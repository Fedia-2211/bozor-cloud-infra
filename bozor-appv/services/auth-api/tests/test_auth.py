"""Unit tests: no database needed. CI runs these."""
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import security

SECRET = "test-secret-that-is-long-enough-for-hs256-ok"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "1")        # nothing listens there
    from app.main import app
    return TestClient(app)


def test_password_hash_roundtrip():
    h = security.hash_password("correct horse")
    assert h != "correct horse"
    assert security.verify_password("correct horse", h)
    assert not security.verify_password("wrong", h)


def test_token_roundtrip_and_claims():
    t = security.make_token(7, "a@b.tj", "admin", SECRET, 5)
    claims = security.read_token(t, SECRET)
    assert claims["sub"] == "7" and claims["role"] == "admin" and claims["iss"] == "bozor-auth"


def test_token_rejected_with_wrong_secret_or_expired():
    t = security.make_token(1, "a@b.tj", "customer", SECRET, 5)
    with pytest.raises(jwt.InvalidTokenError):
        security.read_token(t, "another-secret-that-is-long-enough-xx")
    expired = jwt.encode({"sub": "1", "iss": "bozor-auth", "exp": int(time.time()) - 10}, SECRET, algorithm="HS256")
    with pytest.raises(jwt.ExpiredSignatureError):
        security.read_token(expired, SECRET)


@pytest.mark.parametrize("email,password,ok", [
    ("user@shop.tj", "longenough", True),
    ("not-an-email", "longenough", False),
    ("user@shop.tj", "short", False),
    ("user@shop.tj", "x" * 73, False),
])
def test_validation(email, password, ok):
    assert (security.validate_credentials(email, password) is None) == ok


def test_healthz_works_without_database(client):
    assert client.get("/healthz").status_code == 200


def test_readyz_503_without_database(client):
    r = client.get("/readyz")
    assert r.status_code == 503
    assert "database unavailable" in r.json()["reason"]


def test_register_rejects_bad_input_before_touching_db(client):
    r = client.post("/api/auth/register", json={"email": "nope", "password": "longenough"})
    assert r.status_code == 400


def test_me_requires_valid_token(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401
    t = security.make_token(3, "c@d.tj", "customer", SECRET, 5)
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"})
    assert r.status_code == 200 and r.json()["email"] == "c@d.tj"


def test_request_id_header_is_returned(client):
    r = client.get("/api/auth/version", headers={"X-Request-ID": "abc123"})
    assert r.headers["X-Request-ID"] == "abc123"
