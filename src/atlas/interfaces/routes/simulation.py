"""Versioned ATLAS HTTP API."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
)

from atlas.application.simulation import ReplayChanged
from atlas.interfaces.dependencies import Runtime

router = APIRouter()


class StartReplay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_sample: PositiveInt
    steps_per_second: float = Field(default=1, ge=0.1, le=60, allow_inf_nan=False)


@router.get("/simulation")
async def simulation(runtime: Runtime):
    return runtime.simulations.status()


@router.post("/simulation/{provider_id}/start")
async def start_simulation(runtime: Runtime, provider_id: str, body: StartReplay):
    try:
        return await runtime.simulations.start(
            provider_id, body.start_sample, body.steps_per_second
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.get("/simulation/{provider_id}/steps")
async def simulation_steps(
    runtime: Runtime,
    provider_id: str,
    run: str,
    start: PositiveInt = 1,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    try:
        return runtime.simulations.steps(provider_id, run, start, limit)
    except ReplayChanged:
        raise HTTPException(409, "Replay has changed") from None


@router.post("/simulation/{provider_id}/stop")
async def stop_simulation(runtime: Runtime, provider_id: str):
    return runtime.simulations.stop(provider_id)


@router.post("/simulation/{provider_id}/resume")
async def resume_simulation(runtime: Runtime, provider_id: str):
    return runtime.simulations.resume(provider_id)
