from typing import Literal
from uuid import UUID

from pydantic import Field

from app.core.schemas import ApiSchema


class StarterContentAction(ApiSchema):
    action: Literal["prepare", "disable"] = "prepare"
    expected_step: int | None = Field(default=None, ge=0)


class StarterContentRead(ApiSchema):
    status: str
    step: int = 0
    total_steps: int
    can_initialize: bool
    source_id: UUID | None = None
    symbol_id: UUID | None = None
    timeframe: str = "1h"
    sample_data: bool = False
    busy: bool = False
