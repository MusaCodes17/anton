"""
SSENSE scraper (ssense.com, Canadian store) — roadmap R15.1.

Bespoke HTML scraper for a Cloudflare-protected Next.js storefront. Probed
2026-12-07 (R15 spike):

- Cloudflare blocks plain `requests`; curl_cffi with a Chrome fingerprint (the
  "impersonate" fetch backend) passes from the Hetzner host (R15, 2026-12-07).
  Everything goes through `self.fetch_page`, which is where the politeness
  sleep and the robots.txt check live.
- robots.txt disallows `/*?q=*` and `/*?page=*`, so the search URL and
  pagination are never used. Discovery is the brand's men's shoe listing,
  `/en-ca/men/designers/<slug>/shoes`, FIRST PAGE ONLY: a very large brand
  may be truncated (paging is robots-disallowed; accepted compromise).
- The brand slug is validated against the men's designers index
  (`/en-ca/men/designers`, fetched once per instance). A brand SSENSE doesn't
  carry (Hoka, Brooks...) returns [] — absence is not an error. A designers
  or listing page that can't be fetched raises ValueError (Champs precedent).
- Each listing tile is an `<a href="/en-ca/men/product/...">` holding a
  schema.org Product JSON-LD (name, brand, price, availability, image).
  Prices in the tile markup have INVERTED naming: `regularPriceText` holds
  the CURRENT price; `salePriceText` (only when on sale) holds the struck-
  through ORIGINAL price.
- Names carry a colour prefix ("Black Pegasus Premium Sneakers"), so model
  matching is whole-word token matching (boutique_courir.title_matches).
- PDP: JSON-LD gives name/price/availability/image; the original price and
  the per-size stock live in the Next.js RSC payload (escaped JSON in a
  script): `regularPrice.full_price.amount` and the `variants` list.
"""
import json
import logging
import re
from typing import Dict, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.scrapers.base_scraper import BaseScraper
from app.scrapers.boutique_courir import title_matches

logger = logging.getLogger(__name__)

_IN_STOCK = ("InStock", "LimitedAvailability")

# Watched brand name -> SSENSE designer slug where plain slugification differs.
_SLUG_ALIASES = {"on": "on-running", "on running": "on-running"}

_REGULAR_PRICE_RE = re.compile(r'"regularPrice":\{"full_price":\{"amount":([0-9.]+)')
_VARIANT_RE = re.compile(
    r'"stock":(\d+),"sku":"[^"]*"[^{}]*?"size":\{"id":\d+,"name":"([^"]+)"'
)
_DESIGNER_HREF_RE = re.compile(r'/en-ca/(?:men|women)/designers/([^/"?#\s]+)')


def _brand_slug(brand: str) -> str:
    """'New Balance' -> 'new-balance'; applies the alias map first."""
    key = re.sub(r"\s+", " ", brand.strip().lower())
    if key in _SLUG_ALIASES:
        return _SLUG_ALIASES[key]
    return re.sub(r"[^a-z0-9]+", "-", key).strip("-")


def _gender_path(model: str) -> str:
    """'women' if the watched model says so, else 'men' (men's-only by default)."""
    return "women" if re.search(r"\bwomen'?s?\b", model.lower()) else "men"


def _to_float(value) -> Optional[float]:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class SsenseScraper(BaseScraper):
    """Scraper for SSENSE (ssense.com) — listing tiles + PDP JSON-LD/RSC."""

    def __init__(self):
        super().__init__(
            retailer_name="SSENSE",
            base_url="https://www.ssense.com",
            config={"use_browser": False, "fetch_backend": "impersonate"},
        )
        self._designers: Dict[str, set] = {}  # gender path -> slugs, fetched once

    # ----- brand discovery -----------------------------------------------------

    def _designer_slugs(self, gender: str) -> set:
        """Designer slugs SSENSE carries. Raises ValueError if the index is unreachable."""
        if gender not in self._designers:
            url = f"{self.base_url}/en-ca/{gender}/designers"
            logger.info(f"[{self.retailer_name}] Fetching designers index: {url}")
            html_text = self.fetch_page(url, use_browser=False)
            if not html_text:
                raise ValueError(f"No page returned for {url}")
            self._designers[gender] = {
                s for s in _DESIGNER_HREF_RE.findall(html_text) if s != "shoes"
            }
        return self._designers[gender]

    # ----- listing -------------------------------------------------------------

    @staticmethod
    def _ld_product(node) -> Optional[Dict]:
        """First schema.org Product JSON-LD inside `node` (a soup or a tile)."""
        for script in node.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.string or "")
            except (TypeError, json.JSONDecodeError):
                continue
            items = data.get("@graph", [data]) if isinstance(data, dict) else data
            for item in items or []:
                if isinstance(item, dict) and item.get("@type") == "Product":
                    return item
        return None

    @staticmethod
    def _offer(product: Dict) -> Dict:
        offers = product.get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}
        return offers if isinstance(offers, dict) else {}

    @staticmethod
    def _image(product: Dict) -> Optional[str]:
        image = product.get("image")
        if isinstance(image, list):
            image = image[0] if image else None
        if isinstance(image, dict):
            image = image.get("url")
        return image

    def _parse_tiles(self, html_text: str, brand: str, model: str) -> List[Dict]:
        soup = BeautifulSoup(html_text, "html.parser")
        wanted = {brand.strip().lower(), _brand_slug(brand).replace("-", " ")}
        results: List[Dict] = []
        seen = set()
        for link in soup.select('a[href*="/product/"]'):
            product = self._ld_product(link)
            if not product:
                continue
            name = product.get("name") or ""
            brand_node = product.get("brand")
            tile_brand = (brand_node.get("name") if isinstance(brand_node, dict) else brand_node) or ""
            if tile_brand.strip().lower() not in wanted or not title_matches(name, model):
                continue
            url = urljoin(self.base_url, link["href"])
            if url in seen:
                continue
            seen.add(url)

            offer = self._offer(product)
            price = _to_float(offer.get("price"))
            # Inverted naming: salePriceText is the struck-through original.
            sale_el = link.select_one('[data-test="salePriceText"]')
            original = self.parse_price(sale_el.get_text()) if sale_el else None
            results.append({
                "product_url": url,
                "name": name,
                "price": price,
                "original_price": original if original and price and original > price else None,
                "in_stock": str(offer.get("availability", "")).rsplit("/", 1)[-1] in _IN_STOCK,
                "sizes_available": [],  # filled in by get_product_details
                "image_url": self._image(product),
                "colorway": None,
            })
        return results

    def search_products(self, brand: str, model: str) -> List[Dict]:
        gender = _gender_path(model)
        slug = _brand_slug(brand)
        if slug not in self._designer_slugs(gender):
            logger.info(f"[{self.retailer_name}] Brand '{brand}' (slug '{slug}') not carried; skipping")
            self.log_scrape_attempt(brand, model, 0)
            return []
        # First page only: `?page=` is robots-disallowed, so big brands may truncate.
        url = f"{self.base_url}/en-ca/{gender}/designers/{slug}/shoes"
        logger.info(f"[{self.retailer_name}] Listing: {url}")
        html_text = self.fetch_page(url, use_browser=False)
        if not html_text:
            raise ValueError(f"No page returned for {url}")
        results = self._parse_tiles(html_text, brand, model)
        self.log_scrape_attempt(brand, model, len(results))
        return results

    # ----- product page --------------------------------------------------------

    def get_product_details(self, product_url: str) -> Optional[Dict]:
        html_text = self.fetch_page(product_url, use_browser=False)
        if not html_text:
            return None
        soup = BeautifulSoup(html_text, "html.parser")
        product = self._ld_product(soup)
        if product is None:
            logger.warning(f"[{self.retailer_name}] No Product JSON-LD on {product_url}")
            return None

        offer = self._offer(product)
        price = _to_float(offer.get("price"))
        in_stock = str(offer.get("availability", "")).rsplit("/", 1)[-1] in _IN_STOCK

        payload = html_text.replace('\\"', '"')  # RSC payload is escaped JSON in a script
        m = _REGULAR_PRICE_RE.search(payload)
        regular = float(m.group(1)) if m else None
        original_price = regular if regular and price and regular > price else None

        sizes: List[str] = []
        for stock, name in _VARIANT_RE.findall(payload):
            if int(stock) <= 0:
                continue
            size = self.extract_numeric_size(name)
            if size and size not in sizes:
                sizes.append(size)

        brand_node = product.get("brand")
        brand = brand_node.get("name") if isinstance(brand_node, dict) else (brand_node or "")
        image = self._image(product)
        return {
            "product_url": product_url,
            "name": product.get("name") or "",
            "brand": brand or "",
            "price": price,
            "original_price": original_price,
            "in_stock": in_stock,
            "sizes_available": sorted(sizes, key=float),
            "image_url": urljoin(self.base_url, image) if image else None,
            "colorway": None,
        }
