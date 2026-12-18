"""SQLite-backed conversation storage."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path


class ChatStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.executescript("""
                PRAGMA foreign_keys = ON;
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
                    role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_messages_conversation_id
                    ON messages(conversation_id);
            """)
        except BaseException:
            self.db.close()
            raise

    @staticmethod
    def _row(row: sqlite3.Row) -> dict:
        item = dict(row)
        for key in ("created_at", "updated_at"):
            if key in item:
                value = datetime.fromisoformat(item[key])
                item[key] = value.replace(tzinfo=value.tzinfo or UTC)
        if "role" in item:
            item["role"] = item["role"].lower()
        return item

    def conversations(self) -> list[dict]:
        return [
            self._row(row)
            for row in self.db.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC, id DESC"
            )
        ]

    def require_conversation(self, conversation_id: int) -> None:
        if not self.db.execute(
            "SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)
        ).fetchone():
            raise LookupError("Conversation not found")

    def messages(self, conversation_id: int) -> list[dict]:
        self.require_conversation(conversation_id)
        return [
            self._row(row)
            for row in self.db.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            )
        ]

    def append(self, conversation_id: int | None, prompt: str, answer: str) -> int:
        now = datetime.now(UTC).replace(tzinfo=None).isoformat(sep=" ")
        with self.db:
            if conversation_id is None:
                conversation_id = self.db.execute(
                    "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
                    (prompt[:80], now, now),
                ).lastrowid
            else:
                self.require_conversation(conversation_id)
                self.db.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conversation_id),
                )
            self.db.executemany(
                "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                [
                    (conversation_id, "USER", prompt, now),
                    (conversation_id, "ASSISTANT", answer, now),
                ],
            )
        return conversation_id

    def delete(self, conversation_id: int) -> None:
        with self.db:
            self.require_conversation(conversation_id)
            self.db.execute(
                "DELETE FROM messages WHERE conversation_id = ?", (conversation_id,)
            )
            self.db.execute(
                "DELETE FROM conversations WHERE id = ?", (conversation_id,)
            )

    def close(self) -> None:
        self.db.close()
