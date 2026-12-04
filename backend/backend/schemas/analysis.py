from pydantic import BaseModel, Field

from backend.types import Granularity


class AnalysisTrendQuery(BaseModel):
    years: int = Field(default=3, ge=1, le=10)
    granularity: Granularity = "monthly"
