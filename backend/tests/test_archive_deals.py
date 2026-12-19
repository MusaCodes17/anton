"""
Bulk deal archive (services/deals.archive_deals) and its MCP adapter: filters
combine with AND, at least one is required, dry run changes nothing, and
archiving keeps rows and price history (is_active=False only).
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

from app import mcp_server
from app.models.models import Deal, PriceRecord, Retailer, Shoe
from app.services import deals as deals_svc


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.fixture()
def seeded(db):
    a = Retailer(name="A", base_url="https://a.example", platform="custom", is_active=True)
    b = Retailer(name="B", base_url="https://b.example", platform="custom", is_active=True)
    s = Shoe(brand="Nike", model="Vaporfly 4", msrp=340.0, is_active=True)
    db.add_all([a, b, s])
    db.flush()

    def deal(r, days, active=True):
        d = Deal(shoe_id=s.id, retailer_id=r.id, current_price=250.0, savings_amount=90.0,
                 savings_percent=26.5, product_url=f"https://{r.name}.example/{days}",
                 is_active=active, detected_at=_now() - timedelta(days=days))
        db.add(d)
        return d

    deals = {"a_old": deal(a, 20), "a_new": deal(a, 2), "b_old": deal(b, 11),
             "b_edge": deal(b, 9), "a_inactive": deal(a, 40, active=False)}
    db.add(PriceRecord(shoe_id=s.id, retailer_id=a.id, product_url="https://a.example/20", price=250.0))
    db.commit()
    return db, a, b, deals


def _active(db):
    return {d.product_url for d in db.query(Deal).filter(Deal.is_active == True)}  # noqa: E712


def test_requires_a_filter(db):
    with pytest.raises(ValueError):
        deals_svc.archive_deals(db, dry_run=False)


def test_dry_run_counts_and_changes_nothing(seeded):
    db, *_ = seeded
    before = _active(db)
    res = deals_svc.archive_deals(db, detected_before=_now() - timedelta(days=10))
    assert (res.dry_run, res.matched, res.archived, res.by_retailer) == (True, 2, 0, {"A": 1, "B": 1})
    assert _active(db) == before


def test_archive_by_age_keeps_rows_and_history(seeded):
    db, *_ = seeded
    res = deals_svc.archive_deals(db, detected_before=_now() - timedelta(days=10), dry_run=False)
    assert (res.matched, res.archived) == (2, 2)
    assert _active(db) == {"https://A.example/2", "https://B.example/9"}
    assert db.query(Deal).count() == 5 and db.query(PriceRecord).count() == 1


def test_filters_combine_with_and(seeded):
    db, a, b, _ = seeded
    res = deals_svc.archive_deals(db, detected_before=_now() - timedelta(days=10),
                                  retailer_ids=[b.id], dry_run=False)
    assert res.archived == 1
    assert "https://B.example/11" not in _active(db) and "https://A.example/20" in _active(db)


def test_aware_cutoff_is_converted_to_utc(seeded):
    db, *_ = seeded
    cutoff = (datetime.now(timezone.utc) - timedelta(days=10)).astimezone(timezone(timedelta(hours=-5)))
    assert deals_svc.archive_deals(db, detected_before=cutoff).matched == 2


@pytest.fixture()
def mcp_db(seeded, monkeypatch):
    db = seeded[0]

    @contextmanager
    def fake_session():
        yield db
    monkeypatch.setattr(mcp_server._core, "get_session", fake_session)
    return seeded


def test_mcp_archive_defaults_to_dry_run(mcp_db):
    db, *_ = mcp_db
    out = mcp_server.archive_deals(older_than_days=10)
    assert out["success"] is True and out["dry_run"] is True and out["matched"] == 2
    assert len(_active(db)) == 4


def test_mcp_archive_for_real_and_by_retailer(mcp_db):
    db, a, _, _ = mcp_db
    out = mcp_server.archive_deals(retailer_ids=[a.id], dry_run=False)
    assert (out["success"], out["archived"]) == (True, 2)
    assert _active(db) == {"https://B.example/11", "https://B.example/9"}


def test_mcp_archive_without_filters_returns_error_envelope(mcp_db):
    out = mcp_server.archive_deals(dry_run=False)
    assert out["success"] is False and "detected_before" in out["error"]
