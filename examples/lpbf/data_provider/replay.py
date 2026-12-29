import asyncio
import csv
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas.core.contracts import DataRecord
from atlas.data.replay import ReplayProvider
from examples.lpbf.data_provider.nist_csv import read_records
from examples.lpbf.schema import SCHEMA


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReplaySettings(Settings):
    dataset: Path | None = None
    datasets: list[Path] = Field(default_factory=list, max_length=32)
    dataset_directory: Path | None = None
    samples: int | None = Field(default=None, ge=1, le=100_000)

    @model_validator(mode="after")
    def validate_sources(self):
        if (
            sum(
                (
                    self.dataset is not None,
                    bool(self.datasets),
                    self.dataset_directory is not None,
                )
            )
            != 1
        ):
            raise ValueError("Set one of dataset, datasets or dataset_directory")
        return self


def natural_order(path: Path) -> tuple:
    parts = re.split(r"([0-9]+)", path.name.casefold())
    return tuple(
        int(part) if index % 2 else part for index, part in enumerate(parts)
    ), path.name


def read_streams(settings: ReplaySettings, directory: Path) -> list[list[DataRecord]]:
    if settings.dataset_directory is not None:
        folder = directory / settings.dataset_directory
        datasets = sorted(
            (
                path
                for path in folder.iterdir()
                if path.is_file() and path.suffix.lower() == ".csv"
            ),
            key=natural_order,
        )
    else:
        datasets = (
            [settings.dataset] if settings.dataset is not None else settings.datasets
        )
    if not datasets:
        raise ValueError("The LPBF replay directory contains no CSV files")
    streams = []
    for dataset in datasets:
        path = directory / dataset
        with path.open(encoding="utf-8-sig", newline="") as stream:
            streams.append(read_records(stream, path.name, settings.samples))
    return streams


class LPBFReplayProvider(ReplayProvider):
    def __init__(self, settings: ReplaySettings, directory: Path) -> None:
        directory = directory.resolve()
        streams = read_streams(settings, directory)

        async def reload_queue() -> list[list[DataRecord]]:
            try:
                return await asyncio.to_thread(read_streams, settings, directory)
            except (OSError, UnicodeError, csv.Error) as error:
                raise ValueError("Could not read the LPBF CSV queue") from error

        super().__init__(
            SCHEMA,
            streams[0],
            queued=streams[1:],
            load_queue=reload_queue if settings.dataset_directory is not None else None,
        )
