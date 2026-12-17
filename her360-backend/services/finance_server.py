"""Starts the Finance module (Flask) as its own small server, unchanged.
Usage (run_backend.py does this for you):  python services/finance_server.py <port>
It uses the same DATABASE_URL as the rest of HER360. On the first start it creates Finance's tables and loads its
scheme data (the module's own init_db / seed scripts), only if the opportunities table is empty."""
import os
import pathlib
import sys

FIN = pathlib.Path(__file__).resolve().parents[1] / "finance"
sys.path.insert(0, str(FIN))
os.chdir(FIN)                                    # Finance reads some files relative to its own folder

from app import app                              # noqa: E402  (Finance's own app)
from extensions import db                        # noqa: E402
from models import Opportunity                   # noqa: E402


# Uploaded documents go to her360-backend/finance_uploads (Finance's default is a fixed C:\Dev folder)
app.config["UPLOAD_STORAGE_DIR"] = str(FIN.parent / "finance_uploads")


def first_time_setup():
    with app.app_context():
        db.create_all()                          # = Finance's init_db.py
        if db.session.query(Opportunity).count() == 0:
            print("Finance: first start, loading scheme data ...", flush=True)
            import seed_opportunities, seed_eligibility_rules, seed_scheme_requirements
            seed_opportunities.seed()
            seed_eligibility_rules.seed()
            seed_scheme_requirements.seed_requirements()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8001
    first_time_setup()
    from werkzeug.serving import run_simple
    print(f"Finance service on http://127.0.0.1:{port}", flush=True)
    run_simple("127.0.0.1", port, app, threaded=True, use_reloader=False)
