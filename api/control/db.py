"""Thin database adapter: one API for SQLite (laptop / tests) and PostgreSQL (cloud).

The same adapter as the pharmacy API (Pharmacy-Management/api/pharmacy_api/db.py):
SQL is written once with `?` placeholders and runs on both engines.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Iterator


class Conn:
    """A single connection plus helpers. Not thread-safe; one per request."""

    def __init__(self, raw: Any, dialect: str):
        self.raw = raw
        self.dialect = dialect
        self._in_tx = False

    # --- Dialect helpers ----------------------------------------------------
    @property
    def for_update(self) -> str:
        return " FOR UPDATE" if self.dialect == "postgres" else ""

    def _sql(self, sql: str) -> str:
        if self.dialect == "postgres":
            return sql.replace("%", "%%").replace("?", "%s")
        return sql

    def _params(self, params: Iterable[Any]) -> tuple:
        if self.dialect == "postgres":
            return tuple(params)
        out = []
        for p in params:
            if isinstance(p, datetime):
                out.append(p.astimezone(timezone.utc).isoformat(timespec="seconds"))
            elif isinstance(p, date):
                out.append(p.isoformat())
            else:
                out.append(p)
        return tuple(out)

    @staticmethod
    def _value(v: Any) -> Any:
        # Postgres returns NUMERIC for SUM(bigint); all our money is integral.
        if isinstance(v, Decimal):
            return int(v) if v == v.to_integral_value() else float(v)
        return v

    @classmethod
    def _norm(cls, row: dict) -> dict:
        for k, v in row.items():
            v = row[k] = cls._value(v)
            if isinstance(v, datetime):
                row[k] = v.astimezone(timezone.utc).isoformat(timespec="seconds")
            elif isinstance(v, date):
                row[k] = v.isoformat()
        return row

    # --- Execution ----------------------------------------------------------
    def execute(self, sql: str, params: Iterable[Any] = ()) -> Any:
        cur = self.raw.cursor()
        cur.execute(self._sql(sql), self._params(params))
        return cur

    def all(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        cur = self.execute(sql, params)
        if cur.description is None:
            return []
        cols = [d[0] for d in cur.description]
        return [self._norm(dict(zip(cols, r))) for r in cur.fetchall()]

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: Iterable[Any] = ()) -> Any:
        cur = self.execute(sql, params)
        row = cur.fetchone()
        return None if row is None else self._value(row[0])

    def executemany(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        cur = self.raw.cursor()
        cur.executemany(self._sql(sql), [self._params(r) for r in rows])

    def insert(self, sql: str, params: Iterable[Any] = ()) -> int:
        """Run an INSERT and return the new id (uses RETURNING, both engines)."""
        cur = self.execute(sql.rstrip().rstrip(";") + " RETURNING id", params)
        return int(cur.fetchone()[0])

    def executescript(self, script: str) -> None:
        if self.dialect == "sqlite":
            self.raw.executescript(script)
        else:
            with self.raw.cursor() as cur:
                cur.execute(script)
            self.raw.commit()

    @contextmanager
    def transaction(self) -> Iterator["Conn"]:
        """Write transaction. Nested calls join the outer transaction."""
        if self._in_tx:
            yield self
            return
        self._in_tx = True
        try:
            if self.dialect == "sqlite":
                self.raw.execute("BEGIN IMMEDIATE")
            yield self
            self.raw.commit()
        except BaseException:
            self.raw.rollback()
            raise
        finally:
            self._in_tx = False

    def close(self) -> None:
        self.raw.close()


def is_unique_violation(exc: BaseException) -> bool:
    """The database refused a second copy of something unique (a client_uuid seen twice)."""
    if isinstance(exc, sqlite3.IntegrityError):
        return "UNIQUE" in str(exc).upper()
    return getattr(exc, "sqlstate", None) == "23505"   # PostgreSQL unique_violation (psycopg)


class Database:
    def __init__(self, url: str):
        self.url = url
        if url.startswith(("postgres://", "postgresql://")):
            self.dialect = "postgres"
        elif url.startswith("sqlite:///") or url == "sqlite://":
            self.dialect = "sqlite"
        else:
            raise ValueError(f"Unsupported DATABASE_URL: {url!r}")

    def connect(self) -> Conn:
        if self.dialect == "sqlite":
            path = self.url[len("sqlite:///"):] if self.url != "sqlite://" else ":memory:"
            if path not in (":memory:", "") and not path.startswith("file:"):
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            raw = sqlite3.connect(path or ":memory:", isolation_level=None,
                                  check_same_thread=False, uri=path.startswith("file:"))
            raw.execute("PRAGMA foreign_keys = ON")
            raw.execute("PRAGMA busy_timeout = 5000")
            if path not in (":memory:", "") and "mode=memory" not in path:
                raw.execute("PRAGMA journal_mode = WAL")
            return Conn(raw, "sqlite")
        import psycopg  # optional dependency, only needed for Postgres

        raw = psycopg.connect(self.url)
        return Conn(raw, "postgres")
