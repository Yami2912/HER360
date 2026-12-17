# HER360 backend: Healthcare integration (local, before `main`)

Healthcare = Menstrual + PCOS (Gayatri) and Fertility + Mental Health (teammate), taken from `feature/healthcare`
at commit `368dea4`. **Neither module's files were changed.** Everything that connects them is new and lives in
`gateway/`.

```
her360-backend/
├── healthcare/            ← the HER360-Healthcare-ML folder from feature/healthcare, unchanged
├── gateway/               ← NEW: one app, one login, one database, the module bridge
│   ├── config.py              settings (.env), one DATABASE_URL for every module
│   ├── accounts.py            signup / login / profile (table her360_users)
│   ├── healthcare_bridge.py   Menstrual/PCOS ↔ Fertility/Mental Health  (/integrated/...)
│   ├── main.py                mounts every module's routes + the identity guard
│   └── tests/                 14 tests of the connections
├── database/setup_postgres.sql
├── tools/smoke_test.py    ← checks a RUNNING backend end to end
├── run_backend.py, requirements.txt, .env.example, .gitignore
└── (later) finance/, career/
```

---

## 1. Contract check: what passes between the modules

| From → To | Field | Sender gives | Receiver expects | Result |
|---|---|---|---|---|
| Menstrual → Fertility | `last_period_date` | date, ISO string | `date` (required) | ✅ same; ❌ missing when no period logged (gap 2) |
| Menstrual → Fertility | `previous_cycle_lengths` | list of days, oldest first, most recent last | same order; uses last 3, valid 15–60 | ✅ |
| Menstrual → Fertility | `cycle_regularity` | `regular` / `irregular` / `insufficient_history` (FIGO) | same enum | ✅ |
| Menstrual → Fertility | `menstrual_history_reliable` | `False` when the Menstrual predictor refuses | `Optional[bool]` | ✅ |
| Profile → Fertility | `reproductive_state` | 6 states | same 6 states | ✅ |
| Profile → Fertility | `pcos_diagnosis_status` | user's own "diagnosed by a doctor" (`hc_users.diagnosed_pcos`) | `confirmed` / `not_diagnosed` / `unknown` | ✅ mapped: diagnosed → `confirmed`, else `unknown`. The PCOS **screening band is never sent as a diagnosis** (both modules require this) |
| Menstrual (paused) → Fertility | only `reproductive_state: paused` | — | needs `last_period_date` to read the request | ❌ Fertility answered `error / INVALID_INPUT` (gap 1) |
| anyone → Fertility partner sharing, Mental Health | `cycle_day`, `cycle_phase` | **no module computes them** | `cycle_updates` = {cycle_day, cycle_phase} | ❌ missing (gap 3) |
| Menstrual → PCOS | logged cycle pattern | `pcos_cycle_pattern` | read in place of "irregular periods?" | ✅ (same module family, already tested) |
| All → Coordinator | `submodule, assessment, confidence_label, flags, recommendations, limitations, details, source` | Menstrual, PCOS, Fertility v1, Mental Health: `coordinator-draft-0.1`; Fertility **v2: `coordinator-draft-0.2`** | one format | ✅ same fields; v2 adds `assessment: ovulation_prediction_abstained` |

**Gaps fixed in `gateway/healthcare_bridge.py` (not in the modules):**
1. **Paused user:** the bridge sends Fertility a placeholder date so Fertility's *own* paused branch answers
   (`paused`, no reason). The placeholder is never used for an estimate.
2. **No period logged:** Fertility now answers `insufficient_data` instead of `error`.
3. **cycle_day / cycle_phase:** computed once from Menstrual's last period date and Fertility's ovulation range:
   `menstrual` (first 5 days; bleeding days are not logged), `follicular`, `estimated_fertile_window`, `luteal`,
   or `unknown` (no estimate). Always marked `is_estimate: true`; empty when paused.

## 2. Decisions for the team (nothing was changed for these)

1. **Which Fertility ovulation version the app uses** (`FERTILITY_OVULATION_VERSION` in `.env`, default `v2`).
   For very irregular cycles Menstrual refuses to predict; **v2 also abstains** (consistent), **v1 still shows a
   low-confidence date**. Test: `test_irregular_cycles_menstrual_refuses_and_fertility_abstains`.
2. **Contract version:** Fertility v2 says `coordinator-draft-0.2`, everyone else `0.1`. The Coordinator must accept
   both, or everyone moves to 0.2 (only difference: the extra `abstained` assessment).
3. **Two ultrasound models.** `fertility/ultrasound_visual_context.py` classifies 5 classes (`healthy`, `poly_cyst`,
   `dominant_follicle`, `simple_cyst`, `complex_cyst`), the classes of the Kaggle "Ovarian Ultrasound Image Dataset",
   with a random image split (`train_test_split`) and an exact-MD5 check. Our duplicate audit of that dataset (v4,
   16 Dec) found its `healthy` class is **one scan copied 1,464 times** and `poly_cyst` is **3 scans**; copies are
   flipped/rotated/cropped, so an MD5 check does not catch them. Its held-out accuracy will therefore look much higher
   than it is, and the same image could get `poly_cyst` there and "PCO pattern unlikely" from the PCOS model.
   Suggest: one ultrasound entry point in the app; PCOS questions go to the PCOS model; the fertility visual aid is
   used only after the same duplicate check and a by-scan split. Its checkpoint is not in the repo and it has no route,
   so it is **not** part of this integration yet (its adapter answers `abstained: checkpoint_not_configured`).
4. **Identity:** Fertility/Mental Health routes read `X-User-Id` and fall back to `USR_001` if it is missing. The gateway
   now removes any `X-User-Id` from the app and writes the logged-in user instead, and refuses calls without login
   (test: `test_x_user_id_header_cannot_be_spoofed`). Keep this rule when the frontend is built.
5. **Not stored yet:** the loss-sensitive protocol and postpartum support keep their state **in memory** (lost on
   restart) and have no routes. Until they do, the **one** reproductive state is `hc_users.reproductive_state`, set
   with `PUT /integrated/me/reproductive-state`; it pauses Menstrual, PCOS and Fertility together, while Mental Health
   keeps working.
6. **Double logging:** Menstrual's daily log (mood, stress, sleep) and Mental Health check-ins (mood, stress, sleep)
   ask similar things. For now both work separately; later one daily check-in could feed both.
7. **Partner sharing:** `cycle_updates` and `fertile_window_ovulation` exist in Fertility's dual-sync, but nothing
   publishes them yet. The bridge's `cycle_context` and Fertility's own `build_safe_ovulation_payload` are ready for it.

## 3. PostgreSQL: one database, one signup

**Install (Windows, once):** download PostgreSQL 16 from postgresql.org → run the installer → keep port **5432**,
set a password for the `postgres` superuser (write it down), keep pgAdmin ticked.

**Create the HER360 database (once):** open pgAdmin → Servers → PostgreSQL 16 → right-click → Query Tool → open
`database/setup_postgres.sql` → replace `CHANGE_ME` with a new password for `her360_app` → Run (F5).
This makes the login `her360_app` and two databases: `her360` (real) and `her360_test` (tests only).

**Tell the backend:** in `her360-backend`, copy `.env.example` to `.env` and fill in:
```
DATABASE_URL=postgresql+psycopg://her360_app:<her360_app password>@localhost:5432/her360
HER360_SECRET_KEY=<long random string>     # python -c "import secrets; print(secrets.token_hex(32))"
```
`.env` is in `.gitignore`: passwords never go to GitHub. Each teammate has their own `.env`.

**One profile, one signup:** `POST /auth/signup` creates one row in `her360_users` (email, scrypt password hash,
name, date of birth, age at first period, phone, city) and gives one id like `usr_3f9c...`. The same id is the user
in every module: Healthcare creates `hc_users` with that id automatically (`PROFILE_HOOKS`), Fertility/Mental Health
store it in their `user_id` columns, and Finance/Career will do the same. Age is always worked out from the date of
birth, so it never goes stale. The app sends `Authorization: Bearer <token>` on every call.

Tables after the first start (all in `her360`): `her360_users`; `hc_users, hc_periods, hc_symptom_logs,
hc_pcos_screens, hc_scans, hc_lifestyle_logs`; `mh_checkins, mh_support_plans, mh_intervention_feedback`;
`partner_invitations, partner_connections, partner_permissions, consent_history, shared_events, shared_tasks,
notification_jobs, dual_sync_audit`. No two modules use the same table name.

## 4. Run it

```
cd her360-backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run_backend.py               → http://127.0.0.1:8000/docs
```
The ultrasound model is not in git: put `pcos_us_model.pt` in `healthcare/models/pcos_ultrasound/deploy/`.

## 5. Test it (three levels, in this order)

| # | What | Command | Expected |
|---|---|---|---|
| 1 | Each module alone, unchanged | `cd healthcare` then `python -m pytest -q` | **306 passed** |
| 2 | The connections (throw-away SQLite) | `python -m pytest gateway/tests -q` | **14 passed** |
| 2b | Same on PostgreSQL | set `TEST_DATABASE_URL=postgresql+psycopg://her360_app:<pw>@localhost:5432/her360_test`, run the same | **14 passed** |
| 3 | The running backend, like the app | terminal 1: `python run_backend.py`; terminal 2: `python tools/smoke_test.py` | **ALL PASSED** |

PowerShell for 2b: `$env:TEST_DATABASE_URL="postgresql+psycopg://her360_app:<pw>@localhost:5432/her360_test"`.
Never point tests at `her360` (the real database): they create test users.

What the gateway tests prove:
- signup/login/me; duplicate email refused; wrong password refused; tampered token refused; no login → 401
- one signup creates the Healthcare profile with the same id
- nobody can read or write another user's data; a fake `X-User-Id` is ignored
- regular cycles → Menstrual range + Fertility estimate, same day 1, cycle day and phase
- 1 period → both `insufficient_data`; no period → `insufficient_data` (not `error`)
- very irregular → Menstrual refuses, Fertility v2 abstains (v1 low-confidence date)
- a PCOS screen band does **not** reach Fertility; a user-confirmed diagnosis does (`PCOS_NOT_MODELLED`, low confidence)
- one paused state → Menstrual, PCOS, Fertility all `paused`, no reason anywhere; Mental Health still works
- the Coordinator payload has Menstrual, Fertility, PCOS and Mental Health in one shared format
- every module's tables are in the same database

**By hand in the browser** (`/docs`): `POST /auth/signup` → copy the `token` → click **Authorize** (top right) → paste
it → try `POST /healthcare/users/{your id}/periods`, `GET /integrated/me/cycle-overview`,
`POST /mental-health/support-plan`, `GET /integrated/me/coordinator-payload`, `PUT /integrated/me/reproductive-state`.
Look at the data in pgAdmin: `her360` → Schemas → public → Tables → right-click → View/Edit Data.

## 6. Finance and Career next (same pattern)

1. Copy each module into `her360-backend/finance/` and `her360-backend/career/`, unchanged; run its own tests.
2. In `gateway/main.py`: import its router(s) and `app.include_router(...)`; add its prefix to `LOGIN_REQUIRED`.
3. If it keeps users, add a function to `accounts.PROFILE_HOOKS` so signup creates its profile with the same id.
4. Point its database setting at the same `DATABASE_URL` in `gateway/config.py`; check its table names do not clash.
5. Add `gateway/tests/test_finance.py` / `test_career.py` and smoke-test steps. All three test levels green → commit.
