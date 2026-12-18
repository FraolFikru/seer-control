"""Test setup. The controller is tested against the real pharmacy server
(Pharmacy-Management/api), run in-process: set PHARMACY_API_DIR to its api/ folder.
CI checks Pharmacy-Management out next to this repo. Without it, the tests that need
a pharmacy server are skipped and the rest still run.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from control.main import create_app  # noqa: E402

TOKEN = "test-control-token"
SERVER_URL = "https://pharmacy.test"
ADMIN = ("ada", "admin-password-1")


def _pharmacy_api():
    path = os.environ.get("PHARMACY_API_DIR") or str(Path(__file__).resolve().parents[2] / "pharmacy-management" / "api")
    if not Path(path, "pharmacy_api", "pharmacies.py").exists():
        pytest.skip("needs a pharmacy server: set PHARMACY_API_DIR to Pharmacy-Management/api (with many-pharmacies support)")
    if path not in sys.path:
        sys.path.insert(0, path)
    import pharmacy_api
    from pharmacy_api.pharmacies import Directory
    return pharmacy_api, Directory


def pharmacy_server(tmp_path, env=None, default_code=None):
    """A pharmacy server in "many pharmacies" mode on SQLite, reachable as https://pharmacy.test."""
    pharmacy_api, Directory = _pharmacy_api()
    directory = Directory(f"sqlite:///{tmp_path / 'directory.db'}", f"sqlite:///{tmp_path / 'pharmacies' / '{name}.db'}",
                          default_code=default_code, environ=env or {})
    app = pharmacy_api.create_app(directory=directory, control_token=TOKEN)
    return SimpleNamespace(app=app, client=TestClient(app, base_url=SERVER_URL), directory=directory)


class Admin:
    """The controller's API, signed in."""

    def __init__(self, client: TestClient, token: str):
        self.c = client
        self.h = {"Authorization": f"Bearer {token}"}

    def get(self, path):
        return self.c.get(path, headers=self.h)

    def post(self, path, body=None):
        return self.c.post(path, headers=self.h, json=body or {})

    def patch(self, path, body=None):
        return self.c.patch(path, headers=self.h, json=body or {})


def controller(tmp_path, monkeypatch, http=None, server_url=SERVER_URL, token=TOKEN):
    monkeypatch.setenv("ADMIN_USERNAME", ADMIN[0])
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN[1])
    monkeypatch.setenv("PHARMACY_SERVER_URL", server_url)
    monkeypatch.setenv("PHARMACY_SERVER_TOKEN", token)
    app = create_app(f"sqlite:///{tmp_path / 'control.db'}", http=http, web_dist=None)
    return TestClient(app)


def sign_in(client: TestClient, creds=ADMIN) -> Admin:
    r = client.post("/api/auth/login", json={"username": creds[0], "password": creds[1]})
    assert r.status_code == 200, r.json()
    return Admin(client, r.json()["token"])


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """A pharmacy server and a controller that knows it, signed in as the first admin."""
    server = pharmacy_server(tmp_path)
    ctl = controller(tmp_path, monkeypatch, http=server.client)
    return SimpleNamespace(server=server, ctl=ctl, admin=sign_in(ctl))
