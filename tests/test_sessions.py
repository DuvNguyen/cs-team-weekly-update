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
    monkeypatch.setenv("WUT_DATA", str(tmp_path))
    sessions.save_token(EMAIL, '{"token": "shared"}')
    mine, hers = sign_in(), sign_in()

    assert mine.post("/api/auth/logout").status_code == 200
    assert mine.get("/api/auth/me").status_code == 401
    assert hers.get("/api/auth/me").status_code == 200
    assert sessions.load_token(EMAIL) == {"token": "shared"}      # she can still reach Google

    assert hers.post("/api/auth/logout").status_code == 200
    assert sessions.load_token(EMAIL) is None                     # last one out removes the Google token


def test_tokens_are_encrypted_when_a_key_is_set(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet
    import store
    monkeypatch.setenv("WUT_TOKEN_KEY", Fernet.generate_key().decode())
    sessions.save_token(EMAIL, '{"refresh_token": "secret"}')
    raw = store.get(sessions._token_key(EMAIL))
    assert "secret" not in raw
    assert sessions.load_token(EMAIL) == {"refresh_token": "secret"}


def test_hosted_without_a_token_key_refuses_to_store_tokens(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    import pytest
    with pytest.raises(RuntimeError):
        sessions.save_token(EMAIL, "{}")


def test_allow_list(monkeypatch):
    assert auth_web._email_allowed("anyone@gmail.com")                    # laptop, nothing set: open as before
    monkeypatch.setenv("VERCEL", "1")
    assert not auth_web._email_allowed("anyone@gmail.com")                # hosted, nothing set: nobody
    monkeypatch.setenv("WUT_ALLOWED_EMAILS", "developers@saigon.digital")
    assert auth_web._email_allowed("developers@saigon.digital")
    assert not auth_web._email_allowed("someone@saigon.digital")
