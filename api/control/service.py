"""What the controller does: the pharmacy list with how each is doing, creating and
suspending pharmacies, owner passwords, servers, and the code lookup the apps use.

Every change to a pharmacy goes to its server first, then to this register, and
is written to the audit. If the register write fails after the server said yes,
the pharmacy shows up under "On a server, not in the controller" with an Add button.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from .auth import ControlError, now
from .db import Conn
from .servers import ENV_NAME, ServerClient, normalize_url

PLANS = ("trial", "paid", "free")
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
DETAIL_FIELDS = ("owner_name", "owner_phone", "city", "notes")


def normalize_code(raw: Any) -> str | None:
    """'7k2q-9xmd' -> '7K2Q9XMD' (the same rule as the pharmacy server)."""
    s = re.sub(r"[\s-]", "", str(raw or "")).upper()
    return s if re.fullmatch(r"[A-Z0-9]{4,20}", s) else None


def display_code(code: str) -> str:
    return f"{code[:4]}-{code[4:]}" if len(code) == 8 else code


def new_password() -> str:
    """A first password for an owner, easy to read out: 'kp7m-x2q9'."""
    pick = "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(8))
    return f"{pick[:4]}-{pick[4:]}"


def audit(conn: Conn, admin: dict | None, action: str, code: str | None = None, **details: Any) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO audit (admin_id, action, code, details, created_at) VALUES (?, ?, ?, ?, ?)",
                     (admin["id"] if admin else None, action, code, json.dumps(details, default=str) if details else None, now()))


# --- Servers ----------------------------------------------------------------
def servers(conn: Conn) -> list[dict]:
    return conn.all("SELECT * FROM servers ORDER BY id")


def get_server(conn: Conn, server_id: Any = None) -> dict:
    rows = servers(conn)
    if not rows:
        raise ControlError("no_server", "Add a pharmacy server first (Servers).", 400)
    if server_id in (None, ""):
        return rows[0]
    for s in rows:
        if str(s["id"]) == str(server_id):
            return s
    raise ControlError("not_found", "There is no such server.", 404)


def public_server(s: dict, environ=os.environ, count: int | None = None) -> dict:
    return {"id": s["id"], "name": s["name"], "url": s["url"], "token_env": s["token_env"],
            "key_set": bool(environ.get(s["token_env"])), "created_at": s["created_at"],
            **({"pharmacies": count} if count is not None else {})}


def _check_server(server: dict, http: httpx.Client) -> int:
    """The server answers the controller with its key: returns how many pharmacies it has."""
    return len(ServerClient(server, http).pharmacies())


def add_server(conn: Conn, http: httpx.Client, admin: dict, data: dict) -> dict:
    name = (data.get("name") or "").strip() or "Pharmacy server"
    url = normalize_url(data.get("url", ""))
    token_env = (data.get("token_env") or "").strip().upper()
    if not ENV_NAME.fullmatch(token_env):
        raise ControlError("invalid_field", "Give the name of the controller setting that holds the server's key, "
                           "e.g. PHARMACY_SERVER_TOKEN.")
    _check_server({"name": name, "url": url, "token_env": token_env}, http)
    with conn.transaction():
        sid = conn.insert("INSERT INTO servers (name, url, token_env, created_at) VALUES (?, ?, ?, ?)",
                          (name[:80], url, token_env, now()))
    audit(conn, admin, "server.add", None, name=name, url=url)
    return public_server(conn.one("SELECT * FROM servers WHERE id = ?", (sid,)))


def update_server(conn: Conn, http: httpx.Client, admin: dict, server_id: Any, data: dict) -> dict:
    """Rename it, or give its new address after a move (every pharmacy on it follows)."""
    s = get_server(conn, server_id)
    name = (data.get("name") or s["name"]).strip()[:80]
    url = normalize_url(data["url"]) if data.get("url") else s["url"]
    if url != s["url"]:
        _check_server({**s, "url": url}, http)
    with conn.transaction():
        conn.execute("UPDATE servers SET name = ?, url = ? WHERE id = ?", (name, url, s["id"]))
    audit(conn, admin, "server.update", None, server=s["id"], name=name, url=url, old_url=s["url"])
    return public_server(get_server(conn, s["id"]))


def ensure_server_from_env(conn: Conn, environ=os.environ) -> None:
    """PHARMACY_SERVER_URL (+ PHARMACY_SERVER_TOKEN): the first server, so a fresh controller is ready to use."""
    url = environ.get("PHARMACY_SERVER_URL")
    if not url or servers(conn):
        return
    try:
        url = normalize_url(url)
    except ControlError:
        return
    with conn.transaction():
        conn.execute("INSERT INTO servers (name, url, token_env, created_at) VALUES (?, ?, ?, ?)",
                     ("Main server", url, "PHARMACY_SERVER_TOKEN", now()))


# --- Pharmacies -------------------------------------------------------------
def _row(conn: Conn, code: Any) -> dict:
    c = normalize_code(code)
    row = conn.one("SELECT * FROM pharmacies WHERE code = ?", (c,)) if c else None
    if not row:
        raise ControlError("not_found", "There is no pharmacy with this code.", 404)
    return row


def api_url(server: dict, code: str) -> str:
    """Where a pharmacy's apps talk to: its server, at its own address on it."""
    return f"{server['url']}/p/{code}"


def _ago(ts: str | None) -> timedelta | None:
    if not ts:
        return None
    return now() - datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(timezone.utc)


def attention(p: dict, stats: dict | None, error: str | None) -> list[dict]:
    """What needs a look, most serious first: {level: bad|warn|info, text}."""
    out: list[dict] = []
    if error:
        out.append({"level": "bad", "text": error})
    if p["status"] == "suspended":
        out.append({"level": "warn", "text": "Suspended"})
    if not stats:
        return out
    if stats.get("refused_offline_sales_7d"):
        out.append({"level": "bad", "text": f"{stats['refused_offline_sales_7d']} offline sale(s) refused this week"})
    created = _ago(p["created_at"])
    last_sale = _ago(stats.get("last_sale_at"))
    if p["status"] == "active" and created and created > timedelta(days=2) and (last_sale is None or last_sale > timedelta(hours=24)):
        out.append({"level": "warn", "text": "No sales in 24 hours" if last_sale else "No sales yet"})
    if stats.get("offline_sales_today"):
        out.append({"level": "info", "text": f"{stats['offline_sales_today']} sale(s) made offline today"})
    fridge = _ago(stats.get("last_temperature_at"))
    if p["status"] == "active" and created and created > timedelta(days=2) and (fridge is None or fridge > timedelta(hours=26)):
        out.append({"level": "info", "text": "Fridge not logged in 24 hours" if fridge else "Fridge log not used"})
    return out


def view(p: dict, server: dict | None, stats: dict | None = None, error: str | None = None) -> dict:
    return {
        "code": p["code"], "display_code": display_code(p["code"]), "name": p["name"], "status": p["status"],
        "plan": p["plan"], "owner_name": p["owner_name"], "owner_phone": p["owner_phone"], "city": p["city"],
        "notes": p["notes"], "created_at": p["created_at"],
        "server": {"id": server["id"], "name": server["name"]} if server else None,
        "api_url": api_url(server, p["code"]) if server else None,
        "stats": stats, "error": error, "attention": attention(p, stats, error),
    }


def overview(conn: Conn, http: httpx.Client) -> dict:
    """The dashboard: every pharmacy with its totals, servers' state, and pharmacies not yet in the controller."""
    server_rows = servers(conn)
    live: dict[tuple[int, str], dict] = {}
    server_state: dict[int, dict] = {}
    for s in server_rows:
        try:
            for item in ServerClient(s, http).all_stats():
                live[(s["id"], item["pharmacy"]["code"])] = item
            server_state[s["id"]] = {"ok": True}
        except ControlError as exc:
            server_state[s["id"]] = {"ok": False, "error": exc.message}
    by_id = {s["id"]: s for s in server_rows}
    pharmacies = []
    for p in conn.all("SELECT * FROM pharmacies ORDER BY name"):
        server = by_id.get(p["server_id"])
        state = server_state.get(p["server_id"], {"ok": False, "error": "Its server is not in the controller."})
        item = live.pop((p["server_id"], p["code"]), None)
        if not state["ok"]:
            pharmacies.append(view(p, server, None, state["error"]))
        elif item is None:
            pharmacies.append(view(p, server, None, "Not on its server any more."))
        else:
            pharmacies.append(view(p, server, item.get("stats"), item.get("error")))
    unlisted = [{"server": {"id": sid, "name": by_id[sid]["name"]}, **item["pharmacy"]} for (sid, _), item in live.items()]
    active = [p for p in pharmacies if p["status"] == "active"]
    totals = {
        "pharmacies": len(pharmacies), "active": len(active),
        "today": {k: sum((p["stats"] or {}).get("today", {}).get(k, 0) for p in active) for k in ("count", "total")},
        "month": {k: sum((p["stats"] or {}).get("month", {}).get(k, 0) for p in active) for k in ("count", "total")},
        "attention": sum(1 for p in pharmacies if any(a["level"] in ("bad", "warn") for a in p["attention"])),
    }
    counts = {s["id"]: sum(1 for p in pharmacies if p["server"] and p["server"]["id"] == s["id"]) for s in server_rows}
    return {"totals": totals, "pharmacies": pharmacies, "unlisted": unlisted,
            "servers": [{**public_server(s, count=counts[s["id"]]), **server_state[s["id"]]} for s in server_rows]}


def pharmacy(conn: Conn, http: httpx.Client, code: Any) -> dict:
    p = _row(conn, code)
    server = get_server(conn, p["server_id"])
    try:
        stats = ServerClient(server, http).stats(p["code"])["stats"]
        out = view(p, server, stats)
    except ControlError as exc:
        out = view(p, server, None, exc.message)
    out["activity"] = conn.all("SELECT a.created_at, a.action, a.details, ad.full_name AS by_name FROM audit a "
                               "LEFT JOIN admins ad ON ad.id = a.admin_id WHERE a.code = ? ORDER BY a.id DESC LIMIT 30",
                               (p["code"],))
    return out


def _details(data: dict) -> dict:
    out = {}
    for k in DETAIL_FIELDS:
        if k in data:
            v = (data.get(k) or "").strip()
            out[k] = v[:500] if k == "notes" else v[:120]
    if "plan" in data:
        if data["plan"] not in PLANS:
            raise ControlError("invalid_field", "Plan must be trial, paid or free.")
        out["plan"] = data["plan"]
    return out


def _register(conn: Conn, admin: dict, server: dict, made: dict, data: dict) -> dict:
    details = {"plan": "trial", **_details(data)}
    with conn.transaction():
        conn.execute(
            "INSERT INTO pharmacies (code, server_id, name, status, plan, owner_name, owner_phone, city, notes, created_at, created_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (made["code"], server["id"], made["name"], made["status"], details["plan"], details.get("owner_name") or None,
             details.get("owner_phone") or None, details.get("city") or None, details.get("notes") or None, now(), admin["id"]))
    return _row(conn, made["code"])


def create_pharmacy(conn: Conn, http: httpx.Client, admin: dict, data: dict) -> dict:
    """A new client pharmacy: its database and owner login on the server, then its place here."""
    server = get_server(conn, data.get("server_id"))
    _details(data)  # check everything before the server makes anything
    owner_username = (data.get("owner_username") or "").strip().lower()
    password = (data.get("owner_password") or "").strip() or new_password()
    code = data.get("code") or None
    if code and not normalize_code(code):
        raise ControlError("invalid_field", "A pharmacy code is 4–20 letters and digits.")
    if code and conn.one("SELECT code FROM pharmacies WHERE code = ?", (normalize_code(code),)):
        raise ControlError("code_taken", "That code is already used by another pharmacy.", 409)
    made = ServerClient(server, http).create(
        (data.get("name") or "").strip(),
        {"username": owner_username, "password": password, "full_name": (data.get("owner_name") or "").strip()},
        normalize_code(code) if code else None)
    row = _register(conn, admin, server, made, data)
    audit(conn, admin, "pharmacy.create", made["code"], name=made["name"], owner_username=owner_username, server=server["name"])
    return {"pharmacy": view(row, server), "owner": {"username": owner_username, "password": password}}


def adopt_pharmacy(conn: Conn, http: httpx.Client, admin: dict, data: dict) -> dict:
    """A pharmacy that already has its database on the server (the first pharmacy): put it here too."""
    server = get_server(conn, data.get("server_id"))
    _details(data)
    code = data.get("code") or None
    if code and not normalize_code(code):
        raise ControlError("invalid_field", "A pharmacy code is 4–20 letters and digits.")
    if code and conn.one("SELECT code FROM pharmacies WHERE code = ?", (normalize_code(code),)):
        raise ControlError("already_here", "That pharmacy is already in the controller.", 409)
    client = ServerClient(server, http)
    listed = {p["code"]: p for p in client.pharmacies()}
    wanted = normalize_code(code) if code else None
    if wanted and wanted in listed and not data.get("db_url_env"):
        made = listed[wanted]  # already on the server's list: just add it here
    else:
        made = client.adopt((data.get("db_url_env") or "DATABASE_URL").strip(), wanted, (data.get("name") or "").strip() or None)
    if conn.one("SELECT code FROM pharmacies WHERE code = ?", (made["code"],)):
        raise ControlError("already_here", "That pharmacy is already in the controller.", 409)
    if (data.get("name") or "").strip() and data["name"].strip() != made["name"]:
        made = client.update(made["code"], name=data["name"].strip())
    row = _register(conn, admin, server, made, data)
    audit(conn, admin, "pharmacy.add_existing", made["code"], name=made["name"], server=server["name"])
    return {"pharmacy": view(row, server)}


def update_pharmacy(conn: Conn, http: httpx.Client, admin: dict, code: Any, data: dict) -> dict:
    p = _row(conn, code)
    server = get_server(conn, p["server_id"])
    fields = _details(data)
    if "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            raise ControlError("invalid_field", "Give the pharmacy a name.")
        if name != p["name"]:
            ServerClient(server, http).update(p["code"], name=name)
        fields["name"] = name[:120]
    if fields:
        with conn.transaction():
            for k, v in fields.items():
                conn.execute(f"UPDATE pharmacies SET {k} = ? WHERE code = ?", (v or None, p["code"]))
        audit(conn, admin, "pharmacy.update", p["code"], **fields)
    return view(_row(conn, p["code"]), server)


def set_status(conn: Conn, http: httpx.Client, admin: dict, code: Any, status: str) -> dict:
    p = _row(conn, code)
    server = get_server(conn, p["server_id"])
    made = ServerClient(server, http).update(p["code"], status=status)
    with conn.transaction():
        conn.execute("UPDATE pharmacies SET status = ? WHERE code = ?", (made["status"], p["code"]))
    audit(conn, admin, "pharmacy.suspend" if status == "suspended" else "pharmacy.reactivate", p["code"])
    return view(_row(conn, p["code"]), server)


def reset_owner_password(conn: Conn, http: httpx.Client, admin: dict, code: Any, data: dict) -> dict:
    p = _row(conn, code)
    server = get_server(conn, p["server_id"])
    password = (data.get("password") or "").strip() or new_password()
    done = ServerClient(server, http).owner_password(p["code"], password, (data.get("username") or "").strip().lower() or None)
    audit(conn, admin, "pharmacy.owner_password", p["code"], username=done["username"])
    return {"username": done["username"], "password": password}


def lookup(conn: Conn, code: Any) -> dict:
    """For a new PC or website: where does the pharmacy with this code live? (public, no sign-in)"""
    c = normalize_code(code)
    p = conn.one("SELECT * FROM pharmacies WHERE code = ?", (c,)) if c else None
    if not p:
        raise ControlError("unknown_pharmacy", "There is no pharmacy with this code. Check it with the pharmacy owner.", 404)
    server = get_server(conn, p["server_id"])
    return {"code": p["code"], "display_code": display_code(p["code"]), "name": p["name"], "status": p["status"],
            "api_url": api_url(server, p["code"])}


def activity(conn: Conn, limit: int = 200) -> list[dict]:
    return conn.all("SELECT a.created_at, a.action, a.code, a.details, ad.full_name AS by_name FROM audit a "
                    "LEFT JOIN admins ad ON ad.id = a.admin_id ORDER BY a.id DESC LIMIT ?", (limit,))
