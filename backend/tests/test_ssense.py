"""
SSENSE scraper rules: brand slug validation against the designers index,
first-page-only discovery (robots disallows ?q= and ?page=), inverted tile
price naming, and PDP JSON-LD + RSC-payload parsing. Synthetic HTML modelled
on the live 2026-12-07 samples; fetch_page is mocked (no network).
"""
import json
from unittest.mock import patch

import pytest

from app.scrapers.ssense import SsenseScraper, _brand_slug, _gender_path

DESIGNERS = (
    '<a href="/en-ca/men/designers/nike">Nike</a>'
    '<a href="/en-ca/men/designers/on-running">On</a>'
    '<a href="/en-ca/men/designers/new-balance">NB</a>'
)


def _tile(slug, name, brand, price, original=None, avail="InStock", pid="1"):
    href = f"/en-ca/men/product/{slug}/{pid}"
    ld = json.dumps({
        "@type": "Product", "name": name, "brand": {"@type": "Brand", "name": brand},
        "offers": {"@type": "Offer", "price": price, "availability": f"https://schema.org/{avail}"},
        "image": f"https://img.ssensemedia.com/{pid}.jpg",
    })
    sale = (f'<div data-test="salePriceText"><span class="line-through">${original}</span></div>'
            if original else "")
    return (f'<div><a href="{href}"><script type="application/ld+json">{ld}</script>'
            f'<h3><span>{brand}</span><span>{name}</span></h3>'
            f'<div><span data-test="regularPriceText">${price}</span>{sale}</div></a></div>')


LISTING = "<html><body>" + "".join([
    _tile("nike/black-pegasus-premium-sneakers", "Black Pegasus Premium Sneakers", "Nike", 142, 180, pid="1"),
    _tile("nike/white-pegasus-premium-sneakers", "White Pegasus Premium Sneakers", "Nike", 200, pid="2", avail="OutOfStock"),
    _tile("nike/pegasus-41-sneakers", "Black Pegasus 41 Sneakers", "Nike", 150, pid="3"),
    _tile("other/pegasus-premium", "Black Pegasus Premium Sneakers", "Other", 99, pid="4"),
    _tile("nike/black-pegasus-premium-sneakers", "Black Pegasus Premium Sneakers", "Nike", 142, 180, pid="1"),
]) + "</body></html>"


def _fetcher(pages):
    calls = []

    def fake(url, use_browser=False):
        calls.append(url)
        return pages.get(url)
    return fake, calls


def _scraper(pages):
    s = SsenseScraper()
    fake, calls = _fetcher(pages)
    s.fetch_page = fake
    return s, calls


D_URL = "https://www.ssense.com/en-ca/men/designers"
NIKE_URL = D_URL + "/nike/shoes"


def test_config_uses_impersonate_backend():
    s = SsenseScraper()
    assert s.config["fetch_backend"] == "impersonate"
    assert s.config["use_browser"] is False
    assert s.retailer_name == "SSENSE"


def test_slug_alias_and_gender():
    assert _brand_slug("On") == "on-running"
    assert _brand_slug("On Running") == "on-running"
    assert _brand_slug("New Balance") == "new-balance"
    assert _gender_path("Pegasus 41") == "men"
    assert _gender_path("Pegasus Womens") == "women"


def test_listing_parse_sale_and_brand_model_filters():
    s, calls = _scraper({D_URL: DESIGNERS, NIKE_URL: LISTING})
    res = s.search_products("Nike", "Pegasus Premium")
    assert [r["product_url"] for r in res] == [
        "https://www.ssense.com/en-ca/men/product/nike/black-pegasus-premium-sneakers/1",
        "https://www.ssense.com/en-ca/men/product/nike/white-pegasus-premium-sneakers/2",
    ]  # Pegasus 41 and the other brand are excluded; duplicate tile deduped
    sale, plain = res
    assert (sale["price"], sale["original_price"], sale["in_stock"]) == (142.0, 180.0, True)
    assert (plain["price"], plain["original_price"], plain["in_stock"]) == (200.0, None, False)
    assert sale["image_url"].endswith("/1.jpg")
    assert calls == [D_URL, NIKE_URL]


def test_listing_original_ignored_when_not_higher():
    html = "<body>" + _tile("nike/x-pegasus", "Black Pegasus Sneakers", "Nike", 150, 150) + "</body>"
    s, _ = _scraper({D_URL: DESIGNERS, NIKE_URL: html})
    assert s.search_products("Nike", "Pegasus")[0]["original_price"] is None


def test_unknown_brand_returns_empty_without_listing_fetch():
    s, calls = _scraper({D_URL: DESIGNERS})
    assert s.search_products("Hoka", "Clifton 10") == []
    assert calls == [D_URL]


def test_designers_fetch_failure_raises():
    s, _ = _scraper({})
    with pytest.raises(ValueError, match="designers"):
        s.search_products("Nike", "Pegasus")


def test_listing_fetch_failure_raises():
    s, _ = _scraper({D_URL: DESIGNERS})
    with pytest.raises(ValueError, match="nike/shoes"):
        s.search_products("Nike", "Pegasus")


def test_alias_on_maps_to_on_running_and_designers_cached():
    url = D_URL + "/on-running/shoes"
    html = "<body>" + _tile("on-running/cloudmonster", "Black Cloudmonster 2 Sneakers", "On", 190) + "</body>"
    s, calls = _scraper({D_URL: DESIGNERS, url: html})
    assert len(s.search_products("On", "Cloudmonster 2")) == 1
    s.search_products("On", "Cloudmonster 2")
    assert calls.count(D_URL) == 1
    assert url in calls


def test_never_requests_search_or_pagination_urls():
    s, calls = _scraper({D_URL: DESIGNERS, NIKE_URL: LISTING})
    s.search_products("Nike", "Pegasus Premium")
    assert not any("?q=" in c or "?page=" in c for c in calls)


# ----- PDP -------------------------------------------------------------------

def _pdp(price=142, regular=180, ld=True):
    product = json.dumps({
        "@type": "Product", "name": "Black Pegasus Premium Sneakers",
        "brand": {"name": "Nike"},
        "offers": {"price": price, "availability": "https://schema.org/InStock"},
        "image": "https://img.ssensemedia.com/1.jpg",
    })
    rsc = (
        '"regularPrice":{"full_price":{"amount":%s,"is_final_sale":false}},'
        '"variants":['
        '{"stock":2,"sku":"A00","gtin":"1","size":{"id":301,"name":"US 8"},"measurements":null},'
        '{"stock":0,"sku":"A01","gtin":"2","size":{"id":302,"name":"US 8.5"},"measurements":null},'
        '{"stock":4,"sku":"A02","gtin":"3","size":{"id":303,"name":"US 10"},"measurements":null},'
        '{"stock":1,"sku":"A03","gtin":"4","size":{"id":304,"name":"US 9.5"},"measurements":null},'
        '{"stock":3,"sku":"A04","gtin":"5","size":{"id":305,"name":"US 10"},"measurements":null}]'
    ) % regular
    escaped = rsc.replace('"', '\\"')
    ld_tag = f'<script type="application/ld+json">{product}</script>' if ld else ""
    return f'<html>{ld_tag}<script>self.__next_f.push([1,"{escaped}"])</script></html>'


def test_pdp_parse_price_original_and_in_stock_sizes():
    s, _ = _scraper({"u": _pdp()})
    d = s.get_product_details("u")
    assert d["price"] == 142.0 and d["original_price"] == 180.0
    assert d["in_stock"] is True and d["brand"] == "Nike"
    assert d["sizes_available"] == ["8", "9.5", "10"]  # stock 0 dropped, sorted, deduped
    assert d["image_url"] == "https://img.ssensemedia.com/1.jpg" and d["colorway"] is None


def test_pdp_original_only_when_higher():
    s, _ = _scraper({"u": _pdp(price=180, regular=180)})
    assert s.get_product_details("u")["original_price"] is None


def test_pdp_missing_json_ld_returns_none():
    s, _ = _scraper({"u": _pdp(ld=False)})
    assert s.get_product_details("u") is None


def test_pdp_fetch_failure_returns_none():
    s, _ = _scraper({})
    assert s.get_product_details("u") is None
