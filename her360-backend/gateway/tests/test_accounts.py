"""One signup, one login, one identity for every module."""
import uuid


def test_signup_login_me(client):
    email = f"a{uuid.uuid4().hex[:6]}@her360.test"
    r = client.post("/auth/signup", json=dict(email=email, password="a-long-password", date_of_birth="1999-01-01"))
    assert r.status_code == 200 and "password_hash" not in r.json()["user"]
    assert client.post("/auth/signup", json=dict(email=email.upper(), password="another-password")).status_code == 409
    assert client.post("/auth/login", json=dict(email=email, password="wrong-password")).status_code == 401
    t = client.post("/auth/login", json=dict(email=email, password="a-long-password")).json()["token"]
    me = client.get("/auth/me", headers={"Authorization": "Bearer " + t}).json()
    assert me["email"] == email and me["age"] >= 26


def test_bad_inputs_refused(client):
    assert client.post("/auth/signup", json=dict(email="not-an-email", password="a-long-password")).status_code == 422
    assert client.post("/auth/signup", json=dict(email="x@y.com", password="short")).status_code == 422


def test_tampered_or_missing_token_refused(client, user):
    uid, H = user
    bad = {"Authorization": H["Authorization"][:-2] + "00"}
    for path in ("/auth/me", "/integrated/me/cycle-overview", f"/healthcare/users/{uid}"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=bad).status_code == 401


def test_one_signup_creates_the_healthcare_profile(client, user):
    uid, H = user
    p = client.get(f"/healthcare/users/{uid}", headers=H).json()["user"]
    assert p["id"] == uid and p["age_at_first_period"] == 12 and p["age"] >= 26


def test_cannot_touch_another_users_data(client, user):
    uid, H = user
    other = client.post("/auth/signup", json=dict(email=f"o{uuid.uuid4().hex[:6]}@her360.test", password="a-long-password")).json()["user"]["id"]
    assert client.get(f"/healthcare/users/{other}", headers=H).status_code == 403
    assert client.post(f"/healthcare/users/{other}/periods", json=dict(dates=["2026-12-01"]), headers=H).status_code == 403
    assert client.post("/healthcare/users", json=dict(id="sneaky"), headers=H).status_code == 403


def test_x_user_id_header_cannot_be_spoofed(client, user):
    """Mental Health trusts X-User-Id (default USR_001). The gateway replaces it with the logged-in user."""
    uid, H = user
    r = client.post("/mental-health/checkins", json=dict(user_text="feeling a bit low today", stress_intensity_0_10=4),
                    headers={**H, "X-User-Id": "USR_001"})
    assert r.status_code == 200 and r.json()["user_id"] == uid
    assert client.post("/mental-health/checkins", json=dict(user_text="hi")).status_code == 401   # no login, no default user
