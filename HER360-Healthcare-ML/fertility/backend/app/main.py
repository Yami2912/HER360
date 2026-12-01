from fastapi import FastAPI

from app.config import settings
from app.database import Base, engine
from app.models import partner, permission, shared_activity  # noqa: F401
from app.routes.partner import router as partner_router


def create_app() -> FastAPI:
    app = FastAPI(title="HER360 Fertility Backend", version="0.1.0")
    app.include_router(partner_router)

    @app.on_event("startup")
    def on_startup() -> None:
        Base.metadata.create_all(bind=engine)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "env": settings.app_env}

    return app


app = create_app()
