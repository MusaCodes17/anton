"""R15.1 / D3a: per-retailer fetch_backend ("requests" | "impersonate").
Network is always mocked."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from curl_cffi import requests as curl_requests
from pydantic import ValidationError

from app.models.models import Retailer
from app.models.schemas import ScraperConfig
from app.scrapers.base_scraper import BaseScraper
from app.scrapers.registry import build_dynamic_scraper
from app.scrapers.shopify_scraper import ShopifyScraper


class _Scraper(BaseScraper):
    def search_products(self, brand, model):  # pragma: no cover
        return []

    def get_product_details(self, url):  # pragma: no cover
        return None


def _scraper(backend=None):
    cfg = {"fetch_backend": backend} if backend else {}
    return _Scraper("Test", "https://example.com", cfg)


def _resp(status=200, text=""):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.raise_for_status = MagicMock()
    return r


@pytest.fixture(autouse=True)
def _no_sleep():
    with patch("time.sleep"):
        yield


@pytest.fixture
def fake_robots(monkeypatch):
    """Stand-in for robots.robots_allows: anything under /private is disallowed."""
    monkeypatch.setattr("app.scrapers.robots.robots_allows",
                        lambda txt, url: "/private" not in url)


# ---- ScraperConfig ----

def test_default_fetch_backend_omitted_from_stored():
    assert "fetch_backend" not in ScraperConfig().as_stored()
    assert "fetch_backend" not in ScraperConfig(fetch_backend="requests").as_stored()


def test_impersonate_stored():
    assert ScraperConfig(fetch_backend="impersonate").as_stored()["fetch_backend"] == "impersonate"


def test_invalid_fetch_backend_raises():
    with pytest.raises(ValidationError):
        ScraperConfig(fetch_backend="bogus")


# ---- session construction ----

def test_default_backend_is_requests_session_with_ua():
    s = _scraper()
    assert s.fetch_backend == "requests"
    assert isinstance(s.session, requests.Session)
    assert "Chrome/120" in s.session.headers["User-Agent"]


def test_impersonate_backend_builds_curl_session():
    with patch("app.scrapers.base_scraper.curl_requests.Session") as ctor:
        s = _scraper("impersonate")
    ctor.assert_called_once_with(impersonate="chrome")
    assert s.session is ctor.return_value


def test_impersonate_real_session_type_has_no_ua_override():
    s = _scraper("impersonate")
    assert isinstance(s.session, curl_requests.Session)
    assert s.session.headers.get("User-Agent") != _scraper().session.headers["User-Agent"]


def test_unknown_backend_raises():
    with pytest.raises(ValueError):
        _scraper("bogus")


# ---- retry loop ----

def test_retry_catches_curl_cffi_error():
    s = _scraper("impersonate")
    s.session.get = MagicMock(side_effect=[
        curl_requests.exceptions.RequestException("boom"), _resp(text="<html/>")])
    assert s._fetch_with_requests("https://example.com/p") == "<html/>"
    assert s.session.get.call_count == 2


def test_retry_gives_up_on_curl_cffi_error():
    s = _scraper("impersonate")
    s.session.get = MagicMock(side_effect=curl_requests.exceptions.RequestException("boom"))
    assert s._fetch_with_requests("https://example.com/p") is None
    assert s.session.get.call_count == s._RETRY_ATTEMPTS + 1


# ---- robots.txt ----

def _urls(s):
    return [c.args[0] for c in s.session.get.call_args_list]


def test_robots_disallowed_not_fetched(fake_robots):
    s = _scraper("impersonate")
    s.session.get = MagicMock(return_value=_resp(200, "User-agent: *\nDisallow: /private"))
    assert s.fetch_page("https://example.com/private/x") is None
    assert _urls(s) == ["https://example.com/robots.txt"]


def test_robots_allowed_fetched(fake_robots):
    s = _scraper("impersonate")
    s.session.get = MagicMock(side_effect=[_resp(200, "ok"), _resp(200, "<html>page</html>")])
    assert s.fetch_page("https://example.com/p") == "<html>page</html>"
    assert _urls(s) == ["https://example.com/robots.txt", "https://example.com/p"]


@pytest.mark.parametrize("status", [404, 410])
def test_robots_missing_allows_all(fake_robots, status):
    s = _scraper("impersonate")
    s.session.get = MagicMock(side_effect=[_resp(status), _resp(200, "<html>page</html>")])
    assert s.fetch_page("https://example.com/p") == "<html>page</html>"


def test_robots_403_disallows(fake_robots):
    s = _scraper("impersonate")
    s.session.get = MagicMock(return_value=_resp(403))
    assert s.fetch_page("https://example.com/p") is None
    assert _urls(s) == ["https://example.com/robots.txt"]


def test_robots_exception_disallows(fake_robots):
    s = _scraper("impersonate")
    s.session.get = MagicMock(side_effect=curl_requests.exceptions.RequestException("x"))
    assert s.fetch_page("https://example.com/p") is None
    assert _urls(s) == ["https://example.com/robots.txt"]


def test_robots_fetched_once_per_host(fake_robots):
    s = _scraper("impersonate")
    s.session.get = MagicMock(side_effect=[
        _resp(200, "ok"), _resp(200, "<a/>"), _resp(200, "<b/>")])
    assert s.fetch_page("https://example.com/a") == "<a/>"
    assert s.fetch_page("https://example.com/b") == "<b/>"
    assert _urls(s).count("https://example.com/robots.txt") == 1


def test_requests_backend_never_fetches_robots():
    s = _scraper()
    s.session.get = MagicMock(return_value=_resp(200, "<html/>"))
    assert s.fetch_page("https://example.com/p") == "<html/>"
    assert _urls(s) == ["https://example.com/p"]


# ---- registry ----

def _row(cfg):
    return Retailer(name="Shop X", base_url="https://shop.example", platform="shopify",
                    scraper_config=cfg)


def test_registry_shopify_impersonate():
    sc = build_dynamic_scraper(_row({"fetch_backend": "impersonate"}))
    assert isinstance(sc, ShopifyScraper)
    assert sc.fetch_backend == "impersonate"


def test_registry_shopify_default_requests():
    assert build_dynamic_scraper(_row({})).fetch_backend == "requests"
    assert build_dynamic_scraper(_row(None)).fetch_backend == "requests"
