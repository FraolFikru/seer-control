"""Admins: the people who own SEER Pharmacy. Username + password, bearer sessions, lockout.

The first admin comes from ADMIN_USERNAME / ADMIN_PASSWORD (like the pharmacy's
OWNER_USERNAME): on every start that admin exists, is active and has that
password, so changing the setting is also how you get back in.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from .db import Conn

PBKDF2_ITERATIONS = 240_000
SESSION_HOURS = 12
MAX_FAILED = 5
LOCK_MINUTES = 10
PASSWORD_RULE = "An admin password needs at least 10 characters."
USERNAME = re.compile(r"[a-z0-9._-]{2,40}")


class AuthError(Exception):
    """Not signed in, or the sign-in is wrong (HTTP 401)."""


class ControlError(Exception):
    """Something the admin can fix, or a pharmacy server's answer (HTTP 400, 404, 409, 502 …)."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def now() -> datetime:
    return datetime.now(timezone.utc)


def _ts(v) -> datetime | None:
    return None if v is None else datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, hexdigest = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(digest.hex(), hexdigest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def public_admin(a: dict) -> dict:
    return {"id": a["id"], "username": a["username"], "full_name": a["full_name"], "active": bool(a["active"]),
            "created_at": a["created_at"]}


def valid_new_admin(username: str, full_name: str, password: str) -> tuple[str, str]:
    username = (username or "").strip().lower()
    if not USERNAME.fullmatch(username):
        raise ControlError("invalid_field", "Username: 2–40 letters, digits, dots, dashes or underscores.")
    if len(password or "") < 10:
        raise ControlError("invalid_field", PASSWORD_RULE)
    return username, (full_name or "").strip() or username.title()


def login(conn: Conn, username: str, password: str) -> dict:
    username = (username or "").strip().lower()
    admin = conn.one("SELECT * FROM admins WHERE username = ?", (username,))
    if not admin or not admin["active"]:
        raise AuthError("Wrong username or password.")
    locked = _ts(admin["locked_until"])
    if locked and locked > now():
        raise AuthError("Too many wrong tries. Try again in a few minutes.")
    if not check_password(password or "", admin["pw_hash"]):
        failed = admin["failed_attempts"] + 1
        lock = now() + timedelta(minutes=LOCK_MINUTES) if failed >= MAX_FAILED else None
        with conn.transaction():
            conn.execute("UPDATE admins SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                         (0 if lock else failed, lock, admin["id"]))
        raise AuthError("Wrong username or password.")
    token = secrets.token_urlsafe(32)
    with conn.transaction():
        conn.execute("UPDATE admins SET failed_attempts = 0, locked_until = NULL WHERE id = ?", (admin["id"],))
        conn.execute("INSERT INTO admin_sessions (token_hash, admin_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                     (_token_hash(token), admin["id"], now(), now() + timedelta(hours=SESSION_HOURS)))
    return {"token": token, "admin": public_admin(admin)}


def admin_from_token(conn: Conn, token: str | None) -> dict:
    if not token:
        raise AuthError("Please sign in.")
    row = conn.one("SELECT a.*, s.expires_at AS session_expires FROM admin_sessions s "
                   "JOIN admins a ON a.id = s.admin_id WHERE s.token_hash = ?", (_token_hash(token),))
    if not row or not row["active"] or _ts(row["session_expires"]) < now():
        raise AuthError("Session expired. Please sign in again.")
    return row


def logout(conn: Conn, token: str) -> None:
    with conn.transaction():
        conn.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (_token_hash(token),))


def create_admin(conn: Conn, username: str, full_name: str, password: str) -> dict:
    username, full_name = valid_new_admin(username, full_name, password)
    if conn.one("SELECT id FROM admins WHERE username = ?", (username,)):
        raise ControlError("username_taken", "There is already an admin with this username.", 409)
    with conn.transaction():
        new_id = conn.insert("INSERT INTO admins (username, full_name, pw_hash, active, created_at) VALUES (?, ?, ?, ?, ?)",
                             (username, full_name, hash_password(password), True, now()))
    return public_admin(conn.one("SELECT * FROM admins WHERE id = ?", (new_id,)))


def set_password(conn: Conn, admin_id: int, password: str) -> None:
    if len(password or "") < 10:
        raise ControlError("invalid_field", PASSWORD_RULE)
    with conn.transaction():
        conn.execute("UPDATE admins SET pw_hash = ?, failed_attempts = 0, locked_until = NULL WHERE id = ?",
                     (hash_password(password), admin_id))
        conn.execute("DELETE FROM admin_sessions WHERE admin_id = ?", (admin_id,))


def _say(msg: str) -> None:
    """One line in the server log (the host's logs). Never the password itself."""
    print(f"[SEER Control] {msg}", flush=True)


def ensure_admin_from_env(conn: Conn) -> None:
    """ADMIN_USERNAME + ADMIN_PASSWORD: that admin exists, is active, and has that password.

    Says in the log what it did, or why it did nothing, so a reset that didn't
    take is easy to see. Spaces or quotes around the values (easy to paste into
    a host's settings by mistake) are ignored."""
    username = (os.environ.get("ADMIN_USERNAME") or "").strip().strip("\"'").strip().lower()
    password = (os.environ.get("ADMIN_PASSWORD") or "").strip().strip("\"'")
    if not username and not password:
        _say("ADMIN_USERNAME / ADMIN_PASSWORD not set: no admin was created or reset.")
        return
    if not USERNAME.fullmatch(username):
        _say(f"ADMIN_USERNAME {username!r} not used: 2-40 letters, digits, '.', '_' or '-' only. No admin was reset.")
        return
    if len(password) < 10:
        _say(f"ADMIN_PASSWORD for '{username}' not used: it has {len(password)} characters, it needs 10 or more. "
             "The old password still works.")
        return
    existing = conn.one("SELECT id, pw_hash, active FROM admins WHERE username = ?", (username,))
    try:
        with conn.transaction():
            if existing:
                if not existing["active"] or not check_password(password, existing["pw_hash"]):
                    conn.execute("UPDATE admins SET pw_hash = ?, active = ?, failed_attempts = 0, locked_until = NULL "
                                 "WHERE id = ?", (hash_password(password), True, existing["id"]))
                    _say(f"Admin '{username}': password set from ADMIN_PASSWORD ({len(password)} characters), "
                         "login unlocked.")
                else:
                    _say(f"Admin '{username}': ADMIN_PASSWORD already in use, nothing to change.")
            else:
                conn.execute("INSERT INTO admins (username, full_name, pw_hash, active, created_at) VALUES (?, ?, ?, ?, ?)",
                             (username, os.environ.get("ADMIN_NAME") or username.title(), hash_password(password), True, now()))
                _say(f"Admin '{username}' created from ADMIN_USERNAME / ADMIN_PASSWORD.")
    except Exception as e:  # usually a second worker did it at the same moment
        if conn.dialect == "postgres":
            conn.raw.rollback()
        _say(f"Admin '{username}': could not save the password ({type(e).__name__}: {e}).")
