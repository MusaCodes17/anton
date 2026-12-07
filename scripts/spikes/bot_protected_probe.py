#!/usr/bin/env python3
"""THROWAWAY spike (R15) — not production code.

Probes bot-protected retailers up a fetch ladder and emits JSON:
  L0       requests + production UA (baseline)
  L1       curl_cffi impersonating chrome, then safari
  L2       external JS-challenge command (--l2-cmd), stdout = page HTML
  L3       Scrapling StealthyFetcher (real browser)
Plan and results: changelog R15 entry (2026-12-07) and roadmap §R15. Run notes: README_bot_protected_probe.md.

One pass only. Imports nothing from backend/app. Third-party packages are
imported lazily inside the rung functions, so --self-test and --dry-run run
on the stdlib alone. The human writes the verdict; verdict_hint is only a hint.
"""
import argparse
import importlib.metadata as md
import json
import os
import platform
import re
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

try:
    import resource  # Unix only; used for peak RSS in L3
except ImportError:  # pragma: no cover
    resource = None

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TARGETS = os.path.join(HERE, "bot_protected_targets.json")

SLEEP_S = 3
MAX_REQUESTS_PER_RETAILER = 12
TIMEOUT_S = 30
L2_TIMEOUT_S = 120
# L0 mirrors the session headers production sends in
# backend/app/scrapers/base_scraper.py (~line 96). Keep it identical so L0 is
# an honest baseline of what production does today.
L0_USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

BUDGET_MSG = "request budget exhausted"
ARGS = None  # set by main(); fetchers read --no-l3 and --l2-cmd from here

PRICE_RE = re.compile(r"\$\s?\d{2,4}(?:[.,]\d{2})?")
JSONLD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
CHALLENGE_MARKERS = [
    "_Incapsula_Resource",
    "Incapsula incident",
    "Just a moment...",
    "cf-chl",
    "captcha-delivery.com",
    "Access Denied",
]


@dataclass
class Attempt:
    rung: str
    status: Optional[int] = None
    bytes: int = 0
    elapsed_s: float = 0.0
    final_url: Optional[str] = None
    vendors: List[str] = field(default_factory=list)
    challenge_markers: List[str] = field(default_factory=list)
    product_jsonld_price: bool = False
    price: Optional[str] = None
    item_count: Optional[int] = None  # search URLs only; None elsewhere
    success: bool = False
    error: Optional[str] = None
    skipped: Optional[str] = None
    peak_rss_mb: Optional[float] = None  # L3 only
    html: str = field(default="", repr=False)  # kept in memory, never serialised

    def to_dict(self) -> dict:
        d = {
            "rung": self.rung,
            "status": self.status,
            "bytes": self.bytes,
            "elapsed_s": self.elapsed_s,
            "final_url": self.final_url,
            "vendors": sorted(self.vendors),
            "challenge_markers": list(self.challenge_markers),
            "product_jsonld_price": self.product_jsonld_price,
            "price": self.price,
            "item_count": self.item_count,
            "success": self.success,
            "error": self.error,
            "skipped": self.skipped,
        }
        if self.rung == "L3":
            d["peak_rss_mb"] = self.peak_rss_mb
        return d


# ---------------------------------------------------------------- detection

def _cookie_names_from_set_cookie(values) -> List[str]:
    names = []
    for v in values or []:
        first = str(v).split(";", 1)[0]
        if "=" in first:
            names.append(first.split("=", 1)[0].strip())
    return names


def detect_vendors(cookie_names, headers, html) -> List[str]:
    """Vendor fingerprint from cookie names, headers (case-insensitive) and HTML.

    The HTML checks exist for L2, which returns only a page body with no
    headers or cookies. They are the only addition beyond the cookie/header
    rules in the plan.
    """
    cookies = [str(c) for c in (cookie_names or [])]
    hdrs = {str(k).lower(): str(v).lower() for k, v in (headers or {}).items()}
    text = html or ""
    server = hdrs.get("server", "").strip()
    found = set()

    if (any(c.startswith("visid_incap") or c.startswith("incap_ses") for c in cookies)
            or "x-iinfo" in hdrs
            or "imperva" in hdrs.get("x-cdn", "") or "incapsula" in hdrs.get("x-cdn", "")
            or "_Incapsula_Resource" in text or "Incapsula incident" in text):
        found.add("Imperva")
    if ("__cf_bm" in cookies or "cf_clearance" in cookies
            or "cf-ray" in hdrs or server == "cloudflare"
            or "cf-chl" in text or "challenges.cloudflare.com" in text):
        found.add("Cloudflare")
    if ("_abck" in cookies or "bm_sz" in cookies or "akamaighost" in server):
        found.add("Akamai")
    if ("datadome" in cookies or "x-datadome" in hdrs or "captcha-delivery.com" in text):
        found.add("DataDome")
    return sorted(found)


def detect_challenge(html) -> List[str]:
    text = html or ""
    return [m for m in CHALLENGE_MARKERS if m in text]


def _jsonld_nodes(html):
    """Yield every dict node from every parseable JSON-LD block. Invalid blocks are skipped."""
    stack = []
    for raw in JSONLD_RE.findall(html or ""):
        try:
            stack.append(json.loads(raw))
        except ValueError:
            continue
    while stack:
        obj = stack.pop()
        if isinstance(obj, dict):
            yield obj
            stack.extend(v for v in obj.values() if isinstance(v, (dict, list)))
        elif isinstance(obj, list):
            stack.extend(x for x in obj if isinstance(x, (dict, list)))


def _has_type(node, name) -> bool:
    t = node.get("@type")
    return t == name or (isinstance(t, list) and name in t)


def _offer_price(offer) -> Optional[str]:
    if not isinstance(offer, dict):
        return None
    for key in ("price", "lowPrice"):
        v = offer.get(key)
        if v not in (None, ""):
            return str(v)
    # AggregateOffer may carry the real offers nested underneath it.
    nested = offer.get("offers")
    subs = nested if isinstance(nested, list) else ([nested] if nested else [])
    for sub in subs:
        p = _offer_price(sub)
        if p is not None:
            return p
    return None


def extract_product_price(html) -> Optional[str]:
    """Price from the first schema.org Product JSON-LD offer that has one, else None."""
    for node in _jsonld_nodes(html):
        if not _has_type(node, "Product"):
            continue
        offers = node.get("offers")
        for offer in (offers if isinstance(offers, list) else [offers]):
            p = _offer_price(offer)
            if p is not None:
                return p
    return None


def count_itemlist(html) -> int:
    """Items in JSON-LD ItemList nodes. Falls back to distinct Product nodes when that is 0."""
    nodes = list(_jsonld_nodes(html))
    n = 0
    for node in nodes:
        if _has_type(node, "ItemList"):
            els = node.get("itemListElement")
            if isinstance(els, list):
                n += len(els)
            elif els is not None:
                n += 1
    if n:
        return n
    seen = set()
    for node in nodes:
        if _has_type(node, "Product"):
            seen.add(node.get("@id") or node.get("url") or node.get("name")
                     or json.dumps(node, sort_keys=True, default=str))
    return len(seen)


def _robots_parser(text) -> RobotFileParser:
    rp = RobotFileParser()
    rp.parse(text.splitlines())
    return rp


def evaluate(att: Attempt, kind: str) -> bool:
    """Success per URL kind. A 200 alone is never success."""
    if kind == "search":
        att.item_count = count_itemlist(att.html or "")
    if att.status != 200 or att.challenge_markers:
        return False
    if kind == "pdp":
        return att.product_jsonld_price
    if kind == "search":
        return att.item_count > 0 or len(PRICE_RE.findall(att.html)) >= 3
    if kind == "homepage":
        return att.bytes > 20000
    return False


# ---------------------------------------------------------------- fetch helpers

def _lower(h) -> dict:
    try:
        return {str(k).lower(): str(v) for k, v in dict(h).items()}
    except Exception:
        return {}


def _set_cookie_values(hdrs) -> List[str]:
    if hdrs is None:
        return []
    for getter in ("get_list", "getlist"):  # curl_cffi / urllib3
        fn = getattr(hdrs, getter, None)
        if callable(fn):
            try:
                return list(fn("set-cookie"))
            except Exception:
                pass
    try:
        v = hdrs.get("set-cookie")
        return [v] if v else []
    except Exception:
        return []


def _jar_names(jar) -> List[str]:
    names = []
    try:
        for c in jar or []:
            if isinstance(c, str):
                names.append(c)
            elif isinstance(c, dict):
                names.append(str(c.get("name", "")))
            else:
                names.append(str(getattr(c, "name", "") or ""))
    except TypeError:
        pass
    return [n for n in names if n]


def _populate(att: Attempt, *, status, body: bytes, text: str, final_url,
              headers: dict, cookie_names: List[str], started: float) -> Attempt:
    att.status = status
    att.bytes = len(body)
    att.final_url = str(final_url) if final_url is not None else None
    att.elapsed_s = round(time.monotonic() - started, 2)
    att.html = text
    att.vendors = detect_vendors(cookie_names, headers, text)
    att.challenge_markers = detect_challenge(text)
    att.price = extract_product_price(text)
    att.product_jsonld_price = att.price is not None
    return att


def _failed(rung: str, started: float, exc: Exception) -> Attempt:
    return Attempt(rung=rung, elapsed_s=round(time.monotonic() - started, 2),
                   error=f"{type(exc).__name__}: {exc}")


def _peak_rss_mb() -> Optional[float]:
    """Self plus largest waited child (the browser), in MB.

    ru_maxrss values are process-lifetime maxima, so this is a running peak,
    not a per-fetch figure. Units: bytes on macOS, KB on Linux.
    """
    if resource is None:
        return None
    raw = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
           + resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    mb = raw / (1024 * 1024) if sys.platform == "darwin" else raw / 1024
    return round(mb, 1)


# ---------------------------------------------------------------- rungs

def fetch_L0(url: str) -> Attempt:
    """L0: plain requests with the production UA."""
    try:
        import requests
    except ImportError:
        return Attempt(rung="L0", skipped="requests not installed")
    started = time.monotonic()
    try:
        r = requests.get(url, headers={"User-Agent": L0_USER_AGENT},
                         timeout=TIMEOUT_S, allow_redirects=True)
    except Exception as e:
        return _failed("L0", started, e)
    names = _jar_names(r.cookies)
    for h in r.history:
        names += _jar_names(h.cookies)
    raw_hdrs = getattr(r.raw, "headers", None) or r.headers
    names += _cookie_names_from_set_cookie(_set_cookie_values(raw_hdrs))
    return _populate(Attempt(rung="L0"), status=r.status_code, body=r.content,
                     text=r.text, final_url=r.url, headers=_lower(r.headers),
                     cookie_names=names, started=started)


def _fetch_curl(url: str, impersonate: str, rung: str) -> Attempt:
    try:
        from curl_cffi import requests as cr
    except ImportError:
        return Attempt(rung=rung, skipped="curl_cffi not installed")
    started = time.monotonic()
    try:
        r = cr.get(url, impersonate=impersonate, timeout=TIMEOUT_S, allow_redirects=True)
    except Exception as e:
        return _failed(rung, started, e)
    names = _jar_names(r.cookies) + _cookie_names_from_set_cookie(_set_cookie_values(r.headers))
    return _populate(Attempt(rung=rung), status=r.status_code, body=r.content,
                     text=r.text, final_url=r.url, headers=_lower(r.headers),
                     cookie_names=names, started=started)


def fetch_L1_chrome(url: str) -> Attempt:
    return _fetch_curl(url, "chrome", "L1-chrome")


def fetch_L1_safari(url: str) -> Attempt:
    return _fetch_curl(url, "safari", "L1-safari")


def fetch_L2(url: str) -> Attempt:
    """L2: external command, shell-free. Its stdout is the page HTML."""
    if not ARGS.l2_cmd:
        return Attempt(rung="L2", skipped="no --l2-cmd")
    argv = [tok.replace("{url}", url) for tok in shlex.split(ARGS.l2_cmd)]
    started = time.monotonic()
    try:
        p = subprocess.run(argv, capture_output=True, timeout=L2_TIMEOUT_S)
    except Exception as e:
        return _failed("L2", started, e)
    body = p.stdout or b""
    if p.returncode == 0 and body.strip():
        return _populate(Attempt(rung="L2"), status=200, body=body,
                         text=body.decode("utf-8", "replace"), final_url=url,
                         headers={}, cookie_names=[], started=started)
    tail = (p.stderr or b"").decode("utf-8", "replace").strip()[-300:]
    msg = f"exit {p.returncode}, stdout {len(body)} bytes"
    return Attempt(rung="L2", elapsed_s=round(time.monotonic() - started, 2),
                   error=msg + (f": {tail}" if tail else ""))


def fetch_L3(url: str) -> Attempt:
    """L3: Scrapling StealthyFetcher. Imported here only, so nothing else needs it."""
    if ARGS.no_l3:
        return Attempt(rung="L3", skipped="--no-l3")
    try:
        from scrapling.fetchers import StealthyFetcher
    except ImportError:
        return Attempt(rung="L3", skipped="scrapling not installed")
    started = time.monotonic()
    try:
        page = StealthyFetcher.fetch(url, headless=True)
    except Exception as e:
        att = _failed("L3", started, e)
        att.peak_rss_mb = _peak_rss_mb()
        return att
    status = getattr(page, "status", None)
    html_val = None
    for name in ("html_content", "body"):
        v = getattr(page, name, None)
        if v is not None:
            html_val = v
            break
    if isinstance(html_val, bytes):
        body = html_val
        text = body.decode("utf-8", "replace")
    else:
        text = str(html_val or "")
        body = text.encode("utf-8")
    names = _jar_names(getattr(page, "cookies", {}) or {})
    att = _populate(Attempt(rung="L3"), status=status, body=body, text=text,
                    final_url=getattr(page, "url", None) or url,
                    headers=_lower(getattr(page, "headers", None) or {}),
                    cookie_names=names, started=started)
    att.peak_rss_mb = _peak_rss_mb()
    return att


RUNGS = [
    ("L0", fetch_L0),
    ("L1-chrome", fetch_L1_chrome),
    ("L1-safari", fetch_L1_safari),
    ("L2", fetch_L2),
    ("L3", fetch_L3),
]


# ---------------------------------------------------------------- flow

class Budget:
    def __init__(self):
        self.used = 0


def _run(name, fn, url, budget: Budget) -> Attempt:
    """One rung call. Counts and sleeps only for real requests (skipped rungs cost nothing)."""
    if budget.used >= MAX_REQUESTS_PER_RETAILER:
        return Attempt(rung=name, skipped=BUDGET_MSG)
    att = fn(url)
    if att.skipped is None:
        budget.used += 1
        time.sleep(SLEEP_S)
    return att


def climb(kind: str, url: str, budget: Budget):
    """Climb the ladder from L0 and stop at the first success."""
    attempts, first = [], None
    for name, fn in RUNGS:
        att = _run(name, fn, url, budget)
        if att.skipped is None:
            att.success = evaluate(att, kind)
        attempts.append(att)
        if att.skipped == BUDGET_MSG:
            break
        if att.success:
            first = name
            break
    return attempts, first


def check_robots(homepage: str, budget: Budget):
    """robots.txt from the homepage origin: L0, then L1-chrome if not 200."""
    robots_url = urljoin(homepage, "/robots.txt")
    body, fetched_with, status = None, None, "unavailable"
    for name, fn in (("L0", fetch_L0), ("L1-chrome", fetch_L1_chrome)):
        att = _run(name, fn, robots_url, budget)
        if att.skipped == BUDGET_MSG:
            break
        if att.skipped is None and att.status == 200:
            body, fetched_with, status = att.html, name, 200
            break
    rec = {"url": robots_url, "status": status, "fetched_with": fetched_with}
    return rec, (_robots_parser(body) if body is not None else None)


def verdict_hint(urls) -> str:
    scraped = [u for u in urls if u["url"]]
    if scraped and not any(u["robots_allowed"] for u in scraped):
        return "robots.txt blocks scraper URLs"
    parts = []
    for kind in ("pdp", "search"):
        rungs = [u["first_success_rung"] for u in urls
                 if u["kind"] == kind and u["first_success_rung"]]
        if rungs:
            parts.append(f"{kind} ok at {rungs[0]}")
    return ", ".join(parts) if parts else "no rung returned product data"


def probe_retailer(t: dict) -> dict:
    budget = Budget()
    robots_rec, rp = check_robots(t["homepage"], budget)
    urls = []
    for kind in ("pdp", "search", "homepage"):
        url = (t.get(kind) or "").strip()
        rec = {"kind": kind, "url": url, "robots_allowed": None, "skipped": None,
               "attempts": [], "first_success_rung": None}
        urls.append(rec)
        if not url:
            rec["skipped"] = "no PDP URL configured" if kind == "pdp" else f"no {kind} URL configured"
            continue
        if rp is None:
            rec["robots_allowed"] = False
            rec["skipped"] = "robots.txt unavailable"
            continue
        rec["robots_allowed"] = rp.can_fetch("*", url)
        if not rec["robots_allowed"]:
            rec["skipped"] = "robots.txt disallows"
            continue
        attempts, first = climb(kind, url, budget)
        rec["attempts"] = [a.to_dict() for a in attempts]
        rec["first_success_rung"] = first
    return {
        "retailer": t["retailer"],
        "requests_used": budget.used,
        "robots": robots_rec,
        "urls": urls,
        "verdict_hint": verdict_hint(urls),
    }


def _fmt_attempt(a: dict) -> str:
    if a["skipped"]:
        return f"{a['rung']}:skip"
    if a["status"] is None:
        return f"{a['rung']}:ERR"
    mark = "✓" if a["success"] else ""
    return f"{a['rung']}:{a['status']}{mark}"


def print_summary(r: dict) -> None:
    print(f"{r['retailer']}: robots={r['robots']['status']} requests={r['requests_used']}"
          f" -> {r['verdict_hint']}", file=sys.stderr)
    for u in r["urls"]:
        if not u["attempts"]:
            line = f"skipped ({u['skipped']})"
        else:
            line = " ".join(_fmt_attempt(a) for a in u["attempts"])
        print(f"  {u['kind']:<9} {line}", file=sys.stderr)


# ---------------------------------------------------------------- CLI

def load_targets(path: str) -> List[dict]:
    with open(path, encoding="utf-8") as fh:
        targets = json.load(fh)
    if not isinstance(targets, list):
        raise SystemExit(f"{path}: expected a JSON list")
    return targets


def print_plan(targets: List[dict], args) -> None:
    l2 = f"L2 (--l2-cmd: {args.l2_cmd})" if args.l2_cmd else "L2 (skipped: no --l2-cmd)"
    l3 = "L3 (skipped: --no-l3)" if args.no_l3 else "L3 (Scrapling StealthyFetcher)"
    print(f"label={args.label}  budget={MAX_REQUESTS_PER_RETAILER} requests/retailer  "
          f"sleep={SLEEP_S}s  timeout={TIMEOUT_S}s")
    for t in targets:
        print(f"\n== {t['retailer']} ==")
        print(f"  robots:   {urljoin(t['homepage'], '/robots.txt')}  (L0, then L1-chrome if not 200)")
        for kind in ("pdp", "search", "homepage"):
            url = (t.get(kind) or "").strip() or "(none configured, will be skipped)"
            print(f"  {kind:<9} {url}")
        print("  rungs:    L0 requests | L1-chrome curl_cffi | L1-safari curl_cffi | " + l2 + " | " + l3)
    print("\nDry run: no network requests made.")


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def self_test() -> None:
    """Offline asserts on embedded samples. No network, no third-party imports."""
    def jl(obj) -> str:
        return '<script type="application/ld+json">' + json.dumps(obj) + '</script>'

    # JSON-LD price extraction
    _check(extract_product_price(jl({"@type": "Product", "offers": {"@type": "Offer", "price": "149.99"}})) == "149.99",
           "Product offers dict")
    _check(extract_product_price(jl({"@type": "Product", "offers": [{"@type": "Offer"}, {"@type": "Offer", "price": 89.5}]})) == "89.5",
           "offers list, first without price")
    _check(extract_product_price(jl({"@type": "Product", "offers": {"@type": "AggregateOffer", "lowPrice": "99.00", "highPrice": "150"}})) == "99.00",
           "AggregateOffer lowPrice")
    _check(extract_product_price(jl({"@type": "Product", "offers": {"@type": "AggregateOffer", "offers": [{"@type": "Offer", "price": "77"}]}})) == "77",
           "AggregateOffer nested offers")
    graph = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage"}, {"@type": ["Product", "Thing"], "offers": {"price": "120"}}]}
    _check(extract_product_price(jl(graph)) == "120", "@graph wrapper")
    bad = '<script type="application/ld+json">{not json</script>'
    _check(extract_product_price(bad + jl({"@type": "Product", "offers": {"price": "10"}})) == "10",
           "invalid JSON-LD skipped")
    _check(extract_product_price(jl({"@type": "Organization", "name": "X"})) is None, "no Product -> None")

    # ItemList / product counting
    il = jl({"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i} for i in range(3)]})
    _check(count_itemlist(il) == 3, "ItemList count")
    prods = (jl({"@type": "Product", "@id": "a", "offers": {"price": "1"}})
             + jl({"@type": "Product", "@id": "b", "offers": {"price": "2"}}))
    _check(count_itemlist(prods) == 2, "distinct Product fallback")
    _check(count_itemlist("<html></html>") == 0, "empty page count")

    # Vendor detection: cookies
    _check(detect_vendors(["visid_incap_1234"], {}, "") == ["Imperva"], "imperva visid cookie")
    _check(detect_vendors(["incap_ses_1"], {}, "") == ["Imperva"], "imperva incap_ses cookie")
    _check(detect_vendors(["__cf_bm"], {}, "") == ["Cloudflare"], "cloudflare __cf_bm cookie")
    _check(detect_vendors(["cf_clearance"], {}, "") == ["Cloudflare"], "cloudflare cf_clearance cookie")
    _check(detect_vendors(["_abck"], {}, "") == ["Akamai"], "akamai _abck cookie")
    _check(detect_vendors(["bm_sz"], {}, "") == ["Akamai"], "akamai bm_sz cookie")
    _check(detect_vendors(["datadome"], {}, "") == ["DataDome"], "datadome cookie")
    # Vendor detection: headers (case-insensitive)
    _check(detect_vendors([], {"CF-RAY": "abc"}, "") == ["Cloudflare"], "cf-ray header")
    _check(detect_vendors([], {"X-Iinfo": "1"}, "") == ["Imperva"], "x-iinfo header")
    _check(detect_vendors([], {"X-CDN": "Imperva"}, "") == ["Imperva"], "x-cdn imperva header")
    _check(detect_vendors([], {"Server": "AkamaiGHost"}, "") == ["Akamai"], "akamaighost server header")
    _check(detect_vendors([], {"Server": "cloudflare"}, "") == ["Cloudflare"], "server cloudflare header")
    _check(detect_vendors([], {"x-datadome": "1"}, "") == ["DataDome"], "x-datadome header")
    # Vendor detection: HTML only (L2)
    _check(detect_vendors([], {}, "<script src='https://ct.captcha-delivery.com/x'>") == ["DataDome"],
           "datadome from html")
    _check(detect_vendors([], {}, "") == [], "no vendor")

    # Challenge markers (case-sensitive)
    _check(detect_challenge("<title>Just a moment...</title>") == ["Just a moment..."], "cloudflare interstitial")
    _check(detect_challenge("<script src='/_Incapsula_Resource?x'>") == ["_Incapsula_Resource"], "incapsula marker")
    _check(detect_challenge("<p>access denied</p>") == [], "marker is case-sensitive")
    _check(detect_challenge("<p>Access Denied</p>") == ["Access Denied"], "access denied marker")
    _check(detect_challenge("<html>ok</html>") == [], "clean page")

    # robots.txt
    rp = _robots_parser("User-agent: *\nDisallow: /en-CA/search\n")
    _check(rp.can_fetch("*", "https://www.sportsexperts.ca/en-CA/search?text=pegasus") is False,
           "robots disallows search")
    _check(rp.can_fetch("*", "https://www.sportsexperts.ca/en-CA/p/pegasus-41/123.html") is True,
           "robots allows PDP")

    # Success rules per URL kind
    def mk(status, h):
        a = Attempt(rung="L0", status=status, bytes=len(h), html=h)
        a.challenge_markers = detect_challenge(h)
        a.price = extract_product_price(h)
        a.product_jsonld_price = a.price is not None
        return a
    pdp_ok = jl({"@type": "Product", "offers": {"price": "149.99"}})
    _check(evaluate(mk(200, pdp_ok), "pdp") is True, "pdp success")
    _check(evaluate(mk(403, pdp_ok), "pdp") is False, "non-200 is never success")
    _check(evaluate(mk(200, "<p>Just a moment...</p>" + pdp_ok), "pdp") is False, "challenge blocks success")
    _check(evaluate(mk(200, "<p>no product</p>"), "pdp") is False, "200 alone is not success")
    _check(evaluate(mk(200, "<ul>$19.99 $49.99 $59.00</ul>"), "search") is True, "search by 3 prices")
    _check(evaluate(mk(200, "only $19.99 here"), "search") is False, "search needs 3 prices or items")
    _check(evaluate(mk(200, ""), "search") is False, "200 with empty search body is not success")
    _check(evaluate(mk(200, "x" * 20001), "homepage") is True, "homepage > 20000 bytes")
    _check(evaluate(mk(200, "x" * 20000), "homepage") is False, "homepage exactly 20000 bytes fails")

    print("self-test OK")


def main(argv=None) -> int:
    global ARGS
    ap = argparse.ArgumentParser(description="THROWAWAY R15 bot-protected retailer probe.")
    ap.add_argument("--targets", default=DEFAULT_TARGETS, help="targets JSON (default: next to this script)")
    ap.add_argument("--label", help="free text, e.g. hetzner or home (required unless --self-test)")
    ap.add_argument("--out", help="also write the JSON to this path (always printed to stdout)")
    ap.add_argument("--only", action="append", default=[], metavar="RETAILER", help="repeatable")
    ap.add_argument("--l2-cmd", dest="l2_cmd", default=None,
                    help="shell-free command template containing {url}; stdout = page HTML")
    ap.add_argument("--no-l3", action="store_true", help="skip the Scrapling rung")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and exit, no network")
    ap.add_argument("--self-test", action="store_true", help="offline asserts, no network")
    args = ap.parse_args(argv)
    ARGS = args

    if args.self_test:
        self_test()
        return 0
    if not args.label:
        ap.error("--label is required")
    if args.l2_cmd and "{url}" not in args.l2_cmd:
        ap.error("--l2-cmd must contain {url}")

    targets = load_targets(args.targets)
    if args.only:
        known = {t["retailer"] for t in targets}
        unknown = [o for o in args.only if o not in known]
        if unknown:
            ap.error(f"unknown --only retailer(s): {', '.join(unknown)}")
        targets = [t for t in targets if t["retailer"] in args.only]

    if args.dry_run:
        print_plan(targets, args)
        return 0

    report = {
        "label": args.label,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "versions": {name: _pkg_version(name) for name in ("requests", "curl_cffi", "scrapling")},
        "retailers": [],
    }
    for t in targets:
        r = probe_retailer(t)
        report["retailers"].append(r)
        print_summary(r)

    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


def _pkg_version(name: str) -> Optional[str]:
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return None


if __name__ == "__main__":
    sys.exit(main())
