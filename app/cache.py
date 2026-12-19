from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from app.config import CACHE_DB_PATH


class TranslationCache:
    """Thread-safe persistent SQLite translation cache for instant repeat UI lookups."""

    def __init__(self, db_path: Path = CACHE_DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._mem: dict[tuple[str, str], str] = {}
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._init_db()
        self._preload()

    def _init_db(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS translations (
                    provider TEXT NOT NULL,
                    source TEXT NOT NULL,
                    target TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    hits INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (provider, source)
                )
                """
            )
            self._conn.commit()

    def _preload(self) -> None:
        with self._lock:
            rows = self._conn.execute(
                "SELECT provider, source, target FROM translations ORDER BY updated_at DESC LIMIT 20000"
            ).fetchall()
        for provider, source, target in rows:
            self._mem[(provider, source)] = target

    def get(self, provider: str, source: str) -> str | None:
        return self._mem.get((provider, source))

    def put_many(self, provider: str, pairs: dict[str, str]) -> None:
        if not pairs:
            return
        now = time.time()
        rows = [(provider, src, tgt, now) for src, tgt in pairs.items() if src and tgt]
        if not rows:
            return
        with self._lock:
            for _, src, tgt, _ in rows:
                self._mem[(provider, src)] = tgt
            self._conn.executemany(
                """
                INSERT INTO translations (provider, source, target, updated_at, hits)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(provider, source) DO UPDATE SET
                    target = excluded.target,
                    updated_at = excluded.updated_at,
                    hits = translations.hits + 1
                """,
                rows,
            )
            self._conn.commit()

    def count(self) -> int:
        return len(self._mem)

    def clear(self) -> None:
        with self._lock:
            self._mem.clear()
            self._conn.execute("DELETE FROM translations")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
