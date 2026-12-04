from typing import Any, ClassVar

from sqlmodel import SQLModel, Field
from sqlalchemy import UniqueConstraint, Index, Column, Numeric, String, Table


class OriginShareData(SQLModel, table=True):
    # sqlmodel 将 __tablename__ 标注为 declared_attr，字面量赋值需放宽为 Any
    __tablename__: Any = "origin_share_data"
    __table__: ClassVar[Table]
    __table_args__ = (
        UniqueConstraint("year", "month", "origin", name="uk_year_month_origin"),
        Index("idx_year_month", "year", "month"),
        Index("idx_origin", "origin"),
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_unicode_ci"},
    )

    id: int | None = Field(default=None, primary_key=True)
    year: int
    month: int
    origin: str = Field(sa_column=Column(String(20), nullable=False))
    sales_volume: float | None = Field(default=None, sa_column=Column(Numeric(15, 4)))
