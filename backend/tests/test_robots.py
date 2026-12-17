"""Rules of app.scrapers.robots.robots_allows (RFC 9309, '*' agent only)."""
from app.scrapers.robots import robots_allows

SSENSE = """\
User-agent: GPTBot
User-agent: ClaudeBot
Disallow: /

User-agent: *
Disallow: /*?q=*
Disallow: /account
"""

SPORTS_EXPERTS = """\
User-agent: *
Allow: /

User-agent: *
Disallow: /en-CA/Search*
Disallow: /fr-CA/Recherche*
"""


def test_wildcard_query_disallowed_stdlib_would_allow():
    assert not robots_allows(SSENSE, "https://www.ssense.com/en-ca/men?q=pegasus")


def test_ssense_normal_paths_allowed():
    assert robots_allows(SSENSE, "https://www.ssense.com/en-ca/men/designers/nike/shoes")
    assert robots_allows(SSENSE, "https://www.ssense.com/en-ca/men/product/nike/x/123")


def test_two_star_groups_are_merged():
    assert not robots_allows(SPORTS_EXPERTS, "https://x.ca/en-CA/Search?keywords=ghost")
    assert robots_allows(
        SPORTS_EXPERTS, "https://x.ca/en-CA/p-ghost-18-mens-running-shoes/722591"
    )


def test_named_bot_group_does_not_affect_star():
    txt = "User-agent: ClaudeBot\nDisallow: /\n"
    assert robots_allows(txt, "https://x.ca/anything")


def test_dollar_anchor():
    txt = "User-agent: *\nDisallow: /*.pdf$\n"
    assert not robots_allows(txt, "https://x.ca/a/b.pdf")
    assert robots_allows(txt, "https://x.ca/a/b.pdf?x=1")
    assert robots_allows(txt, "https://x.ca/a/b.pdfx")


def test_prefix_match_without_anchor():
    txt = "User-agent: *\nDisallow: /cart\n"
    assert not robots_allows(txt, "https://x.ca/cart/items")
    assert robots_allows(txt, "https://x.ca/shop")


def test_longest_match_wins():
    txt = "User-agent: *\nDisallow: /shoes\nAllow: /shoes/sale\n"
    assert robots_allows(txt, "https://x.ca/shoes/sale/1")
    assert not robots_allows(txt, "https://x.ca/shoes/new")


def test_allow_wins_tie():
    txt = "User-agent: *\nDisallow: /a\nAllow: /a\n"
    assert robots_allows(txt, "https://x.ca/a")


def test_leading_star_pattern():
    txt = "User-agent: *\nDisallow: */popup\nDisallow: *&p=1*\n"
    assert not robots_allows(txt, "https://x.ca/shoes/popup")
    assert not robots_allows(txt, "https://x.ca/shoes?a=2&p=1")
    assert robots_allows(txt, "https://x.ca/shoes?a=2&p=2")


def test_bom_before_user_agent_mid_file():
    txt = "Sitemap: https://x.ca/s.xml\n﻿User-agent: *\nDisallow: /private\n"
    assert not robots_allows(txt, "https://x.ca/private/a")


def test_leading_bom():
    assert not robots_allows("﻿User-agent: *\nDisallow: /p\n", "https://x.ca/p")


def test_empty_and_blank_file_allow():
    assert robots_allows("", "https://x.ca/a")
    assert robots_allows("  \n\n", "https://x.ca/a")


def test_empty_disallow_ignored():
    assert robots_allows("User-agent: *\nDisallow:\n", "https://x.ca/a")


def test_comments_and_unknown_fields_ignored():
    txt = (
        "# header\nUser-agent: * # everyone\nCrawl-delay: 5\n"
        "Content-Signal: search=yes\nDisallow: /x # nope\nSitemap: https://x.ca/s\n"
    )
    assert not robots_allows(txt, "https://x.ca/x/1")
    assert robots_allows(txt, "https://x.ca/y")


def test_field_names_case_insensitive():
    assert not robots_allows("USER-AGENT: *\nDISALLOW: /z\n", "https://x.ca/z")


def test_empty_path_defaults_to_root():
    assert not robots_allows("User-agent: *\nDisallow: /\n", "https://x.ca")
