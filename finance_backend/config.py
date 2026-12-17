import os
from dotenv import load_dotenv
load_dotenv()

class Config:
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    MODEL_PATH = os.getenv("MODEL_PATH", "models/finance_relevance_model.joblib")
    if not SQLALCHEMY_DATABASE_URI:
        raise RuntimeError("DATABASE_URL missing. Copy .env.example to .env and edit it.")
