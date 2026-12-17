"""Stand-alone HER360 Healthcare app (Menstrual + PCOS) with the demo page.

Run from the repository folder:   python run_demo.py         (or: uvicorn healthcare_app:app from integration/api)
Then open  http://127.0.0.1:8000        the demo page
           http://127.0.0.1:8000/docs   every route, to try in the browser
"""
import pathlib

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from healthcare_api import router, load_model
from healthcare_user_api import router as user_router

DEMO = pathlib.Path(__file__).resolve().parents[1] / "demo"

app = FastAPI(title="HER360 Healthcare API (Menstrual + PCOS)", version="1.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(user_router)


@app.on_event("startup")
def preload():
    # load the ultrasound model once, so the first scan is not slow
    print("Ultrasound model loaded" if load_model() is not None else
          "Ultrasound model not found: put pcos_us_model.pt in models/pcos_ultrasound/deploy/ (scan check will say MODEL_NOT_AVAILABLE)")


@app.get("/", include_in_schema=False)
def demo_page():
    return FileResponse(DEMO / "index.html")


@app.get("/demo/samples", include_in_schema=False)
def samples():
    f = DEMO / "samples" / "samples.json"
    return JSONResponse(__import__("json").loads(f.read_text()) if f.exists() else [])


if (DEMO / "samples").exists():
    app.mount("/demo/sample-files", StaticFiles(directory=DEMO / "samples"), name="samples")
