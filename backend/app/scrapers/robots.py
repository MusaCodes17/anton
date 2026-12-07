"""Pure robots.txt matcher for Anton's scraper (roadmap R15.1).

Job: decide whether a URL may be fetched under a robots.txt, for the ``*``
user agent only (Anton has no named UA token).

Why not ``urllib.robotparser``: the stdlib parser ignores ``*`` wildcards, so
it wrongly allows e.g. ``/en-ca/men?q=pegasus`` under ``Disallow: /*?q=*``.
D3a requires robots.txt to hold, so we implement RFC 9309 matching here:
``*`` matches any character sequence, a trailing ``$`` anchors the end,
otherwise prefix match; the longest matching pattern wins and Allow wins ties.
No I/O, no state.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit


def _parse_rules(robots_txt: str) -> list[tuple[bool, str]]:
    """Return merged (allow, pattern) rules from all groups applying to ``*``."""
    rules: list[tuple[bool, str]] = []
    in_agents = False  # True while reading consecutive User-agent lines
    applies = False
    for raw in robots_txt.lstrip("﻿").splitlines():
        line = raw.split("#", 1)[0].strip().lstrip("﻿")
        if ":" not in line:
            continue
        field, value = (p.strip() for p in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if not in_agents:  # first agent line after rules starts a new group
                applies = False
            in_agents = True
            if value == "*":
                applies = True
        elif field in ("allow", "disallow"):
            in_agents = False
            if applies and value:  # empty Disallow/Allow is ignored
                rules.append((field == "allow", value))
        # unknown fields (Sitemap, Crawl-delay, Content-Signal...) are ignored
    return rules


def _matches(pattern: str, target: str) -> bool:
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    regex = ".*".join(re.escape(part) for part in pattern.split("*"))
    return re.match(regex + ("$" if anchored else ""), target, re.DOTALL) is not None


def robots_allows(robots_txt: str, url: str) -> bool:
    """Return True if ``url`` may be fetched under ``robots_txt`` for ``*``."""
    parts = urlsplit(url)
    target = parts.path or "/"
    if parts.query:
        target += "?" + parts.query
    best_len = -1
    best_allow = True  # no matching rule -> allowed
    for allow, pattern in _parse_rules(robots_txt):
        if _matches(pattern, target):
            n = len(pattern)
            if n > best_len or (n == best_len and allow):
                best_len, best_allow = n, allow
    return best_allow
