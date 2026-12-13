"""SEER Control: the owners' controller for SEER Pharmacy.

    DATABASE_URL            the controller's own database (default: sqlite file in data/)
    ADMIN_USERNAME / ADMIN_PASSWORD   the first admin (and how to get back in)
    PHARMACY_SERVER_URL     the first pharmacy server, e.g. https://pharmacy-management-0dwy.onrender.com
    PHARMACY_SERVER_TOKEN   that server's CONTROL_TOKEN

    uvicorn control.main:app --app-dir api      # or: python -m control serve

The web app (web/, built to web/dist) is served from / ; the API is under /api.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import auth, service
from .auth import AuthError, ControlError
from .db import Conn, Database
from .schema import create_tables
from .servers import TIMEOUT

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIST = REPO_ROOT / "web" / "dist"


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app(database_url: str | None = None, *, http: httpx.Client | None = None, web_dist: Path | None = WEB_DIST) -> FastAPI:
    url = database_url or os.environ.get("DATABASE_URL") or f"sqlite:///{REPO_ROOT / 'data' / 'control.db'}"
    db = Database(url)
    conn = db.connect()
    try:
        create_tables(conn)
        auth.ensure_admin_from_env(conn)
        service.ensure_server_from_env(conn)
    finally:
        conn.close()

    app = FastAPI(title="SEER Control", version="1.0.0", docs_url=None, redoc_url=None)
    app.state.db = db
    app.state.http = http or httpx.Client(timeout=TIMEOUT, follow_redirects=False)

    # Only the code lookup is for other sites (the pharmacy websites): GET, no sign-in header.
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=[], max_age=86400)

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            # Never kept by a browser or a proxy: admin data, and where a pharmacy lives (it can move).
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(AuthError)
    async def _auth(_: Request, exc: AuthError) -> JSONResponse:
        return _error(401, "unauthorized", str(exc))

    @app.exception_handler(ControlError)
    async def _control(_: Request, exc: ControlError) -> JSONResponse:
        return _error(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _bad(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(400, "invalid_field", "Some of the values sent are not valid.")

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error(exc.status_code, {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "error"), str(exc.detail))

    # ------------------------------------------------------------ dependencies
    def get_conn(request: Request) -> Iterator[Conn]:
        c = request.app.state.db.connect()
        try:
            yield c
        finally:
            c.close()

    def admin(request: Request, c: Conn = Depends(get_conn)) -> dict:
        header = request.headers.get("Authorization", "")
        return auth.admin_from_token(c, header[7:] if header.lower().startswith("bearer ") else None)

    async def body(request: Request) -> dict:
        raw = await request.body()
        if not raw.strip():
            return {}
        try:
            data = await request.json()
        except ValueError:
            raise ControlError("bad_json", "Request body must be JSON.")
        if not isinstance(data, dict):
            raise ControlError("bad_json", "Request body must be a JSON object.")
        return data

    def http_of(request: Request) -> httpx.Client:
        return request.app.state.http

    # ------------------------------------------------------------ routes
    @app.get("/api/health")
    def health(c: Conn = Depends(get_conn)):
        c.scalar("SELECT 1")
        return {"ok": True, "app": "seer-control"}

    @app.get("/api/lookup/{code}")
    def lookup(code: str, c: Conn = Depends(get_conn)):
        return service.lookup(c, code)

    @app.post("/api/auth/login")
    def login(d: dict = Depends(body), c: Conn = Depends(get_conn)):
        return auth.login(c, d.get("username", ""), str(d.get("password") or ""))

    @app.post("/api/auth/logout")
    def logout(request: Request, c: Conn = Depends(get_conn)):
        header = request.headers.get("Authorization", "")
        if header.lower().startswith("bearer "):
            auth.logout(c, header[7:])
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(a: dict = Depends(admin)):
        return {"admin": auth.public_admin(a)}

    @app.post("/api/auth/password")
    def change_password(d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn)):
        if not auth.check_password(str(d.get("current") or ""), a["pw_hash"]):
            raise ControlError("wrong_password", "Your current password is not right.")
        auth.set_password(c, a["id"], str(d.get("new") or ""))
        service.audit(c, a, "admin.password")
        return auth.login(c, a["username"], str(d["new"]))

    @app.get("/api/overview")
    def overview(a: dict = Depends(admin), c: Conn = Depends(get_conn), h: httpx.Client = Depends(http_of)):
        return service.overview(c, h)

    @app.post("/api/pharmacies", status_code=201)
    def create(d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return service.create_pharmacy(c, h, a, d)

    @app.post("/api/pharmacies/add-existing", status_code=201)
    def add_existing(d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return service.adopt_pharmacy(c, h, a, d)

    @app.get("/api/pharmacies/{code}")
    def one(code: str, a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return {"pharmacy": service.pharmacy(c, h, code)}

    @app.patch("/api/pharmacies/{code}")
    def update(code: str, d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return {"pharmacy": service.update_pharmacy(c, h, a, code, d)}

    @app.post("/api/pharmacies/{code}/suspend")
    def suspend(code: str, a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return {"pharmacy": service.set_status(c, h, a, code, "suspended")}

    @app.post("/api/pharmacies/{code}/reactivate")
    def reactivate(code: str, a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return {"pharmacy": service.set_status(c, h, a, code, "active")}

    @app.post("/api/pharmacies/{code}/owner-password")
    def owner_password(code: str, d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return service.reset_owner_password(c, h, a, code, d)

    @app.get("/api/servers")
    def list_servers(a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        out = []
        for s in service.servers(c):
            row: dict[str, Any] = service.public_server(s)
            try:
                row.update(ok=True, on_server=service._check_server(s, h))
            except ControlError as exc:
                row.update(ok=False, error=exc.message)
            out.append(row)
        return {"servers": out}

    @app.post("/api/servers", status_code=201)
    def add_server(d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return {"server": service.add_server(c, h, a, d)}

    @app.patch("/api/servers/{server_id}")
    def update_server(server_id: int, d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn), h=Depends(http_of)):
        return {"server": service.update_server(c, h, a, server_id, d)}

    @app.get("/api/admins")
    def list_admins(a: dict = Depends(admin), c: Conn = Depends(get_conn)):
        return {"admins": [auth.public_admin(x) for x in c.all("SELECT * FROM admins ORDER BY id")]}

    @app.post("/api/admins", status_code=201)
    def add_admin(d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn)):
        made = auth.create_admin(c, d.get("username", ""), d.get("full_name", ""), str(d.get("password") or ""))
        service.audit(c, a, "admin.add", None, username=made["username"])
        return {"admin": made}

    @app.patch("/api/admins/{admin_id}")
    def update_admin(admin_id: int, d: dict = Depends(body), a: dict = Depends(admin), c: Conn = Depends(get_conn)):
        target = c.one("SELECT * FROM admins WHERE id = ?", (admin_id,))
        if not target:
            raise ControlError("not_found", "There is no such admin.", 404)
        if "active" in d:
            if target["id"] == a["id"] and not d["active"]:
                raise ControlError("self", "You can't turn off your own login.")
            with c.transaction():
                c.execute("UPDATE admins SET active = ? WHERE id = ?", (bool(d["active"]), admin_id))
                if not d["active"]:
                    c.execute("DELETE FROM admin_sessions WHERE admin_id = ?", (admin_id,))
            service.audit(c, a, "admin.on" if d["active"] else "admin.off", None, username=target["username"])
        return {"admin": auth.public_admin(c.one("SELECT * FROM admins WHERE id = ?", (admin_id,)))}

    @app.get("/api/activity")
    def activity(a: dict = Depends(admin), c: Conn = Depends(get_conn)):
        return {"activity": service.activity(c)}

    # ------------------------------------------------------------ the web app
    if web_dist and (web_dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
    else:
        @app.get("/", include_in_schema=False)
        def _no_web():
            return HTMLResponse("<p>SEER Control API is running. Build the web app: <code>cd web && npm install && npm run build</code></p>")

    return app


_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    # `uvicorn control.main:app` builds the app on first use (tests import the module freely).
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(name)
