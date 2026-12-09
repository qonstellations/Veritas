"""Lightweight SQLite TTL cache storing JSON payloads with stale-read support."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class TTLCache:
    """SQLite-backed JSON TTL cache supporting fresh and stale reads."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        clock_fn: Callable[[], float] | None = None,
    ) -> None:
        self._is_memory = str(db_path) == ":memory:"
        self.db_path: Path | str = ":memory:" if self._is_memory else Path(db_path)
        self._clock = clock_fn
        self._lock = threading.Lock()
        self._memory_conn: sqlite3.Connection | None = None

        if not self._is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        else:
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)

        self._init_schema()

    def _now(self) -> float:
        return float(self._clock() if self._clock is not None else time.time())

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        if self._is_memory:
            assert self._memory_conn is not None
            yield self._memory_conn
            return
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ttl_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def get(self, key: str, allow_stale: bool = False) -> Any | None:
        """Return cached JSON payload for key, or None if missing/expired."""
        now = self._now()
        with self._lock, self._connection() as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM ttl_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()

        if row is None:
            return None

        payload_json, expires_at = row
        if not allow_stale and now >= float(expires_at):
            return None

        try:
            return json.loads(payload_json)
        except (TypeError, json.JSONDecodeError):
            return None

    def set(self, key: str, payload: Any, ttl_seconds: int | float) -> None:
        """Store JSON-serializable payload under key with an expiration timestamp."""
        now = self._now()
        expires_at = now + float(ttl_seconds)
        payload_json = json.dumps(payload, default=str)

        with self._lock, self._connection() as conn:
            conn.execute(
                """
                INSERT INTO ttl_cache (cache_key, payload_json, updated_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at,
                    expires_at = excluded.expires_at
                """,
                (key, payload_json, now, expires_at),
            )
            conn.commit()

    def delete(self, key: str) -> None:
        """Remove a cached entry by key if present."""
        with self._lock, self._connection() as conn:
            conn.execute("DELETE FROM ttl_cache WHERE cache_key = ?", (key,))
            conn.commit()

    def clear_expired(self) -> int:
        """Delete expired cache rows and return the number of deleted rows."""
        now = self._now()
        with self._lock, self._connection() as conn:
            cur = conn.execute("DELETE FROM ttl_cache WHERE expires_at <= ?", (now,))
            conn.commit()
            return cur.rowcount

    def close(self) -> None:
        """Close any retained in-memory SQLite connection."""
        with self._lock:
            if self._memory_conn is not None:
                self._memory_conn.close()
                self._memory_conn = None
