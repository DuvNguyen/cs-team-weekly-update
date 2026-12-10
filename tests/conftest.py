# Every test runs on files in its own temp folder, never on a real database or with hosted settings.
import pytest


@pytest.fixture(autouse=True)
def _local_store(tmp_path, monkeypatch):
    monkeypatch.setenv("WUT_DATA", str(tmp_path / "data"))
    for name in ("DATABASE_URL", "VERCEL", "WUT_TOKEN_KEY", "GOOGLE_CLIENT_SECRET_JSON", "WUT_ALLOWED_EMAILS", "WUT_ALLOWED_DOMAINS"):
        monkeypatch.delenv(name, raising=False)
