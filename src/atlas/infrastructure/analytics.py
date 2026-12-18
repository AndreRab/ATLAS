"""Bounded local metrics with explicit scope for querying request data."""

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from atlas.core.config import AnalyticsConfig
from atlas.core.contracts import ExecutionContext, Metric

_IDENTIFIER = re.compile(r"[A-Za-z0-9_.-]{1,80}")
_TAGS = {"agent", "bundle", "model", "source", "status", "tool"}


class SQLiteAnalytics:
    def __init__(self, path: Path, config: AnalyticsConfig) -> None:
        self.config = config
        self.db = sqlite3.connect(path)
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS atlas_metrics (
                    id INTEGER PRIMARY KEY, version INTEGER NOT NULL DEFAULT 1,
                    timestamp TEXT NOT NULL, name TEXT NOT NULL, value REAL NOT NULL,
                    unit TEXT, tags TEXT NOT NULL, session_id TEXT NOT NULL, request_id TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS atlas_metrics_name_time
                    ON atlas_metrics(name, timestamp);
                CREATE INDEX IF NOT EXISTS atlas_metrics_scope
                    ON atlas_metrics(session_id, name, timestamp);
            """)
        except BaseException:
            self.db.close()
            raise

    def emit_metric(self, metric: Metric, context: ExecutionContext) -> None:
        if not _IDENTIFIER.fullmatch(metric.name):
            raise ValueError("Invalid metric name")
        tags = {
            key: value
            for key, value in metric.tags.items()
            if key in _TAGS and _IDENTIFIER.fullmatch(value)
        }
        now = metric.timestamp.astimezone(UTC).isoformat()
        with self.db:
            self.db.execute(
                """
                INSERT INTO atlas_metrics (timestamp, name, value, unit, tags, session_id, request_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    now,
                    metric.name,
                    metric.value,
                    metric.unit,
                    json.dumps(tags),
                    context.session_id,
                    context.request_id,
                ),
            )
            self.db.execute(
                "DELETE FROM atlas_metrics WHERE timestamp < ?", (self._cutoff(),)
            )
            self.db.execute(
                """
                DELETE FROM atlas_metrics WHERE id <= COALESCE((
                    SELECT id FROM atlas_metrics ORDER BY id DESC LIMIT 1 OFFSET ?
                ), 0)
            """,
                (self.config.capacity,),
            )

    def _cutoff(self) -> str:
        return (
            datetime.now(UTC) - timedelta(days=self.config.retention_days)
        ).isoformat()

    def points(
        self,
        name: str,
        session_id: str | None,
        since: datetime | None,
        limit: int,
        before_id: int | None = None,
    ) -> list[dict]:
        filters = ["name = ?", "timestamp >= ?"]
        parameters = [
            name,
            max(self._cutoff(), since.astimezone(UTC).isoformat())
            if since
            else self._cutoff(),
        ]
        if session_id is not None:
            filters.append("session_id = ?")
            parameters.append(session_id)
        if before_id is not None:
            filters.append("id < ?")
            parameters.append(before_id)
        parameters.append(limit)
        rows = self.db.execute(
            "SELECT id, timestamp, value, unit FROM atlas_metrics WHERE "
            + " AND ".join(filters)
            + " ORDER BY id DESC LIMIT ?",
            parameters,
        ).fetchall()
        return [
            {"id": row[0], "timestamp": row[1], "value": row[2], "unit": row[3]}
            for row in reversed(rows)
        ]

    def close(self) -> None:
        self.db.close()
