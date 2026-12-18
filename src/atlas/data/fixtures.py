"""Fixture-backed data providers."""

import csv
from collections.abc import Iterable
from pathlib import Path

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
