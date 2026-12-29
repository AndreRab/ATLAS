from asyncio import Lock
from collections.abc import Awaitable, Callable, Iterable
from itertools import chain
from time import monotonic
from uuid import uuid4

from atlas.core.contracts import DataRecord, DataSchema, DataSnapshot
from atlas.data.fixtures import FixtureProvider


class ReplayProvider(FixtureProvider):
    """Advance through queued sources at a configured rate."""

    def __init__(
        self,
        schema: DataSchema,
        records: Iterable[DataRecord],
        *,
        queued: Iterable[Iterable[DataRecord]] = (),
        load_queue: Callable[[], Awaitable[list[list[DataRecord]]]] | None = None,
    ) -> None:
        streams = (tuple(records), *(tuple(stream) for stream in queued))
        if any(not stream for stream in streams):
            raise ValueError("Replay requires at least one sample per source")
        super().__init__(schema, chain.from_iterable(streams))
        self._load_queue = load_queue
        self._start_lock = Lock()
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
        async with self._start_lock:
            if self._load_queue is None:
                return self._start(first, rate, self._records, self._sources)
            streams = await self._load_queue()
            if not streams or any(not stream for stream in streams):
                raise ValueError("Replay requires at least one sample per source")
            records = tuple(chain.from_iterable(streams))
            if any(record.schema_id != self._schema.schema_id for record in records):
                raise ValueError("Replay records do not match the provider schema")
            return self._start(
                first, rate, records, tuple(stream[0].source_id for stream in streams)
            )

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

    def get_snapshot(self) -> DataSnapshot:
        self.status()
        return DataSnapshot(self._steps, self._position)

    async def get_current_state(self) -> DataRecord:
        return self.get_snapshot().current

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
        return self.get_snapshot().history(limit)
