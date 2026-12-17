"""
Sport Experts scraper rules: slug heuristic, sitemap discovery + class-level
cache, PDP parsing, brand verification. Synthetic XML/HTML only; fetch_page is
mocked (no network). The real DOM is verified live (AGENTS §10).
"""
import json
from unittest.mock import patch

import pytest

from app.scrapers import sport_experts as se
from app.scrapers.sport_experts import MAX_PDPS_PER_SEARCH, SportExpertsScraper, brand_matches, slug_matches

BASE = "https://www.sportsexperts.ca"


@pytest.fixture(autouse=True)
def _reset_cache():
    se._url_cache.update({"urls": None, "fetched_at": 0.0})
    yield
    se._url_cache.update({"urls": None, "fetched_at": 0.0})


def pdp_url(slug, n=1):
    return f"{BASE}/en-CA/p-{slug}/{n}"


def urlset(urls):
    return "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"


def index(*sitemaps):
    return "<sitemapindex>" + "".join(f"<sitemap><loc>{s}</loc></sitemap>" for s in sitemaps) + "</sitemapindex>"


def pdp_html(brand="BROOKS", variants=(("7_Half", 179.99, True),), list_price=None, name="Ghost 18 - Men's Running Shoes"):
    ld = {
        "@type": "ProductGroup", "name": name, "brand": {"@type": "Brand", "name": brand},
        "hasVariant": [
            {"@type": "Product", "size": s, "image": f"https://img/{i}.jpg",
             "offers": [{"price": p, "availability": "https://schema.org/" + ("InStock" if ok else "OutOfStock")}]}
            for i, (s, p, ok) in enumerate(variants)
        ],
    }
    blob = f'{{\\"DefaultListPrice\\":\\"${list_price}\\"}}' if list_price else ""
    return f'<html><script type="application/ld+json">{json.dumps(ld)}</script><script>{blob}</script></html>'


class FakeSite:
    """Routes fetch_page by URL and records requests."""
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def __call__(self, url, use_browser=False):
        self.calls.append(url)
        return self.pages.get(url)


def make(pages):
    s = SportExpertsScraper()
    site = FakeSite(pages)
    s.fetch_page = site
    return s, site


SM1 = f"{BASE}/sitemap-en-CA-products-1.xml"
SM2 = f"{BASE}/sitemap-en-CA-products-2.xml"
IDX = index(SM1, SM2, f"{BASE}/sitemap-en-CA-categories-1.xml")


def test_config_uses_impersonate_backend():
    s = SportExpertsScraper()
    assert s.config["fetch_backend"] == "impersonate"
    assert s.fetch_backend == "impersonate"


@pytest.mark.parametrize("slug,model,ok", [
    ("ghost-18-mens-running-shoes", "Ghost 18", True),
    ("ghost-18-wide-mens-running-shoes", "Ghost 18", True),
    ("pegasus-plus-2-mens-running-shoes", "Pegasus 2", False),   # contiguous run
    ("ghost-max-4-mens-running-shoes", "Ghost 4", False),
    ("ghost-18-womens-running-shoes", "Ghost 18", False),
    ("ghost-18-womens-running-shoes", "Ghost 18 Womens", True),
    ("ghost-18-womens-running-shoes", "Ghost 18 Women", True),
    ("ghost-18-kids-running-shoes", "Ghost 18", False),
    ("ghost-18-juniors-running-shoes", "Ghost 18", False),
    ("ghost-18-boys-running-shoes", "Ghost 18", False),
    ("ghost-18-girls-running-shoes", "Ghost 18", False),
    ("ghost-18-running-socks", "Ghost 18", False),                # not footwear
    ("ghost-18-mens-footwear", "Ghost 18", True),
    ("ghost-18-mens-running-shoes", "", False),
])
def test_slug_matches(slug, model, ok):
    assert slug_matches(slug, model) is ok


def test_sitemap_discovery_and_failed_sitemap_tolerated():
    a, b = pdp_url("ghost-18-mens-running-shoes", 1), pdp_url("ghost-17-mens-running-shoes", 2)
    s, site = make({f"{BASE}/sitemap.xml": IDX, SM1: urlset([a, f"{BASE}/en-CA/men/shoes"]), SM2: None})
    assert s._product_urls() == [a]  # SM2 failed -> tolerated; non-PDP dropped
    assert not any("categories" in c for c in site.calls)
    assert b not in s._product_urls()


def test_all_sitemaps_failing_raises_and_is_not_cached():
    s, _ = make({f"{BASE}/sitemap.xml": IDX})
    with pytest.raises(ValueError):
        s._product_urls()
    assert se._url_cache["urls"] is None
    u = pdp_url("ghost-18-mens-running-shoes")
    s2, _ = make({f"{BASE}/sitemap.xml": IDX, SM1: urlset([u])})
    assert s2._product_urls() == [u]  # the failure did not stick


def test_index_failure_and_empty_urls_raise():
    s, _ = make({})
    with pytest.raises(ValueError):
        s._product_urls()
    s, _ = make({f"{BASE}/sitemap.xml": IDX, SM1: urlset([f"{BASE}/en-CA/x"]), SM2: urlset([])})
    with pytest.raises(ValueError):
        s._product_urls()


def test_cache_reused_within_ttl_and_refetched_after():
    u = pdp_url("ghost-18-mens-running-shoes")
    pages = {f"{BASE}/sitemap.xml": IDX, SM1: urlset([u]), SM2: urlset([])}
    s, site = make(pages)
    with patch.object(se.time, "time", return_value=1000.0):
        s._product_urls()
    n = len(site.calls)
    s2, site2 = make(pages)  # new instance, shared class-level cache
    with patch.object(se.time, "time", return_value=1000.0 + se.SITEMAP_TTL_S - 1):
        s2._product_urls()
    assert site2.calls == []
    with patch.object(se.time, "time", return_value=1000.0 + se.SITEMAP_TTL_S + 1):
        s2._product_urls()
    assert len(site2.calls) == n


def test_search_filters_brand_and_excludes_women_kids_socks():
    good = pdp_url("ghost-18-mens-running-shoes", 1)
    other_brand = pdp_url("ghost-18-wide-mens-running-shoes", 2)
    pages = {
        f"{BASE}/sitemap.xml": index(SM1),
        SM1: urlset([good, other_brand,
                     pdp_url("ghost-18-womens-running-shoes", 3),
                     pdp_url("ghost-18-kids-running-shoes", 4),
                     pdp_url("ghost-18-running-socks", 5)]),
        good: pdp_html(brand="BROOKS"),
        other_brand: pdp_html(brand="Saucony"),
    }
    s, site = make(pages)
    res = s.search_products("Brooks", "Ghost 18")
    assert [r["product_url"] for r in res] == [good]
    assert set(site.calls) - {f"{BASE}/sitemap.xml", SM1} == {good, other_brand}
    assert not any("/Search" in c for c in site.calls)


def test_search_caps_pdp_fetches():
    urls = [pdp_url(f"ghost-18-v{i}-mens-running-shoes", i) for i in range(MAX_PDPS_PER_SEARCH + 4)]
    pages = {f"{BASE}/sitemap.xml": index(SM1), SM1: urlset(urls), **{u: pdp_html() for u in urls}}
    s, site = make(pages)
    res = s.search_products("brooks", "Ghost 18")
    assert len(res) == MAX_PDPS_PER_SEARCH
    assert len([c for c in site.calls if c in urls]) == MAX_PDPS_PER_SEARCH


def test_get_product_details_uses_search_cache():
    u = pdp_url("ghost-18-mens-running-shoes")
    s, site = make({f"{BASE}/sitemap.xml": index(SM1), SM1: urlset([u]), u: pdp_html()})
    res = s.search_products("Brooks", "Ghost 18")
    before = len(site.calls)
    assert s.get_product_details(u) == res[0]
    assert len(site.calls) == before


def test_pdp_parse_sizes_price_and_original():
    u = pdp_url("ghost-18-mens-running-shoes")
    html = pdp_html(variants=[("7_Half", 150.0, True), ("10", 140.0, True), ("8", 120.0, False), ("7_Half", 150.0, True)],
                    list_price="179.99")
    s, _ = make({u: html})
    d = s.get_product_details(u)
    assert d["sizes_available"] == ["7.5", "10"]
    assert d["price"] == 140.0           # min over in-stock only
    assert d["original_price"] == 179.99
    assert d["in_stock"] is True
    assert d["product_url"] == u
    assert d["brand"] == "BROOKS" and d["colorway"] is None
    assert d["image_url"].startswith("https://img/")


def test_original_price_only_when_higher():
    u = pdp_url("ghost-18-mens-running-shoes")
    s, _ = make({u: pdp_html(variants=[("8", 179.99, True)], list_price="179.99")})
    assert s.get_product_details(u)["original_price"] is None


def test_all_out_of_stock():
    u = pdp_url("ghost-18-mens-running-shoes")
    s, _ = make({u: pdp_html(variants=[("8", 160.0, False), ("9", 150.0, False)])})
    d = s.get_product_details(u)
    assert d["in_stock"] is False and d["sizes_available"] == [] and d["price"] == 150.0


def test_missing_json_ld_returns_none():
    u = pdp_url("ghost-18-mens-running-shoes")
    s, _ = make({u: "<html><body>nothing</body></html>"})
    assert s.get_product_details(u) is None


@pytest.mark.parametrize("page,watched,ok", [
    ("ON RUNNING", "On", True),
    ("ONITSUKA TIGER", "On", False),
    ("BROOKS", "Brooks", True),
    ("HOKA", "Asics", False),
    ("NEW BALANCE", "New Balance", True),
    ("NIKE SB", "Nike", True),
    ("", "Nike", False),
])
def test_brand_matches(page, watched, ok):
    assert brand_matches(page, watched) is ok
