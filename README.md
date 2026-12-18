# SEER Control

The controller for the people who own **SEER Pharmacy**: create client pharmacies, see how each one
is doing, suspend and reactivate them, and help an owner who can't sign in. It runs separately from
the pharmacies and never holds their data.

| page | what it does |
|---|---|
| **Pharmacies** | Every client pharmacy with today's and this month's sales (totals), last sale and last sign-in, and what needs a look: server unreachable, offline sales refused, no sales in 24 hours, suspended, fridge not logged. Refreshes every minute. |
| **New pharmacy** | Creates the pharmacy on a pharmacy server: its **own database** (with the starter product list), its name, the owner's login, and its **pharmacy code** (e.g. `7K2Q-9XMD`). Shows a handover sheet to print: code, username, password (shown once). |
| **Add existing** | Puts a pharmacy that already has its database (the first pharmacy) in the controller. |
| **One pharmacy** | Its numbers and health, how to connect a PC, its details (owner, phone, city, plan, notes), a new owner password (also unlocks the login), suspend / reactivate, and its activity. |
| **Servers** | The pharmacy servers and their keys. After moving a server, put its new address here: PCs and browsers set up with a pharmacy code follow within minutes (at the latest when they next start), still signed in. |
| **Admins / Activity** | Who may use the controller, and who did what. |

**What it never sees:** single sales, customers or patients. A pharmacy server only hands over
totals and health (`/internal/.../stats`), and the addresses and passwords of the pharmacies'
databases stay on the pharmacy servers.

## How the pieces fit

```
  SEER Control (this repo)                Pharmacy-Management/api, "many pharmacies" mode
  ┌───────────────────────────┐  /internal/...   ┌──────────────────────────────────────┐
  │ admins, pharmacies,       │ ───────────────▶ │ seer_directory     the list          │
  │ servers, activity         │  CONTROL_TOKEN   │ pharmacy_7k2q9xmd  one database each │
  └─────────────▲─────────────┘                  │ pharmacy_…                           │
                │ /api/lookup/{code}             └──────────────────▲───────────────────┘
                │                                                   │ /p/{code}/api/...
     a new PC or browser asks where the pharmacy lives ─────────────┘ and then talks to it directly
```

- A **pharmacy code** is what the shop's staff type once on a new PC (or in a browser): the controller
  answers with the pharmacy's address, and from then on the PC talks to the pharmacy's server directly.
  If the controller is down, pharmacies keep working; only setting up a new PC waits.
- The controller reaches each pharmacy server with that server's `CONTROL_TOKEN`, kept in the
  controller's settings under the name shown on the Servers page (never in its database).

## Deploy (Render + Neon, like the pharmacy)

1. **The pharmacy server first:** switch it to "many pharmacies" mode, Pharmacy-Management's README,
   *Many pharmacies on one server* (`DIRECTORY_URL`, `PHARMACY_DB_TEMPLATE`, `CONTROL_TOKEN`,
   `DEFAULT_PHARMACY`).
2. **Its database:** in Neon's SQL Editor, `CREATE DATABASE seer_control;`
3. **The controller:** Render → New → Web Service → this repo. It builds the `Dockerfile` (web app +
   API in one service); `render.yaml` lists the settings:

   | setting | what it is |
   |---|---|
   | `DATABASE_URL` | the controller's database: the Neon address ending in `/seer_control`. Must be PostgreSQL on Render (its disk is wiped on every deploy). |
   | `ADMIN_USERNAME` / `ADMIN_PASSWORD` | the first admin (password 10+ characters). On every start this admin exists with this password, so changing it is also how you get back in. The log shows a `[SEER Control]` line saying whether the password was set or why it was ignored (e.g. too short). |
   | `PHARMACY_SERVER_URL` | the pharmacy server, e.g. `https://pharmacy-api.example.et` |
   | `PHARMACY_SERVER_TOKEN` | the same value as `CONTROL_TOKEN` on that server |

4. **Open it and sign in.** The first pharmacy shows under *On a server, not in the controller yet*:
   press **Add**. New pharmacies come from **New pharmacy** from now on.
5. **Tell the pharmacy apps where the controller is**, so staff can type a pharmacy code:
   - desktop app: in Pharmacy-Management on GitHub → Settings → Secrets and variables → Actions →
     Variables, add `SEER_CONTROL_URL` = the controller's address; the next desktop release asks for a
     code on new PCs.
   - websites (one set for every pharmacy): `VITE_CONTROL_URL` = the controller's address on each
     Vercel project, instead of `VITE_API_URL`.

Use your own domain names when you have them (e.g. `control.yourdomain.et`, `api.yourdomain.et`):
moving to another host is then a DNS change.

## Run it on a laptop

```bash
cd web && npm install && npm run build          # the web app, into web/dist
cd ../api && pip install -r requirements-dev.txt
ADMIN_USERNAME=me ADMIN_PASSWORD=a-long-password \
PHARMACY_SERVER_URL=http://localhost:8000 PHARMACY_SERVER_TOKEN=the-servers-control-token \
python -m control serve --port 8200            # http://localhost:8200 (SQLite in data/ by default)
```

While changing the web app: `cd web && npm run dev` (http://localhost:5180; it sends `/api` to a
controller on :8000). Another admin from the command line: `python -m control create-admin USERNAME "Full Name" PASSWORD`.

## Tests

The controller is tested against the **real pharmacy server**, run in-process, so the two can't drift
apart. Point `PHARMACY_API_DIR` at Pharmacy-Management's `api/` folder:

```bash
cd api && PHARMACY_API_DIR=../../Pharmacy-Management/api python -m pytest -q
cd web && npm run build                          # type check + build
```

Without it, the tests that need a pharmacy server are skipped. CI (`.github/workflows/checks.yml`)
checks Pharmacy-Management out next to this repo and runs them all.

## Code

```
api/control/
  main.py      routes (/api/...) and the web app
  service.py   pharmacies, servers, attention flags, the code lookup, activity
  servers.py   calls to a pharmacy server's /internal/... with its key
  auth.py      admins: passwords (PBKDF2), sessions, lockout, ADMIN_* bootstrap
  schema.py    the controller's tables (admins, servers, pharmacies, audit)
  db.py        SQLite / PostgreSQL adapter (the same one as the pharmacy API)
api/tests/     the controller against the real pharmacy server
web/src/       React + TypeScript, the SEER design (seer.css, ui.tsx, Icon.tsx from Pharmacy-Management)
Dockerfile     web app + API in one image
```
