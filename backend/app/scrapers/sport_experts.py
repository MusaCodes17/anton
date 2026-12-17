"""
Sport Experts scraper (sportsexperts.ca) — PDP-based, sitemap-discovered.

Why it looks the way it does (roadmap R15.1, probed 2026-12-07):

- The site sits behind a bot wall (Cloudflare; R7.3 had recorded Imperva).
  curl_cffi with a Chrome fingerprint (fetch_backend "impersonate", the L1
  backend of R15 / D3a) passes from the Hetzner host, so no browser is needed.
- Site search is NOT usable: robots.txt has a second `User-agent: *` group
  disallowing `/en-CA/Search*` (the earlier R15 note that search was allowed
  was wrong), and it was unreliable anyway. Discovery is therefore the product
  sitemaps (`sitemap-en-CA-products-*.xml`, ~20 files, ~1000 PDP URLs each).
- PDP slugs carry the model but not the brand
  (`/en-CA/p-ghost-18-mens-running-shoes/722591`), so candidates are chosen by
  a slug heuristic (the model's tokens as a contiguous run, footwear only,
  women's/kids excluded) and the brand is then VERIFIED on the PDP's JSON-LD.
- Each PDP carries a schema.org ProductGroup with per-size variants (price,
  availability) and an embedded price blob with `DefaultListPrice`, used for
  the pre-discount price.
"""
import json
import logging
import re
import threading
import time
from html import unescape
from typing import Dict, List, Optional

from bs4 import BeautifulSoup

from app.scrapers.base_scraper import BaseScraper
from app.scrapers.boutique_courir import _tokens

logger = logging.getLogger(__name__)

MAX_PDPS_PER_SEARCH = 6  # candidate PDPs fetched per search (each is a polite, slow fetch)
SITEMAP_TTL_S = 12 * 3600

_PDP_RE = re.compile(r"/en-CA/p-[a-z0-9-]+/\d+")
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_LIST_PRICE_RE = re.compile(r'DefaultListPrice\\?":\s*\\?"\$?([\d,]+(?:\.\d+)?)')
_GENDER_TOKENS = {"women", "womens", "men", "mens"}
_EXCLUDED_TOKENS = {"girls", "boys", "kids", "junior", "juniors"}

# In-process, single-worker cache of PDP URLs (AGENTS INV-9): registry instances
# are rebuilt per scrape/dry-run and the ~21 polite sitemap fetches take about
# a minute, so the list is shared at class level for SITEMAP_TTL_S. Failures
# are never cached.
_cache_lock = threading.Lock()
_url_cache: Dict[str, object] = {"urls": None, "fetched_at": 0.0}


def _slug_of(url: str) -> str:
    m = re.search(r"/en-CA/p-([a-z0-9-]+)/\d+", url)
    return m.group(1) if m else ""


def slug_matches(slug: str, model: str) -> bool:
    """Heuristic: does this PDP slug look like a shoe of the watched model?

    The model's tokens must be a CONTIGUOUS run in the slug tokens (so
    'pegasus-plus-2' is not 'Pegasus 2' and 'ghost-max-4' is not 'Ghost 4').
    Footwear only; women's excluded unless the model says women; kids excluded.
    """
    slug_tokens = slug.lower().split("-")
    model_tokens = _tokens(model)
    # Gender words only drive the women's rule below; the slug may place them
    # anywhere ("ghost-18-womens-running-shoes"), so they're not matched.
    wanted = [t for t in model_tokens if t not in _GENDER_TOKENS]
    if not wanted or not ({"shoes", "footwear"} & set(slug_tokens)):
        return False
    if _EXCLUDED_TOKENS & set(slug_tokens):
        return False
    if "womens" in slug_tokens and not ({"women", "womens"} & set(model_tokens)):
        return False
    n = len(wanted)
    return any(slug_tokens[i:i + n] == wanted for i in range(len(slug_tokens) - n + 1))


def brand_matches(page_brand: str, watched_brand: str) -> bool:
    """Token-wise brand match: one normalized token list is a prefix of the other.

    'On' matches 'ON RUNNING', 'Nike' matches 'NIKE SB' (same family), but
    'On' does not match 'ONITSUKA TIGER' (whole tokens only).
    """
    a, b = _tokens(page_brand or ""), _tokens(watched_brand or "")
    if not a or not b:
        return False
    n = min(len(a), len(b))
    return a[:n] == b[:n]


class SportExpertsScraper(BaseScraper):
    """Scraper for Sport Experts (sportsexperts.ca) — sitemap + JSON-LD PDPs."""

    def __init__(self):
        super().__init__(
            retailer_name="Sport Experts",
            base_url="https://www.sportsexperts.ca",
            config={"use_browser": False, "fetch_backend": "impersonate"},
        )
        self._details_cache: Dict[str, Optional[Dict]] = {}

    # ----- discovery -----------------------------------------------------------

    def _product_urls(self) -> List[str]:
        """All PDP URLs from the product sitemaps (class-level cache, 12 h TTL).

        Raises:
            ValueError: the index or every product sitemap failed, or no PDP
                URL resulted (loud run error rather than a silent zero).
        """
        with _cache_lock:
            cached = _url_cache["urls"]
            if cached and time.time() - _url_cache["fetched_at"] < SITEMAP_TTL_S:
                return cached  # type: ignore[return-value]

            index = self.fetch_page(f"{self.base_url}/sitemap.xml")
            if not index:
                raise ValueError("Sport Experts: could not fetch sitemap index")
            sitemaps = [unescape(u) for u in _LOC_RE.findall(index)
                        if "sitemap-en-CA-products-" in u]
            if not sitemaps:
                raise ValueError("Sport Experts: no product sitemaps in index")

            urls: List[str] = []
            seen = set()
            ok = 0
            for sm in sitemaps:
                xml = self.fetch_page(sm)
                if not xml:
                    logger.warning(f"[{self.retailer_name}] product sitemap failed: {sm}")
                    continue
                ok += 1
                for u in _LOC_RE.findall(xml):
                    u = unescape(u)
                    if _PDP_RE.search(u) and u not in seen:
                        seen.add(u)
                        urls.append(u)
            if not ok:
                raise ValueError("Sport Experts: every product sitemap failed")
            if not urls:
                raise ValueError("Sport Experts: product sitemaps contained no PDP URLs")

            _url_cache["urls"] = urls
            _url_cache["fetched_at"] = time.time()
            logger.info(f"[{self.retailer_name}] sitemap cache: {len(urls)} PDPs from {ok}/{len(sitemaps)} sitemaps")
            return urls

    def search_products(self, brand: str, model: str) -> List[Dict]:
        candidates = [u for u in self._product_urls() if slug_matches(_slug_of(u), model)]
        if len(candidates) > MAX_PDPS_PER_SEARCH:
            logger.info(
                f"[{self.retailer_name}] {len(candidates)} candidate PDPs for "
                f"{brand} {model}; truncating to {MAX_PDPS_PER_SEARCH}"
            )
            candidates = candidates[:MAX_PDPS_PER_SEARCH]

        results: List[Dict] = []
        for url in candidates:
            details = self.get_product_details(url)
            if details and brand_matches(details["brand"], brand):
                results.append(details)
        self.log_scrape_attempt(brand, model, len(results))
        return results

    # ----- product page --------------------------------------------------------

    @staticmethod
    def _json_ld_product(soup: BeautifulSoup) -> Optional[Dict]:
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or "")
            except (TypeError, json.JSONDecodeError):
                continue
            nodes = data.get("@graph", [data]) if isinstance(data, dict) else data
            for node in nodes or []:
                if isinstance(node, dict) and node.get("@type") in ("ProductGroup", "Product"):
                    return node
        return None

    def get_product_details(self, product_url: str) -> Optional[Dict]:
        if product_url in self._details_cache:
            return self._details_cache[product_url]
        details = self._parse_pdp(product_url)
        if details is not None:
            self._details_cache[product_url] = details
        return details

    def _parse_pdp(self, product_url: str) -> Optional[Dict]:
        html_text = self.fetch_page(product_url)
        if not html_text:
            return None
        node = self._json_ld_product(BeautifulSoup(html_text, "html.parser"))
        if node is None:
            logger.warning(f"[{self.retailer_name}] No Product JSON-LD on {product_url}")
            return None

        variants = node.get("hasVariant") or ([node] if node.get("offers") else [])
        priced = []  # (price, in_stock, size, image)
        for v in variants:
            offers = v.get("offers") or []
            offer = offers[0] if isinstance(offers, list) and offers else (offers if isinstance(offers, dict) else {})
            try:
                price = float(offer.get("price"))
            except (TypeError, ValueError):
                continue
            in_stock = str(offer.get("availability", "")).rsplit("/", 1)[-1] == "InStock"
            raw_size = str(v.get("size") or "").replace("_Half", ".5")
            image = v.get("image")
            if isinstance(image, list):
                image = image[0] if image else None
            priced.append((price, in_stock, self.extract_numeric_size(raw_size), image))

        in_stock_rows = [p for p in priced if p[1]]
        pool = in_stock_rows or priced
        price = min((p[0] for p in pool), default=None)
        sizes = sorted({p[2] for p in in_stock_rows if p[2]}, key=float)

        list_prices = []
        for m in _LIST_PRICE_RE.findall(html_text):
            try:
                list_prices.append(float(m.replace(",", "")))
            except ValueError:
                pass
        original = max(list_prices, default=None)
        original_price = original if original and price and original > price else None

        brand = node.get("brand")
        brand_name = brand.get("name") if isinstance(brand, dict) else brand
        image_url = next((p[3] for p in priced if p[3]), None)
        if not image_url:
            img = node.get("image")
            image_url = img[0] if isinstance(img, list) and img else (img if isinstance(img, str) else None)

        return {
            "product_url": product_url,
            "name": node.get("name") or "",
            "brand": brand_name or "",
            "price": price,
            "original_price": original_price,
            "in_stock": bool(in_stock_rows),
            "sizes_available": sizes,
            "image_url": image_url,
            "colorway": None,
        }
