"""Talking to a pharmacy server's /internal/... (Pharmacy-Management/api/pharmacy_api/routes/internal.py).

Each server's CONTROL_TOKEN stays in this controller's environment; the servers
table only names the setting that holds it (token_env), so no key is stored in
the database.
"""
from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from .auth import ControlError

# A free server can sleep and take up to a minute to answer the first request.
TIMEOUT = httpx.Timeout(90.0, connect=20.0)
ENV_NAME = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")


def is_local(host: str) -> bool:
    """This computer or a shop's own network: the only places plain http is allowed."""
    h = host.lower().strip("[]")
    if h in ("localhost", "::1") or h.endswith(".local"):
        return True
    ip = h.split(".")
    if len(ip) != 4 or not all(p.isdigit() and int(p) <= 255 for p in ip):
        return False
    a, b = int(ip[0]), int(ip[1])
    return a in (127, 10) or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31)


def normalize_url(raw: str) -> str:
    """'pharmacy-api.example.et/' -> 'https://pharmacy-api.example.et'."""
    s = (raw or "").strip()
    if not s:
        raise ControlError("invalid_field", "Give the server's address.")
    if "://" not in s:
        s = f"https://{s}"
    parts = urlsplit(s)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise ControlError("invalid_field", "That doesn't look like a server address.")
    if parts.scheme == "http" and not is_local(parts.hostname):
        raise ControlError("invalid_field", "Use an address that starts with https://")
    path = parts.path.rstrip("/")
    if path.lower().endswith("/api"):
        path = path[:-4]
    return f"{parts.scheme}://{parts.netloc.lower()}{path}"


class ServerClient:
    """One pharmacy server, called with its CONTROL_TOKEN."""

    def __init__(self, server: dict, http: httpx.Client, environ=os.environ):
        self.server = server
        self.http = http
        self.token = environ.get(server["token_env"]) or ""

    @property
    def name(self) -> str:
        return self.server["name"]

    def _call(self, method: str, path: str, body: dict | None = None) -> Any:
        if not self.token:
            raise ControlError("server_key_missing",
                               f"The key for {self.name} is missing: set {self.server['token_env']} on the controller.", 502)
        try:
            r = self.http.request(method, f"{self.server['url']}{path}", json=body,
                                  headers={"Authorization": f"Bearer {self.token}"})
        except httpx.HTTPError as exc:
            raise ControlError("server_unreachable", f"Can't reach {self.name} ({type(exc).__name__}). "
                               "Check its address and that it is running.", 502) from exc
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 401:
            raise ControlError("server_key_rejected",
                               f"{self.name} refused the controller's key: its CONTROL_TOKEN and "
                               f"{self.server['token_env']} here must be the same.", 502)
        err = (data.get("error") if isinstance(data, dict) else None) or {}
        if r.status_code == 404 and err.get("code") in (None, "not_found"):
            raise ControlError("no_internal", f"{self.name} doesn't take the controller yet: set DIRECTORY_URL and "
                               "CONTROL_TOKEN on it (Pharmacy-Management README, \"Many pharmacies on one server\").", 502)
        if r.status_code >= 400:
            status = r.status_code if r.status_code < 500 else 502
            raise ControlError(err.get("code") or "server_error", err.get("message") or f"{self.name} answered {r.status_code}.", status)
        return data

    # The pharmacy server's /internal routes, one by one.
    def pharmacies(self) -> list[dict]:
        return self._call("GET", "/internal/pharmacies")["pharmacies"]

    def create(self, name: str, owner: dict, code: str | None = None) -> dict:
        body: dict = {"name": name, "owner": owner}
        if code:
            body["code"] = code
        return self._call("POST", "/internal/pharmacies", body)["pharmacy"]

    def adopt(self, db_url_env: str, code: str | None = None, name: str | None = None) -> dict:
        body = {"db_url_env": db_url_env, **({"code": code} if code else {}), **({"name": name} if name else {})}
        return self._call("POST", "/internal/pharmacies/adopt", body)["pharmacy"]

    def update(self, code: str, **fields: Any) -> dict:
        return self._call("PATCH", f"/internal/pharmacies/{code}", fields)["pharmacy"]

    def owner_password(self, code: str, password: str, username: str | None = None) -> dict:
        body = {"password": password, **({"username": username} if username else {})}
        return self._call("POST", f"/internal/pharmacies/{code}/owner-password", body)

    def stats(self, code: str) -> dict:
        return self._call("GET", f"/internal/pharmacies/{code}/stats")

    def all_stats(self) -> list[dict]:
        return self._call("GET", "/internal/stats")["pharmacies"]
