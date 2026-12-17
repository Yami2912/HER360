"""HER360 backend: one place for settings, read from environment variables (or a .env file next to run_backend.py).

DATABASE_URL       postgresql+psycopg://her360_app:<password>@localhost:5432/her360   (one database for every module)
HER360_SECRET_KEY  long random string used to sign login tokens (never commit the real one)
TOKEN_HOURS        how long a login token stays valid (default 24)

The modules were written to read their own variable names, so this file copies DATABASE_URL into each one BEFORE any
module is imported:  Menstrual+PCOS read HER360_DATABASE_URL, Fertility/Mental Health read DATABASE_URL.
"""
import os
import pathlib
import sys

BACKEND = pathlib.Path(__file__).resolve().parents[1]          # .../her360-backend
HEALTHCARE = BACKEND / "healthcare"


def _load_dotenv(path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(BACKEND / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL") or f"sqlite:///{BACKEND / 'her360_local.db'}"
SECRET_KEY = os.environ.get("HER360_SECRET_KEY", "")
TOKEN_HOURS = float(os.environ.get("TOKEN_HOURS", 24))
# Fertility ovulation estimator used by the cycle overview: "v2" abstains when cycles are too irregular (matches the
# Menstrual predictor, which also refuses), "v1" always gives a low-confidence date. TEAM DECISION, see INTEGRATION_HEALTHCARE.md
FERTILITY_OVULATION_VERSION = os.environ.get("FERTILITY_OVULATION_VERSION", "v2")
# Finance (Flask) and Career (FastAPI) run as their own small servers; the gateway forwards to them
FINANCE_PORT = int(os.environ.get("FINANCE_PORT", 8001))
CAREER_PORT = int(os.environ.get("CAREER_PORT", 8002))
FINANCE_URL = os.environ.get("FINANCE_URL", f"http://127.0.0.1:{FINANCE_PORT}")
CAREER_URL = os.environ.get("CAREER_URL", f"http://127.0.0.1:{CAREER_PORT}")

if not SECRET_KEY:
    if DATABASE_URL.startswith("sqlite"):
        SECRET_KEY = "local-dev-only-secret"                   # fine for a laptop SQLite test, never for PostgreSQL
    else:
        raise RuntimeError("Set HER360_SECRET_KEY in .env (any long random string) before using PostgreSQL.")

# one database for every module
os.environ["HER360_DATABASE_URL"] = DATABASE_URL               # Menstrual + PCOS (integration/storage/her360_db.py)
os.environ["DATABASE_URL"] = DATABASE_URL                      # Fertility + Mental Health (fertility/backend/app/config.py)

# import paths of the healthcare modules (their own folders are not changed)
for sub in ("integration/api", "fertility/backend", "", "models/menstrual", "integration/menstrual",
            "models/fertility/ovulation_predictor", "integration/fertility", "integration/pcos", "integration/storage"):
    p = str(HEALTHCARE / sub) if sub else str(HEALTHCARE)
    if p not in sys.path:
        sys.path.insert(0, p)
