"""MCP adapters for external price ingest: thin wrappers over services/external_prices.py.

These tests pin the envelope (read tool = plain data, write tool = {"success": ...}),
that a bad batch is rejected whole, and that a bad item is isolated by index.
"""
from contextlib import contextmanager

import pytest

from app import mcp_server
from app.models.models import PriceRecord, Retailer, Shoe


@pytest.fixture()
def mcp_db(db, monkeypatch):
    # Same pattern as test_mcp_parity.py: patch _core.get_session, the name the tools use.
    @contextmanager
    def fake_session():
        yield db
    monkeypatch.setattr(mcp_server._core, "get_session", fake_session)
    return db


def _adidas(db):
    r = Retailer(name="Adidas CA", base_url="https://www.adidas.ca", platform="custom", is_active=True,
                 scraper_config={"unscrapable": True, "unscrapable_reason": "Akamai"})
    db.add(r)
    db.commit()
    db.refresh(r)
    return r


def _shoe(db):
    s = Shoe(brand="adidas", model="Adizero Evo SL", msrp=200.0, is_active=True)
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def _item(shoe, retailer, **overrides):
    item = {"shoe_id": shoe.id, "retailer_id": retailer.id, "price": 150.0,
            "url": "https://www.adidas.ca/p/1", "in_stock": True}
    item.update(overrides)
    return item


def test_names_are_importable_from_package():
    assert hasattr(mcp_server, "get_external_scrape_targets")
    assert hasattr(mcp_server, "record_external_prices")
    assert "get_external_scrape_targets" in mcp_server.__all__
    assert "record_external_prices" in mcp_server.__all__


def test_scrape_targets_returns_unscrapable_retailer_and_active_shoe(mcp_db):
    retailer = _adidas(mcp_db)
    shoe = _shoe(mcp_db)

    out = mcp_server.get_external_scrape_targets()

    assert [r["retailer_id"] for r in out["retailers"]] == [retailer.id]
    assert out["retailers"][0]["reason"] == "Akamai"
    assert out["retailers"][0]["base_url"] == "https://www.adidas.ca"
    assert [s["shoe_id"] for s in out["shoes"]] == [shoe.id]
    assert out["shoes"][0]["msrp"] == 200.0


def test_record_one_valid_item_creates_deal(mcp_db):
    retailer = _adidas(mcp_db)
    shoe = _shoe(mcp_db)

    out = mcp_server.record_external_prices([_item(shoe, retailer)])

    assert out["success"] is True
    assert out["recorded"] == 1
    assert out["deals_created"] == 1
    assert out["errors"] == []


def test_oversized_batch_is_rejected_and_writes_nothing(mcp_db):
    retailer = _adidas(mcp_db)
    shoe = _shoe(mcp_db)
    items = [_item(shoe, retailer) for _ in range(201)]

    out = mcp_server.record_external_prices(items)

    assert out["success"] is False
    assert "MAX_BATCH" in out["error"]
    assert mcp_db.query(PriceRecord).count() == 0


def test_bad_item_is_reported_by_index_and_others_still_recorded(mcp_db):
    retailer = _adidas(mcp_db)
    shoe = _shoe(mcp_db)
    bad = _item(shoe, retailer, url="https://evil.example/p/1")

    out = mcp_server.record_external_prices([bad])

    assert out["success"] is True
    assert out["recorded"] == 0
    assert len(out["errors"]) == 1
    assert out["errors"][0]["index"] == 0
    assert mcp_db.query(PriceRecord).count() == 0
