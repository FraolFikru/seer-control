"""Command line: python -m control <command>

    serve [--host 0.0.0.0] [--port 8000]     run the controller (API + web app)
    create-admin USERNAME "Full Name" PASSWORD
"""
from __future__ import annotations

import argparse
import os
import sys

from .auth import ControlError, create_admin
from .main import REPO_ROOT, create_app


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="control")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    a = sub.add_parser("create-admin")
    a.add_argument("username")
    a.add_argument("full_name")
    a.add_argument("password")
    args = p.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run(create_app(), host=args.host, port=args.port, proxy_headers=True)
        return
    from .db import Database
    from .schema import create_tables

    db = Database(os.environ.get("DATABASE_URL") or f"sqlite:///{REPO_ROOT / 'data' / 'control.db'}")
    conn = db.connect()
    try:
        create_tables(conn)
        made = create_admin(conn, args.username, args.full_name, args.password)
    except ControlError as exc:
        sys.exit(exc.message)
    finally:
        conn.close()
    print(f"admin {made['username']} created")


if __name__ == "__main__":
    main()
