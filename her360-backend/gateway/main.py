"""HER360 backend: ONE app for every module, ONE database, ONE login.

Run:   python run_backend.py         then open http://127.0.0.1:8000/docs

Routes
  /auth/...                 signup, login, profile (gateway/accounts.py)
  /healthcare/...           Menstrual + PCOS (healthcare/integration/api), unchanged
  /mental-health/...        Mental Health (healthcare/fertility/backend/app/routes/mental_health.py), unchanged
  /mental-health/me/psychiatrists/nearby   psychiatrist finder (gateway/mental_health_bridge.py)
  /partner/...              Fertility partner sharing (healthcare/fertility/backend/app/routes/partner.py), unchanged
                            + /partner/dashboard and /partner/transparency (gateway/partner_bridge.py)
  /integrated/...           connections between the Healthcare modules (gateway/healthcare_bridge.py)
                            + /integrated/me/all-modules: every module's Coordinator result in one call
  /finance/...              Finance (Flask, its own server) through the gateway (gateway/finance_bridge.py)
  /career/...               Career (FastAPI, its own server) through the gateway (gateway/career_bridge.py)
  /safety/...               Safety (safety/backend/safety_api.py, unchanged) inside the gateway (gateway/safety_bridge.py);
                            help pages, helplines and F4 work without login

Security (the modules trusted whoever called them; this layer makes that safe):
  - The logged-in user comes ONLY from the token (Authorization: Bearer ...).
  - Fertility/Mental Health read the user from the X-User-Id header and fall back to "USR_001" if it is missing.
    This layer REMOVES any X-User-Id the app sends and writes the token's user id instead, and refuses the call
    without a login, so nobody can read or write another user's (or USR_001's) records.
  - /healthcare/users/{id}/... only works for the logged-in user's own id; profiles are created by /auth/signup.
"""
import json
import re

from gateway import config                                         # sets DATABASE_URL for every module FIRST
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from gateway import accounts, links, healthcare_bridge, finance_bridge, career_bridge, services  # noqa: F401
from gateway import partner_bridge                                      # partner dashboard + guarded reminders
from gateway import mental_health_bridge                                # psychiatrist finder (route was missing)
from gateway import safety_bridge                                       # Safety module (feature/safety), unchanged
from gateway import demo_pages                                          # /demo pages for the review
from healthcare_api import load_model, router as healthcare_router                  # Menstrual + PCOS
from healthcare_user_api import router as healthcare_user_router
from app.database import Base as fertility_base, engine as fertility_engine        # Fertility + Mental Health
from app.models import mental_health, partner, permission, shared_activity          # noqa: F401  (registers tables)
from app.routes.mental_health import router as mental_health_router
from app.routes.partner import router as partner_router

LOGIN_REQUIRED = ("/healthcare/users", "/mental-health", "/partner", "/integrated", "/auth/me", "/finance", "/career",
                  "/safety")
# open to everyone, even without an account: someone in trouble must reach help and helplines without logging in
PUBLIC = ("/safety/health", "/safety/helplines", "/safety/help/", "/safety/f4/")
# paths that carry a user id: it must be the logged-in user's own id
OWN_ID = re.compile(r"^/(?:healthcare/users|mental-health/trends|safety/contacts|safety/context|safety/personal|safety/auto)/([^/]+)")
# Safety: a walk belongs to one user; these requests carry user_id in their JSON body
SAFETY_WALK = re.compile(r"^/safety/walk/([^/]+)(?:/|$)")
SAFETY_BODY_USER = ("/safety/walk/start", "/safety/sos")
SAFETY_FORM_USER = ("/safety/live/score",)             # user_id sent as a form field


def create_app() -> FastAPI:
    app = FastAPI(title="HER360 backend", version="0.1-healthcare")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def one_identity(request, call_next):
        path = request.url.path
        if path.startswith(LOGIN_REQUIRED) and not path.startswith(PUBLIC) and path.rstrip("/") != "/safety/demo":
            uid = accounts.user_from_header(request.headers.get("authorization"))
            if not uid:
                return JSONResponse({"detail": "login required"}, status_code=401)
            if path.rstrip("/") == "/healthcare/users":
                if request.method == "GET":                   # the profile list shows only your own profile
                    from her360_db import get_user
                    me = get_user(uid)
                    from fastapi.encoders import jsonable_encoder
                    return JSONResponse(jsonable_encoder([me] if me else []))
                return JSONResponse({"detail": "accounts are created with /auth/signup"}, status_code=403)
            m = OWN_ID.match(path)
            if m and m.group(1) != uid:
                return JSONResponse({"detail": "not your account"}, status_code=403)
            if path.rstrip("/") in SAFETY_BODY_USER and request.method == "POST":
                try:
                    body_uid = json.loads(await request.body() or b"{}").get("user_id")
                except (ValueError, AttributeError):
                    body_uid = None                      # malformed JSON: Safety's own validation answers 422
                if body_uid is not None and body_uid != uid:
                    return JSONResponse({"detail": "not your account"}, status_code=403)
            if path.rstrip("/") in SAFETY_FORM_USER and request.method == "POST":
                if await safety_bridge.form_user_id(request) not in (None, uid):
                    return JSONResponse({"detail": "not your account"}, status_code=403)
            if path.startswith("/safety/demo/outbox") and not safety_bridge.DEMO_MODE:
                return JSONResponse({"detail": "demo outbox is only available with HER360_DEMO=1"}, status_code=404)
            w = SAFETY_WALK.match(path)
            if w and w.group(1) != "start" and safety_bridge.walk_owner(w.group(1)) not in (None, uid):
                return JSONResponse(safety_bridge.not_found_body(w.group(1)))   # same answer as a walk that does not exist
            # the only user id any module ever sees is the token's
            headers = [(k, v) for k, v in request.scope["headers"] if k.lower() != b"x-user-id"]
            headers.append((b"x-user-id", uid.encode()))
            request.scope["headers"] = headers
        return await call_next(request)

    app.include_router(accounts.router)
    app.include_router(healthcare_router)
    app.include_router(healthcare_user_router)
    app.include_router(mental_health_bridge.router)                # before Yami's router, so /me/... is matched here
    app.include_router(mental_health_router)
    app.include_router(partner_bridge.router)                      # before Yami's router: it guards two of her routes
    app.include_router(partner_router)
    app.include_router(healthcare_bridge.router)
    app.include_router(finance_bridge.router)
    app.include_router(career_bridge.router)
    app.include_router(demo_pages.router)
    demo_pages.mount_samples(app)
    app.include_router(safety_bridge.demo_router)          # serves Safety's demo page with a login box (before Safety's own)
    app.include_router(safety_bridge.router)

    @app.get("/integrated/me/all-modules", tags=["healthcare integration"])
    def all_modules(uid: str = Depends(accounts.current_user)):
        """Every module's Coordinator result for the logged-in user, in the shared format."""
        from gateway.cross_module import career_coordinator
        out = {"user_id": uid, "healthcare": healthcare_bridge.coordinator_payload(uid)["results"]}
        out["finance"] = finance_bridge.finance_coordinator(uid) if services.is_up("finance") else {"status": "service_not_running"}
        out["career"] = career_coordinator(uid)
        out["safety"] = safety_bridge.safety_coordinator(uid)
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
