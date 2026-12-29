from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from atlas.data.replay import ReplayProvider

from ..schema import SCHEMA
from .cnc_milling import read_records


class ReplaySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset: Path
    samples: int | None = Field(default=None, ge=1, le=100_000)


def create_replay(settings: ReplaySettings, directory: Path) -> ReplayProvider:
    path = directory / settings.dataset
    with path.open(encoding="utf-8-sig", newline="") as stream:
        records = read_records(stream, path.name, settings.samples)
    return ReplayProvider(SCHEMA, records)
