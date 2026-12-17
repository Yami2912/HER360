"""HER360 backend: ONE app for every module, ONE database, ONE login.

Run:   python run_backend.py         then open http://127.0.0.1:8000/docs

Routes
  /auth/...                 signup, login, profile (gateway/accounts.py)
  /healthcare/...           Menstrual + PCOS (healthcare/integration/api), unchanged
  /mental-health/...        Mental Health (healthcare/fertility/backend/app/routes/mental_health.py), unchanged
  /partner/...              Fertility partner sharing (healthcare/fertility/backend/app/routes/partner.py), unchanged
  /integrated/...           connections between the Healthcare modules (gateway/healthcare_bridge.py)
                            + /integrated/me/all-modules: every module's Coordinator result in one call
  /finance/...              Finance (Flask, its own server) through the gateway (gateway/finance_bridge.py)
  /career/...               Career (FastAPI, its own server) through the gateway (gateway/career_bridge.py)

Security (the modules trusted whoever called them; this layer makes that safe):
  - The logged-in user comes ONLY from the token (Authorization: Bearer ...).
  - Fertility/Mental Health read the user from the X-User-Id header and fall back to "USR_001" if it is missing.
    This layer REMOVES any X-User-Id the app sends and writes the token's user id instead, and refuses the call
    without a login, so nobody can read or write another user's (or USR_001's) records.
  - /healthcare/users/{id}/... only works for the logged-in user's own id; profiles are created by /auth/signup.
"""
import re

from gateway import config                                         # sets DATABASE_URL for every module FIRST
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from gateway import accounts, links, healthcare_bridge, finance_bridge, career_bridge, services  # noqa: F401
from healthcare_api import load_model, router as healthcare_router                  # Menstrual + PCOS
from healthcare_user_api import router as healthcare_user_router
from app.database import Base as fertility_base, engine as fertility_engine        # Fertility + Mental Health
from app.models import mental_health, partner, permission, shared_activity          # noqa: F401  (registers tables)
from app.routes.mental_health import router as mental_health_router
from app.routes.partner import router as partner_router

LOGIN_REQUIRED = ("/healthcare/users", "/mental-health", "/partner", "/integrated", "/auth/me", "/finance", "/career")
OWN_ID = re.compile(r"^/healthcare/users/([^/]+)")


def create_app() -> FastAPI:
    app = FastAPI(title="HER360 backend", version="0.1-healthcare")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def one_identity(request, call_next):
        path = request.url.path
        if path.startswith(LOGIN_REQUIRED):
            uid = accounts.user_from_header(request.headers.get("authorization"))
            if not uid:
                return JSONResponse({"detail": "login required"}, status_code=401)
            if path.rstrip("/") == "/healthcare/users":
                return JSONResponse({"detail": "accounts are created with /auth/signup"}, status_code=403)
            m = OWN_ID.match(path)
            if m and m.group(1) != uid:
                return JSONResponse({"detail": "not your account"}, status_code=403)
            # the only user id any module ever sees is the token's
            headers = [(k, v) for k, v in request.scope["headers"] if k.lower() != b"x-user-id"]
            headers.append((b"x-user-id", uid.encode()))
            request.scope["headers"] = headers
        return await call_next(request)

    app.include_router(accounts.router)
    app.include_router(healthcare_router)
    app.include_router(healthcare_user_router)
    app.include_router(mental_health_router)
    app.include_router(partner_router)
    app.include_router(healthcare_bridge.router)
    app.include_router(finance_bridge.router)
    app.include_router(career_bridge.router)

    @app.get("/integrated/me/all-modules", tags=["healthcare integration"])
    def all_modules(uid: str = Depends(accounts.current_user)):
        """Every module's Coordinator result for the logged-in user, in the shared format."""
        from gateway.cross_module import career_coordinator
        out = {"user_id": uid, "healthcare": healthcare_bridge.coordinator_payload(uid)["results"]}
        out["finance"] = finance_bridge.finance_coordinator(uid) if services.is_up("finance") else {"status": "service_not_running"}
        out["career"] = career_coordinator(uid)
        return out

    @app.on_event("startup")
    def startup():
        accounts.create_tables()                                      # her360_users
        fertility_base.metadata.create_all(bind=fertility_engine)     # mh_*, partner_*, ... (Fertility/Mental Health)
        # Menstrual + PCOS tables (hc_*) are created when her360_db is imported
        print("Ultrasound model loaded" if load_model() is not None else
              "Ultrasound model not found: scan check will answer MODEL_NOT_AVAILABLE")

    def openapi_with_login():
        """Adds the green 'Authorize' button to /docs: paste the token from /auth/signup or /auth/login once,
        and every route you try in the browser sends it."""
        if app.openapi_schema:
            return app.openapi_schema
        from fastapi.openapi.utils import get_openapi
        schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
        schema.setdefault("components", {}).setdefault("securitySchemes", {})["HER360Login"] = {
            "type": "http", "scheme": "bearer", "description": "Paste the token from /auth/signup or /auth/login"}
        schema["security"] = [{"HER360Login": []}]
        app.openapi_schema = schema
        return schema

    app.openapi = openapi_with_login

    @app.get("/health", tags=["health"])
    def health():
        return {"status": "ok", "database": config.DATABASE_URL.split("@")[-1].split("/")[-1] if "@" in config.DATABASE_URL else "sqlite",
                "ultrasound_model_loaded": load_model() is not None,
                "fertility_ovulation_version": config.FERTILITY_OVULATION_VERSION,
                "finance_service": "running" if services.is_up("finance") else "not running",
                "career_service": "running" if services.is_up("career") else "not running"}

    return app


app = create_app()
