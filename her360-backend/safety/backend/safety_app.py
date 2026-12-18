"""Stand-alone app for the Safety demo. From the repo root:  uvicorn safety.backend.safety_app:app --reload"""
import logging

from fastapi import FastAPI

from .safety_api import router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
app = FastAPI(title="HER360 Safety", version="v1")
app.include_router(router)
