from typing import cast

from sqlmodel import Session, select

from backend.types import DataType, LevelType, MarketRawRow
from backend.models.overall import SalesData


def get_raw_market_data(db: Session) -> list[MarketRawRow]:
    columns = SalesData.__table__.c
    rows = db.exec(
        select(SalesData)
        .where(columns.date_type == "monthly")
        .order_by(columns.year, columns.month, columns.level_type)
    ).all()
    return [_to_market_row(row) for row in rows]


def _to_market_row(row: SalesData) -> MarketRawRow:
    return {
        "year": row.year,
        "month": row.month,
        "data_type": cast(DataType, row.data_type),
        "level_type": cast(LevelType, row.level_type),
        "sales": float(row.sales or 0),
    }
