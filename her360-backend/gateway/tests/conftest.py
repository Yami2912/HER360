"""Tests run on a throw-away SQLite file by default. To test on PostgreSQL, set TEST_DATABASE_URL to an EMPTY test
database (never the real one), e.g.  postgresql+psycopg://her360_app:...@localhost:5432/her360_test"""
import os, pathlib, sys, tempfile, uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.gettempdir()}/her360_gateway_test_{uuid.uuid4().hex[:6]}.db"
os.environ.setdefault("HER360_SECRET_KEY", "test-secret")
os.environ["HER360_SAFETY_TUNING_DIR"] = tempfile.mkdtemp(prefix="her360_tuning_")

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def client():
    from gateway.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def user(client):
    """A fresh signed-up user: returns (user id, auth headers)."""
    r = client.post("/auth/signup", json=dict(email=f"t{uuid.uuid4().hex[:8]}@her360.test", password="a-long-password",
                                              name="Test", date_of_birth="2000-03-15", age_at_first_period=12))
    assert r.status_code == 200, r.text
    return r.json()["user"]["id"], {"Authorization": "Bearer " + r.json()["token"]}
