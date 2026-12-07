# R15 (proposed) — Bot-protected retailers: probe spike

*Scoped 2026-12-04 at the runner's request. Grounded in `main` @ PR #105: `scrapers/base_scraper.py`, `services/onboarding.py`, `docs/architecture.md` retailer table, `design_decisions.md` D3, `project_state.md` §6.*

*Plan doc lifecycle (AGENTS.md §3): this file lives in `docs/` while R15 is in flight. When it closes, its lasting findings move into `design_decisions.md` (D3/D3a), the `architecture.md` retailer table and the changelog, and this file is deleted.*

## Gate 0 — D3 decision (runner, before any code)

D3 ("Politeness by construction; no bot-evasion arms race", ✅ Keep) currently forbids this work. It records an honest User-Agent and no paid bypass. Browser-TLS impersonation (`curl_cffi`) and solving JS challenges are evasion, even when free.

The spike only makes sense if D3 is amended. Proposed wording:

> **D3a.** Free, open-source browser-like fetching is allowed per retailer: TLS impersonation, and solving JS challenges with no human or CAPTCHA step. The following still hold: politeness sleeps, robots.txt, no paid unblockers, no residential proxies, no CAPTCHA-solving services, and no spoofing as other companies' bots.

If the runner keeps D3 as is, R15 closes here and nothing changes.

**Gate 0 outcome (2026-12-07): the runner amended D3 to D3a as worded above.** D3a goes into `design_decisions.md` in T3, with D3 marked as amended.

## Where things stand (from the repo, not memory)

| Retailer | Status | Blocker |
|---|---|---|
| Sport Experts | unscrapable (R7.3) | Imperva: 403 to headless Chromium from Hetzner; search pages robots-disallowed |
| Sporting Life | unscrapable | Cloudflare (D3) |
| SportChek (#14) | onboarding queue, **unprobed** | unknown (FGL, same family as Sport Experts) |
| ssense (#15) | onboarding queue, **unprobed** | unknown |
| Champs Sports | unscrapable (2026-11-01) | **geo-redirect** from Finland, not a bot wall. Out of scope: no fetch tool fixes it. |
| Boutique Courir | ✅ scraping (R7.4) | none |

## Spike (no app code, no DB writes, no requirements.txt change)

**Script:** `scripts/spikes/bot_protected_probe.py`, standalone, with its own throwaway venv and Docker. It must not touch the FastAPI/Starlette/mcp pin triangle.

**Per retailer, test three URLs:** the homepage, one product page (PDP) for a shoe they stock, and the search URL. Check robots.txt first and skip any URL it disallows. That means Sport Experts gets no search test, and if only its PDPs are allowed, the outcome is a "PDP-only scraper or nothing" verdict.

**Ladder (stop at the first rung that returns real product data):**

| Rung | Fetcher | Notes |
|---|---|---|
| L0 | current `requests` + honest UA | baseline, matches production today |
| L1 | `curl_cffi`, `impersonate="chrome"` and `"safari"` | the cheap win, a likely one-line swap in `BaseScraper` |
| L2 | L1 + JS-challenge pass (sharp-search's `challenge.mjs` approach, happy-dom in a Deno sandbox; MIT) | run from its Docker image; **fallback user agents disabled** (`--no-fallbacks`) |
| L3 | Scrapling `StealthyFetcher` (real browser) | only for retailers that fail L1–L2; record peak memory |

**Record per request:** status, bytes, time, vendor fingerprint from cookies and headers (`visid_incap`/`incap_ses` = Imperva, `__cf_bm`/`cf_clearance` = Cloudflare, `_abck` = Akamai, `datadome`), and whether a schema.org `Product` JSON-LD with a price was parsed. A 200 response with no product data counts as a fail.

**Run it twice:**
1. On Hetzner (the production IP), which is the one that matters.
2. From home (Montreal) for comparison. If it only works from home, the blocker is IP reputation. Under D3a (no residential proxies) the retailer stays dark.

**Politeness:** one pass, 3 s sleeps, at most ~12 requests per retailer in total.

## Exit and decision rules

- **Build** a retailer only if a rung returns parseable price data from Hetzner and robots.txt allows the URLs the scraper would use.
- L1 is preferred. L3 is accepted only if the extra RAM on Hetzner and the scrape time are worth it for that retailer.
- Anything else gets `mark_unscrapable` with the specific reason (the Sporting Life precedent).
- Results go into a changelog entry. The architecture.md retailer table and D3/D3a get updated either way.

## Tasks (orchestrated, one commit each)

| # | Task | Model / effort | Who |
|---|---|---|---|
| T0 | Runner decides D3a | — | Musa |
| T1 | Write `bot_protected_probe.py` + README run notes (venv + docker commands) | cheap model, low | subagent |
| T2 | Run on Hetzner + at home, paste the JSON output | — | Musa (the sandbox can't reach these sites) |
| T3 | Findings table in changelog; D3a in design_decisions; retailer table; per-retailer verdict | mid model, review by orchestrator | subagent |

**Follow-up (only if T3 says build):** add a `fetch_backend: "requests" | "impersonate"` field to `ScraperConfig` per retailer, with `curl_cffi` in requirements. `curl_cffi` has no Starlette dependency, but still run the pin check. Then a bespoke or platform scraper per winning retailer through the existing onboarding flow.

**Size:** Small. The spike is about half a day including the runner's two runs.
