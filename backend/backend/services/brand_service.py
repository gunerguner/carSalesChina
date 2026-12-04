from typing import cast

from sqlmodel import Session, select

from backend.types import BrandMetaRow, BrandTrendSeries, DataType
from backend.core.exceptions import NotFoundAppError
from backend.models.brand import BrandMeta, BrandSales


def get_all_brand_meta(db: Session) -> list[BrandMetaRow]:
    columns = BrandMeta.__table__.c
    rows = db.exec(select(BrandMeta).order_by(columns.brand_name.asc())).all()
    return [_to_brand_meta_row(row) for row in rows if row.brand_name]


def _to_brand_meta_row(row: BrandMeta) -> BrandMetaRow:
    return {"brand_id": cast(int, row.id), "brand_name": row.brand_name}


def get_brand_trend_all_periods(
    db: Session,
    brand_names: list[str],
    data_type: DataType,
) -> list[BrandTrendSeries]:
    meta_columns = BrandMeta.__table__.c
    metas = db.exec(
        select(BrandMeta).where(meta_columns.brand_name.in_(brand_names))
    ).all()
    found_names = {meta.brand_name for meta in metas if meta.brand_name}
    if missing := [name for name in brand_names if name not in found_names]:
        raise NotFoundAppError(f"品牌不存在: {', '.join(missing)}")

    id_to_name = {meta.id: meta.brand_name for meta in metas if meta.id is not None}
    ids = list(id_to_name.keys())

    sales_columns = BrandSales.__table__.c
    rows = db.exec(
        select(BrandSales)
        .where(
            sales_columns.brand_id.in_(ids),
            sales_columns.data_type == data_type,
            sales_columns.level_type == "all",
            sales_columns.date_type == "monthly",
        )
        .order_by(sales_columns.year, sales_columns.month)
    ).all()

    data: dict[str, BrandTrendSeries] = {
        name: {"brand_name": name, "monthly_data": []} for name in brand_names
    }
    for row in rows:
        if (brand_name := id_to_name.get(row.brand_id)) is None:
            continue
        data[brand_name]["monthly_data"].append(
            {
                "year": row.year,
                "month": row.month,
                "sales": float(row.sales_volume or 0),
            }
        )

    return [data[name] for name in brand_names]
