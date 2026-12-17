# HER360 backend: Healthcare + Finance + Career, one login, one database

```
her360-backend/
├── healthcare/   Menstrual, PCOS (Gayatri) + Fertility, Mental Health (teammate)      unchanged
├── finance/      Finance (Palak, Flask)                                    2 one-line bug fixes, see CHANGES.md
├── career/       Career (Bhoomika, FastAPI)                                              unchanged
├── gateway/      NEW: the one app everyone talks to
│   ├── accounts.py            signup / login (one account for every module)
│   ├── links.py               which Finance profile / Career number belongs to which account
│   ├── healthcare_bridge.py   Menstrual ↔ Fertility ↔ PCOS ↔ Mental Health
│   ├── finance_bridge.py      /finance/... routes
│   ├── career_bridge.py       /career/... routes
│   ├── cross_module.py        what Healthcare, Finance and Career tell each other
│   ├── services.py            forwards calls to the Finance and Career servers
│   ├── main.py                puts it all together + the login guard
│   └── tests/                 23 tests
├── services/     starts Finance and Career as their own small servers
├── tools/smoke_test.py        checks the running backend end to end
├── database/setup_postgres.sql
└── run_backend.py             ONE command starts everything
```

## How it fits together

```
 App / Postman / /docs
        │  one address: http://127.0.0.1:8000   (Authorization: Bearer <token>)
        ▼
 ┌──────────────────────── GATEWAY (port 8000) ─────────────────────────┐
 │ login guard: every call runs as the logged-in user, never anyone else │
 │ /auth  /healthcare  /mental-health  /partner  /integrated              │
 │ Healthcare runs INSIDE the gateway                                     │
 │ /finance ──► Finance server (Flask, port 8001)                        │
 │ /career  ──► Career server  (FastAPI, port 8002)                      │
 └──────────────────────────────┬────────────────────────────────────────┘
                                ▼
                 one PostgreSQL database: her360 (all modules' tables)
```
Finance and Career run as their own servers because Finance is Flask and both have files called `models.py`, which
would overwrite each other in one Python program. Running them separately keeps every module exactly as its owner
wrote it. `run_backend.py` starts all three.

## What the modules tell each other (coarse signals only, no diagnoses, no reasons, no amounts)
| From → To | What | Where |
|---|---|---|
| Menstrual → Fertility | last period, cycle lengths, regularity, reliability | healthcare_bridge.py |
| Profile → Fertility | PCOS diagnosis only if the user confirmed it (never the screening band) | healthcare_bridge.py |
| Menstrual + Fertility → others | cycle day and phase (estimate) | healthcare_bridge.py |
| one reproductive state → all cycle features | pregnancy / loss / postpartum pause Menstrual, PCOS, Fertility; no reason shown | healthcare_bridge.py |
| Healthcare → Career | stress level (low / high), recovery mode (yes / no) | cross_module.py (Career's own `from_healthcare`) |
| Finance → Career | monthly upskilling budget (from Finance's budget band) | cross_module.py (Finance's own `to_career_inputs`) |
| Career → Finance | upskilling, free track, maternity planning flags | cross_module.py (Finance's own `from_career`) |
| everyone → Coordinator | one shared result format | `GET /integrated/me/all-modules` |

## Set up (once)
```
cd her360-backend
python -m venv .venv
.venv\Scripts\activate.bat            (PowerShell: .venv\Scripts\Activate.ps1)
pip install -r requirements.txt
pip install -r requirements-career.txt     (large: Career's AI packages)
```
`.env` (copy `.env.example`): `DATABASE_URL`, `HER360_SECRET_KEY` (see INTEGRATION_HEALTHCARE_details.md §3 for PostgreSQL).
Put `pcos_us_model.pt` in `healthcare/models/pcos_ultrasound/deploy/`.

## Run
`python run_backend.py` → prints `finance: running`, `career: running` (first start of Career downloads its models:
needs internet, a few minutes), then the gateway. Open http://127.0.0.1:8000/docs. Logs: `finance_service.log`,
`career_service.log`. If Career's packages are missing, everything else still works and `/career/...` says
"Career service is not running".

## Test (in this order)
| # | What | Command | Expected |
|---|---|---|---|
| 1 | each module alone | `cd healthcare` → `python -m pytest -q`; `cd finance` → `python -m pytest -q` (needs `DATABASE_URL` = a test DB); `cd career` → `python -m pytest tests -q` | 306 / 75 / 3 passed |
| 2 | connections (Healthcare only, SQLite) | `python -m pytest gateway/tests -q` | 14 passed, 9 skipped |
| 3 | connections incl. Finance + Career, PostgreSQL | set `TEST_DATABASE_URL` to `her360_test`, same command | **23 passed** |
| 4 | running backend | terminal 1 `python run_backend.py`; terminal 2 `python tools/smoke_test.py` | **ALL PASSED** (25 checks) |

Test 3 starts the real Finance server and a Career stand-in (Career's real saved-data routes and synergy rules; its AI
models replaced by fixed answers, because they need internet). Test 4 uses the real Career.

## Main routes (all need login)
`/auth/signup` `/auth/login` `/auth/me` ·
`/healthcare/users/{my id}/...` (periods, symptoms, PCOS screen, scan, report, lifestyle) · `/mental-health/...` ·
`/integrated/me/cycle-overview` · `/integrated/me/reproductive-state` · `/integrated/me/all-modules` ·
`/finance/me/profile|recommendations|documents|readiness/evaluate|readiness-report|coordinator` · `/finance/opportunities` ·
`/career/recommend|rights-assistant|analyze-video|skills` · `/career/me/profile|roadmaps|bookmarks|coordinator`
