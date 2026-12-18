"""Versioned ATLAS HTTP API."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import (
    AwareDatetime,
    BaseModel,
    PositiveInt,
)

from atlas.application.monitoring import UnpublishedMetric
from atlas.core.config import DashboardConfig
from atlas.interfaces.dependencies import Runtime

router = APIRouter()


class Point(BaseModel):
    id: int
    timestamp: AwareDatetime
    value: float
    unit: str | None


class Capabilities(BaseModel):
    analytics: bool


@router.get("/capabilities")
async def capabilities(runtime: Runtime) -> Capabilities:
    return Capabilities(analytics=runtime.monitoring.analytics_enabled)


@router.get("/dashboard")
async def dashboard(runtime: Runtime) -> DashboardConfig:
    return runtime.monitoring.dashboard


@router.get("/run")
async def run_status(runtime: Runtime):
    return runtime.monitoring.run_status()


@router.get("/metrics", response_model=list[Point])
async def metrics(
    runtime: Runtime,
    name: Annotated[str, Query(min_length=1, max_length=80)],
    conversation_id: PositiveInt | None = None,
    since: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before_id: PositiveInt | None = None,
):
    try:
        return runtime.monitoring.points(name, conversation_id, since, limit, before_id)
    except UnpublishedMetric:
        raise HTTPException(404, "Metric is not published") from None
    except LookupError:
        raise HTTPException(404, "Conversation not found") from None
