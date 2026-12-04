import logging
from collections.abc import Callable, Mapping, Sequence
from importlib.resources import files
from itertools import batched
from typing import Any

import yaml
from sqlalchemy import text
from sqlmodel import Session, select

from backend.types import BrandSalesUpsertRow
from backend.core.exceptions import AppError, ExternalSourceAppError
from backend.services.progress import ProgressReporter
from backend.models.brand import BrandMeta, BrandSales
from backend.models.origin import OriginShareData
from backend.models.overall import SalesData
from backend.sources.cpca_client import CpcaClient
from backend.sources.fetch_result import SourceFetchResult
from backend.sources.yiche_client import YicheBrandClient, YicheOverallClient

logger = logging.getLogger(__name__)

cpca_client = CpcaClient()
yiche_overall_client = YicheOverallClient()
yiche_brand_client = YicheBrandClient()

OVERALL_SALES_FIELDS = ["year", "month", "sales", "data_type", "date_type", "level_type"]
BRAND_SALES_FIELDS = [
    "year",
    "month",
    "brand_id",
    "sales_volume",
    "data_type",
    "date_type",
    "level_type",
]
ORIGIN_SHARE_FIELDS = ["year", "month", "origin", "sales_volume"]


_BATCH_SIZE = 500


def _batch_upsert(
    db: Session,
    model: type,
    records: Sequence[Mapping[str, Any]],
    fields: Sequence[str],
) -> int:
    if not records:
        return 0

    table = model.__tablename__
    cols = ", ".join(fields)
    updates = ", ".join(f"{field}=VALUES({field})" for field in fields)
    placeholders = ", ".join(f":{field}" for field in fields)
    sql = text(
        f"INSERT INTO {table} ({cols}) VALUES ({placeholders}) "
        f"ON DUPLICATE KEY UPDATE {updates}"
    )

    total = 0
    for batch in batched(records, _BATCH_SIZE):
        db.execute(sql, [{field: rec.get(field) for field in fields} for rec in batch])
        db.commit()
        total += len(batch)
    return total


def _refresh_status(overall_ok: bool, brand_ok: bool) -> str:
    match (overall_ok, brand_ok):
        case (True, True):
            return "success"
        case (False, False):
            return "failed"
        case _:
            return "partial_failure"


def _normalize_brand_records(
    records: Sequence[Mapping[str, Any]],
    master_id_to_brand_id: dict[int, int],
) -> list[BrandSalesUpsertRow]:
    return [
        {
            "year": rec["year"],
            "month": rec["month"],
            "brand_id": brand_id,
            "sales_volume": rec.get("sales_volume"),
            "data_type": rec.get("data_type", "retail"),
            "date_type": rec.get("date_type", "monthly"),
            "level_type": rec.get("level_type", "all"),
        }
        for rec in records
        if (brand_id := master_id_to_brand_id.get(rec["master_id"]))
    ]


META_DATA_PATH = files("backend") / "meta_data.yaml"


def refresh_brand_meta(db: Session) -> dict[str, Any]:
    try:
        if not META_DATA_PATH.is_file():
            raise AppError(message=f"meta_data.yaml 不存在: {META_DATA_PATH}")

        data = yaml.safe_load(META_DATA_PATH.read_text(encoding="utf-8"))

        if not isinstance(data, dict):
            raise AppError(message="meta_data.yaml 格式错误，根节点必须是对象")

        brands: dict[str, Any] = data.get("brands", {})
        if not brands:
            return {"status": "skipped", "reason": "no brands in yaml"}

        inserted, updated = _sync_brand_meta_rows(db, brands)
        db.commit()
        logger.info("BrandMeta 刷新完成: 新增 %s, 更新 %s", inserted, updated)
        return {
            "inserted": inserted,
            "updated": updated,
            "total": len(brands),
            "status": "success",
        }
    except Exception:
        logger.exception("BrandMeta 刷新失败")
        raise


def _sync_brand_meta_rows(db: Session, brands: dict[str, Any]) -> tuple[int, int]:
    existing_map = {r.brand_name: r for r in db.exec(select(BrandMeta)).all()}
    inserted = 0
    updated = 0
    for en_name, info in brands.items():
        cn_name = info.get("name", "") if isinstance(info, dict) else str(info)
        master_id = info.get("master_id") if isinstance(info, dict) else None
        if not cn_name:
            continue
        if row := existing_map.get(cn_name):
            changed = False
            if en_name and row.brand_name_en != en_name:
                row.brand_name_en = en_name
                changed = True
            if master_id is not None and row.master_id != master_id:
                row.master_id = master_id
                changed = True
            if changed:
                updated += 1
        else:
            db.add(
                BrandMeta(
                    brand_name=cn_name, brand_name_en=en_name, master_id=master_id
                )
            )
            inserted += 1
    return inserted, updated


def _fetch_and_upsert_overall(
    db: Session,
    *,
    reporter: ProgressReporter | None,
) -> tuple[SourceFetchResult, int]:
    if reporter:
        reporter.phase_progress("sales", 0, 1, detail="拉取易车总体销量...")
    overall_fr = yiche_overall_client.fetch_overall_sales()
    overall_count = _batch_upsert(
        db, SalesData, overall_fr.records, OVERALL_SALES_FIELDS
    )
    return overall_fr, overall_count


def _fetch_and_upsert_brand(
    db: Session,
    rows: Sequence[BrandMeta],
    *,
    reporter: ProgressReporter | None,
    on_brand_progress: Callable[[int, int], None] | None,
) -> tuple[SourceFetchResult | None, int]:
    if not rows:
        return None, 0
    master_id_to_brand_id = {
        r.master_id: r.id for r in rows if r.master_id is not None and r.id is not None
    }
    if reporter:
        reporter.phase_progress("sales", 0, 1, detail="总体销量完成，拉取品牌销量...")
    brand_fr = yiche_brand_client.fetch_brand_sales(
        list(master_id_to_brand_id.keys()),
        on_progress=on_brand_progress,
    )
    normalized = _normalize_brand_records(
        brand_fr.records,
        master_id_to_brand_id,
    )
    brand_count = _batch_upsert(db, BrandSales, normalized, BRAND_SALES_FIELDS)
    return brand_fr, brand_count


def refresh_sales_data(
    db: Session,
    *,
    reporter: ProgressReporter | None = None,
    on_brand_progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    try:
        overall_fr, overall_count = _fetch_and_upsert_overall(db, reporter=reporter)
        rows = db.exec(
            select(BrandMeta).where(
                BrandMeta.__table__.c.master_id.isnot(None)
            )
        ).all()
        brand_fr, brand_count = _fetch_and_upsert_brand(
            db, rows, reporter=reporter, on_brand_progress=on_brand_progress
        )

        overall_ok = overall_fr.ok
        brand_ok = brand_fr.ok if brand_fr else True
        refresh_status = _refresh_status(overall_ok, brand_ok)
        source_errors = overall_fr.to_error_map("overall") | (
            brand_fr.to_error_map("brand") if brand_fr else {"brand": None}
        )

        logger.info(
            "销量数据刷新完成: 总体 %s 条, 品牌 %s 条, status=%s",
            overall_count,
            brand_count,
            refresh_status,
        )
        if refresh_status == "failed":
            raise ExternalSourceAppError(
                f"外部源全部失败: overall={source_errors['overall']}; brand={source_errors['brand']}"
            )
        return {
            "overall_count": overall_count,
            "brand_count": brand_count,
            "records_count": overall_count + brand_count,
            "status": refresh_status,
            "source_errors": source_errors,
        }
    except Exception:
        logger.exception("销量数据刷新失败")
        raise


def refresh_origin_data(db: Session) -> dict[str, Any]:
    try:
        origin_fr = cpca_client.get_country_data()

        origin_count = _batch_upsert(
            db,
            OriginShareData,
            origin_fr.records,
            ORIGIN_SHARE_FIELDS,
        )

        refresh_status = "success" if origin_fr.ok else "failed"
        logger.info(
            "国别数据刷新完成: %s 条, status=%s", origin_count, refresh_status
        )
        if refresh_status == "failed":
            raise ExternalSourceAppError(
                f"外部源失败: origin={origin_fr.error_summary()}"
            )
        return {
            "origin_count": origin_count,
            "records_count": origin_count,
            "status": refresh_status,
            "source_errors": {"origin": origin_fr.error_summary()},
        }
    except Exception:
        logger.exception("国别数据刷新失败")
        raise
