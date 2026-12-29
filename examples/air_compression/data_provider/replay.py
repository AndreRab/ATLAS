from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from atlas.data.replay import ReplayProvider
from examples.air_compression.data_provider.metropt3_csv import read_records
from examples.air_compression.schema import SCHEMA


class ReplaySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: Path
    first_sample: int = Field(default=1, ge=1)
    samples: int = Field(ge=1, le=100_000)
    max_gap_seconds: int = Field(default=15, ge=1)


def create_replay(settings: ReplaySettings, directory: Path) -> ReplayProvider:
    path = directory / settings.dataset
    with path.open(encoding="utf-8-sig", newline="") as stream:
        records = read_records(
            stream,
            path.name,
            settings.samples,
            first_sample=settings.first_sample,
            max_gap_seconds=settings.max_gap_seconds,
        )
    return ReplayProvider(SCHEMA, records)
