"""The controller: admins, servers, creating and watching pharmacies, the code lookup.

Most tests drive the real pharmacy server (see conftest.py), so the two can't drift apart.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import ADMIN, SERVER_URL, TOKEN, Admin, controller, pharmacy_server, sign_in


def new_pharmacy(admin: Admin, **extra) -> dict:
    body = {"name": "Abebe Pharmacy", "owner_name": "Abebe Kebede", "owner_username": "abebe", "owner_phone": "+251 911 000000",
            "city": "Addis Ababa", "plan": "trial", **extra}
    r = admin.post("/api/pharmacies", body)
    assert r.status_code == 201, r.json()
    return r.json()


def pharmacy_login(server, code, username, password):
    return server.client.post(f"/p/{code}/api/auth/login", json={"username": username, "password": password})


# ---------------------------------------------------------------- admins (no pharmacy server needed)
def test_admins_sign_in_and_are_locked_out_after_wrong_tries(tmp_path, monkeypatch):
    ctl = controller(tmp_path, monkeypatch)
    assert ctl.get("/api/overview").status_code == 401
    for _ in range(5):
        assert ctl.post("/api/auth/login", json={"username": ADMIN[0], "password": "wrong-password"}).status_code == 401
    r = ctl.post("/api/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]})
    assert r.status_code == 401 and "Too many" in r.json()["error"]["message"]


def test_admins_can_add_and_turn_off_other_admins(tmp_path, monkeypatch):
    admin = sign_in(controller(tmp_path, monkeypatch))
    assert admin.post("/api/admins", {"username": "bel", "full_name": "Bel", "password": "short"}).status_code == 400
    r = admin.post("/api/admins", {"username": "bel", "full_name": "Bel Tesfaye", "password": "another-long-pass"})
    assert r.status_code == 201
    bel = sign_in(admin.c, ("bel", "another-long-pass"))
    me = admin.get("/api/auth/me").json()["admin"]
    assert bel.patch(f"/api/admins/{me['id']}", {"active": False}).status_code == 200
    assert admin.get("/api/overview").status_code == 401  # turned off: signed out everywhere
    assert bel.patch(f"/api/admins/{r.json()['admin']['id']}", {"active": False}).status_code == 400  # not yourself


def test_change_own_password(tmp_path, monkeypatch):
    admin = sign_in(controller(tmp_path, monkeypatch))
    assert admin.post("/api/auth/password", {"current": "nope", "new": "a-new-password"}).status_code == 400
    r = admin.post("/api/auth/password", {"current": ADMIN[1], "new": "a-new-password"})
    assert r.status_code == 200 and r.json()["token"]
    assert admin.c.post("/api/auth/login", json={"username": ADMIN[0], "password": "a-new-password"}).status_code == 200


def test_lookup_of_an_unknown_code_and_who_may_call_it(tmp_path, monkeypatch):
    ctl = controller(tmp_path, monkeypatch)
    r = ctl.get("/api/lookup/ZZZZ-9999", headers={"Origin": "https://pharmacy-counter.vercel.app"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_pharmacy"
    assert r.headers.get("access-control-allow-origin") == "*"   # pharmacy websites may ask
    assert r.headers.get("cache-control") == "no-store"          # never kept: a pharmacy can move
    pre = ctl.options("/api/overview", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET",
                                                "Access-Control-Request-Headers": "authorization"})
    assert "authorization" not in (pre.headers.get("access-control-allow-headers") or "").lower()  # admin calls: not from other sites


# ---------------------------------------------------------------- with a pharmacy server
def test_a_new_pharmacy_gets_its_database_owner_login_and_code(setup):
    made = new_pharmacy(setup.admin)
    p, owner = made["pharmacy"], made["owner"]
    assert len(p["code"]) == 8 and p["display_code"] == f"{p['code'][:4]}-{p['code'][4:]}"
    assert owner["username"] == "abebe" and len(owner["password"]) == 9  # generated: 'kp7m-x2q9'
    assert p["api_url"] == f"{SERVER_URL}/p/{p['code']}"

    r = pharmacy_login(setup.server, p["code"], "abebe", owner["password"])   # the owner can sign in at once
    assert r.status_code == 200 and r.json()["user"]["full_name"] == "Abebe Kebede"

    found = setup.ctl.get(f"/api/lookup/{p['display_code'].lower()}").json()       # what a new PC asks
    assert found == {"code": p["code"], "display_code": p["display_code"], "name": "Abebe Pharmacy", "status": "active",
                     "api_url": p["api_url"]}

    view = setup.admin.get("/api/overview").json()
    assert [x["code"] for x in view["pharmacies"]] == [p["code"]]
    assert view["pharmacies"][0]["stats"]["today"] == {"count": 0, "total": 0}
    assert view["pharmacies"][0]["attention"] == []   # new: nothing to worry about yet
    assert view["totals"]["active"] == 1 and view["unlisted"] == [] and view["servers"][0]["ok"] is True


def test_a_chosen_password_and_code_and_bad_input(setup):
    made = new_pharmacy(setup.admin, owner_password="1234", code="shop-0001")
    assert made["pharmacy"]["code"] == "SHOP0001" and made["owner"]["password"] == "1234"
    r = setup.admin.post("/api/pharmacies", {"name": "Again", "owner_username": "x1", "code": "SHOP0001"})
    assert r.status_code == 409
    r = setup.admin.post("/api/pharmacies", {"name": "", "owner_username": "x1"})
    assert r.status_code == 400 and "name" in r.json()["error"]["message"]
    r = setup.admin.post("/api/pharmacies", {"name": "X", "owner_username": "x1", "plan": "gold"})
    assert r.status_code == 400
    # nothing half-made: a refused form leaves no pharmacy on the server
    view = setup.admin.get("/api/overview").json()
    assert [p["code"] for p in view["pharmacies"]] == ["SHOP0001"] and view["unlisted"] == []


def test_sales_show_up_as_totals(setup):
    made = new_pharmacy(setup.admin)
    code, pw = made["pharmacy"]["code"], made["owner"]["password"]
    token = pharmacy_login(setup.server, code, "abebe", pw).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    expiry = (datetime.now(timezone.utc) + timedelta(days=400)).date().isoformat()
    r = setup.server.client.post(f"/p/{code}/api/stock-in", headers=h, json={"supplier_id": 1, "invoice_no": "T", "payment_method": "cash",
        "lines": [{"product_id": 1, "qty": 1, "qty_mode": "pack", "buy_price": 23000, "expiry_date": expiry, "batch_no": "B"}]})
    assert r.status_code == 201, r.json()
    r = setup.server.client.post(f"/p/{code}/api/sales", headers=h, json={"items": [{"product_id": 1, "sell_mode": "unit", "qty": 3}],
                                                                           "payment_method": "cash"})
    assert r.status_code == 201

    view = setup.admin.get("/api/overview").json()
    assert view["totals"]["today"] == {"count": 1, "total": 10500}
    one = setup.admin.get(f"/api/pharmacies/{code}").json()["pharmacy"]
    assert one["stats"]["month"]["total"] == 10500 and one["stats"]["last_sale_at"]
    assert [a["action"] for a in one["activity"]] == ["pharmacy.create"]


def test_suspend_and_reactivate(setup):
    made = new_pharmacy(setup.admin)
    code, pw = made["pharmacy"]["code"], made["owner"]["password"]
    r = setup.admin.post(f"/api/pharmacies/{code}/suspend")
    assert r.status_code == 200 and r.json()["pharmacy"]["status"] == "suspended"
    r = pharmacy_login(setup.server, code, "abebe", pw)
    assert r.status_code == 403 and r.json()["error"]["code"] == "pharmacy_suspended"
    listed = setup.admin.get("/api/overview").json()["pharmacies"][0]
    assert listed["status"] == "suspended" and {"level": "warn", "text": "Suspended"} in listed["attention"]
    assert setup.ctl.get(f"/api/lookup/{code}").json()["status"] == "suspended"  # a PC can say why

    setup.admin.post(f"/api/pharmacies/{code}/reactivate")
    assert pharmacy_login(setup.server, code, "abebe", pw).status_code == 200


def test_owner_password_reset(setup):
    made = new_pharmacy(setup.admin)
    code = made["pharmacy"]["code"]
    r = setup.admin.post(f"/api/pharmacies/{code}/owner-password")
    assert r.status_code == 200 and r.json()["username"] == "abebe"
    new = r.json()["password"]
    assert pharmacy_login(setup.server, code, "abebe", new).status_code == 200
    assert pharmacy_login(setup.server, code, "abebe", made["owner"]["password"]).status_code == 401
    r = setup.admin.post(f"/api/pharmacies/{code}/owner-password", {"password": "12"})
    assert r.status_code == 400


def test_details_and_rename(setup):
    code = new_pharmacy(setup.admin)["pharmacy"]["code"]
    r = setup.admin.patch(f"/api/pharmacies/{code}", {"name": "Abebe Pharmacy Bole", "plan": "paid", "notes": "Pays by Telebirr"})
    assert r.status_code == 200 and r.json()["pharmacy"]["plan"] == "paid"
    on_server = setup.server.client.get("/internal/pharmacies", headers={"Authorization": f"Bearer {TOKEN}"}).json()["pharmacies"]
    assert on_server[0]["name"] == "Abebe Pharmacy Bole"
    assert setup.admin.patch(f"/api/pharmacies/{code}", {"plan": "gold"}).status_code == 400


def test_the_first_pharmacy_is_found_on_its_server_and_added(tmp_path, monkeypatch):
    # The live pharmacy: its server put it on its list at start (DEFAULT_PHARMACY + DATABASE_URL).
    pharmacy_api, _ = __import__("conftest")._pharmacy_api()
    from pharmacy_api.db import Database
    from pharmacy_api.migrate import migrate
    from pharmacy_api.pharmacies import set_owner
    first = Database(f"sqlite:///{tmp_path / 'first.db'}")
    conn = first.connect()
    migrate(conn, first)
    first.run_seed(conn, "010_reference.sql")
    set_owner(conn, "selam", "Selam", "482913")
    conn.close()
    server = pharmacy_server(tmp_path, env={"DATABASE_URL": first.url}, default_code="BETEL-0001")
    admin = sign_in(controller(tmp_path, monkeypatch, http=server.client))

    view = admin.get("/api/overview").json()
    assert view["pharmacies"] == [] and [u["code"] for u in view["unlisted"]] == ["BETEL0001"]
    r = admin.post("/api/pharmacies/add-existing", {"code": "BETEL-0001", "owner_name": "Selam", "plan": "paid"})
    assert r.status_code == 201, r.json()
    assert r.json()["pharmacy"]["name"] == "Betel Pharmacy & Beauty"
    view = admin.get("/api/overview").json()
    assert [p["code"] for p in view["pharmacies"]] == ["BETEL0001"] and view["unlisted"] == []
    assert admin.post("/api/pharmacies/add-existing", {"code": "BETEL0001"}).status_code == 409
    found = admin.c.get("/api/lookup/betel-0001").json()
    assert found["api_url"] == f"{SERVER_URL}/p/BETEL0001"
    assert pharmacy_login(server, "BETEL0001", "selam", "482913").status_code == 200


def test_server_problems_are_said_plainly(tmp_path, monkeypatch):
    server = pharmacy_server(tmp_path)
    admin = sign_in(controller(tmp_path, monkeypatch, http=server.client, token="not-the-key"))
    s = admin.get("/api/overview").json()["servers"][0]
    assert s["ok"] is False and "CONTROL_TOKEN" in s["error"]
    r = admin.post("/api/pharmacies", {"name": "X", "owner_username": "xx"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "server_key_rejected"

    def down(request):
        raise httpx.ConnectError("no route", request=request)
    admin2 = sign_in(controller(tmp_path / "b", monkeypatch, http=httpx.Client(transport=httpx.MockTransport(down))))
    s = admin2.get("/api/overview").json()["servers"][0]
    assert s["ok"] is False and s["error"].startswith("Can't reach")


def test_servers_are_added_checked_and_moved(setup, monkeypatch):
    servers = setup.admin.get("/api/servers").json()["servers"]
    assert servers[0]["ok"] is True and servers[0]["key_set"] is True and servers[0]["url"] == SERVER_URL
    code = new_pharmacy(setup.admin)["pharmacy"]["code"]

    monkeypatch.setenv("SECOND_TOKEN", TOKEN)
    r = setup.admin.post("/api/servers", {"name": "Second", "url": "pharmacy.test/api/", "token_env": "SECOND_TOKEN"})
    assert r.status_code == 201 and r.json()["server"]["url"] == SERVER_URL
    r = setup.admin.post("/api/servers", {"name": "Bad", "url": "http://public.example", "token_env": "SECOND_TOKEN"})
    assert r.status_code == 400 and "https" in r.json()["error"]["message"]
    r = setup.admin.post("/api/servers", {"name": "Bad", "url": "https://x.test", "token_env": "lower-case"})
    assert r.status_code == 400

    # The server moves to its own domain: every pharmacy on it follows.
    sid = servers[0]["id"]
    r = setup.admin.patch(f"/api/servers/{sid}", {"url": "https://api.seerpharmacy.et"})
    assert r.status_code == 200
    assert setup.ctl.get(f"/api/lookup/{code}").json()["api_url"] == f"https://api.seerpharmacy.et/p/{code}"


def test_activity_shows_who_did_what(setup):
    code = new_pharmacy(setup.admin)["pharmacy"]["code"]
    setup.admin.post(f"/api/pharmacies/{code}/suspend")
    acts = setup.admin.get("/api/activity").json()["activity"]
    assert [a["action"] for a in acts[:2]] == ["pharmacy.suspend", "pharmacy.create"]
    assert acts[0]["by_name"] == ADMIN[0].title() and acts[0]["code"] == code


@pytest.mark.parametrize("ago,expect", [(timedelta(hours=1), []), (timedelta(days=3), ["No sales in 24 hours"])])
def test_attention_for_a_quiet_pharmacy(ago, expect):
    from control.service import attention
    old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    last = (datetime.now(timezone.utc) - ago).isoformat()
    stats = {"last_sale_at": last, "last_temperature_at": last, "refused_offline_sales_7d": 0, "offline_sales_today": 0}
    got = [a["text"] for a in attention({"status": "active", "created_at": old}, stats, None) if a["level"] != "info"]
    assert got == expect


def test_a_fresh_controller_without_a_server_says_so(tmp_path, monkeypatch):
    monkeypatch.delenv("PHARMACY_SERVER_URL", raising=False)
    monkeypatch.setenv("ADMIN_USERNAME", ADMIN[0])
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN[1])
    from control.main import create_app
    admin = sign_in(TestClient(create_app(f"sqlite:///{tmp_path / 'c.db'}", web_dist=None)))
    r = admin.post("/api/pharmacies", {"name": "X", "owner_username": "xx"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "no_server"
