"""Unit tests: no database needed."""
import time

import jwt
import pytest
from fastapi.testclient import TestClient

SECRET = "test-secret-that-is-long-enough-for-hs256-ok"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "1")
    from app.main import app
    return TestClient(app)


def token(role, secret=SECRET, exp_in=300):
    return jwt.encode({"sub": "1", "email": "x@y.tj", "role": role, "iss": "bozor-auth",
                       "exp": int(time.time()) + exp_in}, secret, algorithm="HS256")


NEW = {"sku": "T-1", "name": "Test", "price_cents": 100}


def test_healthz_without_database(client):
    assert client.get("/healthz").status_code == 200


def test_readyz_503_without_database(client):
    assert client.get("/readyz").status_code == 503


def test_admin_endpoint_needs_token(client):
    assert client.post("/api/catalog/products", json=NEW).status_code == 401


def test_customer_token_is_forbidden(client):
    r = client.post("/api/catalog/products", json=NEW, headers={"Authorization": f"Bearer {token('customer')}"})
    assert r.status_code == 403


def test_token_from_wrong_secret_or_expired_is_rejected(client):
    bad = token("admin", secret="another-secret-that-is-long-enough-xx")
    assert client.post("/api/catalog/products", json=NEW, headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    old = token("admin", exp_in=-10)
    assert client.post("/api/catalog/products", json=NEW, headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_validation_rejects_negative_price(client):
    r = client.post("/api/catalog/products", json={**NEW, "price_cents": -5},
                    headers={"Authorization": f"Bearer {token('admin')}"})
    assert r.status_code == 422


def test_search_query_length_is_limited(client):
    assert client.get("/api/catalog/products", params={"q": "x" * 101}).status_code == 422
