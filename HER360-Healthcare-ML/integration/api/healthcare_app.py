"""Stand-alone demo app for the Healthcare routes. Run from this folder:  uvicorn healthcare_app:app --reload
Then open http://127.0.0.1:8000/docs to try every route in the browser."""
from fastapi import FastAPI

from healthcare_api import router

app = FastAPI(title="HER360 Healthcare API (Menstrual + PCOS)", version="1.0")
app.include_router(router)
