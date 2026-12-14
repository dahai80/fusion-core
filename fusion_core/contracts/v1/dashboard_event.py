from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

EventType = Literal["lease.state", "eval.verdict", "quote.calibration"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DashboardEvent(StrictModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    event_type: EventType
    ts: datetime
    source: str = Field(min_length=1)
    payload: dict[str, Any]
