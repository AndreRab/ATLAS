"""Fixture-backed data providers."""

import csv
from collections.abc import Iterable
from itertools import chain
from pathlib import Path
from time import monotonic
from uuid import uuid4

from atlas.core.contracts import DataRecord, DataSchema


class FixtureProvider:
    """Expose a fixed snapshot and oldest-first history from a finite fixture."""

    def __init__(self, schema: DataSchema, records: Iterable[DataRecord]) -> None:
        self._schema = schema
        self._records = tuple(records)
        if any(record.schema_id != schema.schema_id for record in self._records):
            raise ValueError(
                f"Fixture record does not match schema {schema.schema_id!r}"
            )

    @classmethod
    def from_csv(
        cls, path: Path, schema: DataSchema, source_id: str
    ) -> "FixtureProvider":
        """Read an ISO timestamp column plus schema fields, represented as text."""
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            missing = (schema.fields.keys() | {"timestamp"}) - set(
                reader.fieldnames or ()
            )
            if missing:
                raise ValueError(f"Missing fixture CSV columns: {sorted(missing)}")
            return cls(
                schema,
                (
                    DataRecord(
                        source_id=source_id,
                        timestamp=row["timestamp"],
                        schema_id=schema.schema_id,
                        payload={name: row[name] for name in schema.fields},
                    )
                    for row in reader
                ),
            )

    async def get_current_state(self) -> DataRecord:
        if not self._records:
            raise LookupError("No current state is available")
        return self._records[-1]

    async def get_history(self, limit: int) -> list[DataRecord]:
        if limit < 0:
            raise ValueError("History limit must be nonnegative")
        return list(self._records[-limit:]) if limit else []

    def get_schema(self) -> DataSchema:
        return self._schema


class ReplayProvider(FixtureProvider):
    """Advance through queued sources at a configured rate."""

    def __init__(
        self,
        schema: DataSchema,
        records: Iterable[DataRecord],
        *,
        queued: Iterable[Iterable[DataRecord]] = (),
    ) -> None:
        streams = (tuple(records), *(tuple(stream) for stream in queued))
        if any(not stream for stream in streams):
            raise ValueError("Replay requires at least one sample per source")
        super().__init__(schema, chain.from_iterable(streams))
        self._position = len(self._records)
        self._first = 1
        self._anchor = 1
        self._started: float | None = None
        self._rate = 1.0
        self._run: str | None = None
        self._steps = self._records
        self._sources = tuple(stream[0].source_id for stream in streams)

    def status(self) -> dict:
        if self._started is not None:
            self._position = min(
                len(self._steps),
                self._anchor + int((monotonic() - self._started) * self._rate),
            )
            if self._position == len(self._steps):
                self._started = None
        return {
            "source": self._steps[self._position - 1].source_id,
            "sources": self._sources,
            "samples": len(self._steps),
            "position": self._position,
            "running": self._started is not None,
            "paused": self._run is not None
            and self._started is None
            and self._position < len(self._steps),
            "steps_per_second": self._rate,
            "start_sample": self._first,
            "run": self._run,
        }

    async def start(self, first: int, rate: float = 1) -> dict:
        return self._start(first, rate, self._records, self._sources)

    def _start(
        self,
        first: int,
        rate: float,
        records: tuple[DataRecord, ...],
        sources: tuple[str, ...],
    ) -> dict:
        if not 1 <= first <= len(records):
            raise ValueError("Start sample is outside the available range")
        self._steps = records
        self._sources = sources
        self._first = first
        self._anchor = first
        self._rate = rate
        self._run = str(uuid4())
        self._started = monotonic()
        return self.status()

    def stop(self) -> dict:
        self.status()
        self._started = None
        return self.status()

    def resume(self) -> dict:
        if self.status()["paused"]:
            self._anchor = self._position
            self._started = monotonic()
        return self.status()

    async def get_current_state(self) -> DataRecord:
        self.status()
        return self._steps[self._position - 1]

    def steps(self, start: int, limit: int) -> list[dict]:
        self.status()
        if not self._run:
            return []
        start = max(start, self._first)
        return [
            {"step": index, "record": self._steps[index - 1]}
            for index in range(start, min(start + limit, self._position + 1))
        ]

    async def get_history(self, limit: int) -> list[DataRecord]:
        if limit < 0:
            raise ValueError("History limit must be nonnegative")
        self.status()
        return list(self._steps[max(0, self._position - limit) : self._position])
