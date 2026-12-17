"""Starts the Career module (FastAPI) as its own small server, unchanged.
Usage (run_backend.py does this for you):  python services/career_server.py <port>
Uses the same DATABASE_URL as the rest of HER360. The first start downloads Career's AI models (needs internet)."""
import os
import pathlib
import sys

CAREER = pathlib.Path(__file__).resolve().parents[1] / "career" / "backend"
sys.path.insert(0, str(CAREER))
os.chdir(CAREER)                                 # Career loads data/ and models/ relative to its folder

if __name__ == "__main__":
    import uvicorn
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8002
    uvicorn.run("main:app", host="127.0.0.1", port=port)
