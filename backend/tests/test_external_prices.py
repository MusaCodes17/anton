"""
Tests for the external-price ingest service (services/external_prices.py):
which retailers are accepted, the validation guards against model misreads,
and that writes go through DealStore + deal_qualifies (INV-6) including
orphan retirement scoped to reported (shoe, retailer) pairs.
"""
import pytest

from app.models.models import Deal, PriceRecord, Retailer, Shoe
from app.scrapers.deal_store import DealStore
from app.services import external_prices as ep

URL = "https://www.adidas.ca/en/adios-pro-4.html"


def _ext(db, name="Adidas CA", base="https://www.adidas.ca"):
    r = Retailer(name=name, base_url=base, platform="custom", is_active=True,
                 scraper_config={"unscrapable": True, "unscrapable_reason": "Akamai"})
    db.add(r)
    db.flush()
    return r


def _shoe(db, model="Adios Pro 4", brand="Adidas", msrp=200.0, active=True):
    s = Shoe(brand=brand, model=model, msrp=msrp, is_active=active)
    db.add(s)
    db.flush()
    return s


def _item(shoe, retailer, **kw):
    d = {"shoe_id": shoe.id, "retailer_id": retailer.id, "price": 150.0, "url": URL}
    d.update(kw)
    return d


def _setup(db):
    r, s = _ext(db), _shoe(db)
    db.commit()
    return r, s


def test_external_targets_lists_and_filters(db):
    _ext(db)
    db.add(Retailer(name="Nowhere", base_url="https://nowhere.example", platform="custom",
                    is_active=True))
    db.add(Retailer(name="Shop", base_url="https://shop.example", platform="shopify",
                    is_active=True))
    db.add(Retailer(name="Off", base_url="https://off.example", platform="custom",
                    is_active=False, scraper_config={"unscrapable": True}))
    _shoe(db, brand="Nike", model="Vaporfly")
    _shoe(db, brand="Adidas", model="Evo SL")
    _shoe(db, brand="Adidas", model="Adios", active=False)
    db.commit()
    out = ep.external_targets(db)
    assert [(r["name"], r["reason"]) for r in out["retailers"]] == [
        ("Adidas CA", "Akamai"), ("Nowhere", "no scraper")]
    assert [(s["brand"], s["model"]) for s in out["shoes"]] == [
        ("Adidas", "Evo SL"), ("Nike", "Vaporfly")]


def test_stale_unscrapable_flag_ignored_when_working_scraper_exists(db):
    # Sport Experts has a bespoke scraper; a leftover unscrapable flag must not
    # make it external (both Anton and the Claude task would scrape it otherwise).
    r = Retailer(name="Sport Experts", base_url="https://www.sportsexperts.ca",
                 platform="custom", is_active=True,
                 scraper_config={"unscrapable": True, "unscrapable_reason": "Imperva"})
    db.add(r)
    s = _shoe(db)
    db.commit()
    assert all(x["name"] != "Sport Experts" for x in ep.external_targets(db)["retailers"])
    res = ep.record_external_prices(db, [_item(s, r, url="https://www.sportsexperts.ca/x")])
    assert res.recorded == 0
    assert "has a working scraper" in res.errors[0]["error"]


def test_valid_price_records_and_creates_one_deal(db):
    r, s = _setup(db)
    res = ep.record_external_prices(db, [_item(s, r)])
    assert (res.recorded, res.deals_created, res.errors) == (1, 1, [])
    assert db.query(PriceRecord).count() == 1
    assert db.query(Deal).filter(Deal.is_active == True).count() == 1
    res2 = ep.record_external_prices(db, [_item(s, r)])
    assert (res2.recorded, res2.deals_created) == (1, 0)
    assert db.query(Deal).count() == 1


def test_price_above_msrp_retires_deal_and_oos_makes_none(db):
    r, s = _setup(db)
    ep.record_external_prices(db, [_item(s, r)])
    res = ep.record_external_prices(db, [_item(s, r, price=210.0)])
    assert res.recorded == 1 and res.deals_retired == 1
    assert db.query(Deal).filter(Deal.is_active == True).count() == 0
    res = ep.record_external_prices(
        db, [_item(s, r, url="https://www.adidas.ca/other", in_stock=False)])
    assert res.recorded == 1 and res.deals_created == 0
    assert db.query(Deal).filter(Deal.is_active == True).count() == 0


@pytest.mark.parametrize("url,ok", [
    ("https://www.other.com/x", False),
    ("https://shop.adidas.ca/x", True),
    ("http://www.adidas.ca/x", False),
    ("https://evil-adidas.ca/x", False),
])
def test_url_host_and_scheme(db, url, ok):
    r, s = _setup(db)
    res = ep.record_external_prices(db, [_item(s, r, url=url)])
    assert (res.recorded == 1) is ok
    assert (res.errors == []) is ok


def test_rejects_working_scraper_inactive_shoe_unknown_ids(db):
    r, s = _setup(db)
    shop = Retailer(name="Shop", base_url="https://shop.example", platform="shopify",
                    is_active=True)
    dead = _shoe(db, model="Dead", active=False)
    db.add(shop)
    db.commit()
    res = ep.record_external_prices(db, [
        {"shoe_id": s.id, "retailer_id": shop.id, "price": 150.0, "url": "https://shop.example/x"},
        _item(dead, r),
        {**_item(s, r), "shoe_id": 9999},
        {**_item(s, r), "retailer_id": 9999},
    ])
    assert res.recorded == 0 and len(res.errors) == 4
    assert "has a working scraper" in res.errors[0]["error"]
    assert str(dead.id) in res.errors[1]["error"]
    assert "9999" in res.errors[2]["error"]


def test_price_sanity_checks(db):
    r, s = _setup(db)
    res = ep.record_external_prices(db, [
        _item(s, r, price=20.0),                        # < 15% of MSRP
        _item(s, r, price=150.0, original_price=100.0),  # original < price
        _item(s, r, price=True),                         # bool
    ])
    assert res.recorded == 0
    assert [e["index"] for e in res.errors] == [0, 1, 2]
    assert "misread" in res.errors[0]["error"]
    assert db.query(PriceRecord).count() == 0


def test_bad_item_does_not_stop_others(db):
    r, s = _setup(db)
    res = ep.record_external_prices(db, [
        _item(s, r), "junk", _item(s, r, url="https://www.adidas.ca/b")])
    assert res.recorded == 2
    assert [e["index"] for e in res.errors] == [1]


def test_oversized_batch_raises_and_writes_nothing(db):
    r, s = _setup(db)
    with pytest.raises(ValueError):
        ep.record_external_prices(db, [_item(s, r)] * (ep.MAX_BATCH + 1))
    with pytest.raises(ValueError):
        ep.record_external_prices(db, "nope")
    assert db.query(PriceRecord).count() == 0


def test_orphan_retirement_is_scoped_to_reported_pairs(db):
    r, s = _setup(db)
    other = _shoe(db, model="Evo SL")
    db.commit()
    store = DealStore(db)
    store.upsert_deal(shoe=s, retailer=r, price=150.0, product_url="https://www.adidas.ca/A",
                      in_stock=True)
    store.upsert_deal(shoe=other, retailer=r, price=150.0, product_url="https://www.adidas.ca/C",
                      in_stock=True)
    res = ep.record_external_prices(db, [_item(s, r, url="https://www.adidas.ca/B")])
    assert res.deals_created == 1 and res.deals_retired == 1
    active = {d.product_url for d in db.query(Deal).filter(Deal.is_active == True)}
    assert active == {"https://www.adidas.ca/B", "https://www.adidas.ca/C"}


def test_last_scraped_at_set(db):
    r, s = _setup(db)
    assert r.last_scraped_at is None
    ep.record_external_prices(db, [_item(s, r)])
    db.refresh(r)
    assert r.last_scraped_at is not None


# --- D9a: observation freshness and expiry of unconfirmed external deals ---

from datetime import datetime, timedelta, timezone  # noqa: E402


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt):
    return dt.replace(tzinfo=timezone.utc).isoformat()


def test_observed_at_is_stored_as_the_price_time_and_deal_last_seen(db):
    r, s = _setup(db)
    seen = _now() - timedelta(hours=5)
    res = ep.record_external_prices(db, [_item(s, r, observed_at=_iso(seen))])
    assert (res.recorded, res.errors) == (1, [])
    rec = db.query(PriceRecord).one()
    assert abs(rec.scraped_at - seen) < timedelta(seconds=1)
    deal = db.query(Deal).one()
    assert abs(deal.last_seen_at - seen) < timedelta(seconds=1)


def test_observed_at_z_suffix_and_offset_are_converted_to_utc(db):
    r, s = _setup(db)
    seen = (_now() - timedelta(hours=1)).replace(microsecond=0)
    toronto = (seen.replace(tzinfo=timezone.utc)).astimezone(timezone(timedelta(hours=-5)))
    res = ep.record_external_prices(db, [_item(s, r, observed_at=toronto.isoformat())])
    assert res.errors == []
    assert db.query(PriceRecord).one().scraped_at == seen


@pytest.mark.parametrize("value, fragment", [
    ("stale", "h old"), ("future", "in the future"), ("garbage", "not an ISO 8601"), (123, "ISO 8601 string")])
def test_bad_observed_at_rejects_item_and_writes_nothing(db, value, fragment):
    r, s = _setup(db)
    if value == "stale":
        value = _iso(_now() - ep.MAX_OBSERVATION_AGE - timedelta(minutes=1))
    elif value == "future":
        value = _iso(_now() + timedelta(hours=1))
    elif value == "garbage":
        value = "last tuesday"
    res = ep.record_external_prices(db, [_item(s, r, observed_at=value)])
    assert res.recorded == 0 and fragment in res.errors[0]["error"]
    assert db.query(PriceRecord).count() == 0 and db.query(Deal).count() == 0


def test_observed_at_just_inside_limit_is_accepted(db):
    r, s = _setup(db)
    value = _iso(_now() - ep.MAX_OBSERVATION_AGE + timedelta(minutes=5))
    assert ep.record_external_prices(db, [_item(s, r, observed_at=value)]).errors == []


def test_missing_observed_at_means_now(db):
    r, s = _setup(db)
    ep.record_external_prices(db, [_item(s, r)])
    assert _now() - db.query(Deal).one().last_seen_at < timedelta(minutes=1)


def _deal(db, shoe, retailer, url, *, seen_days_ago=None, detected_days_ago=0):
    d = Deal(shoe_id=shoe.id, retailer_id=retailer.id, current_price=150.0,
             savings_amount=50.0, savings_percent=25.0, product_url=url, is_active=True,
             detected_at=_now() - timedelta(days=detected_days_ago),
             last_seen_at=None if seen_days_ago is None else _now() - timedelta(days=seen_days_ago))
    db.add(d)
    db.commit()
    return d


def test_expiry_retires_only_unconfirmed_external_deals(db):
    r, s = _setup(db)
    scraped = Retailer(name="Shop", base_url="https://shop.example", platform="shopify", is_active=True)
    db.add(scraped)
    db.commit()
    stale = _deal(db, s, r, "https://www.adidas.ca/old", seen_days_ago=4)
    legacy = _deal(db, s, r, "https://www.adidas.ca/legacy", detected_days_ago=10)  # NULL last_seen
    fresh = _deal(db, s, r, "https://www.adidas.ca/new", seen_days_ago=2, detected_days_ago=30)
    kept = _deal(db, s, scraped, "https://shop.example/p", seen_days_ago=30)
    assert ep.expire_unconfirmed_external_deals(db) == 2
    for d in (stale, legacy, fresh, kept):
        db.refresh(d)
    assert (stale.is_active, legacy.is_active, fresh.is_active, kept.is_active) == (False, False, True, True)


def test_batch_reports_expired_deals_from_unreported_pairs(db):
    r, s = _setup(db)
    other = _shoe(db, model="Evo SL")
    db.commit()
    _deal(db, other, r, "https://www.adidas.ca/C", seen_days_ago=5)
    res = ep.record_external_prices(db, [_item(s, r)])
    assert (res.deals_created, res.deals_retired, res.deals_expired) == (1, 0, 1)


def test_upsert_deal_refreshes_last_seen_without_price_change(db):
    r, s = _setup(db)
    d = _deal(db, s, r, URL, seen_days_ago=2)
    DealStore(db).upsert_deal(shoe=s, retailer=r, price=150.0, product_url=URL, in_stock=True)
    db.refresh(d)
    assert _now() - d.last_seen_at < timedelta(minutes=1)
