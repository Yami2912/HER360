"""Start the HER360 backend:   python run_backend.py      then open http://127.0.0.1:8000/docs
Settings come from .env in this folder (copy .env.example to .env and fill it in)."""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

if __name__ == "__main__":
    import uvicorn
    from gateway import config  # noqa: F401  (reads .env and sets the database for every module)
    print("Database:", config.DATABASE_URL.split("@")[-1] if "@" in config.DATABASE_URL else config.DATABASE_URL)
    uvicorn.run("gateway.main:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
