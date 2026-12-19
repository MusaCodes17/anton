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
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.models.models import Retailer, Shoe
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
    errors: list = field(default_factory=list)  # each {"index": int, "error": str}


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _host(url_or_host: str) -> str:
    host = (urlparse(url_or_host).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _validate(db: Session, item) -> tuple:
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

    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError("url must use https")
    host, base = _host(url), _host(retailer.base_url)
    if not host or not (host == base or host.endswith("." + base)):
        raise ValueError(f"url host {host or url!r} does not match retailer {retailer.name} ({base})")

    return shoe, retailer, {
        "url": url, "price": price, "original_price": original_price, "in_stock": in_stock,
        "sizes": sizes, "colorway": item.get("colorway"), "image_url": item.get("image_url"),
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
    pairs: dict = {}  # (shoe_id, retailer_id) -> (shoe, retailer, set of recorded urls)

    for i, item in enumerate(items):
        try:
            shoe, retailer, f = _validate(db, item)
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
    now = datetime.now(timezone.utc)
    for retailer in touched.values():
        retailer.last_scraped_at = now
    db.commit()

    logger.info(
        "External prices: %d recorded, %d deals created, %d retired, %d errors (of %d items)",
        result.recorded, result.deals_created, result.deals_retired, len(result.errors), len(items),
    )
    return result
