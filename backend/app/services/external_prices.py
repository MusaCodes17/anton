"""
External price ingest — prices found by an external agent (a scheduled Claude
task) for retailers Anton has no working scraper for.

Treated like a scraper result: deals domain, disposable data, no confirmation
gate (INV-8 covers runs only). Accepted ONLY for "external" retailers (marked
unscrapable, or with no working scraper) so it can never overwrite data from a
working scraper. Validation exists because the source is a model reading web
pages: it guards against misreads, wrong sites, and unit slips.

Persistence goes only through DealStore; qualification only through
orchestrator.deal_qualifies (INV-6).

Freshness (D9a): each item may carry `observed_at`, which becomes the price's
scraped_at and the deal's last_seen_at; stale observations are rejected, and
external deals no report confirms for EXTERNAL_DEAL_TTL are expired.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.models.models import Deal, Retailer, Shoe
from app.scrapers.deal_store import DealStore
from app.scrapers.orchestrator import deal_qualifies
# Shared on purpose: onboarding and external ingest must agree on what "external" means.
from app.services.onboarding import _has_working_scraper, _is_unscrapable

logger = logging.getLogger(__name__)

MAX_BATCH = 200
PRICE_BOUNDS_CAD = (1.0, 2000.0)
# Heuristic: a price under 15% of MSRP is far more likely a misread (cents,
# a sale-badge number, wrong product) than a real price; the deepest real
# discount on record is ~23%.
MIN_PRICE_FRACTION_OF_MSRP = 0.15
# D9a — freshness. The agent's page reader can serve a cached copy days or
# weeks old; an observation older than this is rejected instead of being
# stamped as a fresh price. 48 h covers a daily task plus a missed run.
MAX_OBSERVATION_AGE = timedelta(hours=48)
# Clock-skew allowance for an observed_at slightly in the future.
MAX_OBSERVATION_SKEW = timedelta(minutes=10)
# An active deal at an external retailer that no report has confirmed for this
# long is retired: no Anton scraper re-checks those pages, so without this a
# skipped retailer or a colourway that drops out of search keeps a stale deal
# alive forever. 3 days = a daily task can miss two runs.
EXTERNAL_DEAL_TTL = timedelta(days=3)


def is_external_target(retailer: Retailer) -> bool:
    """
    True for an active retailer Anton has no working scraper for.

    A stale `unscrapable` flag on a retailer that does have a working scraper is
    ignored: the working scraper wins, so the retailer drops off the external
    list as soon as a scraper exists (e.g. Sport Experts, whose flag survived
    its scraper shipping).
    """
    return bool(retailer.is_active) and not _has_working_scraper(retailer)


def external_targets(db: Session) -> dict:
    """
    Read-only: what an external agent should scrape. Returns
    {"retailers": [...], "shoes": [...]} — external retailers by name, active
    shoes by brand then model.
    """
    retailers = []
    for r in db.query(Retailer).order_by(Retailer.name).all():
        if not is_external_target(r):
            continue
        if _is_unscrapable(r):
            reason = (r.scraper_config or {}).get("unscrapable_reason") or "marked unscrapable"
        else:
            reason = "no scraper"
        retailers.append(
            {"retailer_id": r.id, "name": r.name, "base_url": r.base_url, "reason": reason}
        )
    shoes = [
        {
            "shoe_id": s.id,
            "brand": s.brand,
            "model": s.model,
            "msrp": s.msrp,
            "target_price": s.target_price,
        }
        for s in db.query(Shoe)
        .filter(Shoe.is_active == True)  # noqa: E712
        .order_by(Shoe.brand, Shoe.model)
        .all()
    ]
    return {"retailers": retailers, "shoes": shoes}


@dataclass
class ExternalIngestResult:
    recorded: int = 0
    deals_created: int = 0
    deals_retired: int = 0
    deals_expired: int = 0  # external deals retired for going unconfirmed (EXTERNAL_DEAL_TTL)
    errors: list = field(default_factory=list)  # each {"index": int, "error": str}


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _host(url_or_host: str) -> str:
    host = (urlparse(url_or_host).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _utc_naive(dt: datetime) -> datetime:
    """Aware -> naive UTC (SQLite stores naive UTC); naive is taken as UTC."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _parse_observed_at(value, now: datetime) -> datetime:
    """Validate an item's observed_at (ISO 8601) against `now` (naive UTC).
    Missing means "read just now". Raises ValueError if unparseable, in the
    future beyond skew, or older than MAX_OBSERVATION_AGE."""
    if value is None:
        return now
    if not isinstance(value, str):
        raise ValueError("observed_at must be an ISO 8601 string or null")
    try:
        observed = _utc_naive(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        raise ValueError(f"observed_at {value!r} is not an ISO 8601 timestamp")
    if observed > now + MAX_OBSERVATION_SKEW:
        raise ValueError(f"observed_at {value} is in the future")
    age = now - observed
    if age > MAX_OBSERVATION_AGE:
        hours = int(age.total_seconds() // 3600)
        raise ValueError(
            f"observed_at {value} is {hours} h old (limit "
            f"{int(MAX_OBSERVATION_AGE.total_seconds() // 3600)} h); re-read the page live"
        )
    return observed


def _validate(db: Session, item, now: datetime) -> tuple:
    """Return (shoe, retailer, fields dict) or raise ValueError(msg)."""
    if not isinstance(item, dict):
        raise ValueError("item must be an object")
    shoe_id, retailer_id = item.get("shoe_id"), item.get("retailer_id")
    price, url = item.get("price"), item.get("url")
    if not _is_int(shoe_id):
        raise ValueError("shoe_id must be an integer")
    if not _is_int(retailer_id):
        raise ValueError("retailer_id must be an integer")
    if not _is_num(price):
        raise ValueError("price must be a number")
    if not isinstance(url, str):
        raise ValueError("url must be a string")

    original_price = item.get("original_price")
    if original_price is not None and not _is_num(original_price):
        raise ValueError("original_price must be a number or null")
    in_stock = item.get("in_stock", True)
    if not isinstance(in_stock, bool):
        raise ValueError("in_stock must be a boolean")
    sizes = item.get("sizes")
    if sizes is not None and not (isinstance(sizes, list) and all(isinstance(s, str) for s in sizes)):
        raise ValueError("sizes must be a list of strings or null")
    for key in ("colorway", "image_url"):
        if item.get(key) is not None and not isinstance(item[key], str):
            raise ValueError(f"{key} must be a string or null")

    shoe = db.get(Shoe, shoe_id)
    if shoe is None or not shoe.is_active:
        raise ValueError(f"shoe_id {shoe_id} not found or not active")
    retailer = db.get(Retailer, retailer_id)
    if retailer is None:
        raise ValueError(f"retailer_id {retailer_id} not found")
    if not is_external_target(retailer):
        raise ValueError(
            f"retailer {retailer.name} has a working scraper; external prices are only "
            "accepted for retailers Anton can't scrape"
        )

    lo, hi = PRICE_BOUNDS_CAD
    if not (lo <= price <= hi):
        raise ValueError(f"price {price} outside allowed range {lo}-{hi} CAD")
    if shoe.msrp and price < MIN_PRICE_FRACTION_OF_MSRP * shoe.msrp:
        raise ValueError(
            f"price {price} is under {MIN_PRICE_FRACTION_OF_MSRP:.0%} of MSRP {shoe.msrp}; "
            "looks like a misread"
        )
    if original_price is not None and original_price < price:
        raise ValueError("original_price must be >= price")
    observed_at = _parse_observed_at(item.get("observed_at"), now)

    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError("url must use https")
    host, base = _host(url), _host(retailer.base_url)
    if not host or not (host == base or host.endswith("." + base)):
        raise ValueError(f"url host {host or url!r} does not match retailer {retailer.name} ({base})")

    return shoe, retailer, {
        "url": url, "price": price, "original_price": original_price, "in_stock": in_stock,
        "sizes": sizes, "colorway": item.get("colorway"), "image_url": item.get("image_url"),
        "observed_at": observed_at,
    }


def record_external_prices(db: Session, items: list[dict]) -> ExternalIngestResult:
    """
    Validate and persist prices reported by an external agent, one item at a
    time (skip-and-continue: a bad item is recorded in `errors` by index).

    Commit ownership: DealStore commits each write; this function commits
    retailer.last_scraped_at at the end.

    Raises:
        ValueError: items isn't a list, or len(items) > MAX_BATCH (whole batch
            rejected, nothing written).
    """
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    if len(items) > MAX_BATCH:
        raise ValueError(f"batch of {len(items)} exceeds MAX_BATCH={MAX_BATCH}")

    store = DealStore(db)
    result = ExternalIngestResult()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    pairs: dict = {}  # (shoe_id, retailer_id) -> (shoe, retailer, set of recorded urls)

    for i, item in enumerate(items):
        try:
            shoe, retailer, f = _validate(db, item, now)
        except ValueError as e:
            result.errors.append({"index": i, "error": str(e)})
            continue
        try:
            sizes, in_stock, url, price = f["sizes"], f["in_stock"], f["url"], f["price"]
            size_available = bool(sizes) or in_stock
            sizes_available = sizes or None
            recorded = store.record_price(
                shoe=shoe, retailer=retailer, product_url=url, price=price,
                original_price=f["original_price"], in_stock=in_stock,
                size_available=size_available, sizes_available=sizes_available,
                image_url=f["image_url"], colorway=f["colorway"],
                scraped_at=f["observed_at"],
            )
            if not recorded:
                result.errors.append({"index": i, "error": "price could not be recorded"})
                continue
            result.recorded += 1
            pairs.setdefault((shoe.id, retailer.id), (shoe, retailer, set()))[2].add(url)
            if deal_qualifies(shoe.msrp, price, is_stocked=in_stock and size_available):
                if store.upsert_deal(
                    shoe=shoe, retailer=retailer, price=price, product_url=url,
                    in_stock=True, sizes_available=sizes_available,
                    image_url=f["image_url"], colorway=f["colorway"],
                    seen_at=f["observed_at"],
                ):
                    result.deals_created += 1
            elif store.deactivate_deal(shoe, retailer, url):
                result.deals_retired += 1
        except Exception as e:  # isolate per-item failures
            logger.error(f"External price item {i} failed: {e}")
            db.rollback()
            result.errors.append({"index": i, "error": f"unexpected error: {e}"})

    # Orphan retirement only runs for (shoe, retailer) pairs the agent actually
    # reported: a pair with no results this run keeps its deals — the same
    # non-empty guard as B10.
    touched = {}
    for shoe, retailer, urls in pairs.values():
        result.deals_retired += store.deactivate_orphaned_deals(shoe, retailer, urls)
        touched[retailer.id] = retailer
    for retailer in touched.values():
        retailer.last_scraped_at = datetime.now(timezone.utc)
    db.commit()
    result.deals_expired = expire_unconfirmed_external_deals(db, now=now)

    logger.info(
        "External prices: %d recorded, %d deals created, %d retired, %d expired, %d errors (of %d items)",
        result.recorded, result.deals_created, result.deals_retired, result.deals_expired,
        len(result.errors), len(items),
    )
    return result


def expire_unconfirmed_external_deals(db: Session, *, now: datetime | None = None) -> int:
    """
    Retire active deals at external retailers that no report has confirmed
    within EXTERNAL_DEAL_TTL (last_seen_at, falling back to detected_at).
    Scraped retailers are untouched: their own scrape retires orphans.

    Runs at the end of every record_external_prices batch and nightly on the
    shared scheduler, so expiry still happens if the external task stops.
    Commit ownership: this function commits when it retires anything.
    Returns the number of deals retired.
    """
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = now - EXTERNAL_DEAL_TTL
    retired = 0
    # Personal scale: one pass over active deals (a few hundred rows).
    for deal in db.query(Deal).filter(Deal.is_active == True).all():  # noqa: E712
        if not is_external_target(deal.retailer):
            continue
        seen = deal.last_seen_at or deal.detected_at
        if seen is not None and _utc_naive(seen) < cutoff:
            deal.is_active = False
            retired += 1
            logger.info(
                "Expired external deal %s (%s %s at %s): unconfirmed since %s",
                deal.id, deal.shoe.brand, deal.shoe.model, deal.retailer.name, seen,
            )
    if retired:
        db.commit()
    return retired


def run_scheduled_expiry() -> int:
    """Scheduler entry (called via asyncio.to_thread): owns a fresh session.
    Errors are logged, never raised into the scheduler."""
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        return expire_unconfirmed_external_deals(db)
    except Exception:
        logger.exception("Scheduled external-deal expiry failed")
        db.rollback()
        return 0
    finally:
        db.close()
