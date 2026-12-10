# Mimi and Vi share one Google account, each with their own browser session.
from fastapi.testclient import TestClient

import auth_web, server, sessions

EMAIL = "team@example.test"


def sign_in():
    c = TestClient(server.app)
    c.cookies.set(auth_web.SESSION_COOKIE, sessions.create({"email": EMAIL, "name": "Team"}))
    return c


def test_logout_only_ends_your_own_session(tmp_path, monkeypatch):
    monkeypatch.delenv("WUT_DEMO", raising=False)
    monkeypatch.setattr(sessions, "DATA_DIR", str(tmp_path))
    sessions.save_token(EMAIL, '{"token": "shared"}')
    mine, hers = sign_in(), sign_in()

    assert mine.post("/api/auth/logout").status_code == 200
    assert mine.get("/api/auth/me").status_code == 401
    assert hers.get("/api/auth/me").status_code == 200
    assert sessions.load_token(EMAIL) == {"token": "shared"}      # she can still reach Google

    assert hers.post("/api/auth/logout").status_code == 200
    assert sessions.load_token(EMAIL) is None                     # last one out removes the Google token
