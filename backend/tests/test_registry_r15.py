"""R15 registry wiring: SSENSE and Sport Experts scrapers are registered by
name and resolvable by host fallback; both use curl_cffi impersonation."""
from app.models.models import Retailer
from app.scrapers.registry import BESPOKE_SCRAPERS, bespoke_class_for
from app.scrapers.ssense import SsenseScraper
from app.scrapers.sport_experts import SportExpertsScraper


def test_both_keys_map_to_classes():
    assert BESPOKE_SCRAPERS['SSENSE'] is SsenseScraper
    assert BESPOKE_SCRAPERS['Sport Experts'] is SportExpertsScraper


def test_host_fallback_resolves_renamed_rows():
    ssense_row = Retailer(name="ssense", base_url="https://www.ssense.com/en-ca")
    sport_experts_row = Retailer(
        name="Sport Experts Canada", base_url="https://www.sportsexperts.ca/en-CA/"
    )
    assert bespoke_class_for(ssense_row) is SsenseScraper
    assert bespoke_class_for(sport_experts_row) is SportExpertsScraper


def test_both_scrapers_use_impersonate_backend():
    assert SsenseScraper().fetch_backend == "impersonate"
    assert SportExpertsScraper().fetch_backend == "impersonate"
