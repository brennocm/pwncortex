from src.domain import auth
from tests.conftest import PASSWORD


def test_routes_require_session(anon):
    assert anon.get("/projects").status_code == 401
    assert anon.get("/health").status_code == 200
    assert anon.get("/auth/status").json() == {"configured": False, "authenticated": False}


def test_setup_token_is_single_use_and_header_required(anon):
    token = auth.current_setup_token()
    assert token
    r = anon.post("/auth/setup", json={"token": token, "password": PASSWORD})
    assert r.status_code == 403  # missing X-PwnCortex
    anon.headers["X-PwnCortex"] = "1"
    assert anon.post("/auth/setup", json={"token": "wrong", "password": PASSWORD}).status_code == 403
    assert anon.post("/auth/setup", json={"token": token, "password": "short"}).status_code == 422
    assert anon.post("/auth/setup", json={"token": token, "password": PASSWORD}).status_code == 200
    assert anon.post("/auth/setup", json={"token": token, "password": PASSWORD}).status_code == 409
    assert anon.get("/projects").status_code == 200


def test_csrf_header_required_on_writes(client):
    del client.headers["X-PwnCortex"]
    assert client.post("/projects", json={"name": "x"}).status_code == 403
    assert client.get("/projects").status_code == 200


def test_login_logout_and_throttle(client):
    client.post("/auth/logout")
    assert client.get("/projects").status_code == 401
    for _ in range(5):
        assert client.post("/auth/login", json={"password": "nope"}).status_code == 401
    r = client.post("/auth/login", json={"password": PASSWORD})  # even the right one waits now
    assert r.status_code == 429
    auth.throttle._fails.clear()
    assert client.post("/auth/login", json={"password": PASSWORD}).status_code == 200
    assert client.get("/projects").status_code == 200


def test_password_change_revokes_other_sessions(client, anon):
    from fastapi.testclient import TestClient

    other = TestClient(client.app)
    other.headers["X-PwnCortex"] = "1"
    assert other.post("/auth/login", json={"password": PASSWORD}).status_code == 200
    r = client.post("/auth/password", json={"current_password": PASSWORD, "new_password": "another long secret"})
    assert r.status_code == 200
    assert other.get("/projects").status_code == 401
    assert client.get("/projects").status_code == 200


def test_session_cookie_flags(anon):
    anon.headers["X-PwnCortex"] = "1"
    r = anon.post("/auth/setup", json={"token": auth.current_setup_token(), "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
