"""Start the whole HER360 backend with ONE command:   python run_backend.py
then open http://127.0.0.1:8000/docs

What starts (all on this computer, all using the same database from .env):
  Finance  (Flask)    on port 8001   services/finance_server.py    (first start: creates its tables, loads scheme data)
  Career   (FastAPI)  on port 8002   services/career_server.py     (first start: downloads its AI models, needs internet)
  Gateway  (FastAPI)  on port 8000   the ONLY address the app uses; Healthcare runs inside it

Ctrl+C stops all three. Healthcare only (no Finance/Career): put START_SERVICES=0 in .env.
Settings come from .env in this folder (copy .env.example to .env and fill it in).
"""
import atexit
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def start_service(name, script, port):
    log = open(HERE / f"{name}_service.log", "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(HERE / "services" / script), str(port)], stdout=log,
                         stderr=subprocess.STDOUT, env=dict(os.environ))
    atexit.register(lambda: p.poll() is None and p.terminate())
    return p


def wait_for(name, port, p, seconds):
    for _ in range(seconds):
        if p.poll() is not None:
            print(f"  {name}: STOPPED with an error. Read {name}_service.log in this folder.")
            return
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2)
            print(f"  {name}: running on http://127.0.0.1:{port}")
            return
        except Exception:
            time.sleep(1)
    print(f"  {name}: still starting (see {name}_service.log). The gateway starts anyway.")


if __name__ == "__main__":
    import uvicorn
    from gateway import config  # reads .env and sets the database for every module
    print("Database:", config.DATABASE_URL.split("@")[-1] if "@" in config.DATABASE_URL else config.DATABASE_URL)
    if os.environ.get("START_SERVICES", "1") != "0":
        fin = start_service("finance", "finance_server.py", config.FINANCE_PORT)
        car = start_service("career", "career_server.py", config.CAREER_PORT)
        wait_for("finance", config.FINANCE_PORT, fin, 90)
        wait_for("career", config.CAREER_PORT, car, 300)    # first start downloads models: can take a few minutes
    uvicorn.run("gateway.main:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
