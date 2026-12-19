"""
HTTP tests for the external-price REST endpoints (routers/external_prices.py).

Covers the thin adapter only: GET /targets lists an unscrapable retailer, POST
records a valid item, an oversize batch maps ValueError -> 400, and the route
sits behind default-deny auth. Rules are tested in test_external_prices.py.

Harness mirrors test_http_smoke.py: ANTON_TOKENS set before importing app.main,
httpx.ASGITransport driven via asyncio.run, get_db overridden with a StaticPool
in-memory DB that is reset per test.
"""
import os

TEST_SECRET = "test-anton-secret-0123456789abcdef"
TEST_OTHER = "test-other-secret-0123456789abcd00"
TEST_CONNECTOR = "test-connector-secret-0123456789ab"
os.environ["ANTON_TOKENS"] = f"desktop:{TEST_SECRET},spa:{TEST_OTHER}"
os.environ["ANTON_CONNECTOR_TOKEN"] = TEST_CONNECTOR

import asyncio  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import models  # noqa: E402

_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_Session = sessionmaker(bind=_engine)
URL = "https://www.adidas.ca/p/1"


def _override_get_db():
    s = _Session()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _fresh_db():
    Base.metadata.drop_all(bind=_engine)
    Base.metadata.create_all(bind=_engine)
    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield
    finally:
        if prev is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = prev


def _seed():
    """Returns (retailer_id, shoe_id) for an unscrapable Adidas CA retailer and an active shoe."""
    db = _Session()
    try:
        r = models.Retailer(
            name="Adidas CA", base_url="https://www.adidas.ca", platform="custom",
            is_active=True,
            scraper_config={"unscrapable": True, "unscrapable_reason": "Akamai"},
        )
        s = models.Shoe(brand="Adidas", model="Adios Pro 4", msrp=200.0, is_active=True)
        db.add_all([r, s])
        db.commit()
        return r.id, s.id
    finally:
        db.close()


def _request(method: str, path: str, *, token=TEST_SECRET, json=None):
    async def _body():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            return await client.request(method, path, headers=headers, json=json)

    return asyncio.run(_body())


def test_targets_lists_unscrapable_retailer():
    _seed()
    r = _request("GET", "/api/external-prices/targets")
    assert r.status_code == 200
    body = r.json()
    assert [(x["name"], x["reason"]) for x in body["retailers"]] == [("Adidas CA", "Akamai")]
    assert [(s["brand"], s["model"]) for s in body["shoes"]] == [("Adidas", "Adios Pro 4")]


def test_post_records_valid_item():
    retailer_id, shoe_id = _seed()
    item = {"shoe_id": shoe_id, "retailer_id": retailer_id, "price": 150.0,
            "url": URL, "in_stock": True}
    r = _request("POST", "/api/external-prices/", json={"items": [item]})
    assert r.status_code == 200
    out = r.json()
    assert out["recorded"] == 1
    assert out["deals_created"] == 1
    assert out["errors"] == []


def test_post_oversize_batch_is_400():
    retailer_id, shoe_id = _seed()
    item = {"shoe_id": shoe_id, "retailer_id": retailer_id, "price": 150.0, "url": URL}
    r = _request("POST", "/api/external-prices/", json={"items": [item] * 201})
    assert r.status_code == 400
    assert "MAX_BATCH" in r.json()["detail"]


def test_endpoints_require_auth():
    assert _request("GET", "/api/external-prices/targets", token=None).status_code == 401
    assert _request("POST", "/api/external-prices/", token=None,
                    json={"items": []}).status_code == 401


def test_post_rejects_stale_observation_per_item():
    retailer_id, shoe_id = _seed()
    item = {"shoe_id": shoe_id, "retailer_id": retailer_id, "price": 150.0, "url": URL,
            "observed_at": "2026-01-01T00:00:00Z"}
    out = _request("POST", "/api/external-prices/", json={"items": [item]}).json()
    assert out["recorded"] == 0 and "h old" in out["errors"][0]["error"]


# REST parity for the archive_deals MCP tool (routers/deals.py).

def test_archive_deals_dry_run_by_retailer():
    retailer_id, shoe_id = _seed()
    item = {"shoe_id": shoe_id, "retailer_id": retailer_id, "price": 150.0, "url": URL}
    _request("POST", "/api/external-prices/", json={"items": [item]})
    r = _request("POST", "/api/deals/archive", json={"retailer_ids": [retailer_id]})
    assert r.status_code == 200
    assert (r.json()["dry_run"], r.json()["matched"], r.json()["archived"]) == (True, 1, 0)
    r = _request("POST", "/api/deals/archive", json={"retailer_ids": [retailer_id], "dry_run": False})
    assert r.json()["archived"] == 1


def test_archive_deals_needs_a_filter_and_auth():
    assert _request("POST", "/api/deals/archive", json={}).status_code == 400
    assert _request("POST", "/api/deals/archive", json={"older_than_days": 0}).status_code == 422
    assert _request("POST", "/api/deals/archive", token=None, json={"older_than_days": 10}).status_code == 401
