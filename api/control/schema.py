"""The controller's own tables. Safe to run on every start (IF NOT EXISTS).

    admins / admin_sessions   the people who own SEER Pharmacy and may use this controller
    servers                   pharmacy servers (Pharmacy-Management/api in "many pharmacies" mode)
    pharmacies                the client pharmacies: which server, status, plan, owner's contact
    audit                     who did what, and when

No pharmacy data lives here: sales, stock, customers and patients stay in each
pharmacy's own database on its server. The controller asks for totals when it
shows them.
"""
from __future__ import annotations

from .db import Conn

TABLES = """
CREATE TABLE IF NOT EXISTS admins (
    id               {pk},
    username         TEXT NOT NULL UNIQUE,
    full_name        TEXT NOT NULL,
    pw_hash          TEXT NOT NULL,
    active           BOOLEAN NOT NULL DEFAULT TRUE,
    failed_attempts  INTEGER NOT NULL DEFAULT 0,
    locked_until     {ts},
    created_at       {ts} NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_sessions (
    token_hash  TEXT PRIMARY KEY,
    admin_id    {fk} NOT NULL REFERENCES admins(id),
    created_at  {ts} NOT NULL,
    expires_at  {ts} NOT NULL
);

CREATE TABLE IF NOT EXISTS servers (
    id          {pk},
    name        TEXT NOT NULL,
    url         TEXT NOT NULL,
    token_env   TEXT NOT NULL,
    created_at  {ts} NOT NULL
);

CREATE TABLE IF NOT EXISTS pharmacies (
    code         TEXT PRIMARY KEY,
    server_id    {fk} NOT NULL REFERENCES servers(id),
    name         TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active',
    plan         TEXT NOT NULL DEFAULT 'trial',
    owner_name   TEXT,
    owner_phone  TEXT,
    city         TEXT,
    notes        TEXT,
    created_at   {ts} NOT NULL,
    created_by   {fk} REFERENCES admins(id)
);

CREATE TABLE IF NOT EXISTS audit (
    id          {pk},
    admin_id    {fk} REFERENCES admins(id),
    action      TEXT NOT NULL,
    code        TEXT,
    details     TEXT,
    created_at  {ts} NOT NULL
);
"""


def create_tables(conn: Conn) -> None:
    if conn.dialect == "postgres":
        sql = TABLES.format(pk="BIGSERIAL PRIMARY KEY", fk="BIGINT", ts="TIMESTAMPTZ")
    else:
        sql = TABLES.format(pk="INTEGER PRIMARY KEY AUTOINCREMENT", fk="INTEGER", ts="TEXT")
    conn.executescript(sql)
