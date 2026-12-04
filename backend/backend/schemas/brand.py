from pydantic import BaseModel, Field, field_validator

from backend.types import DataType

MAX_BRAND_COMPARE = 4


class TrendAllPeriodsQuery(BaseModel):
    brand_names: list[str] = Field(...)
    data_type: DataType = "retail"

    @field_validator("brand_names", mode="before")
    @classmethod
    def split_brand_names(cls, value: str | list[str]) -> list[str]:
        parts = value if isinstance(value, str) else ",".join(map(str, value))
        names = [name.strip() for name in parts.split(",") if name.strip()][
            :MAX_BRAND_COMPARE
        ]
        if not names:
            raise ValueError("brand_names 不能为空")
        return names
