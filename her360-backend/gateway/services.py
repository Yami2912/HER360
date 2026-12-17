"""Talking to the Finance and Career servers.

Finance (Flask) and Career (FastAPI, heavy AI models) each run as their own small server on this computer
(run_backend.py starts them). The gateway is the only thing the app talks to; it forwards calls here.
"""
import importlib.util

import httpx
from fastapi import HTTPException

from gateway import config

URLS = {"finance": config.FINANCE_URL, "career": config.CAREER_URL}
NAMES = {"finance": "Finance", "career": "Career"}


def call(service, method, path, *, json=None, params=None, files=None, data=None, timeout=180):
    """Forward one request. Returns (status_code, body). A service that is not running gives a clear 503."""
    try:
        with httpx.Client(base_url=URLS[service], timeout=timeout) as c:
            r = c.request(method, path, json=json, params=params, files=files, data=data)
    except httpx.TransportError:
        raise HTTPException(503, f"{NAMES[service]} service is not running. Start the backend with "
                                 f"'python run_backend.py' (it starts {NAMES[service]} too).")
    try:
        body = r.json()
    except ValueError:
        body = {"detail": r.text[:500]}
    return r.status_code, body


def ok_or_raise(status, body):
    if status >= 400:
        raise HTTPException(status, body.get("error") or body.get("detail") or body)
    return body


def is_up(service):
    try:
        with httpx.Client(base_url=URLS[service], timeout=3) as c:
            return c.get("/health").status_code == 200
    except httpx.TransportError:
        return False


def load_by_path(name, path):
    """Load one of a module's files by its path, under a unique name (Finance and Career both have models.py etc.,
    so their folders are never put on the import path of the gateway)."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


finance_adapter = load_by_path("finance_coordinator_adapter_her360", config.BACKEND / "finance" / "finance_coordinator_adapter.py")
career_adapter = load_by_path("career_coordinator_adapter_her360", config.BACKEND / "career" / "integration" / "career_coordinator_adapter.py")
