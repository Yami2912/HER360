"""Demo pages for the review: they load, and the Healthcare profile list shows only your own profile."""


def test_demo_pages_load(client):
    for p in ("/demo", "/demo/healthcare", "/demo/wellbeing", "/demo/finance", "/demo/career", "/demo/safety-help", "/demo/samples"):
        assert client.get(p).status_code == 200, p
    assert client.get("/demo/safety", follow_redirects=False).headers["location"] == "/safety/demo"
    assert "lgGo" in client.get("/demo/finance").text                 # login box present


def test_profile_list_is_only_your_own(client, user):
    uid, H = user
    assert client.get("/healthcare/users").status_code == 401
    r = client.get("/healthcare/users", headers=H)
    assert r.status_code == 200 and [u["id"] for u in r.json()] == [uid]
    assert client.post("/healthcare/users", json={"name": "x"}, headers=H).status_code == 403
