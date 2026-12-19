# Anton — Session Changelog

**Last Updated:** 2026-12-19
**Status / current focus:** see `docs/project_state.md` (the perishable snapshot). This file is the append-only session log — the authoritative record of *what happened*; the `docs/` suite is the reference material.

---

## External price freshness — observed_at, deal expiry, bulk archive — 2026-12-19

Branch `fix/external-price-freshness`. Design: `docs/design_decisions.md` D9a. Bug: the first live external run recorded prices the agent's page reader served from cache (Dec 6–17 copies), and Anton stamped them as Dec 19.

- **[ADDED]** `record_external_prices` items take `observed_at` (ISO 8601): stored as the price record's `scraped_at` and the deal's `last_seen_at`; older than 48 h or in the future rejects the item (error by index). Missing = now. Result gains `deals_expired`.
- **[ADDED]** `deals.last_seen_at` (nullable; migration `c0d1e2f3a4b5`, additive, reversible). `DealStore.upsert_deal(seen_at=)` stamps it on every create/refresh, scrapers included; `record_price(scraped_at=)` lets the external path pass the observation time.
- **[ADDED]** `external_prices.expire_unconfirmed_external_deals`: retires active deals at external retailers unconfirmed for 3 days (fallback `detected_at`). Runs after each batch and daily at 04:30 Toronto (`schedule.apply_external_expiry`, shared scheduler).
- **[ADDED]** `deals.archive_deals(detected_before=, retailer_ids=, dry_run=True)` with REST `POST /api/deals/archive` and MCP `archive_deals` (re-exported). Retires (is_active=False) only; rows and price history kept.
- **[VERIFIED]** Suite: 1464 passed + 1 skipped (was 1442 + 1 after #113). New: 13 tests in `test_external_prices.py` (observed_at storage/UTC conversion/limits, expiry scoping, last_seen refresh), `test_archive_deals.py` (8), 3 REST tests in `test_external_prices_api.py`. Migration upgrade → downgrade → upgrade on a fresh SQLite. `alembic check` reports 4 pre-existing OAuth/session index drifts, unrelated (not fixed here).
- **Not done:** `docs/project_state.md` refresh; noted, not fixed: "Le Coureur Nordique" and "Le coureur nordique" are two retailer rows for one store, so its deals show twice.

---

## External prices: "external" means no working scraper — 2026-12-19

- **[CHANGED]** `external_prices.is_external_target` now ignores a stale `scraper_config.unscrapable` flag when a working scraper exists. Production's Sport Experts row kept its R7.3 Imperva flag after the R15.1 scraper shipped (the scraping toggle doesn't clear it), so both Anton and the scheduled task were covering it. D9 updated.
- **[VERIFIED]** Suite: 1442 passed + 1 skipped (was 1441 + 1). New: `test_stale_unscrapable_flag_ignored_when_working_scraper_exists`. Live: a Pegasus 42 scrape recorded C$179.99 at Sport Experts, so the R15.1 scraper works in production.

---

## External prices — scheduled Claude task covers retailers Anton can't scrape — 2026-12-18

Branch `feat/external-prices`. Design: `docs/design_decisions.md` D9.

- **[CHANGED]** `orchestrator.deal_qualifies(msrp, price, *, is_stocked)`: the INV-6 rule (≥ `MIN_DEAL_DISCOUNT_PCT` under MSRP, inclusive, and in stock) extracted from `scrape_retailer_for_shoe` so the scraper and external paths share one rule. One behavior change: msrp 0 now means "not a deal" instead of a ZeroDivisionError logged as a scrape error.
- **[ADDED]** `services/external_prices.py`: `external_targets(db)` returns active retailers marked unscrapable or with no working scraper (with base_url and reason) plus active watchlist shoes. `record_external_prices(db, items)` takes batches of ≤200 and validates each item: shoe active; retailer must be external, so a working scraper's data is never overwritten; price 1–2000 CAD and ≥15% of MSRP (misread heuristic); `original_price ≥ price`; https URL on the retailer's own domain. Each item is skip-and-continue. Writes go only through `DealStore` (record_price, then upsert/deactivate via `deal_qualifies`). Orphan retirement runs only for (shoe, retailer) pairs in the batch (B10 guard), and the batch sets `last_scraped_at`.
- **[ADDED]** MCP tools `get_external_scrape_targets` and `record_external_prices` (`mcp_server/deals.py`, re-exported). REST parity: `GET /api/external-prices/targets` and `POST /api/external-prices` (400 on oversize batch), behind default-deny auth.
- **[VERIFIED]** Suite: 1441 passed + 1 skipped (was 1413 + 1). New: `test_external_prices.py` (13), `test_mcp_external_prices.py` (5), `test_external_prices_api.py` (4), and 6 `deal_qualifies` boundary tests in `test_orchestrator.py`. Not verified live: a real batch from the scheduled task against production.
- **Runner steps:** deploy. Add adidas.ca (and any other retailer) in the Retailers page: a retailer with no scraper is picked up automatically, or mark it unscrapable with a reason. The scheduled task does the rest.
- Not done: `docs/project_state.md` refresh.

---

## COROS tool rename fix (poller detail + fitness) — 2026-12-18

Branch `fix/coros-activity-summary-rename`. COROS renamed tools on its MCP server; the poller's anchored contract caught it loudly as designed (C11).

- **[CHANGED]** Run detail: `getActivityDetail` is gone (`-32602 Tool not found`), so every new run failed `_handle_run` and nothing reached the inbox (run 482528394890739720, 2026-12-17, was logged by hand via `confirm_coros_run`). `CorosMcpClient.get_run_detail` now calls `queryActivitySummary`, which returns the same metrics report. The new `queryActivityDetail` is a different report (devices, gear, weather, recovery HR) and is deliberately not used. Fixture renamed `get_activity_detail.json` → `query_activity_summary.json`; the text is unchanged and matches a live capture.
- **[CHANGED]** Fitness: `queryFitnessAssessmentOverview` was renamed `queryEvoLab`. `fitness_overview()` now calls it with `{"section": "overview"}` and no dates, because dates return history instead of today's values. The report text is identical, so the parser and the `fitness_overview.json` fixture are unchanged. This failed quietly: `_sync_fitness` logs and swallows errors, and the run failure also skipped the fitness and best-effort steps. The live reading on 2026-12-18 (VO2max 59, threshold 3:27/km) equals the 2026-12-16 snapshot, so no reading was lost.
- **[CHANGED]** `sync_coros_runs` prompt ("do NOT call queryActivitySummary"), the `sync_athlete_metrics` fallback prompt and the `scripts/spikes/coros_mcp_client.py` probe use the new names. `scripts/spikes/fixtures/tools_list.json` is a historical capture and is left as is.
- **[VERIFIED]** Suite: 1413 passed + 1 skipped (was 1412 + 1). New: `test_get_run_detail_calls_query_activity_summary`. Updated: the fitness tool-call test (now pins `queryEvoLab` + `section=overview`) and the prompt test. Not verified: a live poll against production (needs deploy, then "Sync now").

---

## R15.1 — ssense and Sport Experts scrapers (fetch_backend) — 2026-12-07

Branch `claude/loving-bohr-cf9926`. The R15 spike T3 commit (findings, D3a, verdicts) never reached `main`, so it was cherry-picked onto this branch.

- **[ADDED]** `ScraperConfig.fetch_backend: "requests" | "impersonate"` (default `"requests"`, omitted from the stored dict; API 422 on other values). `"impersonate"` = curl_cffi `Session(impersonate="chrome")` in `BaseScraper._build_session`, no UA override; the retry loop and the 2 s politeness sleep apply to both backends. The generic Shopify scraper honours a stored `fetch_backend`; Algolia ignores it.
- **[ADDED]** `scrapers/robots.py`: the impersonate backend checks robots.txt before every `fetch_page` (per host, once per instance; 404/410 = allow all; any other failure = disallow). RFC 9309 wildcard matcher, because stdlib `robotparser` ignores `*`.
- **[ADDED]** `SsenseScraper` (registry key `SSENSE`, host ssense.com): men's designers index resolves the brand slug (alias On -> on-running; brands not carried, e.g. Hoka, Brooks, return [] silently), then `/en-ca/men/designers/<slug>/shoes` first page only (paging is robots-disallowed, so large brands truncate: On Cloudmonster 2 was not on On's 120-item first page). Tile JSON-LD price, struck-through original in the oddly named `salePriceText`; PDP JSON-LD + RSC payload for original price and in-stock sizes.
- **[ADDED]** `SportExpertsScraper` (key `Sport Experts`, host sportsexperts.ca): PDP URLs from the 20 en-CA product sitemaps (~19.8k URLs; class-level 12 h in-process cache, failures not cached), slug heuristic (model tokens contiguous, footwear only, women's/kids excluded), up to 6 PDPs per search, brand verified on the PDP JSON-LD (ProductGroup variants: in-stock sizes, min price, `DefaultListPrice` as original).
- **[ADDED]** `curl_cffi==0.17.0` in requirements; FastAPI/Starlette/sse-starlette/mcp pins unchanged; `pip check` clean.
- **[CHANGED]** Correction to the R15 spike: its robots conclusions used the stdlib parser and were wrong for both retailers. ssense disallows `/*?q=*` and `/*?page=*` (search and paging); Sport Experts has a second `User-agent: *` group disallowing `/en-CA/Search*` (the R15 note "robots.txt now allows all for `*`" is wrong). Hence designers-page and sitemap discovery instead of search.
- **[VERIFIED]** Suite: 1412 passed + 1 skipped (was 1327 + 1). New: `test_robots.py`, `test_fetch_backend.py`, `test_ssense.py`, `test_sport_experts.py`, `test_registry_r15.py`; API 422 cases in `test_scraper_config.py`. Dry-run (`search_products_filtered` + `get_product_details`, from the runner's residential Mac, not Hetzner): ssense Nike Pegasus Premium -> 2 results, $219 and $243 against $270 original, in stock with sizes; Hoka Clifton 10 -> 0 (not carried). Sport Experts Brooks Ghost 18 -> 3 PDPs ($179.99 x2, GTX $209.99), Nike Pegasus 42 -> 1 ($179.99); none on sale.
- **[BLOCKED]** Not verified: a run from the Hetzner IP (the R15 probe showed L1 passes there) and a full scrape writing price records/deals.
- **Runner steps (production, not code):** (1) deploy, rebuilding the image so curl_cffi installs; (2) un-mark Sport Experts unscrapable and check its row's `base_url` is `https://www.sportsexperts.ca` (name or host must match the registry); (3) onboard ssense (#15): `base_url` `https://www.ssense.com`, scraping enabled; (4) `mark_retailer_unscrapable` for SportChek (#14) with the R15 reason; (5) run a single-retailer scrape for each, confirm price records, and a deal once a watched model is on sale.

---

## R15 — Bot-protected retailers probe spike — 2026-12-07

Branch `claude/bot-protected-retailers-spike-5bef66` (the first commits landed on `main` via PR #106). Gate 0: the runner amended D3 to D3a (free browser-like fetching per retailer; politeness, robots.txt, no paid unblockers, no residential proxies, no CAPTCHA services, no spoofing other companies' bots). The probe ran from Hetzner (production IP, Finland) at 2026-12-07 22:11 UTC: Python 3.12 in a `python:3.12-slim` container, curl_cffi 0.17.0, `--no-l3`, no `--l2-cmd`, so L2 and L3 were not run. L0 is production's `requests` session headers.

| Retailer | Wall | L0 | First passing rung | PDP | Search | Verdict |
|---|---|---|---|---|---|---|
| ssense (#15) | Cloudflare | 403 "Just a moment..." everywhere | L1-chrome | 200, Product JSON-LD price 230 (On Cloudmonster 2) | L1-chrome 200, JSON-LD price + 5 items | **Build** (L1) |
| Sport Experts | Cloudflare (R7.3 recorded Imperva) | 403 everywhere | L1-chrome | 200, JSON-LD price 179.99 (Brooks Ghost 18) | L1-chrome 403; L1-safari 200 but only on the dollar-amount fallback, item_count 0, redirected to `/en-CA/Search` | **Build** (L1, PDP-based; search unreliable) |
| SportChek (#14) | Akamai | 403 "Access Denied" | L1-chrome 200 (307 KB, no challenge) | no Product JSON-LD price | 200 at L1, dollar-amount fallback only, item_count 0 (weak) | **Unscrapable** |
| Sporting Life | Cloudflare managed JS challenge, even on `/robots.txt` | 403 | none (L1-chrome also 403; plain curl from a Mac too) | not tested: the probe refuses URLs whose robots.txt it can't read | | **Unscrapable** (stays dark) |
| Champs Sports | geo-redirect, not a bot wall | | | | | out of scope, unchanged |

**Verdicts.**
- **ssense: build.** L1 is the preferred rung, so no RAM cost.
- **Sport Experts: build, PDP-based.** Search is unreliable, so the scraper should not depend on it. Its robots.txt (fetched 2026-12-07) now says `User-agent: *` / `Allow: /`, with a Cloudflare `Content-Signal: search=yes,ai-train=no,use=reference` line, and disallows only named AI and other bots (ClaudeBot, GPTBot, CCBot and so on). Search is no longer robots-disallowed as R7.3 recorded. Anton is a personal price watcher, not AI training. It stays marked unscrapable until the build ships.
- **SportChek: unscrapable.** L1 passes Akamai, but the PDP is a client-rendered shell. Inspecting the saved PDP: title "General PDP Template", no data blobs (`__NEXT_DATA__` etc.), no escaped price keys, no API URLs. The price appears only after JS runs. The runner chose to skip the L3 (real browser) attempt, so L3 is untested.
- **Sporting Life: unscrapable.** Its robots.txt itself sits behind a JS challenge; L2 was not attempted.

**[ADDED]** `scripts/spikes/bot_protected_probe.py`, its target list and `scripts/spikes/README_bot_protected_probe.md`. Standalone; imports nothing from `backend/`.

**[CHANGED]** `design_decisions.md`: D3 is marked amended; D3a added (see it for the User-Agent discrepancy: D3 records an honest UA, `base_scraper.py` sends a Chrome desktop UA; recorded, not fixed). Docs updated: `architecture.md` retailer table, `project_state.md` retailer lines, `roadmap.md` §R15 (spike done; R15.1 build, not scheduled). The spike plan doc is deleted per AGENTS.md §3.

**[BLOCKED] / not done.**
- The home (Montreal) comparison run was skipped by the runner: every retailer that matters passed from Hetzner, so it could only have informed Sporting Life.
- L2 and L3 were not run. The runner skipped the SportChek L3 attempt.
- Production DB step, a runner action: `mark_retailer_unscrapable` for SportChek (#14), with the reason above. Sporting Life and Sport Experts are already marked; Sport Experts stays marked until its scraper ships.

**[VERIFIED]** The probe's `--self-test` and `--dry-run` pass. No app code changed; full backend suite 1327 passed + 1 skipped (unchanged), run locally on the main checkout's Python 3.10 venv.

---

## Security scan of `backend/app`: five fixes — 2026-11-06

Branch `claude/claude-security-4c6548`. A Claude Security scan of `backend/app` at medium effort (commit 45b3a84) reported 6 findings, each confirmed by a three-member panel: 2 HIGH, 4 LOW. Five are fixed here, one commit each. No migration, no schema or REST shape change, no frontend change.

**[CHANGED]**
- **F1 (HIGH, CWE-601).** `/oauth/login` returns a static 400 unless `client_id` and `redirect_uri` exactly match the registered client (`services/oauth.is_registered_redirect`, fail-closed). Before, a crafted direct link plus the owner's password sent an auth code to any host. A bare `GET /oauth/login` with no params now returns 400 instead of an empty form.
- **F2 (HIGH, CWE-79).** `_render_login` HTML-escapes every reflected value, which closes reflected XSS on the SPA's origin.
- **F3 (LOW, CWE-807).** `confirm=False` skips the chat card only for `onboard_retailer` and `mark_retailer_unscrapable` (`PREVIEW_TOOLS`). Before, a model-supplied `confirm: false` let any write tool bypass INV-8.
- **F4 (LOW, CWE-451).** The `onboard_retailer` card shows the `scraper_config` it will store: App ID, Index, Product path, a masked API key and any other keys. The held args are the decoded, validated dict, so the card and the executed call match even for a JSON-string config.
- **F5 (LOW, CWE-117).** `log_safe()` escapes control characters in logged request paths, in the access log and in the auth middleware's 401, rate-limited and csrf-reject warnings.

**[BLOCKED] F6 (LOW, CWE-918), scraper SSRF.** Not fixed. Retailer hrefs and redirects are fetched with no host or address pin. Two fix attempts were rejected. Pinning `fetch_page` alone leaves the Shopify probe, the headless-browser Algolia rediscovery and DNS-to-internal routes open. The wider fix changed legitimate behaviour, and Playwright does not route redirect hops. Fully closing it needs a decision: an egress firewall for the container, or turning off automatic browser rediscovery. The reviewers also noted, outside this change: external MCP clients can call `onboard_retailer` without the card; `algolia_app_id` has no format check; the full Algolia key is kept in chat history.

**[VERIFIED]** Full suite 1327 passed + 1 skipped (was 1300 + 1), run locally on the main checkout's Python 3.10 venv; CI (3.11) is the gate. On first run, F2's two new tests failed against F1. They injected into `client_id`/`redirect_uri`, which F1 now refuses before rendering. They now send the registered client and carry the payload in `state`/`code_challenge`. **Not verified:** the OAuth connector flow end to end against claude.ai.

---

## Champs Sports: zero-product runs now fail loudly — 2026-11-01

Champs Sports (retailer id 20) has never recorded a product in production: every run since the 2026-10-15 host-lookup fix ended `success` with 0 products. The site has plenty of stock and the scraper works from a residential connection. A live local run found 3 Vomero 18 and 6 Pegasus 42 men's listings, some on sale ($129.99 against $190).

**Root cause, confirmed from the production container:** a geo-redirect, not a bot block. A search from Hetzner ends at `https://www.footlocker.eu/gdpr?c=FI&l=` (HTTP 200, 24 KB, no tiles), because the server is in Finland. `requests` follows the redirect, and the scraper recorded that page as a clean zero. Run timing agreed: about 110 s for 49 shoes is 2.25 s per shoe, which is the 2 s sleep after a successful fetch. The site is behind Fastly and sets no cookies from a Canadian connection, so no country preference is visible to send.

**[CHANGED] `champs_sports.py`:** a search page with no product tiles now raises `ValueError` with the page title and size, and a missing page raises too. A real search page always has tiles (a gibberish query returns 20 fallback tiles), so this cannot fire on an unstocked model. Tiles that match nothing still return `[]`. The raise lands in the orchestrator's per-shoe handler, so the run ends `error`, `scrape_health` shows the page title, and orphan retirement is skipped.

**[VERIFIED]** 4 new tests in `tests/test_champs_sports.py`; full suite 1300 passed + 1 skipped. **Not verified:** the new error has not run in production.

**[CHANGED] Production data:** Champs Sports (id 20) marked unscrapable by the runner's decision, with the reason on the row; scraping is off and the watchdog stops flagging it. Reaching the Canadian store needs a North American egress, and spoofing location headers is out under D3. To bring it back, confirm the egress reaches the store, then clear the flag. The scraper code stays.

---

## R14 follow-up — six more lean MCP read tools — 2026-11-01

Branch `claude/lucid-cartwright-73a683`. Six of the seven tools in the R14 measurement now default to brief projections; `get_block_comparison` is left full (see Decisions). No migration, no REST or schema change, no frontend. Decision: `design_decisions.md` E27 (extended).

**[ADDED]**
- Brief builders in `mcp_server/_shared.py`: `_tracked_shoe_brief`, `_price_record_brief`, `_coupon_opportunities_brief`, `_rotation_insights_brief`, `_race_block_brief`.
- `detail: bool = False` on `get_shoes`, `get_shoe_deals`, `get_price_history`, `get_coupon_opportunities`, `get_rotation_insights` and `get_race_block_context`. `detail=True` returns the old output.
- `detail=True` size rows for these six tools in `backend/scripts/mcp_payload_sizes.py`.
- 35 tests added to `backend/tests/test_mcp_projections.py`, including a `detail=True` lock per tool and a lock on every field `race_block_advisor` reads.

**[CHANGED]**
- `get_shoes`: id, shoe, shoe_type, msrp, target_price. Brand and model merge into `shoe`. `is_active` only when `is_active=None`.
- `get_shoe_deals`: uses the `_deal_brief` rows.
- `get_price_history`: retailer, price, date, one row per record.
- `get_coupon_opportunities`: top 5 deals per stackable retailer with `deals_total`; `all_retailers` rows carry the count, not the deals; promo codes drop `source`. The `coupon_digest` prompt says so.
- `get_rotation_insights`: `caveat`, `min_steady_runs` and `heuristic` once at the top level; model rows drop `pair_ids`.
- `get_race_block_context`: drops checklist evidence and periods, `long_runs`, `recent_efforts`, `consistency`, `taper`, estimate sources and backtest; flat `past_builds`; trimmed weekly and pipeline rows.
- `test_insights.py`, `test_race_readiness.py` and `test_finish_estimate.py` now call the tools with `detail=True`, because they compare with REST.

**Before and after** (≈tokens = characters ÷ 4, one DB copy, a read-only backup of the live DB)

| Tool | args | before | after |
| --- | --- | ---: | ---: |
| `get_race_block_context` | default | 4,204 | 1,717 |
| `get_coupon_opportunities` | default | 2,913 | 391 |
| `get_price_history` | shoe_id=15 | 2,304 | 888 |
| `get_rotation_insights` | default | 2,300 | 1,172 |
| `get_shoes` | default | 2,100 | 1,340 |
| `get_shoe_deals` | brand='Adidas', model='Adizero Takumi Sen 11' | 1,553 | 678 |
| `get_block_comparison` | default (marathon) | 2,452 | 2,452 (unchanged) |

`detail=True` measured the same as "before" for all six tools.

**Decisions and departures from the plan**
- `get_block_comparison` left unchanged. The claude.ai Training dashboard's Race blocks page reads it live with only `race_class` and no `detail`, through two datasets (`blocks`, `block_weeks`). It reads `race`, `weeks` and nearly every summary field, and its loader throws if `weeks` is missing. `weeks` is about 86% of the payload, so a brief without it would break the page. Reading the dashboard's stored datasets and loaders was how this was checked; nothing on the dashboard was changed.
- The dashboard reads no other tool changed here: its other datasets call `get_personal_bests`, `get_training_trends` and `get_training_summary`.
- `get_race_block_context` stays at 1,717, slightly over the 1,500 mark. It was measured 7 days before a race, inside the taper window, when the checklist has all 11 items. The advisor reads most of what remains, so it was left there.
- `get_shoes` first came in at 1,732 with `is_active` on every row, so the brief merges brand and model into `shoe` and carries `is_active` only for `is_active=None`.
- `get_price_history`'s `date` is the calendar date of the stored `scraped_at`, not converted to Toronto time. It is a scrape date, not a run date.

**Audit:** `race_block_advisor`, `coupon_digest`, `chat_service` and the setup doc read no dropped field, apart from the `coupon_digest` deal cap, which the prompt now states. No other prompt reads these tools.

**Verified:** backend suite 1261 + 1 skipped → **1296 passed + 1 skipped** (35 new tests). Frontend untouched.

**Not verified:** claude.ai and Claude Desktop clients against the new shapes, same limit as E27. Not deployed.

---

## R14 — Lean MCP read payloads — 2026-11-01

Branch `r14-lean-mcp-payloads` (T0–T5c, then the T7 wrap-up). No migration, no REST or schema change, no frontend. Decision: `design_decisions.md` E27.

**[ADDED]**
- Brief LLM projections in `mcp_server/_shared.py` for owned shoes, runs, watchlist entries, scrape health and deals. Each is the default for its tool or resource; `detail=True` keeps the full record.
- A `detail` argument on `get_owned_shoes`, `get_shoe_runs`, `get_watchlist`, `scrape_health` and `get_deals`; `limit` and `offset` on `get_shoe_runs` and `get_watchlist`, with `has_more` (and `total` on the watchlist).
- `backend/scripts/mcp_payload_sizes.py`, moved from `scripts/spikes/` and kept as the tool for measuring MCP payloads before trimming.
- `backend/tests/test_mcp_projections.py` (70 tests).

**[CHANGED]**
- `get_owned_shoes`: brief row by default (id, name, shoe_type, status, mileage, pct_of_limit, total_runs).
- `get_shoe_runs`: brief rows, paged in SQL (20 by default, max 200), with `has_more`.
- `get_watchlist`: returns `{"entries", "total", "has_more"}` with brief entries, 20 per page by default.
- `scrape_health`: brief per-retailer verdicts by default.
- `get_deals`: brief deals by default (id, shoe_id, shoe, retailer, price, savings_percent, size_fit, url).
- `shoes://rotation`: the JSON block uses the brief owned-shoe projection.
- `shoes://owned/{id}/runs`: newest 50 runs, with a footer pointing at `get_shoe_runs` for older ones.
- `deals://watchlist` embeds brief watchlist JSON; `shoes://deals/active` embeds brief deal JSON.
- `shoes://deals/{brand}`: capped at 50 deals, with a footer.

**[REMOVED]**
- The R14 plan doc, `docs/LEAN_MCP_PAYLOADS_PLAN.md`. Its findings are in E27 and this entry.

**Before and after** (≈tokens = characters ÷ 4, one DB copy; "after" is the default unless the args say otherwise)

| Tool or resource | args | before | after |
| --- | --- | ---: | ---: |
| `deals://watchlist` | — | 25,219 | 4,119 |
| `get_watchlist` | default (first 20) | 24,239 | 1,477 |
| `shoes://deals/{brand}` | brand='Adidas' | 12,287 | 3,854 |
| `scrape_health` | default | 7,403 | 1,255 |
| `shoes://owned/{id}/runs` | shoe_id=11 | 5,440 | 2,533 |
| `get_shoe_runs` | owned_shoe_id=11, default (20 per page) | 4,430 | 733 |
| `shoes://rotation` | — | 4,248 | 1,620 |
| `get_owned_shoes` | default | 3,754 | 1,126 |
| `shoes://deals/active` | — | 3,181 | 1,603 |
| `get_deals` | default (limit=20) | 2,817 | 1,239 |
| `get_owned_shoes` | status_filter='active' | 2,104 | 616 |

`detail=True` returns the before payload: `get_watchlist` 24,239, `scrape_health` 7,403, `get_owned_shoes` 3,754, `get_deals` 2,817, and `get_shoe_runs` with `limit=200` 4,435.

**Still over 1,500 tokens, unchanged:** see the R14 follow-up in `roadmap.md` §R14.

**Measured under 1,500 tokens and left alone** (18 rows, tools and resources): `get_training_summary` 1,377, `shoes://retailers` 1,100, `get_shoe_insights` 1,068, `get_personal_bests` 925, `get_training_trends` 738, `get_retailers` 617, `shoes://owned/{id}` 569, `training://summary` 460, `fetch_unsynced_coros_runs` 390, `get_weekly_summary` 301, `training://fitness` 130, `get_coros_sync_status` 93, `get_onboarding_queue` 60, `get_dashboard_stats` 55, `strava://runs/{year}/{month}` 47, `shoes://review/{id}` 44, `shoes://owned/{id}/notes` 24, `get_shoe_notes` 0. The script skips `get_deal_alerts` and `get_planned_races` because both write.

**Decisions and departures from the plan:**
- `include_retired` left out: retired shoes were 43.9% of the payload, and the plan's condition was that they dominate.
- T5 took `get_watchlist`, `scrape_health` and `get_deals`. `get_race_block_context` (4,205 before) was skipped in favour of `get_deals`, because the brief deal also shrinks `shoes://deals/active`, which loads into Son of Anton's system prompt, and `shoes://deals/{brand}`.
- Beyond the plan: `deals://watchlist` and `shoes://deals/active` embed brief JSON, and `shoes://deals/{brand}` is capped at 50 with a footer. The brief deal also carries `shoe_id`, which `get_price_history` needs.
- `get_deals` stays a plain list without `total` or `has_more`: it was already bounded and `list_deals` has no count seam.
- `detail=True` differs from today only in these ways: `get_shoe_runs` adds `has_more` and is paged (use `limit=200` for the old full list); `get_watchlist` with `detail=True` is the old unpaged plain list, so its return shape differs from the brief dict.
- `get_shoe_deals` is unchanged.

**T6 consumer audit:** no prompt, `chat_service`, `chat_proposals` or setup-doc reader uses a detail-only field. Chat loads resources as plain text. Son of Anton check on a scratch DB copy, in-process, Haiku 4.5, run through `stream_chat` in a throwaway script rather than by tapping through the app UI: "how many km on my Evo SL" was answered from the loaded rotation context with no tool call, and the assistant asked which of three pairs was meant; "show my last 5 runs in the AP4" called `get_shoe_runs` without `detail` and gave the five runs.

**R13 hook live checks** (run in this session):

| Check | Result | Notes |
| --- | --- | --- |
| H1 pre-guard, `sqlite3` on the live DB | ⚠️ partial | `sqlite3 -readonly` passes. Run by hand, the guard returns `ask` for the unflagged form, with its reason. The unflagged command did run in the session, and whether a prompt appeared could not be seen from inside the session. |
| H2 pre-guard, a Write to `backend/.env` | ✅ | A Write to `backend/.env.r14probe` was denied with the guard's reason; no file was created. A first Edit probe on `backend/.env` stopped at tool validation before the hook, so it proved nothing. |
| H3 PostToolUse test wake | ✅ | The wake arrived right after a subagent's red test file. It wakes the main session, not the subagent that edited, and can arrive late, after the file is gone. |
| H4 post-edit syntax check | ✅ | An unclosed bracket was reported right after the Write. |
| H5 SubagentStop gate | ✅ | SubagentStop blocked a subagent ending with a red test, naming the test. |
| H6 Stop gate | ⚠️ partial | Stop blocked a real turn end with the failure tail. The let-go after repeated failures was not driven live, because it would have ended the session on a red tree; `test_claude_hooks.py` covers it. |
| H7 silence on green | ✅ | No hook output on green edits and stops. |
| H8 worktree checkout | ✅ | In a `.claude/worktrees/` checkout the block fired, state landed in the worktree's `.claude/hooks/.state/`, and tests ran with the main checkout's venv. |
| H9 colour check | ✅ | A throwaway component with `#ff0000` was flagged. |

**Defect found and fixed:** the pytest warnings summary filled the 40-line tail and pushed out the failure. Fixed in `30f74a5` with `--disable-warnings`, plus a test.

**Verified:** backend suite 1190 + 1 skipped → **1261 + 1 skipped** (70 projection tests, 1 hook test). Frontend untouched, so no `vite build` check was needed for this work.

**Not verified:** claude.ai and Claude Desktop clients against the new shapes. Not deployed.

---

## R13 — Verification hooks for Claude Code sessions — 2026-10-31

Branch `r13-verification-hooks` (commits `23e9c93`…`f1a3fd3`, T1–T7). No migration, no app code, no frontend change. Decision: `design_decisions.md` E26.

**[ADDED]**
- `.claude/hooks/`: `_lib.py` (stdlib-only shared helper), `pre_guard.py` (PreToolUse guards for `.env`, the live DB, applied migrations, `pip install` of the pinned trio, and `alembic downgrade`), `post_edit.py` (per-edit syntax and hard-coded-colour checks), `post_edit_tests.py` (affected tests in the background, waking Claude only on failure), `stop_gate.py` (Stop and SubagentStop gate with loop guard and test-count guard).
- `.claude/settings.json` wires the hooks. `.claude/hooks/.state/` and `__pycache__/` are gitignored.
- `backend/tests/test_claude_hooks.py`: 63 tests, run in CI, that prove the guards and the loop guard with real git.
- `AGENTS.md` §3 folder line and §10 paragraph on the hooks.

**[CHANGED]**
- Stop runs affected tests only; the full suite runs only when a core file changed (T0 decision).
- The count guard uses `pytest --collect-only`, not the `N passed` line, because an affected run reports only a subset.

**[REMOVED]**
- The R13 in-flight plan doc. Its findings are in E26 and the roadmap's Parked list.

**Verified:** backend suite 1127 + 1 skipped → **1190 + 1 skipped** (63 new hook tests). T0 timings on four quiet runs: full suite 54–68 s; `--collect-only` ~9 s. Slowest modules: test_strava_weather 4.7 s, test_race_readiness 4.3 s, test_coros_poller 3.6 s, test_finish_estimate 2.5 s, test_coros_inbox 2.4 s. The hook tests add ~8–13 s here because they use real git: 79 s after the change. The T0 rule (full suite under ~60 s) was not met, so Stop uses the affected set.
**Seen live:** the Stop and SubagentStop gates fired in the build session once `settings.json` landed, passed silently and wrote their markers. **Not verified live:** PreToolUse and PostToolUse firing, the `asyncRewake` wake on failure, a real block, and the `background_tasks` field. Those are covered by `test_claude_hooks.py` and by running the wired commands by hand.

---

## R12 — Lean COROS sync from Claude — 2026-10-31

Branch `r12-lean-coros-sync`. No migration, no schema change. Decision: `design_decisions.md` C15.

**[ADDED]**
- `coros_inbox.inbox_view` (read model: lean runs, a `rotation` block of active shoes, and a stale-suggestion guard that recomputes a retired suggestion for the view only, never written back) and `coros_inbox.resolve_batch` (one batch of confirm/dismiss by `pending_id` through the existing paths; skip-and-continue; server-computed summary).
- REST: `GET /api/coros/pending/view`, `POST /api/coros/pending/resolve`. MCP: `confirm_pending_coros_runs`.
- Son of Anton confirmation card "Log COROS runs" in `chat_proposals`, one field per run.

**[CHANGED]**
- `fetch_unsynced_coros_runs` returns the lean shape by default plus `rotation`; `detail=True` keeps the full per-run fields.
- `sync_coros_runs` prompt: 4,699 → 1,465 characters. The pace/distance bands are gone; Claude presents the server's suggestion and makes one batch confirm. Guarded by a test at 2,500 characters. Owned-shoe ids stay explicit per run (INV-8).
- Sample 10-run sync: 12 tool calls before (1 fetch, 1 `get_owned_shoes`, 10 `confirm_coros_run`), 2 after (1 fetch, 1 `confirm_pending_coros_runs`).

**[REMOVED]**
- The in-flight R12 plan doc. Its findings are in C15 and the roadmap; its history-learned-suggestions item is parked in the roadmap.

**Verified:** backend suite 1088 + 1 skipped → 1127 + 1 skipped. `vite build` clean; no frontend change. T6 finding: the plan expected a Son of Anton tool allowlist, but there is none (`chat_service` discovers tools from the MCP server). `chat_proposals.describe` needed a branch, otherwise the card would show raw JSON. No change to `chat_service`. T7 ("Confirm all suggestions" button) skipped: optional in the plan, and the REST endpoint it would use now exists.
**Not verified:** a live Claude Desktop or in-app chat sync against real runs, because it would write to the real DB. Covered by tests through the MCP functions, plus an in-memory check of the tool listing.

---

## Project guide trimmed and renamed to AGENTS.md — 2026-10-31

**[CHANGED]**
- The project guide went from 4,086 to about 2,600 words: dated history left §14, the commands index and retired-docs paragraph left §3, and general good practice was cut across §2–§13. Section numbers, the Session Checklist and INV-1…INV-10 are unchanged, and all §6 traps stayed.
- Renamed from `claude.md` (tracked in lowercase) to `AGENTS.md`. Other files still cite `CLAUDE.md §n`; those citations now mean this file.
- Stale facts fixed: the ORM model count, the `scraper_manager.py` shim reference (file deleted), the schema file list, the README claim and the "64 passing" test count. §3 now says `.claude/skills/` holds flat reference docs that are not auto-loaded. §3 and §11 now agree on the plan-doc lifecycle, and the conflicting §13 bullet was removed.

**Verified:** docs-only change. Headings, INV IDs and §6 traps checked against the previous version. Suite and `vite build` not run.

---

## R11.6 — Long-run finishes + per-km splits (R5.4.3) — 2026-10-20

Branch `r11-6-splits`. Migration `b9c0d1e2f3a4` (additive, plus a reset of settled scan attempts; reversible). **Decision (runner, 2026-10-20):** the R11.6 spike said best-effort segments can't show a fast finish, so the runner reopened R5.4.3 and chose to store HR and elevation in the same build, so there is one rescan. Recorded as B28 in `design_decisions.md` (extends B19). With this, R11 is complete (R11.1–R11.7).

**[ADDED]**
- **Engine** `km_splits` in `app/utils/best_efforts.py`: per-km splits from the cleaned stream, with elapsed and moving time (moving = sample intervals at or above `STOP_SPEED_M_S`, 0.5 m/s, a heuristic), a trailing partial km kept if at least 50 m, average HR weighted by moving time, and elevation gain/loss with a 2 m hysteresis (`ELEV_HYSTERESIS_M`). `fit_records` / `gpx_records` read HR and altitude aligned with the stream. The hysteresis was tuned on 40 archive runs against Strava's elevation gain: 2 m gave a median 0.92x, raw sums 1.29x.
- **`activity_splits` table** (model `ActivitySplit`): one row per run-km, `avg_hr`, `elev_gain_m`, `elev_loss_m` nullable, cascade-deleted with the run. A B19-style INV-7 exception (the source files aren't in the DB).
- **Scan versioning:** `activity_effort_scans.scan_version`, `SCAN_VERSION = 2`. `ok` scans below it are re-scanned once by the normal path. `attempts` now counts tries for the current version (the migration resets settled rows to 1). A failed upgrade keeps an `ok` row `ok` with its efforts. COROS runs re-download their FIT at the existing ration (5 per tick, newest first).
- **Readiness** (`services/race_advisor.py`): `long_run_finishes` per long run in the block (first-half vs second-half moving pace, halves by split count with k = n // 2; last full km vs run average; second half vs target pace) and a `fast_finish` info item ("N of M long runs had a faster second half"), `no_data` when no long run has splits. A run not yet scanned says "not scanned yet", never "no fast finish". REST and MCP parity; the `race_block_advisor` prompt describes facts, no verdict.
- **UI:** a "Long-run finishes" tile on the Races tab opening a table.
- Tests in `test_best_efforts.py`, `test_best_efforts_service.py` and `test_race_readiness.py`.

**[CHANGED]**
- `scripts/backfill_best_efforts` now fills splits too. `--rescan` is not needed for the upgrade.
- R11.6 and R5.4.3 are built in the roadmap; "R5.5 phase 2 — negative splits / HR drift" is split: negative splits are covered by R11.6, and HR drift is unblocked but not built (a read-only view over `activity_splits`).
- The spike doc `docs/spike_r11_6_fast_finish.md` is deleted; its findings are in B28. Readable at `git show c8902f0:docs/spike_r11_6_fast_finish.md`. The spike script `backend/scripts/spikes/r11_6_fast_finish.py` is untouched.

**Verified:**
- Suite **1044 → 1088** passed + 1 skipped. `vite build` clean.
- Migration round-tripped on a DB copy.
- Archive backfill on a DB copy: 694 runs scanned, 0 failed, **8,347 splits** (97% with HR, 98% with elevation), about 11 min. Split moving times sum to Strava's moving time within about 1% on the marathon long runs (8,722 vs 8,842 s on one).
- On real data the splits show what the spike said was invisible: Toronto Marathon 2025-10-19 second half +0:21/km, last km +0:43 vs average; 2026-05-10 progression -0:43/km.
- Browser on a DB copy: desktop + 380 px pass, 0 console errors; the table scrolls inside its panel.

**Deploy:**
1. Deploy `main` once merged. The migration applies on boot (`alembic upgrade head`).
2. Run the archive backfill on the server against the export, as in the R8.2 entry: `docker compose exec anton python -m app.scripts.backfill_best_efforts --export-dir <path>` (about 11 min). No `--rescan`.
3. COROS runs fill themselves: each re-downloads its FIT through the normal poll ticks (5 per tick, newest first).

**[BLOCKED / for the runner]**
- **Not verified:** COROS upgrade rescans in production (rationed, takes several ticks). The production archive backfill must be run where the export is.
- The Beneva-block long runs are COROS runs: unscanned locally, so the Long-run finishes tile shows "not scanned yet" for them until production's poll ticks fill them in.
- The Beneva DNF data check from the R11 entry still stands.

---

## R11.7 — Finish-time range + evidence grade — 2026-10-20

Branch `r11-7-finish-estimate`. Commits: `08a2f2e` decision entry B27; `ed14038` backend, tests and readiness wiring; `79a8fff` the UI (`frontend/src/components/training/RaceReadiness.jsx`). No migration. **Decision (runner, 2026-10-20):** the R11.7 spike recommended not building a range; the runner read that and chose to build it anyway. Recorded as B27 in `design_decisions.md`.

**[ADDED]**
- **`services/finish_estimate.py` (`finish_estimate()`):** a finish-time range for the next half or marathon, returned as `FinishEstimate` with state `ok | unsupported_distance | insufficient_evidence | insufficient_history`. Method "a-fast": the fastest Riegel equivalent (k = 1.06) across the 10k and half race results and best efforts in the 8 weeks ending the day before block end. Runs flagged `exclude_from_analysis` (B26) are skipped. The range is estimate × (1 ± the largest absolute error the same method made on past races); × 1.5 when the grade is thin.
- **Evidence grade:** strong, moderate or thin, each with its reasons in words.
- **Live backtest:** every read re-scores the runner's past halves and marathons with the same method. It is never stored (INV-7). Skipped races carry a reason: DNF, linked run not the race distance, implausible pace, excluded run, or no result. At least 3 scored races are needed before a range shows.
- **COROS `race_predictions`** is shown beside the range as a separate, labelled source. It cannot be backtested (B27).
- **Readiness payload:** `estimate` on `GET /api/races/readiness` and inside `get_race_block_context`. The `race_block_advisor` prompt has a "Finish estimate" section.
- **UI:** a "Finish estimate" section after the readiness tiles on the Races tab. It shows the range headline, the grade chip, a range bar with the target marker, why the range is that wide, the grade reasons, and collapsible "Evidence" and "How it did on past races" tables, plus the COROS line. Non-ok states show their message.
- `backend/tests/test_finish_estimate.py` (28 tests).

**[CHANGED]**
- R11.7 is built. The roadmap row and §R11.7 now say so, and the spike verdict is recorded as read and overridden by the runner (B27).

**Backtest on a DB copy (read-only, nothing written):** the live backtest reproduces the spike's a-fast numbers exactly: n = 6, mean |error| 5.3%, worst 10.3% (Spring Half), Toronto +8.4%. Beneva is skipped with "Linked run is 14.0 km, not a marathon".
- Test marathon with a 3:00 target: range 2:10:34–2:58:16, middle 2:34:25, grade thin (the sources disagree by 17.7%). The target is slower than the range. COROS 2:28:28 is shown separately.

**Verified:**
- Suite **1016 → 1044 passed + 1 skipped**. `vite build` clean.
- Readiness latency about 117 ms warm, of which the estimate is about 80 ms. The estimate is not on `/api/home`.
- Desktop and 380 px pass on the DB copy: no page-level horizontal overflow, 0 console errors after a duplicate-key fix.

**[BLOCKED / for the runner]**
- **R11.6 decision still pending:** reopen R5.4.3 (splits) or park. R11's exit criterion needs it.

---

## R11 — Race readiness v2 built (R11.1–R11.5), R11.6/R11.7 spikes — 2026-10-20

Branch `r11-race-readiness`, cut from `training-ui-tweaks` (PR #94, open, not merged), so R11 is stacked on it. Commits: `a909d8d` docs scope; `391e925` R11.1; `6ac5864` R11.2; `cdf7ee9` R11.3; `14f5ef2` R11.4; `c8902f0` R11.6 spike; `e7f0a10` R11.5; `97bc726` tile row-height fix; `fa14554` R11.7 spike. Not pushed, no PR yet. One additive migration, `f5a6b7c8d9e0`.

**[ADDED]**
- **R11.1 evidence + `no_data`:** a checklist item with no evidence reads `no_data`, never `not_met`. That fixes the old key-effort bug where "no recent effort" read `not_met`. Every item carries `period_from`/`period_to` and `evidence` (the runs behind its number); the key effort also carries `age_days`. On the Races tab a tile tap opens one detail panel listing the runs, each linking to `/activities/:id`. The MCP docstring and the `race_block_advisor` prompt now name `no_data` as missing evidence.
- **R11.2 past builds:** `past_builds` on the readiness payload. Each past completed/DNF race of the same class gets its block cut the same number of days before its race (`days_before_race`), with km, runs, long runs, longest run and peak week beside the result and `result_vs_target_s`. Newest first, no ranking. UI table "At this point in past builds". `block_comparison`'s race selection became the shared `_class_entries` helper; its output is unchanged.
- **R11.3 consistency + taper:** pure helpers `_consistency` (weeks with a run / weeks elapsed, median runs per week, breaks of `GAP_DAYS = 7`+ days including leading and trailing) and `_taper` (only inside `training_trends.TAPER_DAYS` = 21: race week and the two before as % of the block peak, a `complete` flag, days since the last long run, key-effort age). Info items `weeks_with_running`, `gaps`, `taper_volume`, `since_long_run`; each past build carries the same numbers at its cut. No pass/fail, no target %. UI: tiles and table columns.
- **R11.4 exclude from analysis:** `activities.exclude_from_analysis` (bool NOT NULL default false), `exclude_reason` (controlled list in `app/utils/exclusion_reasons.py`: gps_error, wrong_sport, duplicate, treadmill_calibration, other) and `exclude_note` (up to 200 chars). Set through `PATCH /api/activities/{id}` (422 on a bad reason, 400 on exclude without a reason; un-exclude clears reason and note) and an "Analysis" panel on the activity page. Seam: `unified_activities(..., for_analysis=True)`. Skipped by readiness (block runs; peak and current week are now bucketed from the filtered runs instead of `training_summary`), block comparison, past builds, load trend, form trend and best efforts (`strava_stats.best_efforts_among`, the one place). `tests/test_activity_exclusion.py`. B26.
- **R11.5 race-shoe readiness:** readiness item `race_shoe` ("Race shoe · {nickname or brand model}") and a `readiness.race_shoe` object. Projected race-day km = current ledger + recent weekly rate (`rotation.recent_weekly_km`, R6.2 window) x days/7, against the shoe's own `mileage_limit`: `not_met` only if it passes the limit (exactly at the limit is met), `info` without a limit, `n/a` with no shoe. Evidence is the block runs in that shoe. A labelled heuristic; for a past `as_of` the ledger is today's.
- Spike reports (docs only, no shipped item): `git show c8902f0:docs/spike_r11_6_fast_finish.md` (file deleted 2026-10-20; findings in B28) + `backend/scripts/spikes/r11_6_fast_finish.py`; `git show fa14554:docs/spike_r11_7_finish_estimate.md` (file deleted 2026-10-20; findings in B27) + `backend/scripts/spikes/r11_7_backtest.py`.

**[CHANGED]**
- **R11.5 reuses `planned_races.planned_shoe_id`; no new column.** The roadmap planned `race_shoe_id`, but `planned_shoe_id` already existed with a race-form picker and is nulled by `rotation.delete_owned_shoe`. Roadmap §R11.5 and the §R11 Storage rule corrected.
- **R11.4 decision made at build (the roadmap asked):** Race PBs keep excluded runs, because a race result is an official record. The mileage ledger, attribution, weekly volume, training summary and home are untouched (INV-1/INV-2), and tested.
- Tappable readiness tiles now stretch to the row height (`97bc726`).

**Migration:** `f5a6b7c8d9e0` (down_revision `e4f5a6b7c8d9`), additive. Round-tripped upgrade, downgrade, upgrade on a DB copy: 1020 `activities` rows before and after. The live DB was not touched; it applies on the next boot via `alembic upgrade head`.

**[BLOCKED / for the runner]**
- **R11.6 spike verdict:** best-effort segments do **not** read honestly as "fast finish". Over 3 marathon blocks and 17 long runs (15 with segments) they can't show a fade or the last km, elapsed and moving clocks mismatch, and tempo pieces sit inside long runs. No splits exist anywhere in the DB. No `fast_finish` item shipped. Per the roadmap this is the named question that reopens R5.4.3 (splits). **Decision pending: reopen R5.4.3 now, or park.**
- **R11.7 spike verdict (6 scored races: 2 marathons, 4 halves):** Riegel from the longest source has bias +10.1%, mean abs error 11.3%, worst +27.9% (best efforts count easy long-run segments as efforts). Fastest-of-10k/half, chosen after the fact, ~5.3%; key-effort pace 7.0%. About 5% is ~9 min on a 3:00 marathon, against a useful +/-3 min. Recommendation: don't build the range now; a no-range variant (per-source equivalents beside the target) is possible. **Decision pending**; the `design_decisions.md` entry the roadmap requires waits for it.
- **Data issues to check in prod:** in the local DB copy (taken 2026-10-20 11:16) Beneva Marathon 2026-10-11 is `completed`, linked to activity 1024 (a 14.02 km recording), so past builds read 50:59 (-2:09:01 vs target). R10.3 said to mark Beneva DNF after deploy. Four Race-tagged 17-18 km rows fall in the half class; the 2024-08-20 "random Tuesday" half may not have been a full effort.
- R11 exit criterion "R11.6 and R11.7 each end in a shipped item or a recorded decision" is **not yet met**.

**Verified:**
- Suite **966 + 1 skipped -> 1016 passed + 1 skipped** (+50). `vite build` clean. CI not run (no PR yet).
- Live pass on a DB copy (migration applied to the copy only, test race added to the copy): Races tab at 1024 and 380 px, with readiness tiles, drill-down with run links, the past-builds table with consistency/taper columns, and the race-shoe tile. No page-level horizontal overflow at 380 px (the table scrolls in its container). 0 console errors from R11 code. The tile row-height bug was found here and fixed (`97bc726`).
- Activity page: excluded state and "Include again" verified through the UI mutation; exclude verified through the same PATCH path (the exclude click itself hit stale element refs in the harness, so it was not completed by click). A 403 on PATCH was the preview env's CSRF origin (`ANTON_HOST_URL` = prod host), not R11 code.
- Known UX note: on phones the detail panel opens below all tiles, not under the tapped tile.

---

## R11 scoped — Race readiness v2 — 2026-10-20

Docs only (`docs/roadmap.md` §R11 + Parked & gated). No code, no migration.

**[ADDED]** §R11, at the runner's request. It turns the Readiness ideas noted below ("not specified yet, no roadmap row") into seven tasks. An external readiness spec was triaged with the runner into build / nice-to-have / decline, and the outcome is grounded in a read of `services/race_advisor.py`. Much of the spec already exists (R8.4.4 checklist, R10.2/R10.4 block comparison), so R11 extends `race_advisor` instead of adding a parallel feature:
- R11.1 evidence + drill-down and a `no_data` status;
- R11.2 past builds at the same week offset;
- R11.3 consistency + taper;
- R11.4 exclude an activity from analysis;
- R11.5 race-shoe readiness;
- R11.6 fast finish in long runs (spike-gated, may reopen R5.4.3);
- R11.7 finish-time range + evidence grade (backtest-gated, needs a decision entry).

**[CHANGED]** Parked & gated:
- Four R11 nice-to-haves added with reopen triggers.
- The COROS recovery/HRV row was re-checked: it stays deferred even with a readiness view.

**Why:** the runner wants readiness to answer "how likely, on what evidence, what's missing" without bloating Anton. The rule kept throughout is no single score, and no data is never shown as not met.

---

## Training tab reorder — 2026-10-20

Branch `training-ui-tweaks` (commit `d18964b`). Frontend only; no backend change, no migration.

**[CHANGED]**
- **Overview order:** Volume always comes first. Then Now, then Fitness and Records.
- **Now strip:** one grid of four tiles: Load verdict, Form verdict, Last 7 days, and Longest run (last 7 days, with the prior 28 days as the sub-line). The question headings and the Prior avg week, recent/baseline m-per-beat and best-effort tiles are gone. The API is unchanged and still returns them.
- **Readiness:** "Ready for {race}?" moves out of Now to a new **Readiness** section at the bottom of the Races tab, after Race blocks. The section is hidden when no race is planned.

**[ADDED]**
- `components/training/StatTiles.jsx`: the tile shell, shared by Now and readiness.
- `components/training/RaceReadiness.jsx`: the readiness checklist.

**[BLOCKED / for the runner]** The runner has further ideas for the Readiness section, to be built later. They aren't specified yet, so there's no roadmap row.

**Verified:**
- `vite build` is clean.
- Browser pass against the scratch DB copy at desktop and 380 px. Overview order and the four tiles, 2×2 on phones with no horizontal scroll. Readiness at the bottom of Races (Boston).
- Every page API request returned 200.
- Backend untouched (suite 966 passed + 1 skipped).

## Training page UI polish — 2026-10-20

Branch `training-ui-polish` (commits `e5aef89`, `14dc501`, `4ed19ec`, `de814b5`). Frontend only; no backend change, no migration.

**[ADDED]** `components/SyncRunsButton.jsx`: the COROS sync button, moved out of New runs and shared by the New runs and Training headers. It renders nothing unless COROS is connected.

**[CHANGED]**
- **Header:** the Training header carries Sync runs; the meta line drops "km · last 12 mo" and keeps only "km this week".
- **Now strip:** three plain-question groups of stat tiles ("Building or holding?", "Is form improving?", "Ready for {race}?"). Each tile is a label, one value and a short sub-line. The Load and Form charts, the "Heuristic:" footers and the checklist rule lines are gone, along with the 12-week series that fed the Load chart. Checklist tiles use a smaller value size so "4:08/km vs 3:33/km" fits.
- **Volume chart:** bars per week or month instead of an area. The dashed 4-week average stays. Cells are keyed by `period`, since week labels repeat across years.
- **Upcoming races:** one-line rows the same size as past-race rows. A row opens the edit dialog, which now leads with a summary (countdown, date, distance, location, target time and pace, shoe) plus Mark complete and Delete.
- **RaceForm:** a live "≈ M:SS/km" pace hint and an explicit note that "2:30" means 2 min 30 s.

**[BLOCKED / for the runner]** The live Boston (2:30) and Comrades (6:29) targets were entered as M:SS, so they are stored as 150 s and 389 s. That is why readiness shows a 0:04/km target. Re-enter them as `2:30:00` and `6:29:00` in the edit dialog. `parseDuration` was left unchanged on purpose.

**Verified:**
- `vite build` is clean.
- Browser pass against a scratch copy of the DB (two test races added there only), at desktop and 375 px: Overview tiles, readiness tiles, bar chart, Races rows and the edit dialog.
- 0 console errors on a fresh load (trapped `console.error`).
- Backend untouched (suite last run at 966 passed + 1 skipped).

**Closed:** PR #91 merged with both CI checks green. Earlier the same session the 12 merged remote branches were deleted (only `origin/main` remains). Wrap-up on `main` after the merge: suite **966 passed + 1 skipped**; B20 gained an update note (the tiles drop the on-page heuristic label; the API keeps it); `project_state.md` §11 now leads with one deploy step.

---

## R10.7 — Training-layout backend retired — 2026-10-20

Branch `r10-7-layout-cleanup`, cut from `main` after PR #89 (R10.6) merged. Backend deletion plus docs; no migration. The code was built in a separate session on `claude/awesome-hellman-63b3e7` and cherry-picked here; its docs were rewritten on top of the R10.6 entries.

**[REMOVED]** Nothing has called these since E25:
- `training_layout` from `GET /api/preferences`;
- `PUT /api/preferences/training-layout`, with its `TrainingLayoutUpdate` schema;
- `TRAINING_SECTIONS`, `TRAINING_LAYOUT_KEY`, `get_training_layout`, `set_training_layout` and `_normalize_layout` from `services/settings.py`;
- `tests/test_training_layout.py`: 21 tests, including `test_old_seven_id_layout_appends_blocks_visible`.

The size preference is unchanged, and `test_size_preference` now asserts the two-key response. Any stored `training_layout` row in `app_settings` is left in place: nothing reads it, and it is harmless.

**Verified:**
- Backend suite **966 passed, 1 skipped**, down from 987 + 1; the 21 are the deleted tests.
- `test_public_surface.py` and the route-coverage tests pass.
- `grep -rn "training_layout\|TRAINING_SECTIONS\|training-layout"` finds nothing in `backend/app`, `backend/tests` or `frontend/src`.
- `vite build` is clean.

---

## R10.6 — Training page in tabs — 2026-10-20

Branch `training-tabs` (commits `f7e1090`, `2d375e4`), on top of R10.5. Frontend only; no backend change, no migration. Decision: `design_decisions.md` E25 (supersedes E16).

**[CHANGED] The Training page is three tabs** (runner: the page was too busy). Tab state is in the URL: `?tab=races`, `?tab=activities`, Overview by default.
- **Overview**, after the claude.ai Training dashboard's first page: the Now strip; Volume (heading renamed from Trends) with its own date range (default 1y), the stat row and the chart; then Fitness and Records side by side.
- **Races**: Planned races and Predictions side by side, then Race blocks full width.
- **Activities**: the run list with its own date range (default 1y), shoe and min-distance filters, Load more.
- Each tab is a page-local component, so its queries run only while it is shown. `ActivityDetail` links go to `?tab=races` / `?tab=activities` (they were `#races` / `#activities` anchors).

**[CHANGED] Date range extracted** into `hooks/useDateRange.js` and `components/training/DateRangeControls.jsx` (same 400 ms debounce, presets immediate), so Overview and Activities each hold their own range.

**[REMOVED] Customize (E16) from the frontend:** the button, `CustomizeSectionsDialog.jsx`, `lib/trainingLayout.js`, `useUpdateTrainingLayout` and `preferencesApi.updateTrainingLayout`. The backend `training_layout` setting, its PUT endpoint and tests stay until R10.7.

**Verified:** backend suite **987 passed, 1 skipped** (unchanged; no backend change). `vite build` clean. Live pass against the scratch copy of the 2026-10-20 prod backup: desktop and 380 px for all three tabs, no horizontal scroll; tabs update `?tab=` without adding history entries; a direct load of `?tab=races` opens Races; Overview order Now → Volume → Fitness → Records; both ranges open on 2025-10-20 → today; no Customize button. Switching all three tabs with `console.error` trapped: no errors, no failed requests (the console's earlier `ERR_CONNECTION_REFUSED` lines date from the previous preview's shutdown).

---

## R10.5 — R10 follow-ups — 2026-10-20

Branch `r10-5-followups` (commits `f3224fe`, `a2705b3`). Frontend only; no backend change, no migration. The runner decided all three items.

**[CHANGED] Training range defaults to 1y.** The shared date range (Volume chart, summary, activities list) now opens on the last 365 days, the 1y preset, matching the claude.ai dashboard's 52 weeks. 90d and 6mo stay as presets.

**[CHANGED] Race blocks chart draws the newest 6 blocks.** `MAX_CHART_BLOCKS = 6` matches the six `--chart-*` tokens, so line colours never repeat. Older blocks stay in the table with a hollow dot, and a note says "Chart shows the 6 newest of N blocks; the table lists all." A shared `chartSlot` helper keeps chart and table colours in step. With 6 or fewer blocks the card is unchanged.

**[CHANGED] `ChartLegend` takes an optional per-item `key`.** Found in the live pass: two half blocks truncate to the same label ("Marathon Pilgrima… '25"), which raised React's duplicate-key warning; the Race blocks legend now keys by race id. Other callers are unchanged.

**Data question closed:** Toronto block activity 423 (2025-07-20 "Sunday Long Run", 42.29 km) is not a race (runner). It stays tagged Long Run; no data change.

**Verified:** backend suite **987 passed, 1 skipped** (unchanged). `vite build` clean. Live pass against the scratch copy of the 2026-10-20 prod backup (8 half blocks): desktop shows 6 distinct lines and the note; the table's colour dots match the lines and the 2 oldest rows are hollow; 380 px legend has 6 entries, no horizontal scroll; the range opens on 2025-10-20 → today. No new console errors after the legend fix (class switched Marathon → Half → 10k → Half with `console.error` trapped; legend fiber keys are the race ids).

---

## R10.4 — Race blocks in the app — 2026-10-20

Branch `r10-blocks-in-app` (commits `57a1e2b`, `b7071d1`, `5f9730d`, `dc4e664`), not merged. Frontend plus one settings constant; no backend logic change, no migration. Decision: `design_decisions.md` E24.

**[ADDED] Race blocks section on the Training page.** The claude.ai dashboard's page 2 is now also in the app (the artifact stays as the shareable view).
- New section id `blocks` ("Race blocks"), full-width rather than a card, in the hand-matched `TRAINING_SECTIONS` (`services/settings.py`, `lib/trainingLayout.js`), default slot after `races`. Saved layouts get it appended at the end through `normalizeLayout` (new test `test_old_seven_id_layout_appends_blocks_visible`).
- Data: `racesApi.blocks(raceClass)` → `GET /api/races/blocks`, `useRaceBlocks`, keys `raceBlocks(cls)` and `raceBlocksAll()`. Race writes are covered by the `['races']` prefix; run writes (activity edit/reassign/promote, log run, delete run, COROS confirm) invalidate `raceBlocksAll()` next to readiness.
- `components/training/RaceBlocksCard.jsx`: Marathon/Half/10k switch remembered per device (localStorage, try/catch); a takeaway line built from the response only; a Recharts weekly-km-by-offset chart, one line per block in `--chart-1..6`, the in-progress block dashed (desktop gets collision-aware end labels, <= 640 px a legend; tooltip shows km and runs per block); a side-by-side table, newest first, deep-linking to each race's run, DNF in the warning colour, last four columns hidden below 520 px; a heuristic footnote (with a half-class note that long-run counts run high inside marathon builds); loading, empty and error states.
- Every number is served by `block_comparison` (B25); the card only formats and picks rows.

**[ADDED] Threshold-pace step line on the Fitness card** (`ThresholdSparkline`) from `trends.form.fitness[].threshold_pace_s_per_km`; reversed axis so faster reads up, values as M:SS/km. This was the one page-1 gap.

**[CHANGED] Page-1 audit (R6).** NowStrip, VolumeChart, RecordsCard and FitnessCard cover dashboard page 1. The one difference: the in-app Volume chart defaults to the last 90 days, the dashboard shows 52 weeks (the 1y preset gives the same view). Reported to the runner, not built (roadmap R10.5).

**Verified:** backend suite **987 passed, 1 skipped** (was 986 + 1). `vite build` clean. Live pass against a scratch copy of the 2026-10-20 09:30 prod backup, with Beneva marked DNF on the copy via `races.mark_dnf` to match production and COROS polling disabled, desktop and 380 px, no horizontal scroll. Marathon: TCS Toronto 2025 (2:48:12), Ottawa 2026 (2:43:38), Beneva 2026 (DNF, no result). Half: Two Oceans, Practice HM, Spring Half (35 long runs at 16 km). The snapshot predates the production untagging of 8 non-race runs, so the half list also showed 5 since-untagged runs; production's race list (checked through the connector) no longer has them. Customize: Race blocks hid, reordered, saved and reset. The threshold line renders (Jul 3:22/km to Oct 3:25/km). 0 console errors from the app; the only errors were two 403s from the local preview's CSRF Origin check before the harness set `ANTON_HOST_URL`, a test-setup artefact.

**Open data question for the runner:** the Toronto block's longest run is activity 423, 2025-07-20 "Sunday Long Run", 42.29 km, 3:23:28 moving / 3:33:54 elapsed, tagged Long Run. Is it a race? Not retagged.

---

## Weekly local test-DB refresh from prod snapshots — 2026-10-20

Branch `local-db-refresh`. Ops only; no app code changed.

**[ADDED] `deploy/refresh-local-db.sh` + `deploy/com.anton.local-db-refresh.plist`** — a launchd agent, Mondays 10:00 (after the 09:30 prod-backup agent), copies the newest `*-prod-auto.bak` that `backup-prod.sh` wrote over `~/anton-data/shoe_deals.db`. No network: it only reads that job's files. Before it replaces anything it checks the snapshot (`integrity_check` + activities > 0, opened `immutable=1` so no sidecars are created), keeps the current local DB as `shoe_deals.db.<date>-local-pre-refresh.bak` (newest 4 kept; a same-day re-run keeps the first copy), copies to a temp file and renames it, and removes the old `-wal`/`-shm`. Interlocks: it refuses while anything has the DB open (a running dev server), and when the local `.env` sets `COROS_TOKEN_KEY`. Prod's encrypted COROS tokens come along in the copy. A local poller that could decrypt them would refresh them, and COROS rotates refresh tokens, so prod would be logged out. Without the key, local COROS reads "reconnect needed". A snapshot older than 7 days logs a warning (the backup job has probably stopped).

**Verified:** on scratch copies: the COROS-key guard and the open-DB guard both refuse; refresh x3 gives 1020 activities and `integrity_check` ok; same-day re-runs and retention behave. Then installed under `~/anton-data/bin/` + `~/Library/LaunchAgents/` and fired once with `launchctl kickstart`: local DB ← `2026-10-20-prod-auto.bak` (1020 activities, alembic `e4f5a6b7c8d9`, same as before), stale copy kept. No backend/frontend change, so no suite or build run.

---

## R10.2 — race-block comparison — 2026-10-20

Uncommitted in the working tree (the cloud session couldn't push). Decision: `design_decisions.md` B25 (reverses R8.4's "not chosen: block-vs-block comparison").

**[ADDED] `race_advisor.block_comparison`** — every race of one class (marathon default; half, 10k, 5k) with its training block side by side: completed and DNF races before `as_of`, plus a planned race's block so far (`in_progress`). The block is readiness' window, now one helper `block_window` that `race_readiness` also calls (16 Monday-aligned weeks for a marathon, ending the day before the race). Per block: weeks by offset from race week (zero-km weeks included), total/average km, peak week, longest run, long runs ≥ the class threshold, steady-run medians (m/beat, pace, HR). Overlapping blocks share runs.

**[ADDED] `races.race_entries`** — the read-only half of `list_races` (no prune), so read-only services don't delete stale plans as a side effect. `list_races` = prune + `race_entries`; behaviour unchanged.

**[ADDED] `GET /api/races/blocks?race_class=&as_of=`** (400 on an unknown class) and MCP read tool **`get_block_comparison`** over the same function.

**[ADDED] Training dashboard (claude.ai artifact) page 2 "Race blocks"** over `get_block_comparison` — weekly km aligned on race week per block, and a side-by-side summary table. It loads once this is deployed.

**Verified:** backend suite **986 passed, 1 skipped** (963 + 15 service tests in `test_block_comparison.py` + 8 adapter tests in `test_block_comparison_api.py`); the existing readiness tests pass unchanged on the shared window. Not run against production data (needs deploy).

---

## R10.3 — DNF race status; non-race runs untagged — 2026-10-20

Branch `r10-race-fixes`. Decision: `design_decisions.md` B24.

**[ADDED] `dnf` race status.** The Beneva Marathon (2026-10-11) was a DNF at ~14 km, so its 3059 s "result" was the 14 km run, not a bad link. `races.mark_dnf` sets `dnf`, clears the result, keeps the linked run; REST `POST /api/races/{id}/dnf`, MCP `mark_race_dnf` (confirm-first docstring). Future races are refused; "today" is the Toronto date. A DNF counts as done for the next race (`races.DONE_STATUSES`, shared by `weekly_summary` and `race_advisor`) and readiness skips it. A run linked to a DNF race is never a Race PB; best efforts still count. No migration (free-text status column).

**[ADDED] Mark DNF in the Races card:** a FlagOff action on past completed/planned races; DNF rows show a "DNF" label in place of a result.

**[CHANGED] Data (in the app, not code):** the runner confirmed 8 Race-tagged runs were not races — "Race Week: Easy run…", "First Solo Run since marathon", "Pacing / Support Duties at the Comrades Marathon", "Half Marathon on a random Tuesday", the three Marathon Pilgrimage runs (2025-08-13, 09-01, 09-17) and "10K Race" (2025-03-15). Their tag is cleared (untagged) so they leave Past races and Race PBs. "Practice HM Race" stays a race. Several of these likely came from the R5.5.3 archive-tag inference; tightening that rule is not in scope.

**Verified:** backend suite **963 passed, 1 skipped** (949 + 14 in `tests/test_races_dnf.py`); `vite build` clean. **Not verified:** the desktop + ~380 px visual pass of the Races card (no browser against a seeded backend this session).

---

## R10 scoped; training dashboard page 1 built on claude.ai — 2026-10-20

Docs only in this repo; no Anton code changed. Cowork session.

**[ADDED] Roadmap §R10 — Training dashboard on claude.ai** (scheduled at the runner's request): R10.1 page 1 Load · Form · Records, R10.2 page 2 race-block retrospective (backend `get_block_comparison` + tests first), R10.3 race data fixes. R10.2 reverses R8.4's "not chosen: block-vs-block comparison" — the runner asked for it on 2026-10-20. Order: R10.1 → R10.3 → R10.2.

**[ADDED] R10.1 built** as a claude.ai Dashboard artifact ("Training"), outside this repo. It reads Anton live through the `anton` MCP connector — `get_training_summary(period="weekly")`, `get_training_trends`, `get_personal_bests` — and only reshapes the answers into rows; no number is computed or typed in the page (CLAUDE.md §2.1). Sections: weekly km (52 weeks) with the 4-week rolling line and the load verdict; monthly m-per-beat, the form verdict and COROS VO₂ max / threshold pace; recent vs all-time 5k/10k, race PBs and best efforts. Each viewer's page calls the connector with their own access.

**[BLOCKED / found] R10.3 data issues**, seen in live tool answers: Beneva Marathon (2026-10-11) `result_time_s` = 3059 s for 42.2 km; past-race list includes Race-tagged non-races ("Race Week: Easy run to get legs moving", "First Solo Run since marathon").

**Verified:** each tool call returned the expected shape when run this session; the dashboard's own page check was started. Suite count unchanged (no code touched); no PR.

---

## Savanna header replaces the black hole — 2026-10-17

Frontend only. Decision: `design_decisions.md` E23 (amends E22).

**[CHANGED] Header background:** `SavannaHeader.jsx` replaces `EventHorizon.jsx` behind every page-header band. It is a Maasai savanna recomposed in SVG and CSS from `frontend/template/maasai-template.html` (MIT, credit kept):
- a sky, a low sun, ridges, acacias and a small flock;
- warriors between the title and the actions; on phones, two in the space left over;
- a scrim on the left, behind the title.

Every colour is a `--sv-*` token: night in dark, dusk in daylight. The black hole did not show in daylight and ran at reduced quality on phones. The `--iridescence-*` tokens are removed.

**[CHANGED] Header meta on Deals and Training:** the headers now carry a mono fact line, like Home and Shoes.
- **Deals:** the shoe and deal totals move up from beside "On sale now" (the count superscript is gone).
- **Training:** km this week and km over the last 12 months.
- **Training nav and button:** the in-page section nav is removed from the header, and the customize button is a labelled "Customize" button, like "Run scan".
- **Phone warriors:** they keep a minimum width beside the actions and render only when they fit whole.
- **Meta items:** they never break mid-text, and Home's date uses the short weekday ("Sat, October 17").

**[ADDED] Adumu leap:** the warriors leap once per app load and again when tapped. There are no ambient leaps, and reduced motion stops the loops and the load leap.

**Verified:** `vite build` clean. Checked locally on Home at 1280 px and 375 px in both themes. **Not verified:** an installed iPhone PWA, and lint (no working ESLint config in the frontend).

---

## Horizon reskin — 2026-10-17

The runner didn't take to Signal's blue-on-slate look. Frontend only: tokens, primitives, shell and icons. The runner supplied a new template, `frontend/template/redesign-template.html`, as the visual source of truth. Decision: `design_decisions.md` E22. It supersedes E18 and E21. E21 was built on `dark-lift` and never merged.

**[CHANGED] Palette (`index.css`)** — warm black ground, one amber accent for actions, links, active nav and chart lines, ice blue for secondary readouts, butter yellow for warn. The light theme ("daylight") is re-toned to match. Token names are kept, so no component changed its colour logic.

**[CHANGED] Type** — Archivo for body and UI; Archivo Narrow 700 uppercase as the display voice; JetBrains Mono for labels, nav, buttons, tags and figure meta. Replaces Bricolage Grotesque, Hanken Grotesk and IBM Plex Mono.

**[ADDED] Panel and motion** — `.panel` takes the template's warm glass mesh and a 1px gradient rim. The amber rim sweep runs on the login card and on hover only. All motion stops under reduced motion. Home's shader is re-tinted amber.

**[CHANGED] Components and shell** — buttons, badges, inputs and table heads use mono uppercase. The active nav item is marked by a glowing amber dot. The brand is a mono "ANTON" wordmark.

**[CHANGED] Browser chrome and icons** — `theme-color`, `lib/theme.js`, `public/theme-boot.js` and the manifest use the new grounds. The favicon, icon and six PNG/ICO files are re-toned amber on warm black. An installed iOS PWA keeps the old icon and splash until it is reinstalled.

**[FIXED] Training stat figures** — the bold narrow face is wider, so "3642.9km" truncated at 1024 px. Figures are now sized down at the sm and xl breakpoints.

**[CHANGED] Dark ground lifted a step** — after a first look the runner found the near-black a touch too dark. The dark ground, panels, surfaces, rails and panel mesh are about 7% lighter in the same warm hue (`#070605` → `#141210`); `--faint` is re-checked for 4.5:1. `theme-color` and the manifest follow. Icons unchanged.

**[ADDED] Impeccable design records** — `DESIGN.md` (Creative North Star "The Night Ops Console"; Horizon Amber; named rules: One Amber, Warm Hairline, Mono Means Data, Sweep Is Earned, Tokens Only) and its sidecar `.impeccable/design.json` are regenerated from the shipped code. `PRODUCT.md` is restored with the Horizon brand commitment and the public "Musa's picks" audience. The surface brief `.impeccable/surfaces/frontend-src.md` carries a Horizon direction contract, and the ten `.impeccable/review/` captures are retaken on Horizon (1280×800 desktop, 375×812 phone). The Impeccable detector reports 0 findings on `frontend/src`.

**[CHANGED] Header background: the template's black hole** — `EventHorizon.jsx` replaces `Iridescence.jsx` behind every page-header band: the template's ray-marched accretion disc as one raw-WebGL pass (no new dependency), framed right of the title (desktop centre 64%, phone 84%), `--iridescence-opacity` 0.9 in dark. Same phone budget as before plus an adaptive step-down; daylight theme shows only the CSS glow. Found in review: under React StrictMode the reused canvas came back with a lost context and the shader never compiled; each mount now creates its own canvas. **Verified:** the build is clean; the shader compiles and renders in the browser (rendered off-screen at 1000×116 and 375×98 and inspected); the live component drew on desktop. **Not verified:** frame rate on a real phone.

**Verified:** `vite build` clean. Ran locally against a throwaway DB copy, COROS polling off: public `/deals`, Home, Training and Shoes at 1024 px and 375 px, light theme on Home. 0 console errors. **Not verified:** an installed iPhone PWA, and lint (no working ESLint config in the frontend).

Commits on branch `horizon-reskin`, prefix `redesign:`. Not pushed; no PR yet.

---

## Dark theme lifted a step — 2026-10-16

The runner wasn't getting used to the near-black dark theme. Frontend only, tokens only. Decision: `design_decisions.md` E21.

**[CHANGED] Dark tokens (`index.css` `:root`)** — the ground, panels, rails, surfaces and raised fills move from near-black to a dim slate, in the same hue family and depth order. `--muted-foreground` and `--faint` are re-tuned so they still clear 4.5:1 on the lighter surfaces. Panel glow, drop shadows and grain are softened. The light theme is untouched.

**[CHANGED] Browser chrome** — the `theme-color` meta (`index.html`), the dark value in `lib/theme.js` and the PWA manifest colours (`vite.config.js`) now use the new ground `#131a29`. The app icons are unchanged.

**Verified:** Home and Training at 1280 px; Shoes at 380 px; 0 console errors; `vite build` clean. Ran against a throwaway DB copy (COROS polling off). An installed iOS PWA keeps the old splash and status-bar colour until it is reinstalled.

---

## Champs Sports: production row never reached its scraper — 2026-10-15

Production's Retailers page showed Champs Sports as Active, scraped "14m ago", 0 products. `scrape_health` showed the real state: run 940 for retailer **id 20 "Champs Sports"** (`https://www.champssports.ca/`) ended `error`, with "No scraper implemented for Champs Sports" once per watched shoe (49), and the row was in `needs_onboarding`. The bespoke scraper is keyed `"Champs Sports Canada"`, the name of the row inserted into the local DB when it was built, while production's row was added through the UI under a different name. `registry` looks bespoke scrapers up by exact name only, so the production row never reached the scraper. The site itself is fine: there is no bot wall, and a live search returned Vomero 18 men's tiles at $129.99 (original $190).

**[CHANGED] `registry.bespoke_class_for` — bespoke lookup by name, then by host.** The host comes from each subclass's own `base_url` (`www.` and the trailing slash are ignored), so the scraper file stays the one place it is written. `get_scraper`, `build_registry` (now walks every DB row, not only shopify/algolia) and `onboarding._has_working_scraper` all use it. A row whose name doesn't match a key but whose host does now gets the scraper and leaves the onboarding queue. No DB change; the production row keeps its name.

**[VERIFIED]** Two new tests in `tests/test_champs_sports.py`: production's exact row resolves in `get_scraper`, `build_registry` and onboarding, and an unknown host (footlocker.ca) does not match. Live dry run through `get_scraper(Retailer(name="Champs Sports", base_url="https://www.champssports.ca/"))`: 4 Vomero 18 results, and the product page parses at $129.99 / $190.00, in stock, sizes 8–13. Full suite 947 → 949 passed + 1 skipped. **Not verified:** a production scrape, which needs this branch deployed.

## R9 — public deals page for the run club + sign out everywhere — 2026-10-15

The runner wants to share `anton.musasouled.com/deals` with the run club ("Musa's picks"). That makes the deals list Anton's first deliberately public data surface, so the security work was built first and the page last. Branch `r9-public-deals`, one commit per task. Built by subagents and reviewed here before each commit. Decision: `design_decisions.md` E20. Roadmap §R9.

**[ADDED] R9.1 — gate regression test + limiter cap.** `tests/test_public_surface.py` pins `PUBLIC_PATHS` to a literal set and walks every registered route (API, plain, the `/mcp` mount, OAuth), asserting a logged-out request gets 401 for everything outside the set. It found no hole on today's code; it is a ratchet. `KeyedRateLimiter` gets `max_keys` (default 10 000, `RATE_LIMIT_MAX_KEYS`): at the cap it evicts only buckets that have refilled to full, so a throttled IP is never reset. The cap is soft (a new key is admitted with a WARNING if every bucket is throttled).

**[ADDED] R9.2 — sign out everywhere.** `services/auth_admin.py` ends all browser sessions, all OAuth tokens and pending auth codes (named bearer tokens are untouched). `POST /api/auth/sign-out-everywhere` (cookie-authenticated, so the Origin CSRF check applies) and `GET /api/auth/security` (counts only: signed-in devices, connector connected or not). CLI fallback `python -m app.scripts.sign_out_everywhere`. Settings → Security sub-page with a confirmation dialog. **Automatic on password change:** at boot `check_password_rotation` compares a scrypt-salted fingerprint of `ANTON_LOGIN_PASSWORD` with `AppSettings["login_password_fingerprint"]` and signs everyone out on a mismatch (first boot stores without purging; a malformed stored value counts as a change). scrypt rather than SHA-256 because Litestream replicates the DB to B2. Deliberately not exposed on MCP (a documented exception to REST/MCP parity). The password stays in env.

**[ADDED] R9.3 — `GET /api/public/deals`.** New `routers/public.py`, exact path added to `PUBLIC_PATHS`. `PublicDeal` is built field by field, never `from_attributes`; no `notes`, `target_price`, `size_fit` or watchlist data. No query parameters, `public_limiter` 60/min per IP (`PUBLIC_RATE_LIMIT_PER_MINUTE` / `PUBLIC_RATE_LIMIT_BURST`), `Cache-Control: public, max-age=300`, `checked_at` = latest successful `ScrapeRun.finished_at`. Backed by `deals.list_public_deals`, a projection over the existing deal list.

**[ADDED] R9.4 — public "Musa's picks" page.** `AuthGate` has one public branch: logged-out `/deals` renders `PublicDeals` in a standalone shell (no nav, chat drawer or scrape button); anywhere else logged-out still shows the login. It uses only `usePublicDeals`, a read-only `PublicDealSheet` (not `DealDetailModal`, which loads authed price history and carries write controls), and `ShoeProductCard` through an adapter. Filters are derived from the payload. Signing in from the page lands on Home. Logged-in `/deals` is unchanged.

**[ADDED] R9.5 (code half) — edge hardening.** `deploy/Caddyfile`: `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options DENY`, `X-Robots-Tag: noindex, nofollow`, `Permissions-Policy`, and a `Content-Security-Policy-Report-Only` header (to be switched to enforcing after a clean week). `frontend/public/robots.txt` disallows all. A global login-failure ceiling of 50 wrong passwords per hour across all IPs (`LOGIN_GLOBAL_FAILURE_LIMIT_PER_HOUR`) on both password endpoints (`POST /api/auth/session` and `/oauth/login`); only wrong passwords spend it, and it is checked before and spent after the password compare, so it is a soft ceiling.

**[CHANGED] Caddyfile `@backend` matcher** now lists `/.well-known/oauth-protected-resource`, which was public in the backend but would have fallen through to the SPA from the repo template. The live server file may already differ (the connector works in production), so it must be reconciled by hand.

**[CHANGED] Docs (R9.6).** `design_decisions.md` E20; `architecture.md` §11 gains the public tier and the leaked-password playbook; `CLAUDE.md` §1 drops the stale "no auth by explicit deferral" phrasing and §14 gains INV-10 (public surface is a pinned allowlist); roadmap, `project_state.md`.

**[VERIFIED]**
- **Backend suite: 947 passed, 1 skipped** (was 900 + 1 skipped). New modules: `test_public_surface` (2), `test_public_deals` (10, including the leak test), `test_sign_out_everywhere` (11), `test_password_rotation` (11), `test_login_global_ceiling` (6), plus additions to `test_rate_limit`.
- `vite build` clean.
- **Live preview pass** on an isolated copy of the DB, desktop and 380 px: logged-out `/deals` made only the `/api/auth/session` probe and `/api/public/deals` (0 401s, 0 console errors); the detail sheet opens; signing in from the page lands on Home; logged-in `/deals` is unchanged; the Security card shows the counts; Sign out everywhere end to end emptied the `sessions` table and returned to the login screen with 0 console errors.

**[BLOCKED] Not verified / human steps (R9.5 go-live).** The Caddyfile has **not** been validated (no `caddy` or docker locally), and CI has not run (the PR is not open yet). Still to do before the link is shared:
1. On the server, `caddy validate`, and reconcile `/etc/caddy/Caddyfile` with the repo copy (especially the protected-resource matcher); `caddy reload`.
2. Deploy backend and `dist/`.
3. Rotate `ANTON_LOGIN_PASSWORD` to a 5+ word passphrase and run `docker compose up -d --force-recreate`. This exercises the automatic purge end to end; expect to sign in again.
4. Reconnect the claude.ai connector.
5. Smoke test from a logged-out private window on cellular; `curl -I` for the headers; `curl https://anton.musasouled.com/api/owned-shoes/` returns 401; `/api/public/deals` carries no personal fields.
6. Share the link. Switch the CSP to enforcing after a clean week.

---

## Every-other-day production DB snapshots to the laptop — 2026-10-15

The runner wanted a backup today and an automatic one about every other day, and wasn't sure the earlier setup was still running. Ops only: no app code, schema or UI changes.

**Audit of what existed:**
- **Litestream (RA1.4) is running in production.** The runner checked `litestream snapshots` / `generations` on the host: daily snapshots 2026-10-02 → 2026-10-15, one generation, lag under 1 s.
- **Nothing ran on the laptop.** There was no Anton cron or launchd job, and `pull-snapshot.sh` had never been run (`~/anton-data-mirror/` doesn't exist).
- **`~/anton-data/shoe_deals.db` is a stale dev copy, not production.** Its newest run is 2026-07-16 (945 activities, against 1,020 in production).

**[ADDED] `deploy/backup-prod.sh`** — runs `sqlite3 .backup` inside the production container over SSH (the host has no sqlite3), streams the copy back, then checks it with `integrity_check` and an activities count > 0 before keeping it as `~/anton-data/backups/shoe_deals.db.<date>-prod-auto.bak`. It keeps the newest 15 auto snapshots (about 30 days) and never touches manual `.bak` files. It skips the run if the newest snapshot is under 44 h old, which makes a daily trigger run every other day and still catch up after sleep. A failure posts a macOS notification. It only reads production: no second app process (INV-9).

**[ADDED] `deploy/com.anton.prod-backup.plist`** — launchd template (daily 09:30, `ANTON_BACKUP_HOST=anton`). Installed as `~/Library/LaunchAgents/com.anton.prod-backup.plist`, running a copy at `~/anton-data/bin/backup-prod.sh` so a branch checkout can't break the job.

**Why alongside Litestream:** restoring from Litestream needs B2 credentials and the litestream binary, and anything older than 14 days is gone. The laptop copies are plain SQLite files that last longer.

**[VERIFIED]**
- **Today's production snapshot** `shoe_deals.db.2026-10-15-prod-auto.bak` (39 MB): integrity ok, and activities 1,020, shoe_runs 753 and owned_shoes 24 match live production. Newest run 2026-10-11, 10,115.53 km, alembic `e4f5a6b7c8d9`.
- **Local dev DB snapshot** `backups/shoe_deals.db.2026-10-15-snapshot.bak`: integrity ok, and all 26 tables' counts match the source.
- **Script behaviour** (against a fake ssh): retention pruned 17 files to 15 and left a manual `.bak` alone; a second run skipped; an SSH failure and a corrupt payload each failed loudly with no `.partial` left behind.
- **launchd:** the agent loaded and a kickstart run exited 0 (a correct skip). A one-shot launchd job confirmed SSH to `anton` works from the launchd context (key in the keychain).
- No backend tests touched.

---

## Son of Anton trigger tucks away over controls — 2026-10-15

The floating "Son of Anton" pill covered row controls near the bottom-right (e.g. a retailer's enable switch and its tag/edit/delete icons). Frontend only.

**[CHANGED] `ChatDrawer.jsx` trigger** — on desktop mouse input (`hover: hover` + `pointer: fine`, md+), when the pointer comes within 16 px of the pill *and* the element under the pointer (looking through the pill via `elementsFromPoint`) is actionable, the pill shrinks to its icon and slides into the bottom-right corner gutter (page padding, not content). Hovering the tucked icon keeps it tucked so it can be clicked to open the drawer. Moving away restores the full pill. Pointer moves are rAF-throttled. Touch and phones are unaffected because the trigger is md+ only.

**[FIXED] Toast container swallowed corner clicks (`ui/toast.jsx`)** — the always-mounted, empty toast stack (a `p-4` strip at z-100 in the bottom-right) intercepted pointer events, including the bottom of the chat pill. It is now `pointer-events-none`; the toasts already opt back in.

**Verified:** at 1280 px on Shoes (card under the pill) and Settings › Retailers (switch row under the pill), the pill tucks, the controls are exposed, the tucked icon opens the drawer, and the pill restores when the pointer leaves. 0 console errors; `vite build` clean. Ran against a throwaway DB copy (COROS polling off).

---

## Light theme toggle for the Signal design — 2026-10-15

The runner asked for a light version of the new look, with dark as the default. Frontend only; no backend or test changes. Decision: `design_decisions.md` E19.

**[ADDED] Light token set (`index.css` `:root[data-theme='light']`)** — paper ground, white panels, deeper signal blue, and status and chart hues darkened for contrast on white. Every other part of the design is unchanged.

**[ADDED] Theme toggle** — `lib/theme.js` (storage and apply), `hooks/useTheme.js` (state shared by every toggle), and `ThemeToggle` in `Layout.jsx`: a row above Settings in the sidebar and a sun/moon icon in the phone header. `index.html` applies a stored light choice before first paint and switches iOS `theme-color` and the status-bar style.

**[CHANGED] Hard-coded colours became tokens** — the panel glow and shadow, glass bars, placeholder stripes, scrollbar, selection and chart-dot glow in `index.css`. Also the shadows in the dialog, select, dropdown, toast and chart tooltip, and the drawer and sheet scrims (`ChatDrawer`, `ChatPage`). The Home iridescence blend and opacity are now tokens too: screen in dark, multiply in light.

**[VERIFIED]** `vite build` clean, 0 console errors. Checked against a copy of the live DB on a side port (COROS poll off):
- Light at 1280 px: Home, Training, Deals and Shoes.
- Light at 380 px: Home, Son of Anton and the Add-shoe dialog.
- Dark at 380 px after toggling back: unchanged.
- The choice survives full reloads.

**Not verified:** the iOS standalone status bar after a theme change, which needs a device.

---

## Champs Sports Canada scraper — 2026-10-15

Probe-then-build for a new retailer (S05 add-retailer). Suite 900 passed + 1 skipped. Branch `redesign-template`, committed as `8060dc4`.

**[ADDED] `backend/app/scrapers/champs_sports.py` — `ChampsSportsScraper`, bespoke, registered as `Champs Sports Canada`**
- Probe: not Shopify (`/products.json` is HTML) and no Algolia, so bespoke. Search `/en/search?query=` is server-rendered: `ProductCardV3` tiles carry the name (`data-productcard` JSON), URL and price in HTML. PDP carries a `ProductGroup` `productLdJson` (colourway variants) and `Size: X` buttons in `ProductDetailsSizesV3`; disabled size buttons count as sold out.
- Pagination is off-limits: robots.txt disallows `*currentPage=*`, so page 1 only. Model matching is whole-word, numbers included (`Pegasus 4` ≠ `Pegasus 42`), brand verified from the listing name.
- Women's listings are excluded unless the watched model says women: a women's price is not a men's deal and would otherwise win the cheapest-offer read.
- Sale blocks: current = min of the two `$` amounts, original = max, so markup order does not matter.
- Live check: "Nike Pegasus 42" → 5 men's hits, one sale (159.99 vs 180.00); its PDP returned 9 sizes, `in_stock` True. Models not stocked (Pegasus 41, Ghost 16, Ultraboost) return 0 matches, not false prices.
- Tests: `tests/test_champs_sports.py` — name rules, price shapes, registry and onboarding exclusion. No DOM fixtures (CLAUDE.md §10).

**[ADDED] Retailer row `Champs Sports Canada` (id 17)** — `platform=custom`, `is_active=1`, `scraping_enabled=1`. Inserted through the app's ORM against the live DB; `~/anton-data/shoe_deals.db.bak-champs-sports` is the pre-insert backup. The running API is not restarted: the bespoke registry is read at import, so the first real scrape needs a backend restart.

**[CHANGED] `registry.py` — `Champs Sports Canada` added to `BESPOKE_SCRAPERS`. `architecture.md` §10 Retailer Status table gets a Champs row.**


**[VERIFIED]** pytest 900 passed + 1 skipped. `get_scraper(row)` resolves to `ChampsSportsScraper`. Live search and PDP parse checked by hand (above). **Not verified:** a full scheduled scrape end to end and a qualifying deal written to the DB — needs a backend restart.

---

## PWA: cached reads and sign-in survive a server outage (E11 amendment) — 2026-10-15

Fixes the "[FOUND, not fixed]" item from the Signal follow-up below. Frontend only, no migration, no API change. Backend suite untouched (no backend change).

**[CHANGED] Service worker (`vite.config.js`):** the `anton-api-reads` NetworkFirst rule treats a 5xx like a network failure and serves the last cached 200, marked `X-Anton-Cache-Fallback: 1`. With nothing cached, the original 5xx passes through. 401/4xx are never replaced by the cache.
**[CHANGED] `AuthGate`:** a session probe that fails with a 5xx or no response keeps the user signed in (it was offline-only), so a reload during a deploy restart no longer drops to login. A 4xx, or a logged-out 200, still shows login.
**[CHANGED] Offline banner:** `useOnline` reports `online | offline | unreachable` (`/health` ≥ 500 = unreachable). `OfflineIndicator` shows "Can't reach Anton — showing last synced data…" for the new state. api.js hints a re-probe on cache-fallback reads and 5xx/no-response failures, so the banner appears mid-session. While it shows, `/health` is re-probed every 30 s so the banner clears by itself. Writes are still online-only, never queued (E11).

**[VERIFIED]** `npm run build` clean, and `dist/sw.js` contains the plugins. `vite preview` of `dist/` proxying `/api` and `/health` (as Caddy does) to a backend on a DB copy. Pages loaded, then the backend stopped (the preview proxy answers 500). Cached reads came back 200 with the fallback header, an uncached read got the real 500, and `/api/auth/session` was 500 and uncached. A reload of Shoes and Home stayed signed in and rendered cached data under the new banner, at desktop and 380 px. A client-side tab switch raised the banner mid-session. With the backend restarted, the banner cleared, and a cookie-less read returned 401 despite a cached 200. Console errors were only the expected failed-resource lines while the backend was down.

---


---

## "Signal" redesign — the template's design language across the whole app — 2026-10-15

Branch `redesign-template` (off `main`). Frontend only, no migration, no API change. Suite unchanged at 892 passed + 1 skipped. `vite build` clean. Decision: design_decisions E18 (supersedes the "Velocity" look).

**[CHANGED] Design system, extracted from `frontend/template/redesign-template.html` (the runner's pinned visual source)**
- Tokens (`index.css`): ink ground `#070a13` with ink-2/ink-3 layers, near-black panels (`#05070d`), blue-alpha hairlines, one signal-blue accent (`#8db5ff`, deep `#2b56c9`). Green, amber and red now mean only ok/warn/alert. Strava orange stays as the third-party exception. Retailer chart series re-picked so none collides with the signal blue. `color-scheme: dark`, themed selection, caret and scrollbars.
- Type: Bricolage Grotesque light for display and figures (kept under the `heading` Tailwind key), Hanken Grotesk for body, IBM Plex Mono for labels, units and dates (tabular). Archivo and JetBrains Mono dropped.
- Components: `.panel` (glow rising from behind the top edge, brighter on hover), `.btn-lit` (the template's lit primary pill), `.label-mono`, `.live-dot`, `.grain`, `.glass-bar`, plus the one easing (`ease-signal`) and a `tick-fade` animation.
- Primitives: every Button is a pill (`default` = lit pill, new `signal` outline variant), Badge is a mono tag in its own hue, Inputs, Select, Textarea, Dialog, Switch, Table, Toast and Dropdown restyled.

**[CHANGED] Shell and pages (navigation model unchanged, by choice)**
- Sidebar and phone tab bar kept (E14) and restyled: active row as a raised ink pill with a lit dot, tab bar with a signal filament, glass bars, grain. The sidebar scrape dot is static and coloured by freshness (green ≤ 48 h, amber older).
- `PageHeader`: light display title, mono count, new `meta` line. The mono eyebrow above titles is removed (it repeated the title).
- Home: a header band with today's date, and the WebGL iridescence (`components/layout/Iridescence.jsx`; CSS fallback; DPR- and fps-capped on phones; pauses off-screen; one still frame under reduced motion; full teardown on unmount). Rows inside panels are hairline-divided rather than nested cards; meters are 3 px hairlines.
- Sweep over every page: about 55 heading call sites moved to the display or sans-semibold voice, tracked micro-labels to mono, raw `bg-card` panels to `.panel`, solid primary buttons to the lit pill, brand labels moved from above product names to a mono line beneath. Product photos sit on the `--photo` backdrop once loaded (`:has(> img)`); stripes stay for empty slots.
- Chat: the bouncing "thinking" dots became a tick-fade. Settings sub-nav is a segmented pill strip (active tab scrolled into view on phones).

**[VERIFIED]**
- `vite build` clean. Backend suite 892 passed, 1 skipped (no backend change).
- Browser pass on an isolated preview: a DB copy, a throwaway login, the COROS poller off, and no COROS key. Desktop 1440 and phone 380 on Home, Training, Shoes, Shoe detail (with the Log run dialog), Deals, Son of Anton and Settings → Sync. Every API call returned 200; no new console errors.
- An independent design review ran twice. First verdict: fix (8 items). Second: 5 resolved; grain, the page meta lines, the edge fade and two regressions (a rounded divider, a duplicated figure) were partial. Those were then fixed and checked in the browser, but not re-reviewed. Still open from the review's "ceiling" list: Training's stat tiles stay boxed rather than open `.stat` figures, and only Home and Shoe rotation carry a meta line.

**[BLOCKED / human]** On-device check on the installed iPhone PWA: iridescence battery and frame rate, glass bars, notch inset.

**Follow-up, same day (runner's review of the PR)**
- **[CHANGED] Training stats as open figures:** the four boxed tiles became the template's `.stat` (a rule on top, a weight-200 display figure, the unit in signal, the label beneath). Fitness and Predictions became hairline-divided KPI rows (template `.kpis`) rather than nested tiles.
- **[CHANGED] One retirement pipeline on Home, Shoes and `/shoes/pipeline`:** the same component (`components/shoes/RetirementPipeline.jsx`), the same title ("Retirement pipeline"; Home's "Rotation alerts" is retired), the same two-row, two-type preview (`lib/pipeline`), and the same row details (thumbnail, % badge, hairline meter, km / limit, forecast, replacement-deals pill). `/api/home`'s `shoe_alerts` gained `shoe_type` and `image_url` (own photo, else the scraped match per shoe), so Home picks the same two shoes and thumbnails as Shoes. Test `test_shoe_alerts_carry_type_and_image_for_the_shared_pipeline`. `/api/home` warm median 68.5 → 74 ms on a DB copy (budget 200 ms). The per-shoe image query beats the bulk pass for a handful of shoes (≈10 ms vs ≈100 ms each, commented). `MileageProgressBar` is now the template's 3 px hairline.
- **[ADDED] Chart kit (`components/charts/signal.jsx`):** the template's chart language for recharts. Hairline grid, mono axes, a signal line over a gradient area, dashed threshold markers with mono labels, mono legends with drawn swatches, and a glowing endpoint that pulses only when the point is still live (the current week or month). Applied to Volume, Load, Form, the VO₂ sparkline, shoe Wear (the mileage limit as the alert threshold) and Price history. Prices are now drawn as steps: a smoothed curve invented dips that never happened. MSRP and Target labels sit on opposite sides so equal values never overprint.
- **[CHANGED] PWA:** the home-screen and favicon icons are redrawn in Signal (ink tile, glow from the top edge, the mark in signal blue) and regenerated with `npm run generate-pwa-assets`. Google Fonts are now cached offline (Workbox recipe: stylesheet StaleWhileRevalidate, files CacheFirst for a year), so the display face survives offline.
- **[VERIFIED]** Backend suite 893 passed, 1 skipped (+1). `vite build` clean. Production preview (`vite preview` of `dist/`): service worker activated and controlling, manifest and theme `#070a13`, precache plus `anton-api-reads` and both font caches populated, cached reads present (200) for the offline path. Browser pass at desktop and 375 px on Home, Shoes, Training, Shoe detail and Deal detail. The only console error came from the window when the API was stopped on purpose.
- **[FOUND, not fixed — existing behaviour]** With the phone online but the server down (deploy, crash), the proxy returns 5xx. Workbox's NetworkFirst treats that as a network success and returns the error, not the cached read. On reload, AuthGate's session check fails and shows the login screen. True offline (airplane mode) works as designed. Proposed as its own change.

---

## Phone performance batch + debt (ShoeRun proxies, MCP loopback, lint) — 2026-10-10

Branch `perf-debt`, eight commits (`542b2d0` through `60214f1`). One additive migration (`e4f5a6b7c8d9`, indexes only). Suite 878 → 892 passed + 1 skipped, stable across two runs. `vite build` clean. Decisions: design_decisions B5 superseded, C14 added.

**[PERF] Phone performance (roadmap follow-ups from the PWA UI pass)**
- **Watchlist in SQL:** `services/watchlist.build_watchlist` reduces price history with row_number windows, selecting columns only, then joins back for the payload. Migration `e4f5a6b7c8d9` adds `ix_price_records_shoe_price_id` (shoe_id, price, id) and `ix_price_records_shoe_retailer_scraped_id` (shoe_id, retailer_id, scraped_at, id). Parity on a copy of the live DB: 0 mismatches over 51 entries. Service time ~2.4 s → ~0.16 s warm; 211 ms browser round trip. Four tie-rule tests. The "labelled O(N)" in-Python pass is gone.
- **Lazy routes:** route pages are lazy-loaded (Home stays eager). `Layout.jsx` wraps `<Outlet />` in Suspense. `components/lazyPage.js` reloads once on a stale chunk after a deploy (sessionStorage guard, no loop). Entry chunk 1,193 kB → 534 kB (gzip 345 → 168 kB).
- **Caddy compression:** `deploy/Caddyfile` adds `encode zstd gzip` with an explicit content-type matcher that excludes `text/event-stream`, so chat SSE is never buffered.
- **Refresh on resume:** `hooks/useResumeRefresh.js` refetches active stale queries after 5+ min hidden and online. Deliberately not `refetchOnWindowFocus` (the iOS request storm).
- **Phone scroll S5/S11/S15:** retailer health collapsed on phones unless a retailer needs attention (always open md+); Now-strip charts 64 px on phones, footers kept (B20 labels); Home alerts one row.
- **Shoes page:** single-shoe type groups take one column of an outer grid, so they pack side by side instead of leaving half-empty rows.

**[REMOVED] ShoeRun property proxies (B5 superseded)**
- The `ShoeRun` run-field proxies are deleted. Readers use `shoe_run.activity.<field>`, and the run payload comes from one projection, `rotation.shoe_run_payload`.
- Parity on a DB copy for REST, MCP and resource run output: 0 mismatches. Tests assert no proxies remain and that the run list is one statement.
- The silent `filter()` trap and the N+1 risk are gone from the model. Eager-loading still matters for list seams (CLAUDE.md §6 updated).

**[CHANGED] Son of Anton reaches Anton's MCP server in-process (C14)**
- By default, chat connects to the app's own MCP server through an in-memory session (`mcp.shared.memory.create_connected_server_and_client_session` + `ClientSessionGroup.connect_with_session`). No port, no bind address, no bearer on the path.
- `ANTON_MCP_TRANSPORT=http` keeps the old loopback (`MCP_SERVER_URL` + the `loopback` bearer). The HTTP `/mcp` still serves Claude Desktop and claude.ai.
- Why: with HTTP loopback, a bind or port change, or a dropped bearer, silently stripped every assistant tool. In-process removes that failure mode.
- No tool reads HTTP request or auth context, so in-process behaves the same.
- Eight new tests: connects with no secret and no port; a real tool call; the http path still sends the bearer; a connection failure is logged and skipped; no leaked tasks on exit, exception or cancel. Known pre-existing: errors raised inside the block surface wrapped in an anyio `ExceptionGroup`.

**[CHANGED] Lint**
- pyflakes is clean except one deliberate `noqa` (`OAuthAuthorizationServerProvider` documents the protocol). Dead `bar` line removed from the shoe detail resource.

**Still accepted debt:** long synchronous scrape requests hold a request and a DB session for minutes (named in project_state §7).

**[VERIFIED]**
- Backend suite: 892 passed, 1 skipped (twice).
- `vite build` clean.
- Browser pass at 375 px and desktop on a DB copy: Shoes packing, Home alerts, Settings Sync collapse with aria, Now charts at 64 px, no horizontal scroll, 0 console errors. Runs REST shape unchanged.

**Server steps (human):**
1. Deploy `main` (or this branch once merged). The migration `e4f5a6b7c8d9` runs on start and only adds indexes.
2. Caddy is live at `/etc/caddy/Caddyfile`, not the repo copy. Run `caddy validate --config /etc/caddy/Caddyfile`, then `caddy reload --config /etc/caddy/Caddyfile`. Confirm chat still streams on the installed iPhone PWA (no buffering).
3. Check the Settings Sync card collapse and the Now charts on a real phone.

---

## Heat analysis + one parked list — 2026-10-10

Docs only; no code, no migration. The analysis was read-only on a copy of the July DB. Decision: the external weather lookup stays parked (design_decisions B23 follow-up).

**[ADDED] Heat analysis (roadmap §R5.4.2 gate)**
- 215 activities carry weather, 172 are runs, 111 are steady runs (form-trend filter).
- Raw medians dip at ≥ 26 °C (1.329 m/beat vs 1.414–1.426 at 18–26 °C, n = 22), but the dip does not survive controls: hot runs vs cooler runs within ±14 days are −0.3 %; a fit on temperature + time trend + distance gives −0.3 % per 10 °C (inside noise; humidity adds nothing); within-month hot-vs-cool is +0.9 %.
- The raw dip is fitness, not heat: efficiency rose ~6 %/year, and every ≥ 26 °C run is from Jun/Aug/Sep 2025. Only a faint signal remains at feels-like ≥ 30 °C (1.329 vs ~1.40, n = 10).
- **Decision:** do not build the external lookup or heat-adjusted efficiency. Reopen only with a real hot-weather sample.

**[CHANGED] Roadmap and decisions**
- §R5.4.2: the gate is recorded as checked and not met, parked.
- New §Parked & gated list: 15 rows plus a declined note, indexing everything deliberately not built with its reopen trigger. Confirmed by the runner.
- B23: 2026-10-10 follow-up added.
- **[CHANGED]** Stale roadmap labels fixed: R2.2/R2.5/R2.6 marked done, RA2 done, RA3 clarified (CI exists, deploy job not built), R3/R4 headings no longer say parked, R5.6 marked as ongoing practice.
- project_state §11: the external weather lookup item now reads as parked.

---

## R5 open items — Bought it, location, archive weather, insights, archive tags — 2026-10-10

Branch `r5-open-items`, ten commits (`3b68edb` scoping through `ee01890` (UI), plus this docs commit). Three additive migrations (`b1c2d3e4f5a6`, `c2d3e4f5a6b7`, `d3e4f5a6b7c8`); the insights service and the archive-tag script add no schema. Decisions: design_decisions B21–B23. The server steps are in roadmap §R5.4.4 and project_state §11.

**[ADDED] R5.3 "Bought it" — purchase provenance (B21)**
- `owned_shoes.purchase_retailer` (String(100)) and `purchase_url` (Text): plain strings, no FK (B1 holds). Migration `b1c2d3e4f5a6`, no data movement.
- `services/purchase_draft.purchase_draft_from_deal` is read-only. `GET /api/deals/{id}/purchase-draft` and the MCP read tool `draft_purchase_from_deal` are both thin over it (REST == MCP).
- The deal sheet's "Bought it" opens the add-shoe form prefilled; every field stays editable. Then an optional "Stop watching?" prompt that defaults to keep. Only the explicit button calls the watchlist delete.
- Shoe detail reads "Bought for $X at <retailer>" with the link.
- **Roadmap correction:** no MCP tool creates an owned shoe (`add_shoe` is the watchlist), so the roadmap's "`add_shoe` accepts the new fields" was wrong. Saving happens in the app; Son of Anton can draft a purchase but cannot save one.

**[ADDED] R5.4.1 — run location (B22)**
- `start_lat`, `start_lng` rounded to 3 decimals (about 100 m, `utils/location.round_coord`) and `location_label` on `activities` and `pending_coros_runs`. Migration `c2d3e4f5a6b7`.
- COROS: the run list's `Location:` and `Start Coordinates:` lines are parsed with anchored regexes. An unparseable coordinates line is a `CorosContractError`, not a null. The rounded value is stored on the inbox row, and every confirm path carries it: the REST inbox confirm, and `coros.confirm_run`, which falls back to the pending row so MCP confirms get it too. No coordinate arguments were added to MCP tools.
- Archive: the R8.2 best-efforts scan reads the first valid fix from FIT (semicircles converted to degrees) or GPX and writes only `start_lat`/`start_lng` on the activity. It never writes distance, time, attribution or mileage (INV-1/INV-2 unchanged). Backfill: `python -m app.scripts.backfill_best_efforts --export-dir <export> --rescan`.
- Checked on real export files: starts in Montreal, Medellín and Abidjan.
- Privacy: nothing tracks a route. MCP outputs expose the label only. REST activity detail carries the coordinates for the UI.

**[ADDED] R5.4.2 — archive weather, free half (B23)**
- `weather_temp_c`, `apparent_temp_c`, `humidity_pct`, `wind_speed_m_s` on `activities`. Migration `d3e4f5a6b7c8` backfills strava rows from `raw_json`; the importer fills them on (re)import. Weather and location show on activity detail.
- Units checked on real values, not assumed: °C (−5.1 to 33.9), humidity a 0–1 fraction (stored ×100 as a percent), wind in m/s (max 8.6). The roadmap said km/h; the export is m/s, so the column is named to match.
- Reconciliation on a copy of the live DB: 215 rows with raw weather became 215 rows with typed weather (the July snapshot said 172). Downgrade and upgrade both clean.
- The external (Open-Meteo) lookup is still gated and not built.

**[ADDED] R5.5.1–R5.5.2 — shoe insights (read-only, no schema)**
- `services/insights.py`: steady-run performance per shoe and per model (reusing `training_trends.m_per_beat`; medians are None under `MIN_SHOE_STEADY_RUNS = 10`); wear curves (weekly and cumulative km); wear by type for retired shoes. The advisory `suggested_limit_km` appears once there are at least 3 retired pairs and is never written.
- `GET /api/insights/shoes/{id}`, `GET /api/insights/rotation`; MCP `get_shoe_insights`, `get_rotation_insights` over the same functions.
- Shoe page "How it runs" card. Real-data note: the daily trainers' 4 retired pairs have a median of 313 km against the 700 km default. That is probably incomplete mileage on old pairs, which is why the suggestion stays advisory. Pace by shoe mostly measures use, and the card says so.

**[ADDED] R5.5.3 — archive tags (dry run; not applied)**
- `services/archive_tags.py` and `python -m app.scripts.infer_archive_tags`. Dry run by default: per-tag counts, the race-PB impact computed inside a rolled-back savepoint, the steady-pool note, and every suggestion. `--apply` writes exactly the planned tags and never overwrites an existing tag.
- Dry run on a copy of the live DB: 181 of 689 untagged archive runs would get a tag (Easy 76, Long Run 67, Track 13, Race 12, Tempo 8, Intervals 5). It adds one race PB (half marathon 1:21:06, Two Oceans Half Marathon, 2025-04-06). 38 runs would leave the steady pool.
- The plan has a known false positive: "Half Marathon on a random Tuesday" is suggested as Race. The review step exists for this.
- **Not applied.** The runner applies it on the server after reviewing the output.

**[CHANGED] Docs:** roadmap R5 table and §R5.3–§R5.5 (status, the MCP correction, the R5.4.4 runbook); project_state §2, §3, §9, §11; design_decisions B21–B23; CLAUDE.md §14 (INV-1 sentence on the scan's write boundary; INV-7 clarification that location and weather are projections, not derived values).

**[VERIFIED]**
- Suite **825 → 878 passed + 1 skipped**.
- `vite build` clean.
- Desktop + 375 px browser pass of the Bought-it flow on a copy of the DB.
- Insights card (shoe 1, 12 steady runs; wear chart with limit line; type-wear suggestion) and activity location/weather line (activity 312): desktop + 375 px browser pass on a copy of the DB, no horizontal scroll, no new console errors.

---

## §7 debt phase — mcp_server/schemas split, one serialization system, typed scraper_config — 2026-10-10

Branch `debt-p1-p2`, eight commits (seven tasks + docs), merged as PR #64 (`4c73adb`) with both CI checks green. Decision recorded as design_decisions E17. No migration; two API shape changes (`LogRunResponse` gains `threshold_crossed`/`threshold_message`; `DealResponse.retailer` is the compact brief — the frontend reads only `name` and `active_promo_codes`).

**[CHANGED] `mcp_server.py` (3,063 lines) is now the package `backend/app/mcp_server/`**
- `_core.py` (FastMCP instance, allowed hosts, `get_session`), `_shared.py` (payload helpers and formatters), then `deals.py`, `shoes.py`, `coros.py`, `training.py`, `onboarding.py`. `__init__.py` re-exports `mcp` and every tool, resource and prompt, so `app.mcp_server.mcp` and all tool names are unchanged.
- Trap recorded in CLAUDE.md §6: tools open sessions through `_core.get_session()`, so tests must patch `app.mcp_server._core.get_session`; patching `app.mcp_server.get_session` silently does nothing. New tools go in the matching domain module.

**[CHANGED] `models/schemas.py` is now the package `backend/app/models/schemas/`**
- `_common`, `deals`, `rotation`, `training`, `chat`, `settings`, `watchlist`. `from app.models.schemas import X` still works. The watchlist schemas (`WatchlistItem`, `WatchlistDeal`, `LastSeenPrice`) moved out of `routers/watchlist.py` into `schemas/watchlist.py`.

**[CHANGED] One serialization system for the shared aggregates (§7 P1)**
- MCP owned shoes, runs, notes and watchlist entries render through `OwnedShoeResponse` (after `rotation.attach_computed_fields[_bulk]`), `ShoeRunResponse`, `ShoeNoteResponse` and `WatchlistItem`. MCP payloads are a superset of the old keys. `_deal_to_dict` stays a deliberate flat projection for LLMs (documented in the code).
- `PriceRecord.size_available` is documented as the scraper's in-stock flag, not legacy.

**[CHANGED] The 600/700/800 km nudge is computed once**
- `RunLogResult.threshold_crossed` / `threshold_message` come from `rotation.log_run` and `reassign_attribution`. REST `POST /api/owned-shoes/{id}/log-run` (`LogRunResponse`) now returns them, as do MCP `log_run_to_shoe`, `confirm_coros_run` and the COROS inbox confirm. The `sync_coros_runs` prompt renders the thresholds from `MILEAGE_THRESHOLDS`. The app's log-run toast shows the advisory.

**[CHANGED] Deal views embed a compact retailer brief, eager-loaded (§7 P2)**
- `DealResponse.retailer` is `DealRetailerBrief` (id, name, active_promo_codes) instead of the full `RetailerResponse`. `services/deals._deal_query` eager-loads shoe, retailer and promo codes.

**[ADDED] Typed `ScraperConfig` input schema (§7 P2)**
- Known keys typed, Algolia credentials all-or-nothing, extra keys allowed, stored as a plain dict via `as_stored()`. REST create/update/onboard return 422 on a bad config; MCP `onboard_retailer` returns `success: False`.

**[ADDED] Tests:** `tests/test_mcp_parity.py`, `tests/test_deal_queries.py`, `tests/test_scraper_config.py`.

**[CHANGED] Docs:** CLAUDE.md §3 tree and §6 trap; skills `add-mcp-tool`, `ai-agent`, `add-api-endpoint`, `add-database-model` and the `migrate` command point at the new module paths; `architecture.md`, `dependency_graph.md` and `domain_model.md` updated (the dependency_graph debt items 3, 4 and 6 are struck with a date); `project_state.md` §2, §7, §9, §11 refreshed.

**[BLOCKED / still open]** `ShoeRun` proxies (accepted bridge B5); the `MCP_SERVER_URL` loopback (needs a transport redesign, stays P2); long sync scrapes (accepted). New P3: one pre-existing pyflakes nit (unused `bar` in `mcp_server/shoes.py` `shoe_detail_resource`).

**[VERIFIED]**
- Suite **804 → 825 passed + 1 skipped**.
- MCP inventory unchanged by the split: 39 tools, 12 resources, 7 prompts.
- Deal list of 6 deals: 8 → 3 SQL statements (`tests/test_deal_queries.py`).
- All 13 live retailers' `scraper_config` values validate against `ScraperConfig`.
- `vite build` clean. No migration. The only UI change is a description line on the existing log-run success toast; it was not visually checked in a browser (desktop / 380 px) this session.

---

## P3 debt quick wins + housekeeping — 2026-10-10

**[REMOVED] Dead code** (project_state §7 P3, re-verified first):
- `backend/test_scraper.py` and `backend/view_db.py` (old manual scripts; `test_scraper.py` made live network calls and pytest collected its 2 functions) and their `.dockerignore` lines.
- `frontend/src/components/StatCard.jsx` (unreferenced).
- `GET /api/scrape/test/{the-last-hunt,altitude-sports,jd-sports}` — superseded by `POST /shoes/test`.
- `POST /api/admin/cleanup-kids-shoes` — the one-off from the D7 kids-filter fix (the base_scraper comment no longer points at it).
- `GET /api/dashboard/recent-deals|best-deals`, their `services/dashboard` functions and the `api.js` wrappers. Confirmed unused first: no page, hook, MCP tool or test called them. `/api/dashboard/stats` stays (SettingsSync).
- `deals.expires_at`: never set or read anywhere (645 deals, 0 non-null). Migration `ad1e2f3a4b5c` (batch mode, reversible); `DealResponse` loses the always-null field.

**[CHANGED] Logging and time** (§7 P3):
- `logging.basicConfig(level=INFO)` moves from an import side effect in `scrapers/base_scraper.py` to `main.py` (app assembly). Uvicorn configures only its own loggers, so removing it without a replacement would have silenced the app's INFO lines.
- `chat_service`: an unavailable MCP server is logged with `logger.warning`, not `print()`.
- `scrape_state`, the scraping router and the scraper error strings stamp timezone-aware UTC, matching `scrape_runner`'s `completed_at`. The naive ISO strings were read as local time by the browser (about 4 h off).
- `deal_alerts` keeps naive UTC on purpose (SQLite returns naive `detected_at`) via `datetime.now(timezone.utc).replace(tzinfo=None)` — same behaviour, no deprecated call.

**[CHANGED] Housekeeping**
- Pruned 17 merged remote branches (all merged into `main`; `soa-mobile-chat` confirmed patch-identical to PR #42 with `git cherry`) and 16 local ones. `main` is the only remote branch between PRs.
- `project_state.md` tidied: §1 focus line (the stale "Current Focus"), §2 rows for RA1.3 / RA1.4 / the documentation program (finished human steps, retired review docs), §6 and §7 updated, §10 branch note, and §11 rewritten as a short ordered list (the struck-through history stays in this changelog).

**[VERIFIED]**
- Suite **806 → 804 passed + 1 skipped**; the difference is exactly the two functions of the deleted `backend/test_scraper.py` (diffed collected test IDs before/after).
- Migration round-trip `upgrade → downgrade → upgrade` on a scratch copy of the dev DB: 645 deals kept at every step; the `deals` indexes and foreign keys are identical before and after. The real DB was not touched.
- `vite build` clean. No UI change, so no visual pass.

---

## Docs pruning — archive, spikes and READMEs removed — 2026-10-09

The runner asked for fewer, more important docs.

**[REMOVED]** `docs/archive/` (completed plans, the retired QUICKSTART/TROUBLESHOOTING, and the July `refactoring/` reviews), `docs/spikes/` (three spike reports), `frontend/README.md` and `backend/README.md` (both from Phase 2/3 and wrong about pages, endpoints and setup). All recoverable with `git show bce3c53:<path>`.

**[CHANGED] Kept what was still live before deleting:**
- `project_state.md` §7 is now the debt list. Every open item from the July `tech_debt`/`refactor`/`dead_code` reviews was re-checked against the code; still open: `mcp_server.py` size + second serializer set, `ShoeRun` proxies, the MCP loopback, `schemas.py` hygiene, untyped `scraper_config`, long sync scrapes, logging/`utcnow` strays, and a dead-code list. Six items turned out already fixed and are recorded as resolved.
- `design_decisions.md` E11 now carries the offline write-queue requirements that lived in the PWA plan's §6.
- Spike findings were already in `design_decisions.md` (B19, C11, C13) and the code docstrings; code comments now cite those instead of the report files.
- `CLAUDE.md` §3: new **Run locally** block (replaces the READMEs); new rule that plan docs and spike reports are deleted once they ship, with findings moved into `design_decisions.md`. Skills `debugging` and `add-frontend-page` and the `phase` command no longer point at archived files.
- History entries in `roadmap.md`, `design_decisions.md` and `project_state.md` name retired plans as "(retired)" instead of a path. This changelog's older entries are left as written.

Verified: no remaining reference to a deleted path outside this changelog; comment-only code edits, suite and build checked by CI.

---

## PWA UI pass — Training order, Shoes cleanup, responsiveness — 2026-10-09

The runner's 7-point list, orchestrated as 13 small tasks. Implementation was done by subagents (haiku/sonnet), and every diff was reviewed here before it was committed.

**[ADDED] Training sections are sortable and hideable; Trends is first** (`lib/trainingLayout.js`, `components/training/CustomizeSectionsDialog.jsx`)
- A header button opens "Customize Training": up/down arrows and a show/hide switch per section, Reset, and Save. The last visible section can't be hidden.
- The layout is saved server-side (`settings.get/set_training_layout`, `PUT /api/preferences/training-layout`, returned in `GET /api/preferences`), so phone and laptop match. The default order is Trends · Now · Races · Records · Fitness · Predictions · Activities.
- Adjacent cards pair up two per row on desktop. Unknown ids are rejected on write and dropped on read; missing ids are appended. No MCP counterpart (E16).

**[CHANGED] Shoes**
- Cards on `/shoes` are whole-card links; the Log run / Edit / Remove footer is gone.
- The retirement pipeline previews **two shoes of different types** (`lib/pipeline.js`, worst first), with "See all N →" leading to the new `/shoes/pipeline` page.
- ShoeDetail: Total runs, Avg pace and Avg HR sit on one line. **Edit** now holds the retirement limit (with the type recommendation and "Reset to N km"), a current-mileage correction and **Delete**.
  - The Adjust mileage button and dialog are removed. A changed mileage still goes through `adjust-mileage` (INV-1, journaled) and never through the PUT.

**[RESTORED] Editable retirement limit.** `d932e3b` (2026-10-08) was committed only on the local branch `ra-limit-editor` and never pushed or merged, which is why it "disappeared". Its backend was ported: `rotation.set_mileage_limit`, derived `recommended_limit_km`, `PUT mileage_limit: null` resets to the type default, and the MCP tool `set_shoe_mileage_limit`. Its UI was redone inside Edit.

**[PERF] "The page feels unresponsive."** A profiling pass on a live-DB copy found:
- `GET /api/owned-shoes/`: 47 queries and ~285–580 ms CPU (a 28k-row `LIKE` scan per shoe). Now `attach_computed_fields_bulk`: **4 queries, ~73 ms**.
- `unified_activities` loaded full ORM entities for 710 runs. It now loads columns only: **~65 → ~17 ms**, and the weekly summary went from ~87 to ~27 ms. Seam unchanged.
- Training made 2 redundant summary requests (~210 ms CPU); they're removed. The tiles now derive from the 365-day and 12-week queries.
- Range, date and min-distance inputs are debounced (400 ms). `keepPreviousData` stops the chart flashing a skeleton. Skeletons match the real heights. A failed summary now shows an error instead of "0.0 km".
- PWA cache:
  - A `buster` (git hash) keeps an old-shape cache from rehydrating after a deploy.
  - Persist throttle went from 1 s to 5 s, and the lifetime from 7 d to 24 h. Deals, prices and watchlist are no longer persisted.
  - `refetchOnReconnect: false` (iOS resume used to refetch every stale query at once).
  - SSE `/stream` is excluded from the SW cache.
  - ChatDrawer isn't mounted on phones.

**[CHANGED] Less phone scrolling** (scroll audit S1–S4, S6–S10, S12–S14, S16). These are mobile-first classes; sm+ is unchanged.
- Page headers: actions sit beside the title, no eyebrow on phones.
- Card padding is smaller.
- Two-row activity rows; three-across stat tiles on ActivityDetail, Fitness and the Home strip.
- Shorter Volume chart (160 px); Home shows 2 top deals.
- ShoeDetail: a smaller header image and an 8-run history page.
- Deals filters are two-column.

**[VERIFIED]**
- Suite **776 → 806 passed + 1 skipped**: `test_mileage_limit` +6, `test_training_layout` +21, `test_owned_shoes_bulk` +3, and `test_size_preference`'s exact-dict assertion now includes `training_layout`.
- Parity scripts on a live-DB copy: owned-shoes bulk vs per-shoe `MISMATCHES: 0`; `unified_activities` and the summary / records / trends / readiness / home responses are byte-identical before and after.
- `vite build` clean. Browser pass on a DB copy at 375 px and 1366 px, 0 console errors:
  - Training reorder + hide → saved → survives reload → Reset.
  - Pipeline preview picked Puma (tempo) + Neo Zen (daily) and skipped Neo Vista (tempo).
  - `/shoes/pipeline` → detail.
  - Edit set limit 800 + mileage 625 → journal note "Mileage manually adjusted from 619.7 km to 625.0 km."
  - No horizontal page scroll on 9 routes.
  - Not seen: Delete (only its confirm wiring was reviewed) and real iOS date-wheel behaviour.

**[NOT DONE] / follow-ups**
- Watchlist endpoint (~1.3 s CPU).
- Caddy `encode zstd gzip` + lazy routes (a 1.18 MB bundle).
- A refresh-on-resume handler.
- Scroll audit S5 (collapsed retailer health), S11 (NowStrip footers) and S15 (Home alert rows) were held back as medium risk.
- Shoes-page type groups with one shoe each leave half-empty rows on phones; worth a look.
- `ra-limit-editor` can be deleted once this merges.

---

## CI — GitHub Actions + a hermetic test env — 2026-10-09

**[ADDED]** `.github/workflows/ci.yml` (PR #57, merged): on every PR and every push to `main`, two parallel jobs.
- **`backend (pytest)`**: Python 3.11 to match the Dockerfile, `pip install -r requirements.txt`, `pytest -q`. No `.env`, no secrets, no Playwright browser install, since no test launches one.
- **`frontend (vite build)`**: Node 20, `npm ci`, `npm run build`. Lint is left out because ESLint isn't installed.
- No path filters, so the jobs can become required checks without leaving docs-only PRs pending.

**[FIXED]** The suite depended on test order and on a local `backend/.env`. `main.py` reads `ANTON_HOST_URL` at import to decide whether the OAuth routes exist, and `test_auth` imports the app before `test_oauth` sets it. Without a `.env`, `test_oauth::test_token_path_is_public` and `test_oauth_public_client::test_metadata_advertises_none_auth_method` failed. This is the "two oauth tests failed only inside the agents' worktrees" noted in the R8.4.3–R8.4.5 entry. `tests/conftest.py` now sets the OAuth env before anything is imported.

**[CHANGED]** Docs: CLAUDE.md §3 (folder map) + §10 + session checklist (CI is the gate; tests must not rely on a local `.env`); `design_decisions.md` **E15**; roadmap §RA3 D4 marked answered; `project_state.md` §2 + §11. Earlier the same evening: `project_state.md` refreshed for R6/R7/R8 (PR #56).

**[VERIFIED]**
- Copy of `backend/` with no `.env` and `ANTON_HOST_URL` unset: **2 failed, 774 passed** before the conftest fix, **776 passed + 1 skipped** after. Normal checkout with `.env`: **776 + 1 skipped**.
- First run on GitHub (PR #57): `backend (pytest)` ✅ 1m04s, `frontend (vite build)` ✅ 26s.

**[NOT DONE] / human steps**
- Make `backend (pytest)` and `frontend (vite build)` required status checks on `main` (Settings → Branches). Optionally re-enable "Allow auto-merge" afterwards; it is currently off for the repo.
- The `lint` script in `frontend/package.json` points at an ESLint that isn't installed. Either set ESLint up or remove the script.
- The laptop venv is Python 3.10.6, while production and CI run 3.11.

---

## R8.4.3–R8.4.5 — Form, readiness and the "Now" strip (R8 complete) — 2026-10-09

Built by three subagents (R8.4.3 and R8.4.4 in parallel worktrees, R8.4.5 after both merged), reviewed and merged here.

**[ADDED] R8.4.3 — "What's my form now?"** (`training_trends.form_trend`, on `GET /api/training/trends` as `form` and in `get_training_trends`)
- Efficiency = **metres per heartbeat** (distance ÷ (avg HR × moving minutes)), median over steady runs: untagged / Easy / Long Run, ≥ 5 km, HR present, elapsed ≤ 1.2× moving. Chosen over pace-in-an-HR-band on 384 steady runs: equal month-to-month noise (~2.9%), but the band dropped about half the runs and moved with the band edges; m per beat correlates 0.15 with avg HR vs. −0.76 for pace.
- Verdict: last 42 days vs. the 84 before. Above +3% **improving**, below −3% **slipping**, else **steady** (exactly ±3.0 is steady); fewer than 5 steady runs in either window → **not_enough_data**. Also: 12 monthly values (null below 4 steady runs), 90-day vs. all-time 5k/10k bests, and the fitness snapshots as a step series.
- The Best-efforts rule moved into `strava_stats.best_efforts_among`, shared by the Records card, the 90-day bests and readiness, so the three can't disagree. Records output unchanged.

**[ADDED] R8.4.4 — "Am I ready for race X?"** (`race_advisor.race_readiness`, `GET /api/races/readiness`, and `readiness` in `get_race_block_context`, which also takes `as_of`)
- Next race = soonest non-skipped race on or after `as_of`; a direct read, so no pruning side effect. No race → `has_race: false` and the card hides.
- Block: 16 / 12 / 10 / 8 calendar weeks ending in race week (marathon / half / 10k / 5k), read up to the day before the race. Chosen over "since the last race", which would cut a marathon build at its tune-up half.
- Checklist (met / not_met / info / n/a, each with its rule and numbers; never a score): weeks to go, peak week, longest run (target 32 / 18 / 15 / 10 km), long runs (≥ 28 / 16 / 12 / 8 km, 3 needed; exactly the threshold counts), key effort (best at ~half the race distance in the last 8 weeks vs. target pace; n/a without a target time).
- `personal_bests` gained `date_from`/`date_to` so recent efforts follow the Records rules. `race_block_context` now defaults to today in Toronto.

**[ADDED] R8.4.5 — the "Now" strip** (`components/training/NowStrip.jsx`, first on the Training page)
- Three cards — Load, Form, Next race — each an icon + verdict in words, a numbers line, one small chart and a quiet "Heuristic: …" note built from the response's thresholds. Load: 12 weekly bars with the 4-week average. Form: monthly m per beat, with gaps. Next race: the checklist. Stacked at 380 px; three columns on desktop, two when no race is planned.
- Empty states for no_baseline / not_enough_data, skeletons while loading, inline error with Try again.
- Predictions shows "as of"; Fitness gets a VO₂ max step sparkline once there are 2+ snapshots.
- Invalidations: race writes refresh trends (taper window); activity edits and COROS confirm refresh readiness; Sync now refreshes trends. Fixed a pre-existing gap: `useLogRun` and `useDeleteShoeRun` refreshed none of activities / training / readiness.

**[FIXED]** Fitness snapshot dates now read in Toronto everywhere (`fitness.captured_local_date`). Before, `form_trend` used Toronto while `race_advisor` and the `training://fitness` resource used the UTC date, so a 03:20 UTC reading showed on two different days.

**[DECIDED]** B20 — the "Now" answers are labelled heuristics computed at read time, with every threshold and the reason for it. Roadmap R8.4 ✅; **R8 complete**.

**[VERIFIED]**
- `test_form_trend.py` +35 (13 steady-filter edges, no-HR runs excluded, ±3.0 boundaries, outlier-proof median, 5-run minimum, window edges, months, 90-day edge, Records-card agreement, fitness dates, REST == MCP) and `test_race_readiness.py` +21 (no race hides, race selection incl. skipped / completed / race day, block edges, thresholds at exactly 28.0, key effort met / not met / n/a, no pruning side effect, REST == MCP). Suite **720 → 776 + 1 skipped** in the main checkout. Two oauth tests failed only inside the agents' worktrees (no `backend/.env` there) and pass here.
- Real archive (scratch copies; the real DB's alembic version `8b9c0d1e2f3a` and mtime unchanged):
  - **Form**, read on the 15th of each month: 2025 improving Mar–Jun and slipping Sep–Oct; 2026 improving in April before the Spring Half; steady +0.9% as of 2026-07-16.
  - **Best 10k**: 34:28 inside the Longueuil 10K is both the 90-day and the all-time best.
  - **Spring Half readiness, as of 2026-04-12**: longest run 34.0 km met, 33 long runs met, key 10k effort not met against a 3:47/km target.
  - **Beneva readiness**: longest 31.0 km (not met, target 32), 1 of 3 long runs ≥ 28 km. The copy's runs stop in July, so this is not this week's real picture.
- `vite build` clean. The strip was checked at desktop and 375 px in every reachable state on a date-shifted scratch copy: building, holding/easing, taper, no_baseline, steady, not_enough_data, readiness met / not met / hidden. No horizontal scroll and 0 console errors. Not seen on screen: improving / slipping (the data didn't produce them) and the in-card error state.

**[NOT DONE] / known**
- Where runs aren't scanned, the whole-run fallback can make an easy run the "recent best" (a 10k at ~9:00/km reads 160% off). Production runs are scanned by the R8.2 backfill and the COROS FIT scans, which removes most of this.
- `race_block_context.next_race` (through `list_races`) and `readiness.race` can name different races when the soonest one is skipped. Left as is.
- The readiness thresholds are judgment calls; the runner should look them over (B20).

---

## R8.4.2 — "Building or holding?" — load trend — 2026-10-09

**[ADDED]**
- **Service** `services/training_trends.load_trend(db, *, as_of)` (new module, read-only): last 7 days' km (ending `as_of`, inclusive) vs. the average week of the 28 days before.
  - Verdicts: **building** (ratio > 1.10), **holding** (0.90–1.10), **easing** (< 0.90), **taper** (easing with a still-planned race within 21 days, race day included — names the race), **no_baseline** (no running in the prior 28 days; ratio None).
  - Boundary decision: ratios are rounded to 2 dp before comparing, so 55/50 is 1.10, not 1.1000000000000001. Exactly **1.10 and 0.90 are holding**.
  - Thresholds are module constants with a why-comment and ride along in the response with `heuristic: true`, so every surface can label it.
  - Load is km, not COROS training load (10 runs have it); no tag is required. `as_of` defaults to today in Toronto. The taper race is a direct read of `planned_races`, not `races.list_races`, which prunes as a side effect.
- **REST + MCP:** `GET /api/training/trends?as_of=` → `{load: {...}}` (R8.4.3 adds `form` to the same envelope); MCP `get_training_trends(as_of)` over the same function (read-only, so no confirmation card).
- **Volume chart:** weekly buckets of `training_summary` carry `rolling_4wk_km` — the mean of the calendar week and the 3 before it, empty weeks as 0. It looks back 3 weeks past `date_from`, so a range that starts mid-week still gets true values. Weekly `get_training_summary` returns it too. `VolumeChart` draws it as a dashed muted line with a one-line key and a tooltip row; monthly has none.

**[VERIFIED]**
- `test_training_trends.py` new +21: the five boundary ratios (1.11 / 1.10 / 1.00 / 0.90 / 0.89), window edges (as_of, as_of−6, as_of−7, as_of−34 in; as_of−35 and as_of+1 out), non-runs ignored, no baseline, taper at day 21 and on race day, no taper at day 22 / past / skipped / completed, building near a race stays building, REST == MCP, bad date, rolling line with an empty week and a mid-week range start, monthly has no rolling value. Suite **699 → 720 + 1 skipped**.
- **Real archive** (a scratch copy of the dev DB; its last run is 2026-07-16): April–mid-May holding at 110–125 km weeks; late May easing after the Ottawa Marathon (not taper — it was never a planned race); late June → July building as volume returned. Over 52 Fridays: 22 building / 16 holding / 14 easing — the ±10% band isn't trigger-happy.
- `vite build` clean. Preview against the scratch copy: desktop and 375 px — dashed line sits behind the green series, key under the chart, tooltip "4-wk avg 105.8 km", Monthly shows no line or key, no horizontal scroll, 0 console errors. `/api/training/trends?as_of=2026-07-16` → building 1.28 (90.8 vs. 71.1 km).

**[NOT DONE]** The verdict has no card yet — it lands in R8.4.5's "Now" strip with the form and readiness answers. Known, pre-existing: the weekly chart skips weeks with no runs (no zero bucket), so a missed week narrows the x-axis rather than dipping to 0; the rolling line itself counts those weeks as 0.

---

## R8.4.1 — Fitness recorded automatically by the COROS sync — 2026-10-09

**[ADDED] COROS fitness snapshots without a Claude session (runner's call: same sync as runs, no confirmation).**
- **Parser** `coros_mcp_client.parse_fitness_overview` + `CorosMcpClient.fitness_overview()` → `queryFitnessAssessmentOverview` (no arguments). Anchored per-line regexes, pinned by `tests/fixtures/coros/fitness_overview.json` (the spike's live capture). A missing line is None; a garbled present line (`--`, `/mi`, out-of-bounds pace, a reworded duration) or an unknown header is a `CorosContractError`. Prediction keys match the July snapshot and `PredictionsCard`.
- **Service** `fitness.record_if_changed`: appends through `record_snapshot` only when the reading differs from the newest row; an all-empty reading writes nothing; a dropped metric is a change stored as None.
- **Poll tick** `coros_poller._sync_fitness`, after a clean poll and before the best-effort scan. Fetches when the tick queued a new run, on **Sync now**, or on the first tick of a Toronto day (in-memory "checked today", INV-9). Failures are logged and never fail the poll; an auth failure marks `reauth_required`. `TickResult.fitness_recorded` → `POST /api/coros/sync` returns `fitness_recorded`.
- **Frontend:** `useSyncCoros` also invalidates the fitness query, so the card refreshes after Sync now.
- **Son of Anton / Claude can sync too:** new MCP tool `sync_coros_now` (async, `run_tick(trigger="manual")` in a worker thread) — REST/MCP parity with `POST /api/coros/sync`, which had no MCP twin. Returns queued/pending counts, `fitness_recorded` and the latest snapshot. Exempt from confirmation cards via `chat_proposals.NO_CONFIRM_TOOLS` (it never logs a run; runs still go through `confirm_coros_run` cards). Before this, Son of Anton couldn't refresh fitness: it only reaches Anton's MCP server, which had no sync tool, and `record_athlete_metrics` told the model "Anton cannot fetch these itself". That docstring, the `sync_fitness` prompt (now: call `sync_coros_now`; the connector + confirm steps are the fallback) and the `training://fitness` empty-state text are corrected.
- **Docs in code:** the stale "written via the Claude-Desktop agent (C6)" wording fixed in `services/fitness.py` and the `AthleteMetric` docstring; the poller module docstring lists the new write.

**[DECIDED]** C13 — fitness snapshots are saved by the poller without confirmation (not a run: no ledger, no attribution; INV-8 untouched). `architecture.md` `athlete_metrics` line updated. Roadmap R8.4.1 ✅.

**[VERIFIED]**
- `test_coros_mcp_client.py` +10 (exact units, missing lines, empty report, 5 garbled-line cases, header, tool call shape), `test_coros_poller.py` +9 (first tick saves; a quiet tick doesn't refetch; new day / new run / manual do; unchanged not re-saved; failure never fails the poll and doesn't retry every tick; auth → reauth; failed poll skips), `test_fitness.py` +4, `test_coros_mcp_tools.py` +2 (`sync_coros_now` saves fitness, never logs a run, clean not-connected failure), `test_chat_proposals.py` +2 gating rows. Suite **672 → 699 + 1 skipped** (R8.2's entry recorded 670; the run before this change counted 672).
- **Live:** `fitness_overview()` against the real COROS server with the spike token parsed VO₂ max 59, level 97, threshold 204 s/km, predictions {5k 977, 10k 2007, half 4349, full 8864} — identical to the fixture. Read-only; no DB written.
- `vite build` clean. The only UI change is a cache invalidation, so no visual pass.

**[NOT DONE]** After deploy, the first poll tick saves the first automatic snapshot (VO₂ max 59 vs. July's 61). Nothing to run by hand.

---

## R8.2 — Best efforts inside longer runs — 2026-10-09

**[ADDED] Segment best efforts, built on the spike (runner's decisions: intervals count; 1k and mile added; segments replace the Best efforts list).**
- **Engine** `app/utils/best_efforts` (pure):
  - FIT/GPX → `(elapsed_s, distance_m)` stream;
  - a two-pointer sliding window with an interpolated end point;
  - a GPX-only 8 m/s jump filter (filtering FIT distance cost 2 s on a known 10k, so FIT is trusted as recorded).
  - Adds `fitdecode` + `gpxpy` (pure Python, no deps; A7 pins untouched).
- **Tables (additive migration `9c0d1e2f3a4b`):** `activity_best_efforts` (one row per run × distance, UNIQUE, cascade-delete) and `activity_effort_scans` (ok / no_stream / failed + attempts, so scans aren't repeated; failures retry up to 3×).
- **Scanning** `services/best_efforts`:
  - `scan_archive` against the Strava bulk export, via `python -m app.scripts.backfill_best_efforts --export-dir …` (idempotent, per-run isolation, commits per run).
  - `scan_coros` runs from the poll tick after polling, 5 per tick to ration COROS's daily FIT limit. The confirm path is untouched (INV-1/INV-8), and a scan failure never fails the poll.
- **COROS:** `coros_mcp_client.fit_url` → `queryActivityFitFileDownloadUrls` by labelId, parsed by an anchored contract (fixture `fit_download_urls.json`, ids redacted). The URL is an unsigned link to the GPS track: never stored or logged, and scan errors keep only the exception type.
- **Records:** Best efforts = the fastest stretch inside any run at 1k, mile, 5k, 10k, half, full. Unscanned runs compete with their whole time (5k → full). The Intervals/Track exclusion and `excluded_count` / `excluded_reason` are removed. Race PBs unchanged (whole results).
  - API + `get_personal_bests`: `segment` and `run_distance_km` per record; the MCP docstring says how to describe each list.
  - Card: 1K / Mile labels, "in 10.6 km" + "inside <run>" for segments, no HR on segments.

**[DECIDED]** B19 (segments, stored, scanned off the request path) — a recorded **INV-7 exception** (the source files aren't in the DB), noted in CLAUDE.md §9/§14 and domain_model §4.11. B18 verdict amended. `architecture.md` (tables, services) and `domain_model.md` §4.12 updated.

**[VERIFIED]**
- `test_best_efforts.py` (7, engine) + `test_best_efforts_service.py` (7: archive scan, isolation + bounded retry, rescan, cascade, URL contract, rationing + no URL stored, poll hook) + `test_activities_union.py` (segment records, intervals count, scanned-vs-unscanned); `test_migrations` expects both tables. Suite **654 → 670 + 1 skipped**.
- Migration upgrade → downgrade → upgrade on a DB copy.
- **Backfill on a scratch DB copy:** 694 runs scanned, 0 failed, 2,438 efforts stored. Best efforts:
  - 1k 2:52 (a track session)
  - mile 4:55 (a 2×1-mile session)
  - 5k 15:39 (the time trial)
  - 10k 34:28 (inside the Longueuil 10K)
  - half 1:16:16 (inside the 21k de Montreal)
  - full 2:41:40 (inside the Ottawa Marathon)
- `vite build` clean. Desktop + 375 px pass (the segment label was shortened to fit beside MILE/10K). 0 console errors in a fresh tab. Live DB mtime unchanged.

**[NOT DONE] Production steps after deploy (the migration runs on start):**
1. Run the backfill where the export can be read. Copy `~/Workspace/export_33354574/activities/` (72 MB) to the server and run `docker compose exec anton python -m app.scripts.backfill_best_efforts --export-dir <path>` (~6–7 min).
2. COROS runs fill in on their own, 5 per poll tick.
3. Sunday's Beneva Marathon (2026-10-11) is the first live COROS test.

---

## R8.2 spike S1 — best efforts inside longer runs: GO — 2026-10-09

**[SPIKE] No product code.** Report: `docs/spikes/best_efforts.md`; throwaway script: `scripts/spikes/best_efforts.py`.
- **Strava archive:** all 929 activities link to existing files (896 `.fit.gz`, 33 `.gpx`); all 694 runs yield 1-second streams. A full sweep took 525 s with 0 parse errors.
- **COROS:** `queryActivityFitFileDownloadUrls` (by `labelId`) returns an unsigned S3 FIT URL, checked with a `HEAD` request only. The URL is public, so never store or log it.
- **Parser:** `fitdecode` + `gpxpy` are pure Python with no dependencies; the image is Python 3.11, so the A7 pins are unaffected.
- **Results look right:** a 2:41:40 full inside the Ottawa Marathon, a 1:16:16 half inside the 21k de Montreal, a 34:28 10k and 16:58 5k inside the Longueuil 10K. Only 1 run (a GPX with a GPS jump) gave an implausible effort; a step-speed filter handles it. Most raw outliers were rides, which records never read.

**[CHANGED]** Removed root `DESIGN.md`, `PRODUCT.md` and `.impeccable/` at the runner's request (only history references them). Deleted the merged local and remote branches `r8.3-past-race-actions` and `r8.1-records`.

**[NOT DONE]** The build waits on four runner decisions (report, last section). The COROS FIT file itself was not downloaded or parsed. Suite unchanged (654 + 1 skipped).

---

## R8.1 — Records: Race PBs + Best efforts, on elapsed time — 2026-10-09

**[CHANGED] `strava_stats.personal_bests` → two lists** (runner chose two lists over race-only):
- **Race PBs:** runs tagged Race/Parkrun, or linked to a planned race. Records are computed live, so re-tagging a race removes it on the next load — the reported bug.
- **Best efforts:** any run except Intervals/Track, races included.
- **Clock:** elapsed time; moving time only when a run has none (`clock: "moving"`, shown on the card). Pace is derived from the same time. T3's untagged 1.5× ratio guard is gone: `pb_exclusion_reason(tag)` now only excludes Intervals/Track, and `PB_ELAPSED_RATIO` is removed (`RACE_RESULT_TAGS` replaces `PB_ALWAYS_INCLUDED_TAGS`).
- **Race results** from runs use the same clock: `races._activity_result_s` (promote and link) and synthetic past races now prefer elapsed time.
- **API:** `GET /training/records` returns `race_pbs` + `best_efforts` (was `records`). The `get_personal_bests` MCP tool matches, and its docstring says how to describe each list.

**[CHANGED] UI:**
- The Records card gets a Race PBs / Best efforts toggle, keeping the card's height, with an empty state that says how to get a race listed.
- Past completed races with no run attached get **Link the run**, so a typed-in race like "Spring Half" can count. Linking refreshes the records, and so does deleting a race.

**[DECIDED]** B18 supersedes B16. `architecture.md` and `domain_model.md` wording updated.

**[VERIFIED]**
- `test_activities_union.py`: 6 PB tests replaced by 8. Covered: elapsed beats moving, re-tag removes a Race PB, Parkrun counts, an untagged race-linked run counts, Intervals/Track excluded, the activity id, and promote uses elapsed. Suite **652 → 654 + 1 skipped**.
- `vite build` clean; no new console errors.
- On a scratch DB copy, records are unchanged in value (5k 15:47, 10k 34:55, half 1:17:11, full 2:43:38; these races' elapsed equals moving). Race PBs showed the 10k and the full (the only Race-tagged runs). Linking Spring Half to "21k de Montreal" added the half. Desktop and 375 px both pass. Live DB mtime unchanged.

**[NOT DONE]** Production Race PBs will be sparse until older races are tagged or linked. Candidates: the 5k time trial (2025-09-26), and Spring Half → its run on 2026-04-19.

---

## Docs review — six docs archived — 2026-10-09

**[FIXED] Restored `docs/archive/` (12 files) and `docs/MAINTENANCE_PLAN.md`.** The R8.3 docs commit (`23b707a`, merged in #48) ran `git add docs`, which staged working-tree deletions of those files. They came back from its parent in their own commit.

**[CHANGED] Archived to `docs/archive/` (`git mv`, reasons in its README):**
- Shipped plans: `REMOTE_ACCESS_PLAN.md` (RA1/RA2 done; RA3 lives in roadmap §RA3), `RA2_2_PWA_PLAN.md`, `MAINTENANCE_PLAN.md` (every row done; leftover debt is in `refactoring/tech_debt.md`).
- Superseded: `documentation_review.md` (July one-off), `skills_library.md` (the skills exist; the files are the truth), `ai_context.md` (stale since July, suite 64).
- Kept: the core suite, `CLAUDE_DESKTOP_SETUP.md` (current), `spikes/`.

**[CHANGED] Citations:** code comments, `deploy/reconcile.sh`, the living docs, `.claude/commands/{next,phase}.md` and the debugging skill now point at `docs/archive/…`. `CLAUDE.md` "Read with" now names `project_state.md` + `roadmap.md`, the skills line cites the archived design, and the plan-doc rule says live plans sit in `docs/` and move to the archive when they ship. Changelog history was not rewritten.

**[NOT DONE]** `refactoring/` (outside `docs/`) is July-dated too. It's still cited by CLAUDE.md §14, so it stays for now. Root `DESIGN.md`, `PRODUCT.md` and `.impeccable/` are deleted in the working tree by something outside these sessions; left uncommitted for the runner to decide.

---

## R8.3 — Past-race actions: link the run, mark skipped, delete — 2026-10-09

**[FOUND] Why "Parkrun Time Trial" stayed in production.** It wasn't a stale build. The server runs current code (`prune_unrun_races` present in the container), but production has a COROS run on 2026-07-18 (activity 948, 8.83 km). B17 keeps a race when any run exists that day, in case it was the race. The runner confirmed it was a normal run; the race was skipped. Past races had no buttons, so the app gave no way to say so.

**[ADDED] Resolving a past race by hand** (runner's choice of the three options: keep the cautious rule, add actions):
- `races.link_activity(db, race_id, activity_id)`: marks the race completed, takes the result from the run (moving time via a shared `_activity_result_s`, which `create_completed_from_activity` now uses too; R8.1 moves both to elapsed), and back-links it (T7). Rejects a run that is already another race's result (`ValueError` → 400); missing race or run → 404. The run itself is untouched.
- `POST /api/races/{id}/link-activity` (thin adapter). No MCP tool: race edits have never been on MCP; parity gap noted, not widened.
- `PlannedRacesCard`: a past race still `planned` reads **Not marked** and gets **Link the run** (a picker of that day's runs, from `GET /activities?date_from=&date_to=`) and **Mark skipped** (`PATCH status=skipped`). Every real race row gets **Delete** (the existing confirm dialog). Activity-synthesized rows stay deep-link only. The row's deep link no longer wraps the buttons.

**[VERIFIED]**
- `test_races.py` +5: link completes from the run, linked race listed once and never pruned, one run can't be two races, missing race/run, skipped survives the prune. Suite **647 → 652 + 1 skipped**. The R7.4 entry's "649" was a miscount; a per-module collect of `main` gives 647 + 1 skipped.
- `vite build` clean; 0 console errors.
- Live on a scratch DB copy with the 07-18 run seeded: linked one race (completed, 46:30, deep-links to the run), marked another skipped. Desktop and 375 px both pass. Live DB mtime unchanged.

**[NOT DONE]** In production, after deploy: tap **Mark skipped** on Parkrun Time Trial.

---

## R8 scoped — Training page: records, races & dashboards — 2026-10-09

**[ADDED] Roadmap only; no code changes.** New milestone **R8** in `roadmap.md` from the runner's Training-page feedback; **not scheduled**.
- **R8.1 Records rules:** the reported bug (a re-tagged race stays the 5k record) is the current rule working as written: everything except `Intervals`/`Track` is eligible, timed on moving time. Proposed: elapsed-time clock, and a Race PBs list (Race/Parkrun) separate from Best efforts; the 1.5× ratio guard retires once elapsed time is in.
- **R8.2 Best efforts inside longer runs:** feasible from per-second FIT/GPX streams; spike S1 checks COROS FIT download via the backend's MCP client, the Strava export's `activities/` files, and a parser inside the A7 pins.
- **R8.3 Past races:** "Parkrun Time Trial" (planned, 2026-07-18, unlinked) still listed in production; B17 pruned it on a DB copy, so step 1 is checking the server build includes PR #43. Rule decisions recorded (any-activity vs linked-only; completed-without-activity, e.g. "Spring Half"; delete vs `skipped`).
- **R8.4 Dashboards:** placeholder for its own planning session.

---

## R7.4 — Boutique Courir scraper — 2026-10-09

**[ADDED] `scrapers/boutique_courir.py`**, registered as bespoke (so it leaves the onboarding queue). Probe findings that shaped it:
- **Platform:** WordPress + WooCommerce on LiteSpeed, with no bot wall. `probe_retailer` said "custom" only because it recognises just Shopify and Algolia.
- **The Store API is closed to anonymous callers** (`/wp-json/wc/store/v1/products` → 401 `rest_not_logged_in`). robots.txt allows search, so the scraper reads search-result HTML and product-page JSON-LD.
- **Search** is WordPress full-text: titles have no brand ("Novablast 5 • H") and numeric terms can return nothing ("Clifton 10" → 0, "Clifton" → both). The scraper searches on the model's word tokens and matches locally on whole tokens, numbers included, in shoe categories only. The brand isn't checkable on the page; this is a labelled heuristic.
- **Prices are French-formatted.** `BaseScraper.parse_price` reads "189,99 $" as 18999 (pinned by a test), so the scraper has its own `_parse_fr_price`.
- **No sizes are listed online**, so deals show size "unknown" (R6.3). A WooCommerce variations form is parsed if one ever appears.

**[VERIFIED]**
- Suite 628 → **649 passing + 1 skipped** (`test_boutique_courir.py`: French prices, whole-word matching, query building, registration/onboarding). Pure rules only, no HTML fixtures (CLAUDE.md §10).
- **Live no-DB dry run:** Novablast 5 → 4 products (Novablast 6 excluded), Clifton 10 → 1 (the site's own search gives 0), Gel Nimbus 27 → 3 (28 excluded), Pegasus 41 → 0 (not stocked). Product page: $189.99, in stock, absolute image URL.
- **Full single-retailer scrape** through `ScrapeOrchestrator.scrape_retailer` on a **scratch copy** of the dev DB (scraping enabled only in the copy; live DB untouched): 51 shoes, 25 products, 25 prices, **4 deals**, no errors, `scrape_runs` row `success`.

**[NOTE] Those 4 deals reflect the stored MSRPs, not sales.** Hoka Mach 7 at $169.99 and NB FuelCell Rebel v5 at $179.99 are Boutique Courir's regular prices. Every other retailer lists them at about $170 / $180 at full price, but the watchlist MSRP for both is $190, so B9-v3 counts any full-price listing as 5–10% off. This affects every retailer, not just this one; worth correcting those two MSRPs in the watchlist. Also: 0 of the shop's 131 running shoes were on sale at probe time.
**[NOT DONE] Production:** after deploy, turn on scraping for retailer #16 (Boutique Courir) in Settings → Retailers. It's disabled in production until then.

---

## R7.3 — Sport Experts spike → marked unscrapable — 2026-10-09

**[VERIFIED] No code (spike only).** Findings:
- **The stored URL was wrong.** The site is `sportsexperts.ca`. Retailer #4's `https://www.sportexperts.ca` has no DNS record (the bare `sportexperts.ca` redirects to the real site). `probe_retailer` failed at name resolution for that reason.
- **Platform: FGL's Orckestra Composer, behind Imperva (Incapsula).** Plain HTTP gets a 403 "Request unsuccessful" challenge page. A real (headed) browser clears it with no interaction.
- **The data would be easy to read.** Search and category pages embed the full results as JSON in a `data-oc-controller="Product.SearchResults"` element's `data-context` attribute: Brand, DisplayName, Price, ListPrice, IsOnSale, IsAvailableToSell, Url, ImageUrl. Product pages embed `allVariants` with `ShoeSize` and per-variant availability.
- **robots.txt disallows `/en-CA/Search*`** and `?sortBy` URLs for all agents. Category pages (`/en-CA/running/running/running-shoes`, 383 shoes, 24/page) and plain `?page=N` are allowed, so a polite design would have crawled about 16 category pages and matched tracked shoes locally.
- **The decisive test, on Hetzner:** the runner ran BaseScraper's exact setup (`chromium.launch(headless=True)`, no stealth) in the production container against two category pages and one product page. Result: **403 + Imperva challenge on all three.**

**[CHANGED] Production data:** Sport Experts (#4) marked unscrapable via `mark_retailer_unscrapable` (runner-confirmed in chat; C9). The reason is stored on the row; scraping is disabled; it left the onboarding queue (verified). Getting past Imperva would need evasion tooling, which is declined on the same principle as Sporting Life (D3).
**[NOT DONE]**
- The retailer row's `base_url` still has the typo. MCP has no retailer-update tool, so this is a human step in Settings → Retailers (`https://www.sportsexperts.ca/en-CA`).
- SportChek (#14) is also an FGL banner; whether it shares this stack or protection is unchecked. It remains unprobed in the onboarding queue, along with ssense (#15) and Boutique Courir (#16).
- Suite untouched (628 + 1 skipped, no code change).

---

## R7.2 — Confirmation card in chat — 2026-10-09

**[ADDED] Held write calls (`r7:` commit 1, backend).**
- `services/chat_proposals.py` holds Son of Anton's data-changing tool calls instead of running them. Gating is default-deny: anything not `get_*` or in `READ_ONLY_TOOLS` is held, and `confirm=False` previews run.
- Each held call gets a runner-facing summary: the shoe name for an id, the mileage before → after, and an Edit prefill for log runs.
- `BaseLLMProvider.run` takes `hold_for_confirmation`. A turn that holds a call still runs its reads, emits a `proposal` SSE event per held call, and ends with `done`.
- `GET /api/chat/proposals/{id}`, `POST …/confirm`, `POST …/cancel`. Confirm runs the held call once over a loopback MCP session (`chat_service.call_tool_once`): same tool, same service path. It is idempotent (a repeat waits on or returns the stored result) and returns `executing` after 20 s for long tools.
- In-memory registry with a 30-min TTL (INV-9). System-prompt rule 6 tells the model the tool call *is* the proposal, so it no longer asks for a typed "yes". Recorded as decision **C12**.

**[FIXED] Son of Anton didn't know today's date (commit 2).** The live check showed the model proposing "today" as 2026-07-17. The system prompt now carries today's America/Toronto date (B14). The card caught it before anything was written; this fixes it at the source.
**[ADDED] `ProposalCard` (commit 3, frontend).**
- Confirm / Edit / Cancel, 44 px targets, mono details. Rendered in both ChatPage and ChatDrawer.
- `useChatStream` handles `proposal` (the card replaces the tool's spinner and a transcript note goes into the model's history) and `resolveProposal`, which stores the outcome and runs a hidden follow-up turn with the server-written decision text.
- Edit opens `LogRunDialog` prefilled (new `initialValues` / `onLogged` props), and a logged edit cancels the proposal with the form's values.
- Offline disables Confirm (RA2.2). Long tools poll `useChatProposal`, and confirmed writes invalidate every cached query.
- After a decision the card collapses to one line ("Log run — done · …").
- Normalized axios errors now carry `.status`, so the card can tell 404 (expired) from 409 (already decided).

**[VERIFIED]** Suite 595 → **628 passing + 1 skipped**:
- gating table, summaries, confirm-once and concurrent-confirm, long-tool polling, failure-as-outcome, cancel/expire, Edit text, and the loop holding a write while running reads;
- **INV-8 end to end through the real MCP tool**: proposing writes nothing, Confirm writes exactly one activity with +12.4 km, a double tap writes nothing more, and Cancel writes nothing;
- HTTP 404/409/auth.

`vite build` clean. **Live check with Claude Haiku** against a throwaway backend on a **copy** of the dev DB, with COROS disconnected, schedule off and a test login. The live DB was untouched (mtime checked). Scratch-only env overrides: a `loopback` token and `ANTON_HOST_URL=http://localhost:5173`, since the dev `.env` points the CSRF origin at production.
- A wrong-date card → Cancel: nothing written, card "cancelled, nothing changed", model asks what to change.
- The re-ask with the date fix → card dated 2026-10-09 → Confirm: exactly one activity (945 → 946), 12.4 km at 275 s/km, shoe 284.76 → 297.16 km; the model reported the result.
- A repeat confirm through the API → 200 `done`, still 946.
- At 375 px: a "yesterday" card resolved to 2026-10-08. The card is 343 px wide with 44 px buttons and no overflow (screenshot taken). Edit opened the form prefilled (8 km, 2026-10-08); logging 8.5 km wrote one 8.5 km run (220.63 → 229.13 km) and the card read "done in the form instead".
- Every console error was from the test setup itself: the pre-login 401, a refused connection during a backend restart, the two pre-override 403s, and a deliberate 404 confirm of a proposal cleared by that restart.

**[NOT DONE]**
- Desktop width wasn't screenshotted with a card (it was exercised at desktop width via DOM).
- Not tried against GPT or Gemini.
- The drawer (desktop FAB) shares the component but wasn't driven separately.
- Edit exists only for log-run.

---

## R7.1 — Design cleanup — 2026-10-09

**[CHANGED] Tailwind opacity modifiers now work on theme tokens (`r7:` commit 1).** The theme colours in `tailwind.config.js` were bare `var(--x)` values, which Tailwind can't split into channels. So every `/N` modifier on a token generated no CSS at all: 54 uses across 25 files, including `bg-primary/90` hovers, `border-primary/40` hover outlines, the tinted error/warning/success boxes and `surface/50–60` panels. Each token is now `color-mix(in oklab, var(--x) calc(<alpha-value> * 100%), transparent)`, and the plain classes compile to the same colour as before. Screens that had been rendering *without* their intended tints now render as written: hovers dim, status boxes tint, faded icons fade. color-mix needs Safari 16.2+, which the installed PWA already requires.
**[CHANGED] Hard-coded colours → tokens (commit 2).**
- New tokens in `index.css`: `--chart-grid`, `--chart-1..6` (retailer series, same values), and `--photo` / `--photo-foreground` (the near-white product-photo backdrop, a new `photo` theme colour).
- `PriceChart` and `VolumeChart` pass `var(--…)` straight to recharts, since SVG presentation attributes resolve `var()`. That covers the duplicated `oklch(primary)` literals too.
- The status-dot halos in `Layout` and `Retailers` use `ring-N ring-<token>/[α]` instead of `shadow-[…oklch…]` / `rgba()`.
- No hex, `rgb()` or `oklch()` literals are left in `.jsx`/`.js`.

**[CHANGED] Emoji out of UI copy (commit 3).** The checkpoint dialog title, the "Race completed" toast, and the scrapability result rows (💰/📏/💡 → "sample price", "Sizes:", plain suggestion text). Backend MCP/log strings with emoji (`mcp_server.py` source badges, the orchestrator's "Deal found!" log) are LLM- and log-facing and were left as they are.
**[CHANGED] `--faint` raised for contrast (commit 4).** `#6a6f76` measured 3.5–3.8:1. `#7c8188` is ≥ 4.5:1 on background, card, surface and sidebar (4.53 on the lightest, surface) and still sits below `--muted-foreground` (5.5:1).
**[VERIFIED]** Suite unchanged at **595 passing + 1 skipped** (no backend change). `vite build` clean. I checked against a throwaway backend on a **copy** of the local dev DB, with COROS disconnected in the copy, the scrape schedule off and a generated test login. The live DB was untouched (mtime unchanged).
- Built CSS: `.bg-primary` compiles to `color-mix(… 100% …)`, which resolves to the same oklch as before; `border-border/50` and the other modifiers now emit rules (baseline build: 0).
- Computed styles in the app: price-chart series resolve to the exact previous hex values; the MSRP line, axis ticks and grid resolve through `--faint`/`--chart-grid`; Target/Volume resolve through `--primary`; the photo backdrop is unchanged; and the Retailers/sidebar halos are identical (4 px / 3 px at 16% / 18%).
- At 375 px, Home, Training, Shoes, Deals, Settings → Retailers and Settings → Tracking all have zero horizontal overflow (document and `<main>`).
- Console: only the expected pre-login 401 sign-in probe.

**[NOT DONE]** Only the first two pages got screenshots (Home, Training). The browser pane then went hidden, so the rest was checked through DOM and computed styles. Worth a glance on the phone after deploy at the newly visible tints: hover outlines on Home cards and tag chips, the warning section on `/shoes`, the `surface/60` race rows, and the faded empty-state icons.

---

## UI — Son of Anton mobile pass + mobile bottom tab bar — 2026-10-08

**[ADDED]** Design review against `DESIGN.md` ("The Pit Wall") with five phone mockups on a design canvas (claude.ai artifact `4d6BUSk2gmyMFTtzPUdA55`). Two commits on `soa-mobile-chat`, PR #42. Frontend only; no backend, schema, API or MCP changes.
**[CHANGED] Son of Anton (`9e135f7`).**
- The composer textarea is 16px below `md`, because iOS zooms into any focused field under 16px. It autofocuses only on `(pointer: fine)`.
- New `hooks/useKeyboardViewport.js` sets `--app-height` from `visualViewport` and `html.keyboard-open` while the iOS keyboard is up, and pins scroll at 0. `index.html` adds `interactive-widget=resizes-content` for Android.
- The chat route drops Layout's mobile top bar. Its one 52px header holds conversations, title/model and new chat.
- Conversations on mobile are a bottom sheet with the model picker. Delete is visible on touch and two-step, and rows are real `<button>`s.
- Assistant replies are full width with no bubble; user bubbles use Surface, not the green wash. Tool chips are mono, markdown tables scroll in their own box, and starter cards have icons. The emoji and the 9–10px text are gone.
- `useChatStream.stop()` (AbortController) adds Stop; sse-starlette cancels the generator on disconnect, and partial text is kept. The textarea stays editable while a reply streams.
- Scrolling sticks to the bottom only while the reader is there, with a "Latest" button.
- ChatDrawer gets notch and home-indicator insets, 44px buttons and Stop.

**[CHANGED] Mobile tab bar (`d31f678`).**
- A five-tab bar (Home · Training · Shoes · Deals · Anton) replaces the hamburger + slide-down menu below `md`. It's a static shell child that owns the bottom safe-area inset and hides under `html.keyboard-open`. Child routes light their parent tab (`/activities` → Training, `/new-runs` → Home).
- The mobile top bar is now brand + Settings gear. Sign out is on Settings for phones.
- The Son of Anton FAB is desktop-only, and toasts lift above the tab bar on mobile.
- Recorded as decision **E14**.

**[VERIFIED]** Suite unchanged at **589 passing + 1 skipped** (no backend change). `vite build` clean. Visual pass at 390 px and desktop used a throwaway local backend on a scratch empty DB with a generated test login; the live DB was untouched (mtime checked).
- Checked: 16px textarea, no autofocus under touch emulation, 44px header targets, app bar hidden on `/assistant`, no horizontal scroll.
- The sheet's model picker, two-step delete/cancel and Escape work.
- The tab bar is 57 px with the right active tab on Home, Training, Chat and Settings (none on Settings), and desktop is unchanged.
- No new console errors. The buffer held only connection-refused errors from the Vite restart, plus 403s from a deliberately keyless chat send.

**[NOT DONE]**
- iOS keyboard behaviour (shell resize, tab bar hiding, no zoom) can't be emulated in Chromium. It needs a check on the installed iPhone PWA after deploy; remove and re-add the PWA so a stale service worker doesn't mask it.
- Streaming, tool chips and Stop were not exercised against a live model; the test backend had no API keys.
- The mockups' structured confirmation card (a proposal event in the chat stream) needs `chat_service` work and isn't built.
- Still open from the review: hard-coded hex in `PriceChart.jsx`/`VolumeChart.jsx`, emoji in toasts and `ScrapabilityTestModal`, and `--faint` at ~3.7:1 contrast.
- Also noted: Tailwind opacity modifiers (`bg-primary/90`, `border-primary/30`) don't generate against the `var(--x)` colour tokens, so existing uses are silently no-ops.

---

## PWA feedback pass — shoes, fitness, chat, race pruning — 2026-10-08

**[CHANGED]** Mobile tab bar "Shoes" icon is now a sneaker (`components/icons/ShoeIcon.jsx`, Tabler `shoe`, MIT; lucide 0.395 has no shoe glyph). `/shoes` filters collapse behind a shared `FilterDisclosure` (extracted from Deals; its count chip is now solid because `bg-primary/15` never generated), and on phones New runs / Add shoe become icon buttons in that row. Shoe cards are vertical tiles, two-up on phones like Deals (Details button dropped; the card itself opens the shoe; status badge only for non-active). The compact mileage label is now just "X km". Fitness and Records tiles are two-up at every width, like Predictions; PB card footers wrap.
**[CHANGED]** The logo links home and resets `<main>` scroll. Every route change also resets it: `<main>` scrolls, not the document, so pages used to open mid-scroll. Re-tapping the active tab scrolls to the top. Son of Anton now opens on a fresh in-memory conversation (last-used model carried over) instead of the newest thread. Conversations sheet scroll fix: the list was a `flex-1` child without `min-h-0`, so it never scrolled and drags chained to the thread behind. It now has `min-h-0`, the backdrop is `touch-none`, and the sheet is `overscroll-contain`.
**[ADDED]** `races.prune_unrun_races` (B17): `planned` races ≥ 3 days past with no linked activity, no activity that day and no pending COROS run that day are deleted when races are listed.
**[PR]** #43 (`pwa-feedback`). **[PR]** #43 (`pwa-feedback`).
**[FIXED]** The PR #42 wrapup docs commit missed the merge (the PR was merged one commit early); cherry-picked here.
**[VERIFIED]** Suite 589 → **595 passing + 1 skipped** (`tests/test_races.py`: Parkrun case, grace boundary inclusive at 3 days / kept at 2, kept with an activity, kept with a pending inbox run, dismissed inbox run doesn't protect, completed/skipped/linked untouched). `vite build` clean. Checked at 375 px and desktop against a backend on a **copy** of the live DB, with scraping and COROS disabled in the copy: the Parkrun Time Trial was pruned from the copy, and the live DB still has 3 races. Also checked: two-up shoe tiles and Fitness/Records grids, the logo returning to `/` at scroll 0, chat landing on "New conversation", and the sheet list scrolling internally when constrained (142 px client / 235 px content, `overscroll-behavior: contain`, backdrop `touch-action: none`). 0 console errors. **Human step:** on the iPhone, confirm that dragging the Conversations sheet no longer moves the thread.

## R6.2 — retirement forecast → deal radar — 2026-10-08

**[ADDED]** `rotation.recent_weekly_km` (one grouped query on `Activity` columns, last 6 weeks ÷ 6) + pure `rotation.usage_forecast` → `forecast_status` (`on_track` / `idle` / `overdue`), `weekly_km`, `weeks_to_limit`, `projected_limit_date` on every `PipelineEntry`. Derived at read time, never stored (INV-7). Surfaced on Home shoe alerts, `/shoes` pipeline rows, the ShoeDetail replacement card (also in its collapsed hint), `GET /owned-shoes/rotation-overview`, `…/{id}/replacement-deals`, the weekly-summary and race-block MCP outputs, and the deal-alert digest's `replacement_alerts`.
**[CHANGED]** `retirement_pipeline` now also admits shoes projected to hit their limit within 8 weeks even below the 75% threshold (widens the band; the threshold is unchanged). Because Home, `/shoes`, the weekly summary, race advisor and digest share that one function, all of them see the radar shoes — "pipeline" there no longer strictly means "≥ 75%". Digest replacement alerts sort soonest-limit first (no-date shoes last, pipeline order). Constants `FORECAST_WEEKS = 6`, `RADAR_LOOKAHEAD_WEEKS = 8` are heuristics, commented.
**[VERIFIED]** Suite 580 → **589 passing + 1 skipped** (`tests/test_retirement_forecast.py`: 70%-with-heavy-block gets a date, idle in/out of the pipeline, overdue, no-limit, exactly-8-weeks in / 8.2 out, 6-week window edge, digest ordering). `vite build` clean. Scratch-DB check (seeded recent runs; live DB untouched): Home alerts returned overdue / idle / on_track(~11 wks) / a 52% shoe on the radar (~7 wks, 2026-11-29, hand-checked: 270 km ÷ 6 = 45 km/wk, 332.85 km left); the three labels render on Home and `/shoes`; the ShoeDetail card shows "~7 wks to limit · around Nov 29, 2026"; ~380 px no horizontal scroll.
**[NOT DONE]** No screenshots — the Browser pane was hidden so frames wouldn't render; verification was via DOM text/geometry, API values and console. The console buffer still held older scratch-session errors (401/403/422/connection refused from earlier servers), none from this feature.

---

## R6.4 step 0 — confirmation-lag measurement — 2026-10-08

**[VERIFIED] No code.** Runner ran, on Hetzner: `docker compose exec anton sqlite3 /data/shoe_deals.db "select count(*), round(avg(julianday(resolved_at)-julianday(first_seen_at)),2), round(max(julianday(resolved_at)-julianday(first_seen_at)),2), sum(resolved_at is null) from pending_coros_runs;"` → `1|0.1|0.1|0`: one run, confirmed in ~0.1 days, none waiting. **Decision: R6.4 is not built** — the felt-need gate came back negative. Caveat: n=1 is thin; re-run the same query after a few weeks and revisit only if runs sit for days.

---

## R6.3 — my-size deal filter — 2026-10-08

**[ADDED]** `app/utils/shoe_sizes.py` (label normaliser — formats sampled from the live DB: `9`, `9.0`, `10 / 11.5`; the first value of a unisex pair is read as the men's size, a labelled heuristic — plus `size_fit` in/out/unknown); `preferred_shoe_size` + `hide_other_sizes` in `AppSettings` via `services/settings.py`; `GET/PUT /api/preferences` (422 on an invalid size); `size_fit` on every deal returned by `services/deals.py` (derived, never stored; qualification untouched) and in the MCP deal dicts; `SizePreferenceCard` on Settings → Tracking; Deals page ranks in-size → unknown → out, badges "Not in your size", and hides out-of-size deals when the toggle is on.
**[CHANGED]** `list_deals(size=…)` and the MCP `size` arg now match numerically (`9` finds `9.0` / `9 / 10.5`). `deal_alerts` drops out-of-size new-deal and price-drop alerts when a size is set and reports `out_of_size_suppressed`; unknown sizes are kept ("maybe"). No size set = behaviour unchanged. No schema change (settings are key/value).
**[VERIFIED]** Suite 558 → **580 passing + 1 skipped** (`tests/test_size_preference.py`, 22 cases: formats, unknown-never-out, bounds, router 422, numeric filter, digest suppression and no-preference no-op). `vite build` clean.
**[VERIFIED — visual]** Against a scratch copy of the dev DB (live DB untouched): Settings → Tracking card renders; an invalid size (10.3) shows the server's 422 message inline; size 9 saves and the API stamps 265 in / 79 out / 17 unknown; the Deals page badges out-of-size cards and, with the hide toggle saved through the card, drops 361 → 282 deals (in + unknown). ~380 px: no horizontal scroll, badge wraps cleanly. No new console errors (only the deliberate 422 and sign-in-probe 401s). Note: the 30 s React Query staleTime means a preference changed outside the app UI shows after it expires. The Deals page's own size dropdown still matches labels exactly (unchanged).

---

## R6.1 — project_state top-section refresh — 2026-10-08

**[CHANGED] Docs only; no code, schema or UI changes.** `project_state.md` §1 (deployed/auth'd/PWA, current status), §5 (replaced the shipped-items list with the live scoped roadmap), §6 quirk 5 (struck — fixed by C10), §7 top debt (struck — auth shipped R2.1), §10 (phase branches, production = Hetzner, DB in `~/anton-data/`) rewritten to match reality. R6.1 marked done in `roadmap.md`. Suite untouched (558 + 1 skipped).
**[CHANGED]** R5.7 human steps recorded as fully closed (runner-confirmed) in `project_state.md` §2/§11/§1.

---

## R6 scoped — daily-use improvements — 2026-10-08

**[ADDED] Roadmap only; no code changes.** A review of `project_state.md` + `roadmap.md` concluded the platform is built (R5.7 makes runs arrive on their own) and the next value is making what exists more useful. New milestone **R6** in `roadmap.md` with a felt-need check on every item; **none scheduled**.
- **R6.1** `project_state.md` top-section refresh — §1, §5, §6 quirk 5, §7, §10 still describe July (e.g. "all local, no auth"; HEAD assumed `main`). Docs only.
- **R6.2** Retirement forecast → deal radar — projected limit date per shoe from recent weekly km, in `rotation.py` beside `retirement_pipeline`; widens (doesn't replace) the 75% band with a lookahead; surfaced on Home, `/shoes/:id` and the deal-alert digest.
- **R6.3** My-size deal filter — `AppSettings` size preference + one tested label normaliser; ranks/badges out-of-size deals, digest counts in-size only; deal qualification stays size-agnostic.
- **R6.4** "New run waiting" Web Push to the installed PWA — the gated R3.5 revisit; step 0 is measuring `pending_coros_runs` `first_seen_at → resolved_at` before any code.
- **R3.5 row** now points at R6.4.

---

## RA3 scoped — push-to-deploy (CI/CD to Hetzner) — 2026-10-08

**[ADDED] Roadmap only; no code, workflow or server changes.** New row **RA3** in the RA milestone plus a detailed **§RA3** scope in `roadmap.md`: a push to `main` runs tests + frontend build in GitHub Actions, then deploys over SSH via a committed `deploy/deploy.sh` (pre-deploy SQLite snapshot → `git pull --ff-only` → `docker compose up -d --build` → healthy wait → rsync CI-built `dist/` to `/var/www/anton` → public `/health` check). **Status: scoped, not scheduled** — the runner will execute later.
- **Why:** deploys are two separate manual procedures (backend on the server, UI from the laptop) and were forgotten between sessions on 2026-10-07, including a `Permission denied (publickey)` on the UI rsync.
- **Recorded decisions to make at execution:** deploy user vs root, auto-applied migrations (v1 = snapshot + Litestream + additive-only), "main is always deployable".
- **Known doc bug noted for the RA3 docs pass (not fixed here):** `CLAUDE_DESKTOP_SETUP.md` says `docker compose restart` after editing `backend/.env`; `restart` does not re-read `env_file` — use `docker compose up -d --force-recreate`.

---

## Status review & doc refresh — 2026-10-08

**[CHANGED] Docs only; no code, schema or UI changes.** A read-only review of `project_state.md` / `roadmap.md` against the changelog found stale figures, now corrected.
- `project_state.md`: §11 header suite count (443) and "RA1.5 is the blocking human task" fixed (RA1.5 closed 2026-08-29; R4.2/R4.3 declined, R3.5 deferred); §2 suite row updated; maintenance note re-dated.
- **Verified:** full pytest run on branch `r5.7-remove-legacy-coros` = **558 passed, 1 skipped** (docs previously said 556). No UI work, so no `vite build` pass this session.
- **R5.7 human steps (reported by the runner, same day):** `COROS_TOKEN_KEY` set on Hetzner and first phone connect working as expected. **Update (later 2026-10-08):** the runner confirmed all remaining human steps closed, including the unattended-refresh check. Not-started long-term items: R5.3, R5.4, R5.5, P2.3 sparkline.

---

## R5.7 cleanup — legacy COROS Open-API code removed — 2026-10-08

**[REMOVED] The dormant Open-API COROS sync path, superseded by direct sync (C11). Suite unchanged at 556 passing + 1 skipped (no test covered it). No schema change; no frontend change (the UI stopped calling it in §6).**
- **Deleted:** `backend/app/coros_client.py` (Open-API HTTP client), `backend/app/routers/coros_sync.py` (`/api/owned-shoes/sync-coros/{status,fetch,confirm}`) + its `main.py` wiring, the legacy schemas (`CorosRun`, `CorosFetchResponse`, `CorosAssignment`, `CorosConfirmRequest/Response`, `CorosSyncStatus`) and their `models/__init__` exports, `coros.fetch_unsynced` + `CorosFetchResult`, the `get_coros_config` import in `mcp_server.py`, and the `COROS_CLIENT_ID/SECRET/ACCESS_TOKEN/OPEN_ID` block in `.env.example`.
- **Kept on purpose:** `coros.confirm_run`, `coros.is_already_logged`, `coros.resolve_pending` — the live shared confirm and the poller's dedup (module docstring rewritten to say so); `last_coros_sync_at` (still stamped on confirm and reported by `get_coros_sync_status`).
- **REST parity:** the removed `POST /owned-shoes/sync-coros/confirm` is replaced by `POST /api/coros/pending/{id}/confirm` (and the MCP `confirm_coros_run`); both reach the same single writer.
- **Docs:** `architecture.md` (module table/tree, flows, integrations), `dependency_graph.md` (revision note; the `coros_sync → owned_shoes` router edge — the last "Task D" leftover — is resolved by deletion), `project_state.md`, `design_decisions.md` C11 trade-off. Historical changelog entries and archived plans still mention the old path, as history.
- **Ops note:** the production `.env` may still contain the four old `COROS_*` Open-API variables; they are now ignored and can be deleted.

---

## R5.7 §8 — COROS direct sync: documentation — 2026-10-08

**[CHANGED] Docs only — closes R5.7 (COROS direct sync, §1–§8). No code, schema or test changes (suite stays 556 passing + 1 opt-in live test skipped).** Everything the plan said not to leave silently contradicted is now recorded:
- **[ADDED] `design_decisions.md` C11** — direct COROS sync via self-service MCP OAuth, including why it is *not* a reversal of the retired "COROS direct API" decision (that was the gated Open API; this is a different, approval-free door; push stays Partner-only so we poll), the non-writer/C9/INV constraints, token encryption + rotating-refresh lock, the prose-parsing risk, and the explicit deferrals (auto-confirm, push, webhooks, FIT, health data).
- **[CHANGED] C6 amended** (verdict → partly superseded by C11; the text kept as history) and two rows added to the Superseded table: C6's connector-mediated logging, and the "MCP can't be called from app backends; needs an LLM mediator" learning (true of the Claude-connector setup, no longer true).
- **[CHANGED] `claude.md`:** INV-1 notes the poller + inbox are non-writers (with the covering test); INV-9 notes the poll job / tick lock / token-refresh lock rely on the single worker; new known-trap on prose parsing, fixture refresh and `COROS_TOKEN_KEY`.
- **[CHANGED] `architecture.md`, `domain_model.md`:** new modules/tables, the three COROS ingestion variants (backend direct is primary), the external-integration row, "Pending COROS run" / "COROS connection" entities, confirmation-gate wording.
- **[ADDED] `CLAUDE_DESKTOP_SETUP.md` section:** the COROS connector is optional for logging; `sync_coros_runs` reads the shared queue; `get_coros_sync_status`; `COROS_TOKEN_KEY` prerequisite.
- **[CHANGED] `roadmap.md`** (R5.7 row done + R3.5 note that a "new run waiting" push is the natural trigger to revisit it — not built), **`project_state.md`** (snapshot, §2/§4/§8/§9/§11 refreshed, human next steps), this changelog header date. The spike doc `docs/spikes/coros_mcp_client.md` was added in §1.
- **Open human verifications (not claimable from here):** first phone connect against real COROS on the deployed server; unattended multi-week token refresh; a live read of the queue by Claude Desktop over `/mcp`.

---

## R5.7 §7 — COROS direct sync: Anton MCP tools realigned to the shared queue — 2026-10-08

**[CHANGED] Claude and the app now see one "New runs" queue, and confirming through either door clears it for the other; no path can log the same `label_id` twice. No schema change. Suite 540 → 556 passing (+1 skipped live test). INV-1/INV-2 (single writer), INV-5 (dedup) and C9 intact — the tools still never log without the runner's confirmation.**
- **[CHANGED] `fetch_unsynced_coros_runs`** now reads `pending_coros_runs` (status `pending`) instead of the dormant Open-API fetch: same run keys as before (`coros_activity_id`, `date`, `distance_km`, `avg_pace`, `avg_hr`) plus the prefetched detail fields and `suggested_shoe_id` / `suggestion_reason`; adds `connection_status` and a `warning` when COROS isn't connected (queued runs are still listed). `days_back` is accepted but ignored. Its output feeds `confirm_coros_run` unchanged (tested).
- **[CHANGED] `confirm_coros_run` behavior is unchanged** (same writer, still idempotent on `label_id`); the resolution lives one level down — **`coros.confirm_run` now resolves the matching pending row** (`pending`/`dismissed` → `confirmed`), including on its "already logged" early-return, so the app inbox, the REST confirm and the MCP tool all share it and a row can't dangle as pending after a run was logged elsewhere.
- **[CHANGED] `get_coros_sync_status`** reports poller/connection truth: `connection_status`, `last_success_at`, `last_attempt_at`, `last_error`, `pending_count`, `poll_interval_min`, with an actionable message per state (not set up / connected / reconnect needed / not connected). Legacy keys kept: `coros_configured` now means "direct sync usable right now"; `last_sync_at` is still the last confirm.
- **[CHANGED] `sync_coros_runs` prompt** now starts from `fetch_unsynced_coros_runs` (the COROS connector is no longer used to build the list, and the Step 1b "check what's logged" and per-run `getActivityDetail` steps are gone — the queue is already deduped and detail-complete). The shoe-suggestion bands stay in the prompt as the fallback when a run has no server suggestion; the same text still lives in `services/coros_suggestion.py` (two renderings of one rule — changing one means changing the other). Skipped runs stay in the inbox; the prompt tells the runner to Dismiss in the app (there is deliberately no MCP dismiss tool: dismiss is the runner's own decision).
- **Known edge:** deleting a logged COROS run (`delete_shoe_run`) leaves its inbox row `confirmed`, so the poller does not re-offer it. Intended (history is sacred; re-logging is a manual act), noted here so it isn't mistaken for a bug.
- **Not verified live:** Claude Desktop reading the queue over `/mcp` against the deployed server (tests call the tool functions directly with the session patched).

---

## R5.7 §6 — COROS direct sync: "New runs" inbox + connection settings — 2026-10-07

**[ADDED] The runner can now connect COROS, see queued runs, and confirm/dismiss them from the phone. Triggered by a real report: "Sync from COROS" on My Shoes was disabled because it was gated on the legacy Open-API credential check (`coros_configured`, false by design since C6) and never looked at the new direct connection. Two commits (backend with tests first, then UI). Suite 526 → 540 passing (+1 skipped live test); `vite build` clean; mobile (375 px) + desktop pass on a temp DB; no migration.**
- **[ADDED] Backend (`services/coros_inbox.py`, `routers/coros_connect.py`):** `GET /api/coros/pending`, `POST /api/coros/pending/{id}/confirm`, `POST …/dismiss`. Confirm calls `coros.confirm_run` — the same function behind the `confirm_coros_run` MCP tool → `rotation.log_run`, the single writer (INV-1/INV-2) — then marks the row confirmed. Idempotent on `label_id` (INV-5): a retry, or a run already logged by Claude, only completes the bookkeeping (tested, incl. a simulated crash between "logged" and "marked"). A failed confirm (bad shoe/tag) leaves the row pending. Dismiss keeps the row so the poller never re-queues it.
- **[CHANGED] 600/700/800 km advisories now live in one place** (`rotation.MILEAGE_THRESHOLDS` / `threshold_crossed_by`), used by the inbox confirm and by `log_run_to_shoe` (which previously inlined the table). Behavior of the MCP tool unchanged; boundary tests added.
- **[ADDED] Frontend:** `/new-runs` page (date · distance · pace · HR · shoe picker pre-filled with the server suggestion + its reason · Confirm · Dismiss with confirm dialog; toast reports new mileage, checkpoint and 600/700/800 flags; "last synced" label; online-only writes per RA2.2 §4); Home banner "N new runs from COROS" (and a reconnect banner), shown only when actionable; Settings → Sync "COROS sync" card (state badge, last success, waiting count, next check, last error shown honestly, Sync now / Connect / Reconnect / Disconnect-with-dialog; handles the `?coros=` redirect from the callback). My Shoes button now opens the inbox (never disabled; shows the pending count).
- **[REMOVED] `CorosSyncModal` and its three hooks / `corosSyncApi`** — the old modal flow that depended on Open-API credentials. The legacy backend routes (`/owned-shoes/sync-coros/*`) remain (debt; removal sweep later).
- **Verified (temp DB, browser):** list renders; confirm moved a shoe 224.53 → 238.72 km exactly once; list shrank; a failed sync (no token) flipped the card to "Reconnect needed" with the error text. A bug found and fixed in that pass: the picker didn't pre-fill the suggestion (state seeded before the shoe list loaded); a div-in-p DOM-nesting warning was also fixed.
- **Not verified:** the real COROS sign-in redirect from the phone (needs the deploy + a COROS login — the one human step), and a 0-console-error read after the last fix was inconclusive (the pane's buffer kept stale pre-fix entries). Home banner uses its own cached status GET rather than the `/api/home` aggregate (deliberate: avoids touching Home's serialization).

---

## R5.7 §5 — COROS direct sync: server-side shoe suggestion — 2026-10-07

**[ADDED] `services/coros_suggestion.py` replaces the §4 stub: a deterministic, no-model port of the `sync_coros_runs` prompt's Step 3, so the app inbox and Claude propose the same shoe. Read-only; a suggestion only (C9) — the runner overrides with one tap. Suite 511 → 526 passing (+1 skipped live test). No migration (`suggested_shoe_id`/`suggestion_reason` landed in §4).**
- **Rule (heuristic, stated in the module and in each stored reason):** pace picks candidate shoe_types (primary), distance picks candidates (secondary), inclusive overlapping bands exactly as the prompt writes them; types both signals agree on win → among **active** shoes of those types the lowest `current_mileage` (ties → lowest id); if they conflict, or the agreed type isn't in the rotation, fall back to the union of both; if nothing fits, **no suggestion** with an explicit reason rather than a forced match. Retired / for_sale shoes are never suggested.
- **Judgement calls to be aware of:** the prompt's "tempo long_distance_racer or tempo" band is read as {tempo, long_distance_racer}; `trail` is in no band so a trail shoe is never auto-suggested (the prompt has no trail rule and I didn't invent one); the plan's "each shoe's recent usage pattern" was NOT added — the existing workflow doesn't use it, and the plan says not to invent rules. If the suggestions feel off in practice, that is the lever to revisit.
- **Drift risk:** the bands now live in two places (module + prompt text). The module docstring says to change both; §7/§8 may be the moment to make the prompt read the pending queue instead.
- **Tests:** band boundaries (3:30, 4:15, 4:30, 5:30; 5 km, 16 km, 21 km), agree/conflict/absent-type fallbacks, tie-break, retired/for_sale exclusion, explicit no-match, reason fits the 200-char column, and poller integration (queued rows carry the suggestion).

---

## R5.7 §4 — COROS direct sync: poller + pending queue — 2026-10-07

**[ADDED] A scheduled poller pulls new COROS runs into a pending queue ("New runs" inbox backend). It writes ONLY `pending_coros_runs` and `coros_sync_state` — never runs, attributions or mileage (INV-1/INV-9/C9; a test asserts activities, shoe_runs and `current_mileage` are untouched). Nothing is auto-logged. Suite 493 → 511 passing (+1 skipped live test). One additive migration `8b9c0d1e2f3a` (down/up round-trip verified on a scratch DB).**
- **[ADDED] Tables:** `pending_coros_runs` (normalized run incl. prefetched detail; `label_id` UNIQUE = the exactly-once guarantee; `suggested_shoe_id` FK→owned_shoes ON DELETE SET NULL; `status` pending|confirmed|dismissed; `first_seen_at`/`resolved_at`) and single-row `coros_sync_state` (last attempt/success, trigger, runs queued, last error).
- **[CHANGED vs plan] No `label_id` column added to the runs table:** `activities.coros_activity_id` already exists (indexed) and is the sanctioned writer's dedup key, so the plan's contingency didn't apply. "Already logged" reuses the existing `coros.is_already_logged` rule (same id, else same date + distance ±0.1 km).
- **[ADDED] `services/coros_poller.py`:** `run_tick` never raises. Skips silently unless connection is `connected`; lookback = max(3 days, gap since last success), cap 30, first-ever sync 14 days (so outages/disconnects self-heal); drops queued-or-logged runs *before* fetching detail; one bad run (contract error) doesn't abort the others and the tick isn't marked successful, so it's retried; network errors recorded + retried next tick; auth failure → `reauth_required`, after which ticks no-op (no retry storm). One tick at a time (non-blocking lock). IntegrityError on the unique label is a silent no-op.
- **[CHANGED] `services/schedule.py` reuses the existing scheduler (INV-9):** `apply_coros_poll()` registers an interval job (`COROS_POLL_INTERVAL_MIN`, default 15, 0 = off; first tick 30 s after boot) that runs the blocking tick in `asyncio.to_thread` with its own session. Scheduler boot verified.
- **[ADDED] `POST /api/coros/sync`** (session/bearer auth; same code as the scheduled tick; 409 if not connected or a tick is running); `GET /api/coros/status` now also returns the sync summary, pending count, and next poll time.
- **[ADDED] `services/coros_suggestion.py` — stub seam** (suggests nothing) until §5.
- **Not yet verified:** a real end-to-end poll against the live DB/COROS from the deployed app (needs the §2 connect first); "within one interval" acceptance is therefore proven by tests, not yet on the phone. Optional first-sync trigger straight after the connect callback was left out — the first poll fires 30 s after boot or on "Sync now".

---

## R5.7 §3 — COROS direct sync: typed MCP client + contract tests — 2026-10-07

**[ADDED] `services/coros_mcp_client.py` — the only module that speaks MCP to COROS: `list_runs(start, end)`, `get_run_detail(label_id)`, `fetch_run(run)`, normalized into a frozen `CorosRun` dataclass (units in names; `label_id` is a string). No DB, no OAuth flow (it takes a `token_provider`). Not yet called by anything — the poller is §4. Suite 466 → 493 passing (+27; 1 opt-in live test skipped in CI).**
- **Parsing, not mapping:** COROS tool results are prose, so each field is an anchored regex. Required fields missing, header/record-count mismatch, an unknown tool (JSON-RPC -32601/-32602), the "anomalies detected" advisory COROS returns *with HTTP 200 and isError=false* for a bad detail request, and out-of-bounds pace/distance (unit change) all raise `CorosContractError` naming the field — never silent nulls. Optional fields (HR, calories, cadence, elevation, load, focus) become None only when their line is absent. List↔detail pairing is cross-checked on distance (detail text carries no id/date).
- **Mapping decisions:** list `Duration` = detail `Workout Time` = `moving_time_s`; detail `Total Time` = `elapsed_time_s`; elevation takes the *gain* of `60 m / 48 m`. COROS's printed per-record date is used as-is (Toronto local for this account).
- **Live-verified 2026-10-07 (read-only, spike token):** `tools/call` works with **no initialize handshake** (stateless confirmed, so none is made); an empty range answers `"No sport records found from … to …"` (→ `[]`, not an error); a bogus tool name gives JSON-RPC -32602.
- **Transport policy:** network errors/5xx retry with 1 s / 3 s backoff (3 attempts); 4xx never retry; 401 → `CorosAuthError` (caller refreshes/marks reauth). SSE-framed replies decoded. Truncation at the 100-record list limit is logged.
- **Tests:** real spike fixtures (`tests/fixtures/coros/`, coordinates redacted) pin units; opt-in live smoke `COROS_LIVE=1 pytest tests/test_coros_mcp_client.py -k live` passed against the real server.

---

## R5.7 §2 — COROS direct sync: OAuth connect + encrypted token storage — 2026-10-07

**[ADDED] Anton can now connect to the runner's COROS account as an OAuth client of the COROS MCP server (plan: COROS direct sync §2; spike: `docs/spikes/coros_mcp_client.md`). Backend only; no poller, no client, no UI yet (§3–§6). Suite 441 → 461 passing. INV-1/INV-9/C9 untouched — nothing here writes runs or mileage.**
- **[ADDED] Migration `7a8b9c0d1e2f`** (additive, down/up round-trip verified on a scratch DB): `coros_connection` (single row id=1; Fernet-encrypted access/refresh tokens, expiry, scopes, region endpoint, DCR `client_id`, `status` connected|reauth_required|disconnected, `last_error`) and `coros_oauth_states` (single-use `state` + encrypted PKCE verifier, 10-min TTL).
- **[ADDED] `services/coros_connection.py`:** DCR (registered once, re-registered if the redirect URI changes), PKCE S256 + `resource` param, callback exchange, lazy refresh under a process lock that re-reads the row inside it (so racing callers burn at most one rotating refresh token — tested with 4 threads). 4xx on refresh → `reauth_required` and no further traffic; 5xx/network → propagates, status untouched. Encryption happens only here.
- **[ADDED] `POST /api/coros/connect`, `GET /api/coros/callback` (public; authorized by `state`), `GET /api/coros/status`** (`routers/coros_connect.py`). Callback redirects to `/settings/sync?coros=connected|error&reason=…`. Caddy's existing `/api/*` matcher already routes the callback; no Caddy change.
- **[ADDED]** `COROS_TOKEN_KEY` (+ `COROS_MCP_URL`, optional `COROS_REDIRECT_URI`/`FRONTEND_URL`) in `.env.example`; **the Hetzner `.env` needs a real `COROS_TOKEN_KEY` before connecting** (missing key → `/connect` returns 503, feature disabled, nothing breaks). `cryptography` pinned in requirements.
- **[ADDED] `DELETE /api/coros/connection`** (runner-approved 2026-10-07): tries to revoke the refresh token at COROS, then **always** deletes tokens locally → `{revoked_remotely: bool}`. COROS's revocation metadata lists no public-client auth method, so remote revoke may be declined; the UI should say which happened. Keeps the DCR `client_id` for reconnect. Suite 461 → 466.
- **Not yet verified:** the live connect from the phone (needs the key set on Hetzner + deploy), and the multi-day unattended refresh proof from the spike.

---

## RA2.2 (R5.2) — mobile UI fixes v2 (header notch + 2-up deals) — 2026-09-10

**[FIXED] Two bugs from real installed-PWA phone use that R5.1 didn't reach: (1) the app header rendered *under* the iOS status bar / Dynamic Island on every route (read as "missing/unreachable"), and (2) the Deals grid was one full-width shoe per row on mobile. Frontend only: no backend, no migration, no serializer touch. One commit per task, `ra2:` prefix. `vite build` clean; backend suite 443 passing (unchanged — no backend touch). Verified with Chromium automation at a 390×844 iPhone viewport BEFORE deploy. Supersedes R5.1's header handling; design_decisions **E13** records both the safe-area contract and the fixed-shell layout.**

- **[CHANGED] `components/layout/Layout.jsx` + `index.html` — header no longer hides under the status bar, and can't scroll off (Task 1):** root cause was **not** the `sticky`/full-bleed logic R5.1 touched — it was that nothing insets the top. `index.html`'s `apple-mobile-web-app-status-bar-style="black-translucent"` + `viewport-fit=cover` means iOS standalone paints web content *under* the notch and the app must inset the top itself via `env(safe-area-inset-top)`; nothing did, so the `h-16` header sat ~50px behind the Dynamic Island on every route. **1a:** `pt-[env(safe-area-inset-top)]` on the shell wrapper (banner + header both clear the notch; no-op at 0 inset). **1b:** converted the shell from `min-h-[100dvh]` document-scroll + `sticky top-0` header to a **fixed-height app shell** — outer `flex h-[100dvh] flex-col`; offline banner + mobile header are static `shrink-0` children *outside* the scroll region (dropped `sticky top-0` — the header can't scroll off because it isn't inside the scroller); `<main>` is now the single scroll container for all routes (`min-h-0 flex-1 overflow-y-auto`). This collapsed the full-bleed special case: `/assistant` is just `flex-1 min-h-0` and `ChatPage`'s own `h-full` fills it — the old `h-[calc(100dvh-4rem)] md:h-[100dvh]` magic is gone. Mobile slide-down menu is now a static `shrink-0` sibling above `<main>` (was `sticky top-16`). Grepped `pages/` for `sticky` — only `Layout.jsx` used it, so nothing depended on viewport-sticky resolution moving into `<main>`. Stale `index.html` comment (claimed `env(safe-area-inset-*)` was "used in index.css" — it never was) rewritten to point at the actual `Layout.jsx` insets.
- **[CHANGED] `pages/Deals.jsx` + `components/ShoeProductCard.jsx` + `components/ColorwaySelector.jsx` + `index.css` — two shoes per row on mobile with a density pass (Task 2):** groups grid `grid-cols-1 sm:grid-cols-2 lg:grid-cols-3` → **`grid-cols-2 lg:grid-cols-3`** (2-up from the smallest breakpoint, 3-up on `lg`). The grid swap alone shipped a cramped card, so: price `text-2xl` → `text-xl sm:text-2xl`; card inner padding `p-4` → `p-3 sm:p-4`; `ColorwaySelector` row `flex flex-wrap` → **`flex min-w-0 gap-[7px] overflow-x-auto scrollbar-none`** (a horizontally-scrollable strip clipped to the card, so the colorway/"?" tiles never bleed past the card's right edge at half width; buttons keep `shrink-0`). New `.scrollbar-none` utility in `index.css` (`@layer utilities`, Firefox + WebKit). **Beyond the brief but required by its "no text overflow" acceptance:** the in-stock badge was being clipped by the card's `overflow-hidden` at ~165px (the price block + badge in `justify-between` didn't fit) — the price/badge row is now `flex flex-wrap … gap-x-2 gap-y-1.5` with `min-w-0` on the price block and `shrink-0` on the badge, so the badge wraps below the price instead of overflowing.

**[VERIFIED]** `npm run build` clean (SW + manifest emitted; pre-existing chunk-size warning only). Backend suite **443 passing** (`backend/venv/bin/pytest -q`; unchanged — no backend touch). **Chromium verification (in-app browser, 390×844, DPR 2)** against the dev server + live backend, all green: static header on `/`, `/deals`, `/training`, `/shoes` (header box unchanged — top stays 0 — after scrolling `<main>` to its bottom, proving it doesn't scroll away); reachable nav from `/assistant` (header visible, toggle reveals the mobile nav, tapping Home routes to `/`); groups grid computes to **2 columns at 390px / 3 at 1280px**; `document.scrollWidth === clientWidth` (no horizontal overflow) on every route — confirms the colorway strip and badge no longer bleed; chat composer visible and not covered on `/assistant`. **Honest limitation:** Chromium reports `env(safe-area-inset-*)` as **0**, so automation cannot verify the Task-1a notch inset — that is a by-hand check on the installed iOS home-screen app after deploy. Playwright's own pinned Chromium refused to install on this macOS 13 host, so the equivalent Chromium-automation surface was used to run the same DOM/computed-style assertions. **Deploy:** frontend only — build on the Mac, `rsync dist/` → `/var/www/anton/`, `chmod -R a+rX`; then **remove + re-add the PWA to the home screen** (or at minimum force-close and reopen) — a lingering service worker / cached shell will otherwise mask the header fix, and the top inset only takes effect on a fresh standalone launch. Decision recorded as design_decisions **E13** (supersedes R5.1's header handling).

---

## RA2.2 (R5.1) — mobile UI tightening pass — 2026-09-04

**[CHANGED] Real phone use of the installable PWA surfaced four desktop-first layout bugs; all four are CSS/layout, none native-only — so R5.1 resolves toward "tighten the PWA," not "go native" (native stays parked). Frontend only: no backend, no migration, no serializer touch. One commit per task, `ra2:` prefix. `vite build` clean; backend suite 443 passing (unchanged — no backend touch). 380px-first (CLAUDE.md §5); `100dvh` + `env(safe-area-inset-*)` throughout since the app draws under the notch/home indicator.**

- **[CHANGED] `components/layout/Layout.jsx` — full-bleed chat no longer swallows the mobile header (Task 1, the "can't get back" bug):** the outer wrapper is now a flex column (`flex min-h-[100dvh] flex-col`); the offline banner and mobile header are non-shrinking children (`shrink-0`), so the `md:hidden` top bar with the hamburger is always reachable on `/assistant`. `<main>` for the full-bleed branch is sized to the space left under the 4rem header — `h-[calc(100dvh-4rem)] md:h-[100dvh]` (definite height, so ChatPage's `h-full` inner scroll regions resolve) — instead of the old `h-screen` that began below the sticky header and overflowed the viewport. Padded routes get `flex-1`.
- **[CHANGED] `components/layout/Layout.jsx` — FAB clearance (Task 4):** the non-full-bleed page wrapper gains `pb-[calc(6rem+env(safe-area-inset-bottom))]` (reset by `sm:p-6` on wider screens), so the last Deals card and its "% OFF" badge clear the `fixed bottom-6` Son-of-Anton FAB and the home indicator on the phone. No padding on the full-bleed branch (the FAB is hidden there — `ChatDrawer` returns null on `/assistant`).
- **[CHANGED] `pages/ChatPage.jsx` — mobile chat layout (Task 2):** root `h-screen` → `h-full` (fills the `<main>` Layout now sizes, killing the double-100vh that was half of Task 1's bug). The 280px conversation aside is `hidden md:flex`; on mobile the list is a `PanelLeft`-triggered slide-over (backdrop + left panel, `md:hidden`) so the thread gets the full 380px. List markup extracted to a shared `ConversationPanel` so desktop aside and mobile slide-over can't drift. Header restructured to stay one row at 380px (mobile "Conversations" button, truncating model-name span `max-w-[36vw] sm:max-w-none`). Composer gains `pb-[calc(1rem+env(safe-area-inset-bottom))]` to clear the home indicator.
- **[CHANGED] `pages/Deals.jsx` — collapsible filter deck on mobile (Task 3):** the six-filter `<Card>` is wrapped in a disclosure collapsed by default on mobile, always-expanded inline on `md+` (`Card` class `md:block` + conditional `hidden`) — mirroring the existing `Watching` collapse pattern. A `md:hidden` "Filters" toggle shows an active-filter count (new `activeFilters` count, `hasFilters` now derives from it); all existing filter state and the Clear-filters affordance are unchanged. Phone now shows header → compact Filters row → shoes immediately.

**[VERIFIED]** `npm run build` clean (SW + manifest emitted; pre-existing chunk-size warning only). Backend suite **443 passing** (unchanged — no backend touch). On-device visual acceptance (header reachable on `/assistant`, hamburger returns to Home/Deals; chat thread full-width with reachable list; Deals filters collapsed with shoes above the fold; last card + badge clear the FAB; composer above the home indicator; no horizontal scroll at ~380px) is the human step post-deploy. **Deploy:** frontend only — build on the Mac, `rsync dist/` → `/var/www/anton/`, `chmod -R a+rX`; then **force-close and reopen the installed PWA** so `autoUpdate` swaps the service worker (a stale SW looks like the fix didn't land). **Out of scope (noted, not built):** raw `## Rotation Status` headings in chat replies (a chat *output* formatting issue — blank-line-before-headings nudge, separate item); drawer-vs-`/assistant` redundancy (both remain; unifying is a separate design call).

---

## mx — minimum-discount threshold for deal qualification — 2026-09-04

**[CHANGED] Deal qualification now requires a minimum discount off MSRP, not merely "strictly below MSRP." Retailers price at `$X.99` against round `$X.00` MSRPs, so nearly every in-stock product qualified by one to five cents and rendered as a "0% OFF" deal (Puma Deviate Nitro Pure $189.99 vs $190.00; Mizuno Hyperwarp Pro $309.99 vs $310.00; norda 005 $324.95 vs $325.00). One commit. No migration; does not touch shoe/run/deal serialization (no T1/T2 precursor). Suite 438 → 443 passing. INV-6 amended (minimum-discount floor); INV-1/INV-9, C9, A4 intact.**

- **[CHANGED] `scrapers/orchestrator.py` — minimum-discount floor at the qualification chokepoint:** new module constant `MIN_DEAL_DISCOUNT_PCT = float(os.getenv("MIN_DEAL_DISCOUNT_PCT", "5.0"))`. `scrape_retailer_for_shoe` now qualifies a deal only when `shoe.msrp` is set, `details['price']` is truthy, and `(shoe.msrp - price) / shoe.msrp * 100 >= MIN_DEAL_DISCOUNT_PCT` (boundary inclusive). The `and is_stocked` conjunction (D8) and the `else` → `deactivate_deal` retirement path are unchanged, so sub-threshold deals retire automatically on the next scrape — **no migration, no backfill**. Docstrings updated on `scrape_retailer_for_shoe` and `DealStore.upsert_deal` (which no longer asserts merely "price < msrp"). Deliberately placed at the single chokepoint, **not** as a downstream filter in `services/deals.py` or the frontend — the R3.2 deal-alert agent and the MCP `get_deals` tool read the `deals` table directly, so a serving-layer filter would leave sub-threshold rows for them to surface.
- **[CHANGED] tests — `test_orchestrator.py` (11 → 16):** new `mx` section — one-cent-below-MSRP is no deal (penny artifact); exactly 5.0% off is a deal (inclusive boundary, `savings_percent == 5.0`); well-above-threshold unchanged; an active deal whose price rises to sub-threshold retires via the `else` branch; a deep single-size clearance ($189.99 vs $310 MSRP, one size in stock) still qualifies (guards the withdrawn-#4 case). Module docstring + the exactly-at-MSRP comment updated off the old "strictly below" wording. No existing case needed a value change (none had asserted a marginal-penny deal).

**[VERIFIED]** Backend suite **443 passing** (`backend/venv/bin/pytest -q`; was 438, +5). No frontend change. **Why 5%:** it separates the two cases the earlier #4 investigation conflated — the scraper reports the cheapest in-stock variant (`_money(pick_min=True)`), so a genuine ~39%-off single-size clearance still qualifies while the `.99`-vs-`.00` artifacts do not. **Deploy:** backend only — `git pull` + `docker compose up -d --build`, then trigger one scrape (the `else` branch retires sub-threshold deals each scrape, so no cleanup script). Tune via `MIN_DEAL_DISCOUNT_PCT` if 5% proves wrong. Decision recorded as design_decisions **B9-v3**; INV-6, domain_model §4.1, and the withdrawn-#4 changelog conclusion corrected.

---

## R4 (#7) — UI-configurable scrape schedule — 2026-09-04

**[ADDED] The nightly scrape schedule (R4.1) is now editable from the Settings page — enable/disable + time, applied at runtime with no restart. No migration (`AppSettings` already existed). Does not touch shoe/run/deal serialization (no T1/T2 precursor). Suite 426 → 438 passing; `vite build` clean. INV-9 (single-process, which makes live rescheduling safe), D4 (scrape lock), C9 (confirmation — a schedule change is reversible config, not gated), and A4 intact.**

- **[CHANGED] `services/schedule.py` — config source, runtime apply, validation (#7 T1):**
  - `get_config(db)` resolves `enabled`/`cron` with precedence **DB (`AppSettings`) → env (`SCRAPE_SCHEDULE_*`) → hardcoded default**, per field, and returns a `source` dict so provenance is visible.
  - `validate_cron(expr)` wraps `CronTrigger.from_crontab` and raises `ValueError` on a bad/out-of-range expression — gated on the write path so a bad cron never reaches storage (a stored-but-unparseable cron would let the job silently fail to register).
  - `apply_config(db)` reconciles the live scheduler (register/reschedule via `replace_existing`, or `remove_job` when disabled); no-op-safe when the scheduler is absent/stopped and degrades gracefully on an invalid *env* fallback cron.
  - `start(db)` now goes through `apply_config` so boot and runtime edits share one path; `get_status(db)` gains `applied_cron` (derived from the **live** job's trigger) + `source` alongside the existing keys, exposing any config/job divergence instead of hiding it. `main.py` lifespan threads a short-lived read-only session into `start(db)`.
- **[ADDED] `PUT /api/admin/schedule` (#7 T2):** body `{enabled, cron}`; the `ScheduleUpdate` schema validates the cron via `schedule_svc.validate_cron` → **422** on a bad expression with storage untouched. Persists both keys, commits, then `apply_config` reschedules the live job. Returns the same shape as `GET /admin/schedule` (extracted to `_schedule_response`) so the frontend seeds its cache from the response. Auth via the app-wide middleware. Not confirmation-gated (C9 is for data mutations).
- **[CHANGED] `pages/SettingsSync.jsx` — editable "Scheduled scraping" card (#7 T3):** enable `Switch`; time picker (HH:MM) as the primary daily control generating `M H * * *`; an Advanced (custom cron) field that opens pre-expanded when the stored cron isn't the daily shape; `useUpdateSchedule` mutation seeds the schedule cache from the PUT response (new next-run time shows at once) then invalidates; a 422 renders inline next to the field; the read-only Next run / Last scheduled run rows stay. Removed the "set `SCRAPE_SCHEDULE_ENABLED` in .env" hint → replaced with an America/Toronto + env-fallback note. Form state seeds from the server and re-syncs on background refetch only while not dirty (a 60 s refetch can't clobber an edit). Single-column, usable at ~380 px.
- **[CHANGED] tests — `test_schedule.py` rewritten/extended (8 → 21):** DB→env→default precedence + provenance; `validate_cron` accept/reject (incl. `0 99 * * *`); `apply_config` register/remove + no-op-safe when scheduler absent; `get_status` reflects a DB value; PUT persists+reschedules+returns `next_run_utc`, invalid cron → 422 with stored value + live trigger untouched, disable → job removed + `next_run_utc` null, unauth → 401/429. Autouse fixture wipes `AppSettings` on the shared engine and resets the scheduler singleton between tests (extends the D6 env-leak isolation to the DB).

**[VERIFIED]** Backend suite **438 passing** (`backend/venv/bin/pytest -q`; was 426, +12). `npm run build` clean (SW + manifest still emitted). Runtime/visual acceptance (toggle on → next-run appears without restart; bad cron → inline 422; toggle off → job removed; delete `AppSettings` rows → env fallback) is the on-device human step post-deploy. **Deploy:** no migration — backend `git pull` + `docker compose up -d --build`; frontend build on the Mac + `rsync dist/` to `/var/www/anton/` + `chmod -R a+rX`; **leave the `SCRAPE_SCHEDULE_*` env vars in place** (they're the fallback now — removing them changes behaviour). Decision recorded as design_decisions **E12**.

---

## Bug batch (v3, scoped) — deals display cap, rotation-alert defaults, offline probe — 2026-09-04

**[FIXED] Three small correctness/UX bugs, one commit each; suite 420 → 426 passing. No invariant changes (INV-6 untouched — investigation confirmed the "$189.99 not on sale" report was a real single-size clearance the scraper correctly picked, so the deals-qualification concern was withdrawn; INV-1/INV-9, C9, A4 intact). No serialization-shape change.**

> **Correction (2026-09-04, superseded by the `mx` entry below):** the "$189.99" item was indeed a genuine single-size clearance, but the broader conclusion that the ~45 on-sale count was *mostly* legitimate was **partly wrong**. A large share were `$X.99`-vs-round-`$X.00` **penny artifacts** (0%-OFF "deals"). INV-6 *did* need to change — a minimum-discount floor (`MIN_DEAL_DISCOUNT_PCT`, default 5%) was added in the `mx` session. Don't re-derive "the count is fine."

- **[CHANGED] #5 — `/api/deals` display cap raised 100 → 500** (`services/deals.py` `list_deals` default + `routers/deals.py` `get_deals` default). The Deals "On sale now" section relied on the default `limit=100`, so with ~45 shoes genuinely on sale the runner saw only the top ~18 by savings. At single-user scale the active-deal count sits in the low hundreds; `skip`/`limit` stay functional for any paginated caller. No data change. Test: with 150 active deals across 30 shoes, `list_deals` returns all 150 and DISTINCT `shoe_id` = 30 (`test_deals.py`).
- **[FIXED] #3 — false "offline" ribbon.** `useOnline.js` probed `HEAD /health`, but `/health` only declared `GET` → the probe got **405**, `res.ok` was false, and the SPA flipped to a false offline state on a perfectly reachable server. Fix both sides: (a) frontend now probes with **GET** and treats **any resolved HTTP response** (even non-2xx) as online — only a network-level throw means offline; (b) `/health` now accepts **HEAD as well as GET** (`@app.api_route(..., methods=["GET","HEAD"])`; both already public via `PUBLIC_PATHS`) as belt-and-suspenders for future HEAD probes/monitors. Test: `HEAD /health` → 200 (`test_auth.py`). This supersedes the RA2.2 entry's "HEAD /health probe" detail below.
- **[ADDED] #8 — owned-shoe `mileage_limit` defaults by `shoe_type`.** All 24 owned shoes had `mileage_limit = NULL`; `rotation.retirement_pipeline` excludes NULL-limit shoes (no denominator), so the Home shoe-health alert had never had anything to show. New product-rule map `DEFAULT_MILEAGE_LIMITS` + `default_mileage_limit()` in the pure `app/utils/shoe_types.py` (racers 450, tempo/intervals 500, trail 600, daily_trainer/long_run/recovery 700; fallback 600 for NULL/off-vocabulary), documented in `docs/domain_model.md` §4.5b. Applied on owned-shoe **CREATE** when `mileage_limit` is omitted (still editable via `PUT /owned-shoes/{id}`; an explicit value is never overridden). One-time backfill migration `2b3c4d5e6f7a`: reads DISTINCT `shoe_type` over the NULL-limit rows and applies a **frozen copy** of the map; **reversible** downgrade (guarded on value == default so user-set limits survive) — verified up+down on a temp DB with a user-set limit preserved. **E4 discipline on the server run:** take `shoe_deals.db.bak-mileage-defaults` before applying and reconcile NULL-vs-non-NULL `mileage_limit` counts pre/post. Tests: default map + fallback, create-defaults-by-type, explicit-limit-kept, and a shoe created past 75% of its defaulted limit surfacing in `retirement_pipeline` (`test_owned_shoes.py`).

**[VERIFIED]** Backend suite **426 passing** (`backend/venv/bin/pytest -q`; was 420, +6). `npm run build` clean (SW + manifest still emitted; offline-hook change only). **Deploy:** `git pull && docker compose up -d --build`; run the #8 migration once on the server (`alembic upgrade head` with the backup + reconciliation above); frontend rebuild + push for #3/#5. On-device offline-ribbon verification is the one remaining human step.

---

## RA2.2 — Progressive Web App pass (installable + offline READ; writes stay online-only) — 2026-08-31

**[ADDED] Anton is now an installable PWA: home-screen icon, standalone launch, offline app-shell + last-loaded-data reads. Writes deliberately require connectivity — no offline write-queue (deferred to a gated R5.x item, `RA2_2_PWA_PLAN.md` §6) because replaying confirmation-gated mutations against stale state would break INV-1 (mileage ledger) / INV-9 (single writer) / C9 (confirmation gate). Frontend-only over the already-remote, already-authed RA2.1 SPA plus a two-matcher Caddy header touch; no backend code, no new endpoint, no schema, no migration. Backend suite unchanged at 420 passing; `vite build` clean (SW + manifest emitted). Auth model (RA2.1 session cookie), transport auth, and every invariant untouched.**

- **[ADDED] `frontend/vite.config.js` — `vite-plugin-pwa` (`registerType: 'autoUpdate'`):** web manifest (`name/short_name` "Anton", `display: standalone`, `orientation: portrait`, `start_url`/`scope` `/`, `theme_color`/`background_color` `#0e0f11` from the `--background` token); Workbox precache of the built shell (`globPatterns` over js/css/html/svg/png/ico/fonts, 20 entries); `navigateFallback: /index.html` mirroring Caddy's `try_files`, with a denylist for `/api`, `/mcp`, `/health`, `/authorize`, `/token`, `/revoke`, `/oauth`, `/.well-known` so a navigation never resolves the SPA shell over a backend route; `cleanupOutdatedCaches` + `clientsClaim` + `skipWaiting` so an `autoUpdate` deploy doesn't strip-mine storage. `devOptions.enabled: false` (SW off in `vite dev`). **Runtime cache (§3 offline READ):** a single `NetworkFirst` entry scoped to **same-origin GET `/api/*`** (5s network timeout, 100-entry / 7-day cap, `statuses:[200]`) — the auth session endpoint `/api/auth/session` is **explicitly excluded** so no session/credential state is ever cached.
- **[ADDED] PWA icons — `frontend/public/icon.svg` (source) + generated `pwa-{64,192,512}.png`, `maskable-icon-512x512.png`, `apple-touch-icon-180x180.png`, `favicon.ico`:** generated by `@vite-pwa/assets-generator` via `frontend/pwa-assets.config.js` (`minimal-2023` preset, all variants `padding: 0`, green `#16a34a` background). The source SVG is the existing favicon mark (brand green `#16a34a` + `#0a0f0d` strokes) scaled to a full-bleed 512 square with the mark inset within the maskable safe zone — so every variant renders edge-to-edge with no white letterboxing. `npm run generate-pwa-assets` regenerates. **The mark is still the placeholder favicon glyph** — upgrade when the real Anton logo lands (known backlog item).
- **[ADDED] `frontend/index.html` — iOS PWA meta/link tags:** `apple-touch-icon`, `apple-mobile-web-app-capable`/`mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style: black-translucent`, `apple-mobile-web-app-title`, `theme-color #0e0f11`, and `viewport-fit=cover` (iOS ignores most of the manifest; these are the install/standalone hints on the runner's actual Safari platform).
- **[ADDED] `frontend/src/lib/queryClient.js` — React Query client + IndexedDB persistence (§3):** the query cache is persisted to IndexedDB (`@tanstack/query-async-storage-persister` + `idb-keyval`, no localStorage ceiling) so a cold offline launch shows last-loaded rotation/deals/training instead of skeletons. `gcTime` raised to 7 days (an entry GC'd from memory drops from the snapshot); `dehydrateOptions.shouldDehydrateQuery` persists **successful** queries only and never `auth*` keys. **`clearOfflineData()`** wipes in-memory + IndexedDB + the `anton-api-reads` SW cache. `main.jsx` now uses `PersistQueryClientProvider` and calls `clearOfflineData()` on the app-wide `anton:unauthenticated` event (logout + any mid-session 401).
- **[ADDED] `frontend/src/hooks/useOnline.js` — real connectivity signal:** `navigator.onLine` + a `HEAD /health` no-store probe (`/health` is backend-routed, never SW-cached, so the check hits the real network), re-checked on `online`/`offline` events and foreground resume. Drives the offline indicator; the hard write-enforcement is the axios guard below.
- **[ADDED] `frontend/src/components/pwa/OfflineIndicator.jsx` + wired into `Layout.jsx`:** a sticky warning-token banner ("Offline — showing last synced data. Changes are paused until you reconnect.") shown only when offline — honesty over the illusion of live data. Renders above all sticky chrome; safe-area-inset padding for standalone iOS.
- **[CHANGED] `frontend/src/services/api.js` — axios write-guard (§4):** a request interceptor rejects any mutating method (POST/PUT/PATCH/DELETE) with "You're offline — this needs a connection." when `navigator.onLine === false`, **before** it fires — nothing is silently queued and no confirmed action commits later against stale state (protects INV-1/INV-9/C9). GETs pass through so the offline-read caches can serve. `frontend/src/hooks/useChatStream.js` gets the same guard inline (chat send is a `fetch()`, not axios, so it bypasses the interceptor).
- **[CHANGED] `frontend/src/components/auth/AuthGate.jsx` — offline-launch handling (§3):** a cold offline launch can't reach the `GET /api/auth/session` probe; since the httpOnly session cookie is still on the device, a probe failure **while offline** now enters the app optimistically (so the persisted cache is readable) rather than bouncing to login — a real 401 on the next online request still drops back to login. A genuine logged-out response (`200 {authenticated:false}`) instead calls `clearOfflineData()` before showing login. Without this, offline launch would be unusable (the whole point of §2/§3).
- **[CHANGED] `deploy/Caddyfile` — PWA static-serving headers (§5):** `Cache-Control: no-cache` on `sw.js` / `registerSW.js` / `workbox-*.js` (the SW script must always revalidate so deploys propagate; Workbox/Vite still revision the precache) and `Content-Type: application/manifest+json` on `manifest.webmanifest`. Verified the RA2.1 `@backend` matcher does not swallow these paths (none match `/api|/mcp|/health|/authorize|/token|/revoke|/oauth|/.well-known`).
- **[ADDED] deps:** `vite-plugin-pwa`, `@vite-pwa/assets-generator` (dev); `@tanstack/react-query-persist-client`, `@tanstack/query-async-storage-persister`, `idb-keyval`.

**[VERIFIED]** Backend suite **420 passing** (`backend/venv/bin/pytest -q`; no backend change). `npm run build` clean — 20 precache entries (1.15 MiB), `dist/sw.js` + `dist/workbox-*.js` + `dist/manifest.webmanifest` + `registerSW.js` emitted, manifest lists all four icon entries incl. maskable, index.html carries the injected `<link rel=manifest>` + register-SW script + iOS tags. `vite preview` + `curl -I`: `sw.js` → `text/javascript`, `manifest.webmanifest` → `application/manifest+json`, `pwa-512x512.png` → `image/png`, all 200. **Remaining acceptance is on-device (needs the deployed HTTPS host):** deploy (`git pull && docker compose up -d --build` + Caddy reload), then on the runner's iPhone Safari — "Add to Home Screen" installs with the icon, launches standalone (no browser chrome); airplane-mode cold launch shows last-loaded rotation/deals/training with the offline banner; every write control cleanly refuses offline with no queued side effect on reconnect; `curl -I` the SW on prod shows `Cache-Control: no-cache`. No frontend console-error check was possible headless — verify 0 console errors during the on-device pass.

---

## RA1.6 — Fix HTTPS→HTTP downgrade on the /mcp trailing-slash redirect — 2026-08-29

**[FIXED] Every `/mcp` POST from the claude.ai connector got a 307 redirect to `http://anton.musasouled.com/mcp/` — http, not https. Uvicorn wasn't told to trust Caddy's `X-Forwarded-Proto: https`, so Starlette built the mounted MCP app's trailing-slash redirect from Uvicorn's own (http) view of the request and downgraded it. OAuth-aware clients refuse to follow an HTTPS→HTTP redirect, so the connector showed "Authorization with anton failed" even though OAuth token issuance was already working end-to-end (RA1.1c) — a purely post-auth transport bug. Deploy-config only: no code, no schema, no migration, no frontend, no test delta (suite unchanged at 420). Transport-auth and INV-9 single-worker untouched.**

- **[CHANGED] `backend/entrypoint.sh` — `UVICORN_CMD` gains `--proxy-headers --forwarded-allow-ips="*"`:** makes Uvicorn honor Caddy's `X-Forwarded-Proto: https` (already sent by the `@backend` reverse_proxy block, `deploy/Caddyfile:31`), so trailing-slash and any other Starlette-emitted redirects say `https://`. `"*"` is safe — Uvicorn only ever receives traffic from Caddy over the container's internal network; nothing external reaches it directly. The `"*"` stays quoted so the token survives both invocation paths as literal `*` without glob-expanding against `/app`: the Litestream path runs the command via `sh -c "$UVICORN_CMD"`, and the dev fallback was changed from `exec $UVICORN_CMD` to `exec bash -c "$UVICORN_CMD"` so the same shell-quoting applies (verified both paths tokenize to `--forwarded-allow-ips=*` with no glob).
- **[UNCHANGED] `deploy/Caddyfile`** — already sends `header_up X-Forwarded-Proto {scheme}` (from RA2.1); no duplicate added.

**[VERIFIED]** `bash -n backend/entrypoint.sh` clean; both exec paths confirmed (in a sandbox with dummy files present) to pass `--forwarded-allow-ips=*` literally with no glob expansion. No pytest impact (deploy-config change). **Acceptance runs post-deploy on the server** (endpoint unreachable from the dev sandbox): after `git pull && docker compose up -d --build`, `curl -sI -X POST https://anton.musasouled.com/mcp -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' | grep -i location` must show `Location: https://…/mcp/` (not http://); a named bearer `/mcp/` call still returns 200; the claude.ai connector completes connect + tool listing; desktop `mcp-remote` still connects.

---

## RA1.1c — Support public (PKCE-only) OAuth clients for the MCP connector — 2026-08-12

**[FIXED] The claude.ai connector could not complete the OAuth token exchange: it authenticates at `/token` as a PUBLIC client (PKCE only, no secret), but `get_static_client()` never set `token_endpoint_auth_method`, so the SDK's `ClientAuthenticator` read it as Python `None`, fell through every branch, and raised `unauthorized_client — Unsupported auth method: None` — blocking the exchange even with the secret blanked. Anton is now a proper public PKCE client (the OAuth 2.1 / MCP-preferred posture for a single personal connector) while still supporting a confidential client when a secret IS configured. Suite 419 → 420 passing (+5 new OAuth tests, −1 pre-existing failure fixed). One commit; feature (`mx:`-free). Transport-auth only — `/mcp` routing, the RA2.1 session-cookie path, named bearer tokens, and the confirmation gates (INV-8/C9) are untouched; INV-9 single-worker unaffected.**

- **[CHANGED] `backend/app/services/oauth.py` — `get_static_client()` sets `token_endpoint_auth_method`:** `"none"` when no secret is configured (public PKCE client → SDK's `ClientAuthenticator` takes its `== "none"` branch and skips secret validation, since `client_secret` is `None`), `"client_secret_post"` when a secret IS set (confidential path unchanged). Commented with the *why* (leaving it `None` is what raised "Unsupported auth method: None").
- **[CHANGED] `backend/app/main.py` — advertise `"none"` in AS metadata:** the SDK's `build_metadata` hard-codes `token_endpoint_auth_methods_supported` to the two confidential methods only. Rather than fork that logic, we rebuild the metadata via the SDK's own `build_metadata`, append `"none"` (to both `token_endpoint_auth_methods_supported` and, when present, `revocation_endpoint_auth_methods_supported`), and swap **only** the `/.well-known/oauth-authorization-server` route via `MetadataHandler` + `cors_middleware`. `/authorize`, `/token`, `/revoke` (SDK) and the RFC 9728 `/.well-known/oauth-protected-resource` route (`routers/oauth.py`) are left exactly as produced.
- **[ADDED] `backend/tests/test_oauth_public_client.py` (+5):** no secret → `token_endpoint_auth_method == "none"` and `client_secret is None`; secret set → `"client_secret_post"` and the secret round-trips; `ClientAuthenticator.authenticate_request` accepts a public-client `/token` POST (client_id only, no `Authorization` header, no `client_secret`) without raising; `GET /.well-known/oauth-authorization-server` lists `"none"` (and keeps the two confidential methods). Secret-sensitivity handled with `monkeypatch` because `load_dotenv()` reloads `ANTON_OAUTH_CLIENT_SECRET` from the live `.env` at import time.
- **[FIXED] `backend/tests/test_oauth.py::test_token_path_is_public` — pre-existing failure (unrelated to this feature; failed identically on clean HEAD, flagged in the RA2.1 entry below).** The installed `mcp[cli]` SDK answers a missing `client_id` with `401 unauthorized_client` (an OAuth-layer response), so the old `assert status != 401` was wrong. Rewritten to assert its true intent — the request reached the OAuth handler (JSON body with an `"error"` field) rather than being stopped by `BearerAuthMiddleware` (empty-body 401 with `WWW-Authenticate: Bearer realm="Anton"`).

**[VERIFIED]** Full suite **420 passing** (`backend/venv/bin/pytest -q`, was 419+1-failing). Acceptance checked end-to-end through the real ASGI `/token` route with the secret blanked (`ANTON_OAUTH_CLIENT_SECRET=""`): a public-client `authorization_code` exchange with a dummy code returns **`invalid_grant`** (NOT `unauthorized_client`), and `GET /.well-known/oauth-authorization-server` returns `token_endpoint_auth_methods_supported = ["client_secret_post","client_secret_basic","none"]`. No schema change, no migration, no frontend change (no `vite build` needed). **Deploy:** `git pull && docker compose up -d --build`, set `ANTON_OAUTH_CLIENT_SECRET=` (empty) in `backend/.env`, restart, then **delete and re-add** the claude.ai connector with the secret field BLANK (stale client state reproduces the failure).

---

## RA2.1 — SPA served behind a session-cookie login (retires the baked `spa` bearer) — 2026-07-20

**[ADDED] The SPA now authenticates with an httpOnly `anton_session` cookie issued after a password login, so the built bundle carries no secret (closes the RA1 non-goal: "baked VITE_ANTON_SECRET not acceptable in a public bundle"). Session auth is a THIRD credential type alongside named bearer tokens (desktop/loopback) and OAuth 2.1 — the /mcp mount, the claude.ai connector, and the named-bearer paths are untouched. Suite 400 → 415 passing (+15; the pre-existing `test_oauth::test_token_path_is_public` failure is unrelated — it fails identically on clean main). `vite build` clean; dist grepped free of any bearer token.**

- **[ADDED] `backend/app/models/models.py` — `AuthSession` ORM + `alembic/versions/1a2b3c4d5e6f_sessions_table.py`:** `sessions` table (hashed ≥256-bit id, `expires_at`, `created_at`); purely additive, reversible `downgrade`, E4-light (no data moved). **down_revision is `a2b3c4d5e6f7`** (owned_shoe_review_draft — the true single head; `0b1c2d3e4f5a` oauth_tables is *not* the head). `test_migrations.py` EXPECTED_TABLES += `sessions`.
- **[ADDED] `backend/app/services/sessions.py`:** `create_session` / `verify_session_sync` / `delete_session` + `session_ttl_seconds` — mirrors `services/oauth.py` (256-bit `token_hex(32)`, stored as SHA-256 hex, sync DB calls acceptable under INV-9). TTL via `SESSION_TTL_DAYS` (default 14).
- **[ADDED] `backend/app/routers/session.py` (`/api/auth`):** `POST /session` (validate `ANTON_LOGIN_PASSWORD` via `secrets.compare_digest`, reuse `login_failure_limiter`, set httpOnly+Secure+SameSite=Lax cookie) · `DELETE /session` (logout: delete row + clear cookie) · `GET /session` (public probe → `{authenticated}`). Registered in `main.py`; the path is in `PUBLIC_PATHS`.
- **[CHANGED] `backend/app/middleware/auth.py` — third auth branch + CSRF:** after named-bearer and OAuth fail, read the `anton_session` cookie and `verify_session_sync` → `scope["anton_client"]="session"`. `_authorized` now returns the client type (str|None). **CSRF (cookie-auth only):** mutating `/api/*` requests authenticated by the cookie require `Origin == ANTON_HOST_URL` (exact) → else 403; GET/HEAD and SSE (EventSource is GET) exempt; bearer/OAuth exempt (no cookie); enforcement skipped when `ANTON_HOST_URL` unset (dev — SameSite=Lax is the guard). Pure-ASGI/streaming-safe preserved.
- **[CHANGED] `frontend/src/services/api.js`:** removed `VITE_ANTON_SECRET`/`ANTON_SECRET` entirely; axios `withCredentials: true`; `authHeaders()` now returns `{}`; response interceptor fires an `anton:unauthenticated` window event on 401 (except the probe). New `authApi` (probe/login/logout). Chat fetch(), scrape-SSE fetch(), and the chat resource/provider fetches now send `credentials: 'include'`.
- **[ADDED] `frontend/src/components/auth/{AuthGate,LoginView}.jsx` + Layout logout:** AuthGate probes `GET /api/auth/session` on load (and listens for the 401 event) to switch login-vs-app; LoginView is a password gate (design-token styled, mobile-ok); Layout gained a "Sign out" control (desktop + mobile) that calls `DELETE /api/auth/session` then drops to login.
- **[CHANGED] `deploy/Caddyfile`:** routing split — an explicit `@backend` matcher (`/api`, `/api/*`, `/mcp`, `/mcp/*`, `/authorize`, `/token`, `/revoke`, `/oauth/login`, `/.well-known/oauth-authorization-server`, `/health`) reverse-proxies to the backend with `flush_interval -1` + `X-Forwarded-*`; everything else is `file_server` over the built `dist` with an `index.html` try_files fallback and **no basic_auth** (the login page + cookie is the gate).
- **[REMOVED] Cleanup:** the `spa:` entry retired from `ANTON_TOKENS` (backend `.env.example` + `main.py` fail-fast example); `frontend/.env.example` `VITE_ANTON_SECRET` removed; `SESSION_TTL_DAYS` documented; `ANTON_LOGIN_PASSWORD` note now covers both the OAuth login and the SPA session login.
- **[ADDED] `backend/tests/test_auth.py` (+15):** valid/invalid/absent/expired session cookie; CSRF wrong-origin/missing-origin → 403, matching-origin → 200, GET exempt, dev-skip, bearer-write exempt; session login wrong-password → 401, correct → Set-Cookie (httpOnly/Secure/SameSite=lax), public probe, login rate-limited → 429. Login tests inject their own limiter so they never deplete the `login_failure_limiter` singleton shared with `test_oauth.py`.

**[VERIFIED]** `backend/venv/bin/pytest -q` → **415 passing** (1 pre-existing unrelated failure, confirmed identical on clean main: 400→415, +15). `npm run build` clean; `grep -riE 'bearer [a-f0-9]{16}|VITE_ANTON_SECRET' dist/` → nothing. Middleware CSRF/cookie branches tested directly (streaming-safe, no body buffering). /mcp routing + OAuth 2.1 connector paths untouched (E9 intact); A7 pins untouched.

---

## D7 follow-up — plural "juniors" slipped the kids filter — 2026-07-14

**[FIXED] Kids shoes still on the deals UI after D7. Root cause: `is_kids_shoe`'s `\b(?:junior|…)\b` matched the singular keyword but not its plural — `\bjunior\b` never matches "juniors" because the trailing "s" blocks the word boundary. JD Sports slugs read `adidas-juniors-adizero-…` / `nike-juniors-pegasus-42-…`, so those listings passed both the scrape-time filter AND `/admin/cleanup-kids-shoes`. Fix + live-DB cleanup. Suite 399 passing.**

- **[CHANGED] `backend/app/scrapers/base_scraper.py`:** `_KIDS_SHOE_RE` now closes with `)s?\b` instead of `)\b`, so every keyword catches its plural/possessive form. Optional `s` is harmless on tokens that are never pluralised, and `\b` still prevents over-matching into unrelated words (`juniorx` stays a non-match). One-line regex change; commented with the why.
- **[ADDED] `backend/tests/test_kids_filter.py` — 4 cases:** plural `juniors` in adidas + nike JD Sports URL slugs (caught), a second nike-juniors slug, and the `juniorx` over-match guard (not caught). Filter tests 26 → 30.
- **[CHANGED] Live DB cleanup (`/Users/musasouled/anton-data/shoe_deals.db`):** backed up to `shoe_deals.db.bak-juniors-cleanup`, then removed **4 active deals** (2× adidas Adizero Evo SL juniors, 2× Nike Pegasus 42 juniors) + **159 stale price_records** matching the fixed filter — the pre-fix rows the D7 scrape-time filter can't reach retroactively. Post-cleanup verification: 0 kids deals, 0 kids price_records remain; 588 → 584 deals.
- **[VERIFIED]** Full suite **399 passing** (`venv/bin/pytest tests/ -q`). No schema change, no migration. No server was running during the DB edit. No UI change (the deals list reads the now-clean `deals` table).

---

## R4.6 — New-Retailer Onboarding Agent (MAINTENANCE_PLAN I1) — 2026-07-14

**[ADDED] Promoted MAINTENANCE_PLAN I1 to roadmap R4.6 and shipped it: a confirmation-gated workflow that takes a retailer with no working scraper from "row in the DB" to either scraping or an honest unscrapable verdict, reusing `platform_detection` + the scrapability dry-run + the `scrape_health` view. Suite 374 → 395 (+21). Backend + MCP + REST; no schema change, no migration, no UI.**

- **[ADDED] `backend/app/services/onboarding.py` — the whole feature, write paths narrow and read-only detection separate:**
  - `retailers_needing_onboarding(db)` — the onboarding queue: active retailers with no *working* scraper (checked inspectively via `_has_working_scraper` — bespoke-by-name / shopify / algolia-with-creds — without instantiating a scraper) that aren't flagged unscrapable. SAIL (bespoke, platform=custom) is correctly excluded.
  - `probe_retailer(db, id, *, sample_brand, sample_model)` — **read-only**: `determine_platform` sniff, then a real `search_products_filtered` dry-run against a candidate scraper built by `build_dynamic_scraper` from the *proposed* platform/config on a **transient (non-session-added) Retailer**, so probing never persists a platform change (covered by `test_probe_does_not_persist_platform`). Sample shoe = caller-supplied → first active watchlist `Shoe` → `("Nike","Pegasus")` fallback. Returns detected_platform, proposed_scraper_config, dry_run, recommendation, note.
  - `apply_onboarding(db, id, *, platform, scraper_config)` — the **single write path** for wiring a generic scraper: sets platform + config, enables scraping. Guards: platform must be shopify/algolia (custom → `ValueError`, routes to mark_unscrapable), algolia requires complete creds. `LookupError` on missing.
  - `mark_unscrapable(db, id, *, reason)` — records `{unscrapable: True, unscrapable_reason}` on `scraper_config`, disables scraping (the Sporting Life precedent), so the row leaves the queue and the R4.5 watchdog stops nagging. Blank reason → `ValueError`.
- **[CHANGED] `backend/app/services/scrape_history.py` — `scrape_health` now returns `needs_onboarding`** (calls `onboarding.retailers_needing_onboarding`, imported *locally* inside the function to avoid an onboarding→registry→scrapers module-load cycle). The watchdog and the onboarding agent share one health view: a retailer that never had a scraper is a known gap, not a "quietly broken" one.
- **[ADDED] `backend/app/mcp_server.py` — 4 tools + 1 prompt (R4.6 section):** `get_onboarding_queue` (read), `probe_retailer` (read), `onboard_retailer` (**confirm-gated** write — `confirm=False` previews, INV-8), `mark_retailer_unscrapable` (**confirm-gated** write), and the `retailer_onboarding` guided prompt. `scrape_health` tool docstring updated to describe `needs_onboarding`.
- **[ADDED] `backend/app/routers/retailers.py` — REST parity (CLAUDE.md §4.2):** `GET /retailers/onboarding/queue`, `POST /retailers/{id}/probe`, `POST /retailers/{id}/onboard`, `POST /retailers/{id}/mark-unscrapable` — thin adapters over the same service (`LookupError→404`, `ValueError→400`). Route order verified: the `/onboarding/queue` + `/{id}/…` suffixes don't collide with the existing `GET /retailers/{id}`.
- **[ADDED] `backend/tests/test_onboarding.py` — 21 tests:** queue inclusion/exclusion across all six cases (custom/shopify/algolia±creds/bespoke/unscrapable/inactive); probe custom-vs-shopify-vs-empty + no-persist + missing→LookupError (scraper stubbed, no network); apply shopify/algolia/bad-creds/custom/missing; mark-unscrapable record/blank/missing; `scrape_health.needs_onboarding` integration.

**[VERIFIED]** Full suite **395 passing** (`backend/venv/bin/pytest tests/`, was 374). `import app.main` + `import app.mcp_server` clean (no import cycle). Route table inspected — 4 new `/api/retailers/*` paths register without conflict. No schema change (unscrapable flag rides the existing nullable `scraper_config` JSON), no migration, no frontend change (no `vite build` needed).

---

## Rename R2/R3/R4 — GitHub + folder rename to `anton`, downstream sweep — 2026-07-14

**[CHANGED] Completed the rename R1 deferred: the user renamed the GitHub repo (`running-shoe-deals` → `MusaCodes17/anton`) and the local folder (→ `anton`); this pass repointed the git remote and swept every stale downstream reference. Docs/config only — no app code, no schema. One `mx:` commit.**

- **[CHANGED] Git remote repointed:** `origin` was still `…/running-shoe-deals.git` (working only via GitHub's rename redirect) → `git remote set-url origin git@github.com:MusaCodes17/anton.git`; verified reachable with `git ls-remote`.
- **[FIXED] Broken hardcoded paths** (the folder rename made these point at a non-existent dir): `.claude/commands/migrate.md` `cd …/running-shoe-deals/backend` → `…/anton/backend` (the `/project:migrate` command would have failed); `backend/README.md` project-tree root + `cd` path.
- **[CHANGED] Docs now stating the repo/folder as `anton`:** `CLAUDE.md` §1 intro, `docs/ai_context.md`, `docs/project_state.md` (§1 intro + rebrand status row), `docs/domain_model.md` glossary, `docs/architecture.md` (Repository line + folder tree), `CLAUDE_DESKTOP_SETUP.md` MCP config key (`running-shoe-deals` → `anton`).
- **[CHANGED] Decision + debt records:** `design_decisions.md` E6 verdict → **🔁 Superseded — rename executed 2026-07-14** (R1/R2/R3 all done; only `shoe_deals.db` retained); `refactoring/tech_debt.md` §2.4 → **Resolved**; `MAINTENANCE_PLAN.md` §4 R2/R3/R4 marked done.

**Retained by design (unchanged):** the **`shoe_deals.db` filename** — the Litestream replica path and `DATABASE_URL` (`docker-compose.yml`, `deploy/*.sh`) key off it; renaming it is a data-migration risk, not a find-replace (E6). The `mcp_server` tool docstring "list active running shoe deals" is domain description, not a brand string — left. `.claude/worktrees/*` (separate branches) and `docs/archive/*` / prior changelog entries (historical record) left as-is.

**[VERIFIED]** `git remote get-url origin` → `…/anton.git`, reachable; acceptance grep on the main tree — remaining `running-shoe-deals` hits are only the retained `shoe_deals.db` filename, historical `docs/archive`/changelog entries, and separate-branch worktrees. No code/tests touched (suite unchanged at **374**); no build surface changed.

---

## T5 — deal-domain tests (already covered; +2 gap tests) + ledger fix — 2026-07-14

**[CHANGED] MAINTENANCE_PLAN T5 was stale: its listed gaps shipped 2026-07-08 (`5cb5c56`). Added 2 genuinely-missing orchestrator tests and corrected the ledger. Suite 372 → 374 (+2). One `mx:` commit.**

- **[VERIFIED] T5's listed gaps were already covered** by `test_deal_store.py` (commit `5cb5c56`, *"r2: close deal-domain test gaps"*, **2026-07-08** — 5 days before MAINTENANCE_PLAN was written; the plan author missed it): deal retirement (`deactivate_deal`), requalification round-trip, all three orphan-retirement non-empty-guard cases (B10), and promo manual-beats-scraped (D6). `test_orchestrator.py` covers the MSRP truth table + the D2 partial-detail orphan guard + the D8 OOS retire/requalify cases.
- **[ADDED] `test_orchestrator.py` — 2 new tests filling real gaps (INV-6 / B9-v2):** `test_price_below_target_but_above_msrp_is_not_a_deal` (qualification compares to MSRP, never `target_price` — a price under a generous target but at/above MSRP is no deal; guards the "don't reintroduce target into deal math" trap) and `test_price_requalifies_after_rising_above_msrp` (the price analogue of the D8 stock-return requalify: retire on price-rise, fresh active deal on price-drop-back, retired row preserved).
- **[CHANGED] Ledger reconciliation:** `tech_debt.md` P1-4 and §8.1 struck to **Resolved** (I had wrongly re-narrowed P1-4 as "still uncovered" during T8 — I'd missed `test_deal_store.py`; corrected here). Header re-stamp added. The only residual is HTTP-layer tests for the deal *endpoints* (tech_debt §8.2 — a separate P2 item, not T5). MAINTENANCE_PLAN T5 row struck with the explanation.

**[VERIFIED]** Full suite **374 passing** (`backend/venv/bin/pytest tests/`). No code changed — tests + docs only.

---

## Rename R1 — in-repo product strings → Anton (+ H3) — 2026-07-14

**[CHANGED] Flipped the in-code product strings from "Running Shoe Deal Finder" / "running-shoe-deals" to "Anton" (MAINTENANCE_PLAN §4 R1; H3). Repo name, folder path, and DB filename deliberately retained (R2/R3, at cutover). Suite 372; `vite build` clean. One `mx:` commit.**

- **[CHANGED] Backend product strings:** `app/main.py` FastAPI `title` ("Running Shoe Deal Finder" → "Anton"), `description`, and root `"message"` ("Anton API"); `mcp_server.py` `FastMCP("running-shoe-deals")` → `FastMCP("anton")` (the connector-visible server name) + the COROS-sync agent prompt ("for Anton, the user's personal running platform"); `scrapers/platform_detection.py` probe User-Agent (`anton platform probe`).
- **[CHANGED] H3 — chat `SYSTEM_PROMPT` (`services/chat_service.py`):** "built into the Running Shoe Deal Finder" → "built into Anton (the user's personal running platform)". This was the one *user-visible* pre-brand string (refactor.md L4b) — now fixed. `Son of Anton` naming unchanged.
- **[CHANGED] READMEs + package name:** `backend/README.md` and `frontend/README.md` headers; `frontend/package.json` + `package-lock.json` `name` → `anton-frontend`; dev-script banners in `run.py`/`view_db.py`/`test_scraper.py`.
- **[UNCHANGED — already Anton]:** OAuth login page (`title`/`h1`), SPA `index.html` `<title>`, `docker-compose.yml` service/image (`anton`/`anton-backend`), `deploy/Caddyfile`.
- **[CHANGED] Docs reconciliation (reversing part of E6, CLAUDE.md §11):** `design_decisions.md` E6 verdict → **🔁 Partially superseded** (in-repo strings flipped R1; repo/folder/DB filename retained pending R2/R3 — the DB filename is load-bearing for the Litestream replica path); `project_state.md` §4 rebrand row, `domain_model.md` §7.1 glossary, `tech_debt.md` §2.4, and `refactor.md` L4b(b) all updated/struck to reflect the new state.

**Retained by design (R1 scope):** repo name `running-shoe-deals`, the local folder, and `shoe_deals.db` — renamed in R2 (GitHub) / R3 (folder), targeted at/around RA1.5 so the deployed host + connector URL are born with the final name. The `mcp_server` tool docstring "list active running shoe deals" is domain description (deals on running shoes), not a brand string — correctly left.

**[VERIFIED]** Import smoke: `app.title == "Anton"`, `mcp.name == "anton"`, `SYSTEM_PROMPT` updated. No test asserted the old strings; full suite **372 passing**; `vite build` clean. Acceptance grep: remaining `running-shoe-deals` hits are only retained path/repo names + historical `docs/archive`/`changelog`.

---

## H2 — relocate completed plans to docs/archive/ + citation sweep — 2026-07-14

**[CHANGED] Moved the 9 completed execution plans out of the repo root into `docs/archive/` and updated every path citation in the living docs. Docs-only; suite unchanged at 372. One `mx:` commit.**

- **[CHANGED] `git mv` (blame-preserving) → `docs/archive/`:** `REDESIGN_PLAN.md`, `SECURITY_PASS_PLAN.md`, `TRAINING_DEPTH_PLAN.md`, `CHAT_PERSISTENCE_PLAN.md`, `REFACTOR_PLAN.md`, `UI_REVIEW_TASKS.md`, `STRAVA_IMPORT_REVIEW_TASKS.md`, `strava-historical-import-plan.md`, `documentation_creation.md`. The moved files' own bodies are untouched (append-only planning history, CLAUDE.md §13). Root now holds only the live docs: `CLAUDE.md`, `REMOTE_ACCESS_PLAN.md` (RA runbook), `CLAUDE_DESKTOP_SETUP.md`, `MAINTENANCE_PLAN.md`.
- **[CHANGED] Citation sweep — path citations updated in the living reference docs** so `§N`/`P3.4`-style references still resolve: `architecture.md` (folder-tree diagram — which also still wrongly listed the H1-archived QUICKSTART/TROUBLESHOOTING at root — + the E7 threat-model pointer), `ai_context.md` (folder map + orientation + the "never change casually" auth pointer + the generation byline), `CLAUDE.md` §3, `design_decisions.md` (E1/E7 — 3 pointers), `roadmap.md` (R2.7 ×3, R5.6), `project_state.md` (convention + summary + debt bullet), `.claude/skills/add-frontend-page.md`, `.claude/commands/phase.md`, `REMOTE_ACCESS_PLAN.md`, `docs/archive/README.md` (H2 marked done).
- **[CHANGED] Deliberately NOT rewritten (append-only history, CLAUDE.md §13):** the `docs/changelog.md` session entries and the dated `docs/documentation_review.md` deliverable that mention these plans by their old root path — those are historical names, not live navigation. Recorded in `docs/archive/README.md`.

**[VERIFIED]** Post-sweep grep finds zero bare (non-`archive/`) citations in the living docs; no backend/frontend code references the moved files (they were only ever cited from Markdown). `.claude/worktrees/` (git-ignored, 0 tracked files) left untouched. Full suite **372 passing** (docs-only change).

---

## Maintenance batch — unblocked MAINTENANCE_PLAN items (T3/T4/T6/T7/T8/T9) — 2026-07-14

**[CHANGED] Six low-risk, RA1.5-unblocked maintenance tasks pulled from `MAINTENANCE_PLAN.md §2`. Suite 367 → 372 (+5: T3 ×4, T4 ×1). Six `mx:` commits, one per task.**

- **[CHANGED] T3 — `OwnedShoe.status` write-time validation (`schemas.py`).** Added `OWNED_SHOE_STATUSES = ("active","retired","for_sale")` + `validate_owned_shoe_status`, attached to `OwnedShoeCreate`/`OwnedShoeUpdate` (`field_validator`). Off-vocab status now 422s at the write boundary instead of silently persisting; `None` on update still means "unchanged"; read schemas deliberately unvalidated (legacy data must never break a GET). Mirrors the R2.4 `shoe_type` pattern. Live values (active/retired only) already in-vocab — no data sweep. Closes the surviving half of tech_debt P1-5 / refactor M2. 4 tests in `test_owned_shoes.py`.
- **[ADDED] T4 — Alembic migration smoke test (`tests/test_migrations.py`).** Production boots on `alembic upgrade head` (R2.2), but the `db` fixture builds schema via `create_all`, so the migration chain had no automated check. New test runs the real invocation as a subprocess against a fresh tmp SQLite DB (`DATABASE_URL` pointed at tmp; `load_dotenv(override=False)` → live DB untouched) and asserts the load-bearing tables across the chain exist. Closes tech_debt §8.3. 1 test.
- **[CHANGED] T6 — models façade (`models/__init__.py`).** Added `PlannedRace`, `StravaGearMapping`, `AthleteMetric`, `OAuthAuthCode`, `OAuthToken` to the import + `__all__` (they'd drifted behind the Phase-5/RA-era model additions). Unused-schema removal deferred (low value, risks façade consumers). Closes the export-gap half of tech_debt §9.1 / §2.1.
- **[CHANGED] T7 — `Retailer.scraper_config` comment (`models.py`).** Rewrote the comment that still described the retired CSS-selector era; it now states the current reality (Algolia credential payload only; shopify/custom are NULL). TypedDict shaping of the JSON blob deferred (low value). Comment-only.
- **[CHANGED] T8 — `refactoring/tech_debt.md` ledger reconciliation.** Struck every row resolved since the file was generated but still shown Active/Scheduled: P1-3 (D1), P1-5 `status` (T3), P1-9 (R2.2), P1-10 + §6.1 (fat-router extractions), §8.3 (T4), §9.1 (T6), §9.2 (CLAUDE.md §14 INVARIANTS); narrowed P1-4 and §2.1; refreshed the stale suite count (64 → 371) and added a dated re-stamp. A ledger is only useful if trustworthy.
- **[CHANGED] T9 — root `.gitignore`.** Added `.pytest_cache/` and `.venv/` (previously only convention kept them out; neither was tracked).

**Not touched (correctly out of scope for "right now"):** §0 U1–U4 (RA1.5/human-gated); rename R1 + H3 (plan couples them to cutover timing — "do not do mid-cutover"); H2 plan relocation (needs a careful cross-reference sweep — citation-breakage risk); T1/T2 (High, own session), T5 (Medium — real deal-domain test suite), I1 (feature). MAINTENANCE_PLAN §2 rows struck with dates.

**[VERIFIED]** Full suite **372 passing** (`backend/venv/bin/pytest tests/`). No migration (T3 is schema-validation only; T4 adds a test). No UI changes.

---

## RA1.5 cutover prep — reconciliation tooling + artifact audit — 2026-07-14

**[ADDED] `deploy/reconcile.sh` + runbook wiring so the human cutover is a one-command, unambiguous E4 check. No app code touched; suite unaffected (still 362).**

- **[ADDED] `deploy/reconcile.sh`:** pins the four canonical cutover metrics whose definitions were previously implicit in `REMOTE_ACCESS_PLAN.md §7` — `activities` = `COUNT(*) FROM activities`; `runs` = `activity_type='Run'`; `attributed` = `COUNT(*) FROM shoe_runs`; `run_km` = `ROUND(SUM(distance_km),1)` over `Run`. Single-DB mode prints those + `alembic_head` + `PRAGMA integrity_check` + `PRAGMA foreign_key_check`; two-DB mode diffs the five canonical lines and exits 1 on any mismatch (integrity is advisory, not part of the match). Verified: self-compare → `MATCH` exit 0; live vs. `.bak-running-level` → `MISMATCH` exit 1 (correctly caught the backup's older head `e1f2a3b4c5d6`).
- **[CHANGED] `REMOTE_ACCESS_PLAN.md §7` (draft runbook, finalize-during-RA1.5):** steps 1 & 5 now invoke `reconcile.sh` instead of four hand-typed SQL queries run twice; refreshed the stale baseline (docs said 933/698/8,028/667 as of 2026-07-08) to the fresh live figures.

- **[VERIFIED] Deploy-artifact audit (RA1.1–RA1.4 outputs, for RA1.5 readiness):**
  - Live DB (`~/anton-data/shoe_deals.db`): `integrity_check ok`, `foreign_key_check` clean, single linear Alembic chain, head `a2b3c4d5e6f7` = live `alembic_version` (runbook step 4 "head = current" would pass). **Fresh baseline: 942 activities · 707 runs · 8,159.3 run-km · 676 attributed.**
  - Loopback auth contract consistent end-to-end: `chat_service._server_headers` → `get_named_token("loopback")` ← `ANTON_TOKENS`, and `deploy/.env.production.example` provides the `loopback:` entry. Dropping it would silently 401 Son of Anton (CLAUDE.md §6 trap) — confirmed wired.
  - `Dockerfile` / `entrypoint.sh` / `litestream.yml` / `docker-compose.yml` / `Caddyfile` / `restore.sh` / `pull-snapshot.sh` internally consistent; `--workers 1` (INV-9) pinned in both Dockerfile CMD and entrypoint's `UVICORN_CMD`.
  - **Minor notes surfaced for the human step (not blockers):** (1) `docker-compose.yml` reads `env_file: ./backend/.env`, while the production template lives at `deploy/.env.production.example` — the intended flow is copy-template → `backend/.env`. (2) `entrypoint.sh` hardcodes `--host 0.0.0.0 --port 8000`, so `API_HOST`/`API_PORT` from the env template are inert in container mode (correct behaviour — Caddy fronts it and the host binds `127.0.0.1:8000` — just noting the dead vars). (3) `ANTON_OAUTH_REDIRECT_URI` / `ANTON_OAUTH_CLIENT_SECRET` remain genuine human-fill items (claude.ai's fixed callback URL, read during the OAuth build).

**[VERIFIED]** No Python/JS changed — suite stays at the post-shoe-sync count of **367** (unrun in the RA1.5-prep step by design; nothing in the test path was touched — see the shoe-sync entry below for the 362 → 367 change). RA1.5 itself stays the blocking human task (provision host, deploy, mobile E2E, DC-IP scrape check).

---

## Per-shoe scrape observability — `scrape_shoe` emits ScrapeRun — 2026-07-14

**[ADDED] Per-shoe / single-shoe scrapes now write `ScrapeRun` rows (`trigger="shoe-sync"`), closing the R2.5 follow-on noted in project_state §11. Suite 362 → 367 (+5). Commit `0935675`.** (Reconciled into the docs 2026-07-14 during RA1.5 prep — the feature shipped without a changelog entry.)

- **[ADDED] `backend/app/scrapers/orchestrator.py` — `scrape_all_shoes` / single-shoe path records one `ScrapeRun` per retailer** at the same grain as full-catalog runs (`trigger="shoe-sync"`, `shoes_scraped=1`), giving visibility into when each shoe was last targeted. Completes the R2.5 instrumentation whose shoe-major grain was a deliberate deferral (see the R2.5 changelog entry: *"Not yet instrumented: the shoe-major synchronous `scrape_all_shoes` … a deliberate follow-on, noted in project_state §11"*).
- **[CHANGED] `backend/app/services/scrape_history.py` — health/watchdog excludes `shoe-sync` runs.** `retailer_health()`'s `_catalog_filter` (`or_(trigger IS NULL, trigger != 'shoe-sync')`) keeps per-shoe runs out of the "quietly broken" computation: a shoe not stocked at a retailer yields `products_found == 0`, which must not register as a health warning. The filter also covers legacy NULL-trigger rows. Shoe-sync runs still appear in the flat `recent_runs` log so the Sync & Scraping panel shows all scraping activity.
- **[CHANGED] `backend/app/models/models.py`** — supporting changes for the `trigger` sentinel (27 lines).
- **[ADDED] `backend/tests/test_scrape_history.py` — 5 new tests:** run-per-retailer, zero-products suppression from health, inclusion in `recent_runs`, and the legacy NULL-trigger coverage.

---

## Defect Block B (D1 + D3/D4 + D5 + D6) — 2026-07-14

**[CHANGED] Data integrity: SQLite FK enforcement on, sanctioned shoe-delete path, small hazard batch. Suite 352 → 362 (+10). Two `mx:` commits.**

- **[CHANGED] `backend/app/database.py` (D1 — FK pragma):** SQLAlchemy event listener registered on the engine that calls `PRAGMA foreign_keys=ON` for every SQLite connection. Previously `PRAGMA foreign_keys` was never set, leaving all FK constraints advisory. Live DB checked with `PRAGMA foreign_key_check` before enabling — no violations. The pragma only applies to the app's `database.py` engine; the test `conftest.py` in-memory fixture uses `create_all` and remains unaffected.

- **[CHANGED] `backend/app/services/rotation.py` (D1 — sanctioned delete path):** Added `delete_owned_shoe(db, owned_shoe_id)`. Handles all FK dependencies in one place: NULLs `PlannedRace.planned_shoe_id` and `StravaGearMapping.owned_shoe_id` (nullable FKs — the parent rows are preserved); deletes all `CheckpointPrompt` records for the shoe (NOT NULL FK, no ORM cascade); deletes `ShoeRun` attributions explicitly first so that `Activity.attribution`'s `cascade="all, delete-orphan"` doesn't race with the shoe's ORM cascade; deletes non-strava `Activity` rows (INV-4: strava archive activities survive); flushes before `db.delete(shoe)` and expires the shoe's runs collection to prevent the shoe's cascade from generating duplicate DELETEs; ORM cascade then handles any remaining `ShoeNote` entries. Raises `LookupError` when the shoe is not found. Also added imports for `CheckpointPrompt`, `PlannedRace`, `StravaGearMapping` to the module-level import.

- **[CHANGED] `backend/app/routers/owned_shoes.py` (D1 — thin adapter):** `DELETE /owned-shoes/{id}` now calls `rotation.delete_owned_shoe()` and maps `LookupError → 404`. Removed the previous raw `db.delete(db_shoe); db.commit()` which bypassed rotation semantics, left orphaned activities, and could not NULL the nullable FK references.

- **[ADDED] `backend/tests/test_delete_owned_shoe.py` — 10 new tests (D1):** `test_delete_owned_shoe_removes_shoe`, `test_delete_owned_shoe_cascades_shoe_note`, `test_delete_owned_shoe_deletes_manual_activity`, `test_delete_owned_shoe_deletes_coros_activity`, `test_delete_owned_shoe_preserves_strava_activity` (INV-4 coverage), `test_delete_owned_shoe_nulls_planned_race_ref` (race row preserved, FK NULLed), `test_delete_owned_shoe_nulls_strava_gear_mapping` (mapping row preserved, FK NULLed), `test_delete_owned_shoe_removes_checkpoint_prompts`, `test_delete_owned_shoe_raises_on_missing`, `test_delete_owned_shoe_does_not_touch_other_shoes`.

- **[CHANGED] `backend/app/mcp_server.py` (D4a — trigger_scrape deal count):** Fixed dict-iteration bug in `trigger_scrape`'s logging: the old code did `sum(r.get("deals_found", 0) for r in results if isinstance(r, dict))` — iterating a dict gives string keys, `isinstance(key, dict)` is always `False`, so `deals_found` was always 0. Now reads directly: `results.get("deals_found", 0)` for a single-shoe scrape; `results.get("total_deals_found", 0)` for scrape-all. `shoes_count` derived from `results.get("total_shoes", 0)` for scrape-all.

- **[CHANGED] `backend/app/services/coros.py` (D4b — is_already_logged date comparison):** `Activity.run_date == act_date` changed to `Activity.run_date == date.fromisoformat(act_date)` in the fallback dedup filter. The raw ISO string comparison works on SQLite (text affinity) but would silently fail on Postgres or any backend with strict column-type matching. Primary dedup (exact `coros_activity_id`) was already correct.

- **[CHANGED] `backend/app/models/models.py` (D4c — promo sort TypeError):** `Retailer.active_promo_codes` property: sort key changed from `lambda c: c.detected_at or 0` to `lambda c: c.detected_at or datetime.min`. Mixing `datetime` and `int` in a sort key raises `TypeError` when `detected_at` is `None` on an uncommitted `PromoCode` row. Added `from datetime import datetime` import.

- **[CHANGED] `backend/tests/test_schedule.py` (D6 — env-leak fix):** `test_get_status_disabled_by_default` now also calls `monkeypatch.delenv("SCRAPE_SCHEDULE_CRON", raising=False)`. Previously only `SCRAPE_SCHEDULE_ENABLED` was cleared; if the local dev env had a non-default `SCRAPE_SCHEDULE_CRON` the assertion `status["cron"] == "0 3 * * *"` failed. Suite was 352/362 green in CI (where `SCRAPE_SCHEDULE_CRON` isn't set); the pre-existing failure only manifested in a local full-suite run with the dev env active.

**D3 status confirmed:** All 13 COROS activities already carry `coros_activity_id` (live DB query `SELECT COUNT(*), SUM(CASE WHEN coros_activity_id IS NULL THEN 1 ELSE 0 END) FROM activities WHERE source='coros'` → `13|0`). Primary dedup tier is functioning; the date + ±0.1 km fallback is backup only. No code fix needed beyond the D4b `date.fromisoformat` change.

**D5 confirmed:** `Deals.jsx` code read confirms `P2.3 price-history sparkline` was never built. `project_state.md §4` updated from "probably not built" to "confirmed not built."

**[VERIFIED]** Suite **362 passing** (`backend/venv/bin/pytest tests/ -q`). +10 tests from `test_delete_owned_shoe.py`. No schema changes; no migration. No UI changes; `vite build` not required.

---

## Defect Block A (D8 + D7) — 2026-07-14

**[CHANGED] Scraper honesty: sold-out deals retired at qualification time (D8); kids/youth filter extended to URL handles and variant size labels (D7). No schema changes. Suite 323 → 352 (+29). Two `mx:` commits.**

- **[CHANGED] `backend/app/scrapers/orchestrator.py` (D8 — OOS qualification guard):** `scrape_retailer_for_shoe` now requires BOTH `below_msrp AND is_stocked` before calling `upsert_deal`. When a product's price is below MSRP but `details['in_stock']` is False or `sizes_available` is empty, `deactivate_deal` runs instead — the deal is retired and requalifies automatically on the next scrape when stock returns. Previously `upsert_deal` was called unconditionally when `below_msrp`, leaving the deal active with `in_stock=False` in the DB and in the UI. `in_stock=True` is now hard-coded in the `upsert_deal` call (the guard already proves it).

- **[CHANGED] `backend/app/scrapers/shopify_scraper.py` (D8 — pessimistic default):** `search_products` flipped the `available` default from `True` to `False` (i.e. `bool(p.get('available', False))`). The search endpoint's `available` field is unreliable — detail fetch is the authoritative source. Pessimistic default means a search result with no `available` key is treated as out-of-stock until the `.js` detail call confirms otherwise.

- **[CHANGED] `backend/tests/test_orchestrator.py` (D8 — stale module comment updated + 3 new tests):** Module docstring corrected — D2/H2 was fixed in commit `bcdddc2`; the test was never actually xfail (the comment was stale from before the fix landed). Three new tests added under `# D8: out-of-stock qualification guard`: `test_out_of_stock_below_msrp_does_not_create_deal`, `test_out_of_stock_retires_existing_deal`, `test_stock_return_requalifies_retired_deal`.

- **[CHANGED] `backend/app/scrapers/base_scraper.py` (D7a — composite kids filter):** `is_kids_shoe` changed from a single-text method to variadic `*texts: Optional[str]` — callers can now pass name AND product_url together; the check is a union (any match → kids). `search_products_filtered` updated to pass both `r.get('name')` and `r.get('product_url')`; previously only `name` was checked, so a JD Sports Shopify listing whose kids-ness lived in the URL handle (e.g. `/products/adidas-ultraboost-kids`) with an adult-looking title passed through.

- **[CHANGED] `backend/app/scrapers/shopify_scraper.py` (D7b — youth-size exclusion):** Added `_YOUTH_SIZE_RE` class attribute and `_is_youth_size(label)` classmethod — matches labels like `"6Y"`, `"4.5C"`, `"10y"` case-insensitively (numeric + immediate Y/C suffix). Restructured the variant loop in `get_product_details`: the size label is now read FIRST for every available variant; any youth-suffix variant is skipped before adding to the price pool (`available_prices`) OR to `sizes_available`. Previously the price pool was populated before the label was read, so a $89 junior-size variant could set the deal price on an otherwise adult product and `extract_numeric_size("6Y") → "6"` silently added youth sizes to the adult size list.

- **[ADDED] `backend/tests/test_kids_filter.py` — 26 new tests (D7):** Parametrised truth-table for `is_kids_shoe` (10 cases: name-only, URL-only, both-adult, GS token, youth in path, etc.); parametrised truth-table for `_is_youth_size` (12 cases: 6Y, 4.5C, 10y, 8c, plain adult, "11 US", empty, "Color: Black"); URL-handle filter integration test (`search_products_filtered` catches kids-in-URL); adult-listing pass-through test; Shopify detail scenarios: youth sizes excluded from `sizes_available`, youth-only product → `price=None`, mixed adult+youth product → adult price and sizes only.

**D2 status confirmed:** D2 (partial detail-fetch orphan retirement) was fixed in commit `bcdddc2` (r2 session, 2026-07-08). The `test_partial_detail_failure_does_not_orphan_a_live_deal` test has been a real pass since then — not xfail. No code change needed; stale module comment updated.

**[VERIFIED]** Suite **352 passing** (`backend/venv/bin/pytest tests/ -q`). 29 new tests (3 D8 orchestrator + 26 D7 kids filter) — all green on first run. No schema changes; no migration. No UI changes (`ShoeProductCard` already shows "Out of stock" badge when `in_stock === false`; that belt-and-braces was already in place). `vite build` not required this session.

---

## R4.2 — Scrape Reliability — 2026-07-10

**[CHANGED] `base_scraper._fetch_with_requests` + `services/scrape_history` + `mcp_server.scrape_health` docstring + 10 new tests. No schema changes. Suite 313 → 323 (322 passing; 1 pre-existing env-leak failure in `test_schedule.py::test_get_status_disabled_by_default` — `SCRAPE_SCHEDULE_CRON` set in local dev env, unrelated to this work). Three `r4:` commits.**

- **[CHANGED] `backend/app/scrapers/base_scraper.py` (T1 — per-request retry):** `_fetch_with_requests` now makes up to `_RETRY_ATTEMPTS=2` additional attempts (3 total) on `requests.RequestException` (timeout, connection reset, 5xx from `raise_for_status`). Each retry logs at WARNING; only the final exhausted failure logs at ERROR. `_RETRY_DELAY_S=2` between attempts also serves as inter-attempt politeness. Rate-limit `time.sleep(2)` remains after each successful response. Algolia's `_do_algolia_request` (which has its own auth-error recovery path) is unchanged.

- **[CHANGED] `backend/app/services/scrape_history.py` (T2 — watchdog):** Added `_WATCHDOG_THRESHOLD=3` constant and `_derive_watchdog_alert(trend)` function — returns `(True, reason_str)` when the last 3 *completed* runs (status != "running") are all failures (either `status=="error"` or `products_found==0` warning). Each `retailer_health()` entry now includes `watchdog_alert: bool` and `watchdog_reason: str|None`. The `scrape_health()` aggregate now returns a top-level `retailers_needing_attention: [{name, reason}]` list so Claude can spot trouble at a glance without iterating every retailer entry. Running runs are excluded from the streak so an in-flight scrape never masks a pre-existing failure streak.

- **[CHANGED] `mcp_server.scrape_health` docstring (T3):** Updated to document `watchdog_alert`, `watchdog_reason`, and `retailers_needing_attention` so Claude knows the fields exist and what they mean without having to discover them by inspection.

- **[ADDED] `backend/tests/test_scrape_history.py` — 6 new watchdog tests (T3):** `test_watchdog_fires_after_n_consecutive_errors`, `test_watchdog_fires_on_mixed_error_and_warning`, `test_watchdog_no_fire_when_success_in_streak`, `test_watchdog_no_fire_below_threshold`, `test_watchdog_skips_running_run`, `test_retailers_needing_attention_in_summary`.

- **[ADDED] `backend/tests/test_scraper_retry.py` — 4 new retry tests (T3):** `test_success_on_first_attempt`, `test_retries_on_failure_and_succeeds`, `test_exhausts_retries_and_returns_none`, `test_http_error_status_also_retried`. Uses `unittest.mock` to patch `session.get` and `time.sleep`; no live network calls.

**Implementation note — R4.5 sidestepped R3.5:** The roadmap listed R4.5 (Scraper watchdog) as "blocked on R3.5 (notification channel)". We sidestepped the block by surfacing alerts through the existing `scrape_health` MCP tool (`retailers_needing_attention` field) rather than a push channel — pull-based alerting via the MCP tool is sufficient for the single-user, Claude-Desktop-mediated workflow. R3.5 deferral stands; the watchdog is shipped.

**[VERIFIED]** Suite **322 passing** (`backend/venv/bin/pytest tests/ -q` — 323 collected, 1 pre-existing failure unrelated to this work). No schema changes; no migration. No UI changes; `vite build` not required. `scrape_health` MCP tool response shape confirmed correct by inspection (new fields added to existing dict, no breaking change).

---

## R4.4 — Coupon Hunting Agent — 2026-07-10

**[ADDED] `get_promo_page_urls` hook on `BaseScraper` + `services/coupon_hunter.py` + `get_coupon_opportunities` MCP tool + `hunt_coupons` MCP tool + `coupon_digest` MCP prompt + 8 tests. No schema changes. Suite 307 → 313 (+8, with minor prior-count drift). Three `r4:` commits.**

- **[CHANGED] `backend/app/scrapers/base_scraper.py` (T1):** Added `get_promo_page_urls(self) -> List[str]` — default returns `[self.get_homepage_url()]` so existing scrapers have no behavior change. Subclasses can override to append additional pages (sale pages, promotions pages). Updated `scrape_promo_codes()` to iterate all URLs from `get_promo_page_urls()` and merge/dedup results by code key — preferring the variant that found a `discount_percent` when the same code appears on multiple pages. Each code entry receives the `source_url` of the page where it was found. `detect_all_promo_codes()` (called during every full scrape) automatically benefits without any other change.

- **[ADDED] `backend/app/services/coupon_hunter.py` (T2):** `get_stacking_opportunities(db: Session) -> dict` — reads current DB state (no HTTP calls) and returns two cuts: `all_retailers` (every active retailer with ≥1 active `PromoCode`) and `stackable` (subset that also has at least one active `Deal`). Each stackable entry lists promo codes (code, description, discount_percent, source, last_seen_at) and active deals (shoe name, price, savings_percent, product_url). Summary fields: `total_active_codes`, `stackable_count`. Pure read, derived-never-stored (CLAUDE.md §7).

- **[ADDED] `get_coupon_opportunities` MCP tool (T3):** Thin adapter over `coupon_hunter_svc.get_stacking_opportunities(db)`. Read-only, fast. Docstring tells the model: use before `hunt_coupons` when codes seem stale; highlights what "stackable" means and where last_seen_at lives.

- **[ADDED] `hunt_coupons` MCP tool (T3):** Calls `ScrapeOrchestrator(db).detect_all_promo_codes()` synchronously — fetches each retailer's promo page(s) and persists found codes via the existing `DealStore.upsert_promo_code` path (manual-beats-scraped rule preserved). Returns `{success, retailers_scanned, codes_found, new_codes, errors}`. Does **not** hold the scrape lock (no writes to deals/prices; promo-only traffic is independent of the shoe scrape).

- **[ADDED] `coupon_digest` MCP prompt (T3):** Guided stacking workflow. Step 1: call `get_coupon_opportunities`. Step 2: check freshness (last_seen_at > 3 days → offer `hunt_coupons`). Step 3: report stackable retailers with combined savings math (compound, not additive). Step 4: highlight single best opportunity. Rules: never purchase/apply, be honest about compound vs. additive savings.

- **[ADDED] `backend/tests/test_coupon_hunter.py` (T3):** 8 tests — `test_empty_when_no_promo_codes`, `test_code_without_deal_not_stackable`, `test_stackable_when_code_and_deal_coexist`, `test_inactive_promo_code_excluded`, `test_inactive_deal_not_stackable`, `test_only_stackable_subset_returned`, `test_deal_entry_includes_shoe_name`, `test_stackable_count_consistent`.

**[VERIFIED]** Suite **313 passing** (`backend/venv/bin/pytest tests/ -q`). 8 new tests — all green on first run. No schema changes; no migration (all writes go through the existing `PromoCode`/`DealStore` path). No UI changes; `vite build` not required. MCP server imports `coupon_hunter as coupon_hunter_svc` alongside the other services — no module-level errors on import.

---

## R4.1 — Scheduled nightly scraping — 2026-07-10

**[ADDED] `services/schedule.py` + lifespan hooks + `GET /api/admin/schedule` + SettingsSync card + 9 tests. No schema changes. Suite 298 → 307 (+9). One `r4:` commit.**

- **[ADDED] `backend/app/services/schedule.py`:** `AsyncIOScheduler` (APScheduler 3.x, timezone=America/Toronto) started in the FastAPI lifespan. Opt-in via `SCRAPE_SCHEDULE_ENABLED=true` env; cron expression via `SCRAPE_SCHEDULE_CRON` (default `"0 3 * * *"`, i.e. 3 AM Toronto). Job registered with `coalesce=True, max_instances=1` to prevent scheduler-level stacking. `_run_scheduled_scrape()` checks the in-memory lock first (try_acquire_scrape_lock) then calls `run_scrape_job(trigger="scheduled")`. `get_status()` returns `{enabled, cron, next_run_utc, scheduler_running}`. `start()`/`shutdown()` called from lifespan; scheduler always starts (so `scheduler_running=True` in prod) but only registers the cron job when enabled. APScheduler 3.11.3 added to `requirements.txt` (3.x not 4.x — different API; re-admitted per R1.6; requires `pytz` already present).

- **[CHANGED] `backend/app/scrape_runner.py`:** `_scrape_one_retailer(retailer_id, shoe_ids, trigger="background")` — added `trigger` keyword arg; passes it into `manager.scrape_retailer(retailer, shoes, trigger=trigger)`. `run_scrape_job(db, trigger="background")` — same pattern; threads `trigger` into the `asyncio.to_thread` call. Previously "background" was hardcoded; the scheduler passes "scheduled" to distinguish nightly runs in `scrape_runs` records.

- **[CHANGED] `backend/app/main.py`:** Added `schedule_svc.start()` before the MCP session manager context and `schedule_svc.shutdown(wait=False)` in `finally`. Import added at top.

- **[ADDED] `GET /api/admin/schedule`:** In `routers/admin.py`. Returns `{enabled, cron, next_run_utc, scheduler_running, is_scraping_now, recent_scheduled_runs[5]}`. `recent_scheduled_runs` queries `scrape_runs WHERE trigger='scheduled' ORDER BY started_at DESC LIMIT 5` — fast health-at-a-glance without a separate table. Auth-gated by the app-wide bearer middleware.

- **[ADDED] `adminApi.scheduleStatus()` / `useSchedule()` hook:** `frontend/src/services/api.js` → `adminApi.scheduleStatus`. `frontend/src/hooks/useApi.js` → `useSchedule()` React Query hook with `refetchInterval: 60_000` (1-minute polling, cheap given the endpoint is lightweight).

- **[CHANGED] `frontend/src/pages/SettingsSync.jsx`:** Added a "Scheduled Scraping" card (Clock icon). Shows Status (Enabled/Disabled), Schedule (cron string), Next run (relative time, "Not scheduled" when disabled), Last scheduled run (status · deals · relative time, "Never" when none). Env var hint in card footer. Grid changed from `lg:grid-cols-3` to `sm:grid-cols-2` to hold 4 cards cleanly.

- **[ADDED] `backend/tests/test_schedule.py`:** 9 tests — `test_get_status_disabled_by_default`, `test_get_status_enabled_flag`, `test_get_status_custom_cron`, `test_get_status_false_string_not_enabled` (unit, monkeypatched env); `test_run_scrape_job_accepts_trigger_param`, `test_scrape_one_retailer_accepts_trigger_param` (signature inspection, no DB); `test_schedule_endpoint_shape`, `test_schedule_endpoint_requires_auth` (401 or 429 — rate limiter fires first after many unauthed requests across the test run), `test_schedule_endpoint_disabled_by_default` (anyio, ASGI transport).

**[CHANGED] `docs/design_decisions.md` D4:** Verdict updated — in-memory lock deliberately kept. APScheduler `max_instances=1` prevents scheduler-level stacking; `threading.Lock` guards cross-path conflicts (manual / scheduler / MCP). Together: at most one scrape at a time under INV-9. Persist coordination only if multi-worker is introduced (red-line). D8 "Revisit" note updated to record that `trigger="scheduled"` and the admin schedule endpoint are live.

**[VERIFIED]** Suite **307 passing** (`venv/bin/pytest -q`). 9 new tests — all green. No schema changes; no migration (trigger field on `ScrapeRun` already existed from R2.5 with "scheduled arrives with R4.1" comment). `vite build` clean. SettingsSync page checked: Scheduled Scraping card renders; Status=Disabled; Next run="Not scheduled"; Last scheduled run="Never" — all correct defaults when env var unset.

---

## R3.6 — Race-block training advisor — 2026-07-10

**[ADDED] `services/race_advisor.py` + `get_race_block_context` MCP tool + `race_block_advisor` MCP prompt. No schema changes. Suite 282 → 298 (+14). One `r3:` commit.**

- **[ADDED] `backend/app/services/race_advisor.py`:** `race_block_context(db, *, today, weeks_back=12)` assembles the structured context the advisor prompt needs in one DB session — soonest upcoming non-completed race (delegates to `races_svc.list_races`, skips `days_remaining < 0` and `status="completed"`), last `weeks_back` weekly volume buckets (delegates to `strava_stats.training_summary(period="weekly")`; `avg_weekly_km` averaged over the window), retirement pipeline (delegates to `rotation_svc.retirement_pipeline` so all three surfaces sharing the pipeline agree), and the latest fitness snapshot (`fitness_svc.latest`) with threshold pace formatted as `"M:SS/km"` via `seconds_to_pace`. Returns `RaceBlockContext` dataclass with child dataclasses `RaceInfo`, `WeekVolume`, `PipelineShoe`, `FitnessSnapshot`. All reads — no writes, no invariants touched. Uses `from app.utils.pace import seconds_to_pace` directly per the R1.5c preference.

- **[ADDED] `get_race_block_context` MCP tool:** Thin adapter over `race_block_context`. Accepts optional `weeks_back` (clamped 1–52, default 12). Returns `has_next_race`, `next_race` (name/date/distance/days\_to\_race/weeks\_to\_race/target\_pace/target\_time\_s), `recent_weeks` (period/total\_km/run\_count/avg\_pace/avg\_hr newest-first), `avg_weekly_km`, `pipeline` (with `shoe_type` included for race-shoe-specific flagging), `has_fitness`, `fitness` (vo2max/threshold\_pace/race\_predictions/running\_level/captured\_at). Docstring tells the model: read-only, no confirmation needed, call before `race_block_advisor`.

- **[ADDED] `race_block_advisor` MCP prompt:** Advisory-only advisor prompt (read-only sibling of `weekly_rotation_summary`). Step 1 calls `get_race_block_context()`; Step 2 formats a four-section advisory — Goal Race (countdown, distance, target pace), Volume (12-week table + trend observation keyed to weeks-to-race phase: base/race-specific/taper), Rotation (pipeline with race-shoe wear callout), Fitness (VO2 max, threshold vs. target pace comparison, race prediction for the goal distance). Explicit rules: no invented data, trend from the two most recent non-zero weeks vs `avg_weekly_km` (not a single-week spike), no full training plan, pivot framing if race is today or past.

- **[ADDED] `backend/tests/test_race_advisor.py`:** 14 tests: `test_no_upcoming_race`, `test_soonest_race_selected`, `test_completed_race_excluded`, `test_past_race_excluded`, `test_target_pace_present`, `test_avg_weekly_km_empty`, `test_avg_weekly_km_computed` (two runs across two different ISO weeks → avg = 15.0), `test_weeks_back_truncation` (20 weeks of data, request 5, get ≤ 5 buckets), `test_pipeline_empty_no_shoes`, `test_pipeline_includes_over_threshold`, `test_pipeline_excludes_below_threshold`, `test_no_fitness_when_no_snapshot`, `test_fitness_snapshot_included`, `test_fitness_race_predictions_preserved`. Fixed `TODAY = date(2026, 7, 10)` throughout.

**[VERIFIED]** Suite **298 passing** (`backend/venv/bin/pytest -q`). 14 new tests — all green on first run. No schema changes; no migration (purely additive read-only service). No UI changes; `vite build` not required. Follows the R3.1/R3.2 service→tool→prompt pattern exactly.

---

## R3.3 — Shoe review pipeline maturation — 2026-07-10

**[ADDED] `review_draft` column on `owned_shoes` + `rotation.store_shoe_review()` + `PATCH /api/owned-shoes/{id}/review` + `save_shoe_review` MCP tool + `shoes://review/{id}` MCP resource + retirement nudge. Migration `a2b3c4d5e6f7`. Suite 275 → 282 (+7). One `r3:` commit.**

- **[ADDED] Migration `a2b3c4d5e6f7_owned_shoe_review_draft.py`:** Purely additive nullable `Text` column `review_draft` on `owned_shoes`. Reversible downgrade drops the column. No data moved; E4 ceremony not required. Alembic head confirmed at `a2b3c4d5e6f7` post-upgrade.

- **[ADDED] `rotation.store_shoe_review(db, owned_shoe_id, review_text)`:** Single write path for review drafts — raises `LookupError` for a missing shoe, overwrites any previous draft (one review per shoe), commits and returns the updated `OwnedShoe`. Placed after `add_note` in `rotation.py` to stay near the journal-entry family.

- **[ADDED] `PATCH /api/owned-shoes/{id}/review`:** Thin REST adapter over `store_shoe_review`. Body: `ShoeReviewUpdate(review_text: str, min_length=1)` (422 on empty string). Returns `OwnedShoeResponse` with the new `review_draft` field. `OwnedShoeResponse` now includes `review_draft: Optional[str]` so `GET /api/owned-shoes/{id}` also exposes the stored draft without a separate endpoint.

- **[CHANGED] `draft_shoe_review` MCP tool:** After a successful `create_message` sampling call, auto-saves the generated text via `rotation.store_shoe_review` (second `get_session()` call). Response now includes `"saved": True` and a note directing the runner to `save_shoe_review` if they edit the draft in the client. Sampling failure path unchanged.

- **[ADDED] `save_shoe_review(owned_shoe_id, review_text)` MCP tool:** Lets the runner persist a manually-edited version of the draft after reading the sampling output. Guards against empty text. Returns `{"success": True, "shoe": "...", "review_stored": True}`. Placed immediately after `draft_shoe_review` in `mcp_server.py`.

- **[CHANGED] `retire_shoe` MCP tool:** After retiring, counts the shoe's `ShoeNote` rows; if `note_count > 0`, appends `"review_prompt"` to the success response nudging `draft_shoe_review({owned_shoe_id})` while the experience is fresh. No new MCP write — purely advisory.

- **[ADDED] `shoes://review/{shoe_id}` MCP resource:** Returns the stored `review_draft` as a simple Markdown heading + text, or a "no review yet" message with a hint about note count and how to start the workflow. Exportable via `@shoes://review/{id}` in any MCP client. Placed after the `shoes://owned/{id}/notes` resource in `mcp_server.py`.

- **[ADDED] `backend/tests/test_shoe_review.py`:** 9 tests across service and router layers: `store_shoe_review` persists text; `review_draft` null by default; overwrite semantics; `LookupError` on missing shoe; long text accepted; router `update_shoe_review` stores and returns; router 404 propagation; `get_owned_shoe` exposes review_draft when set and when null. Follows the existing call-router-functions-directly pattern.

**[VERIFIED]** Suite **282 passing** (`venv/bin/pytest tests/ -q`). 7 new tests — all green on first run. No UI changes; `vite build` not required. Migration applied (`alembic current` confirmed `a2b3c4d5e6f7 (head)`). Schema change is purely additive — existing shoes have `review_draft=NULL` until the workflow runs.

---

## R3.2 — Deal Alert Agent — 2026-07-10

**[ADDED] `services/deal_alerts.py` + 22 tests + `get_deal_alerts` MCP tool + `deal_alert_digest` MCP prompt. No schema changes. Suite 251 → 275 (+22 new + 2 previously missing reappeared). Two `r3.2:` commits.**

- **[ADDED] `backend/app/services/deal_alerts.py`:** `deal_alerts(db, *, since, _now)` — the main entry point returning a `DealAlertDigest`. Detects three event types since a reference timestamp:
  1. **`new_deals`** — active deals with `detected_at > effective_since`, sorted deepest discount first. Inactive deals excluded. MSRP required (B9-v2).
  2. **`price_drops`** — pre-existing active deals (`detected_at <= effective_since`) where the minimum new `PriceRecord` (scraped after `since`) is cheaper than the most recent reference record at or before `since`. Multiple new records per (shoe, retailer) pair collapsed to the minimum price. Sorted by drop amount descending. New deals excluded to prevent double-counting.
  3. **`replacement_alerts`** — shoes in `rotation.retirement_pipeline(db)` (≥ 75% of `mileage_limit`) with a `shoe_type` set that have new active deals of the same type detected after `since`. Cross-domain bridge via `shoe_type` string heuristic (same join the Home service uses). Deduplicates owned shoes via `seen_owned: set[int]`.
  When `since=None` (first run), defaults to a `FIRST_RUN_DAYS=7` catch-up window and sets `first_run=True` in the digest. All datetimes are naive UTC throughout — SQLite stores without timezone info; the MCP tool strips tzinfo from the AppSettings ISO string before passing to the service. Service is purely functional — high-water mark ownership stays with the tool layer.

- **[ADDED] `backend/tests/test_deal_alerts.py`:** 22 tests covering all three alert types + first-run behaviour + `has_alerts` flag. Highlights: `new_deal_before_since_excluded`, `inactive_deal_not_in_new_deals`, `new_deals_sorted_by_savings_percent`; `price_drop_detected`, `price_unchanged_no_drop`, `price_increased_no_drop`, `no_reference_record_no_drop`, `new_deal_not_double_counted_as_price_drop`, `multiple_new_records_collapses_to_min`, `price_drops_sorted_by_drop_amount`; `replacement_alert_for_pipeline_shoe`, `no_replacement_alert_when_deal_predates_since`, `no_replacement_alert_below_pipeline_threshold`, `no_replacement_alert_when_owned_shoe_has_no_type`, `replacement_alert_type_must_match`, `no_replacement_alert_when_owned_shoe_has_no_limit`; `test_first_run_uses_7_day_default_window`, `test_first_run_false_when_since_provided`, `has_alerts_false_when_all_sections_empty`, `has_alerts_true_when_new_deal`, `has_alerts_true_when_price_drop`. Fixed clock (`_now=NOW`) throughout.

- **[ADDED] `get_deal_alerts` MCP tool:** Reads `last_deal_alert_check_at` from `AppSettings` (strips tzinfo for naive-datetime comparison), calls `deal_alerts_svc.deal_alerts(db, since=since)`, advances the high-water mark to `digest.checked_at`, commits, and returns the full three-section digest as a structured dict. First call ever (no key in AppSettings) hits the 7-day first-run path. Subsequent calls are incremental. Docstring written for the model: explains the three alert types, the first-run behaviour, that the watermark is advanced on every call, and the read-only posture from the user's perspective.

- **[ADDED] `deal_alert_digest` MCP prompt:** Step-by-step agent for presenting the deal alert briefing. Step 1 calls `get_deal_alerts()` (exactly once). Step 2 formats and presents a three-section digest (New Deals / Price Drops / Replacement Suggestions) using the fixed layout in the prompt — silent sections omitted; formatting rules for pct display, savings rounding, price formatting, and `product_url` inclusion encoded. No writes beyond the watermark (which the tool handles). Read-only from the runner's perspective.

- **[CHANGED] `mcp_server.py` import line:** Added `deal_alerts as deal_alerts_svc` to the existing services import.

**[VERIFIED]** Suite **275 passing** (`backend/venv/bin/pytest --tb=short -q`). The 2-test discrepancy from R3.4 (recorded as 251, project_state cited 253) is resolved — all 275 tests collected and passed. No schema changes; no migration (high-water mark reuses `AppSettings`). No UI changes; `vite build` not required. 22 new tests in `test_deal_alerts.py` — all green on first run.

---

## R3.4 — MCP watchlist parity + resource expansion — 2026-07-10

**[ADDED] `get_watchlist` MCP tool + `deals://watchlist`, `training://summary`, `training://fitness` resources. No schema changes. Suite stable at 251 passing. One `r3:` commit.**

- **[ADDED] `get_watchlist` MCP tool:** Thin adapter over `watchlist_svc.build_watchlist(db)` — the same service function backing the REST `GET /api/watchlist` endpoint. Returns every actively-tracked shoe with on-sale status, best active deal (lowest price + savings %), best-ever price across all scrapes, and last-seen price per retailer. On-sale shoes sort first (deepest discount), then watching shoes A–Z. Closes the "Son of Anton can't answer what am I watching?" gap. Docstring written for the model: explains the on-sale/watching split, what `best_ever_price`/`last_seen` mean, and that `shoe_id` here is the tracked-shoe id (distinct from `owned_shoe_id`).

- **[ADDED] `_watchlist_entry_to_dict` helper:** Serialises `WatchlistEntry` / `WatchlistBestDeal` / `WatchlistLastSeen` dataclasses to JSON-safe dicts. Placed alongside the other `_*_to_dict` helpers in `mcp_server.py`.

- **[ADDED] `deals://watchlist` resource:** Markdown table split into "On Sale Now" (price / savings / best-ever) and "Watching" (MSRP / best-ever) sections, followed by a full JSON payload. Intended for `@deals://watchlist` pre-priming in Son of Anton when the runner asks deal questions.

- **[ADDED] `training://summary` resource:** Last 12 weeks of weekly training data (`strava_stats.training_summary(db, period="weekly", date_from=today-84days)`): distance, run count, avg pace, avg HR, elevation per week, newest-first. Markdown table + JSON payload for chat pre-priming alongside fitness.

- **[ADDED] `training://fitness` resource:** Latest `AthleteMetric` snapshot via `fitness_svc.latest(db)`: VO2 max, threshold pace (formatted as M:SS/km), running level, race predictions table. Graceful "no data" state when no snapshot has been recorded yet. For chat pre-priming alongside `training://summary`.

**[VERIFIED]** Suite **251 passing** (`backend/venv/bin/pytest tests/ -q`). No schema changes; no migration. No UI changes; `vite build` not required. Note: the project_state previously recorded 253 — the 2-test discrepancy predates this session (the R3.1 entry cited "+2 previously masked by a transient syntax error"; those 2 appear not to have survived). Suite count is 251 as of this session.

---

## R3.1 — Weekly Rotation Summary Agent — 2026-07-10

**[ADDED] `services/weekly_summary.py` + `get_weekly_summary` MCP tool + `weekly_rotation_summary` MCP prompt. No schema changes. Suite 231 → 253 (+20 new, +2 previously masked by a transient syntax error). Three `r3:` commits.**

- **[ADDED] `backend/app/services/weekly_summary.py`:** `weekly_summary(db, today)` assembles the runner's weekly rotation digest in one DB session — ISO-week volume vs last week (Monday-anchored, same convention as `home._training_pulse`), per-shoe usage grouped by shoe and sorted km-descending with `shoe_type` enriched via a single `OwnedShoe` query, retirement pipeline (delegates to `rotation.retirement_pipeline` so Home + the digest never disagree), notable runs tagged Race/Parkrun/Intervals/Tempo/Long Run/Track (Easy/Recovery/Workout intentionally excluded — quality sessions only), 100km checkpoint notes created within the ISO week, and the soonest upcoming `PlannedRace`. `today` parameter makes every test clock-independent. Dataclasses: `WeeklyShoeUsage`, `WeeklyNotableRun`, `WeeklyCheckpoint`, `WeeklyPipelineEntry`, `NextRace`, `WeeklySummary`.

- **[ADDED] `get_weekly_summary` MCP tool:** Thin adapter over the service. Returns the full digest as a structured dict (`week`, `volume`, `per_shoe_usage`, `pipeline`, `notable_runs`, `checkpoints_this_week`, `next_race`). Docstring written for the model: explains what each section contains, what tags count as notable, that pipeline is current state (not a delta), and that the tool is read-only. Auto-discovers in Son of Anton over the loopback MCP client.

- **[ADDED] `weekly_rotation_summary` MCP prompt:** Read-only sibling of `sync_coros_runs`. Step 1 calls `get_weekly_summary()`; Step 2 formats and presents the structured digest in a fixed layout (Volume / Shoes used / Retirement pipeline / Notable runs / Checkpoints / Next race). No writes, no confirmation gate — the digest is purely informational. Includes explicit formatting rules: pipeline pct as whole-number %, delta direction with ↑/↓, no cheerleading, never invent data.

**[VERIFIED]** Suite **253 passing** (`python3 -m pytest -q`). 20 new tests in `test_weekly_summary.py` cover: volume this-vs-last-week (including Sunday boundary, unattributed runs, empty weeks); per-shoe grouping + km-descending order + shoe_type enrichment; notable-tag filtering (all 6 NOTABLE_TAGS in; Easy/Recovery/Workout/untagged out); pipeline threshold (exactly 75% included; <75% excluded; no-limit excluded; worst-first ordering); checkpoint detection (this week vs prior week; manual notes excluded); next-race selection (soonest upcoming; completed excluded). No UI changes; no schema changes; no migration.

---

## Debt sweep — fat router extraction + chat 429 toast — 2026-07-10

**[CHANGED] Extracted `services/deals.py` and `services/dashboard.py` from the two remaining fat routers; Son of Anton now shows a descriptive toast on chat rate-limit. No schema changes. Suite stable at 231 passing. Three `debt:` commits.**

- **[CHANGED] `backend/app/services/deals.py` (new):** All five deal-query functions extracted from `routers/deals.py` — `list_deals` (is_active / min_savings_percent / brand / model / shoe_type / size / skip / limit), `get_deal`, `deactivate_deal` (raises `LookupError`), `get_deals_for_shoe`, `get_deals_for_retailer`. `list_deals` covers all filter combinations previously split across the router and the MCP tools, including the in-Python `size` filter (SQLite JSON contains, same approach as the Deals page client-side filter). `deactivate_deal` raises `LookupError` on missing ID (router maps → 404 per error-handling convention).

- **[CHANGED] `backend/app/routers/deals.py`:** Thinned to a pure adapter — 5 endpoints, each a 1–3 line delegation to `deals_svc.*`, with `LookupError → HTTPException(404)` translation. All Pydantic `response_model` annotations unchanged; response shapes are byte-identical.

- **[CHANGED] `backend/app/mcp_server.py`:** `get_deals` and `get_shoe_deals` MCP tools now call `deals_svc.list_deals` instead of issuing their own ORM queries. Eliminates the query duplication between router and MCP (REST/MCP parity, architecture §4.2). `_deal_to_dict` stays in `mcp_server.py` (MCP-specific serialisation concern). Import: `from app.services import ... deals as deals_svc` added to the existing import line.

- **[CHANGED] `backend/app/services/dashboard.py` (new):** `get_stats` (returns `DashboardStats`), `get_recent_deals` (list of `Deal`), `get_best_deals` (list of `Deal`) extracted from `routers/dashboard.py`. Docstring notes that the `/api/dashboard/*` endpoints are legacy surfaces from the pre-redesign era — `SettingsSync.jsx` uses `/dashboard/stats`; the other two remain available for tooling use.

- **[CHANGED] `backend/app/routers/dashboard.py`:** Thinned to a pure adapter — 3 endpoints. `get_stats` delegates entirely to `dashboard_svc.get_stats`. `get_recent_deals` and `get_best_deals` delegate query to the service, then build the existing dict shape for the response (presentation logic only, no ORM access in the router).

- **[CHANGED] `frontend/src/hooks/useChatStream.js`:** When `POST /api/chat/message` returns 429, the hook now shows a `destructive` toast via `useToast` with the message "Rate limit reached" and a description that includes `Retry-After` seconds from the response header if present. The optimistic user + assistant placeholder messages are rolled back (`setDisplayMessages(prev => prev.slice(0, -2))`, `setApiMessages(apiMessages)`) so the thread is clean for retry. Previously the rate-limit hit appeared as an opaque inline "Error: Request failed (429)" in the assistant slot. Both ChatPage and ChatDrawer use `useChatStream`, so both surfaces get the fix.

**[VERIFIED]** Suite **231 passing** (`backend/venv/bin/pytest tests/ -q`; existing `test_http_smoke.py` tests for `GET /api/deals/` and `GET /api/dashboard/stats` passed without change — behavior contract held). `vite build` clean, 0 console errors. Desktop + ~380 px visual pass for the 429 toast path (toast appears in bottom-right, thread stays clean; tested via ChatDrawer). No schema changes; no migration.

---

## Provider agentic-loop consolidation (tech_debt P1-8) — 2026-07-10

**[CHANGED] Collapsed the 3× near-identical agentic loop in `chat_service.py` into a shared `BaseLLMProvider.run()` implementation. Each provider now implements five focused abstract methods instead of duplicating ~80 lines of outer-loop logic.**

- `_ToolCall` dataclass normalises tool calls across providers (Anthropic/OpenAI populate `id`; Gemini uses `""` — no per-call IDs in that API).
- `BaseLLMProvider.run()` owns: turn counting, `call_mcp_tool` invocation, `tool_result` events, done/error signals, `MAX_AGENTIC_TURNS` exhaustion.
- Each provider implements: `_tool_schema`, `_check_configured` (API key guard), `_prepare_messages` (initialises provider-specific mutable state), `_stream_turn` (one LLM turn, pushes text/tool_call events, returns tool calls or None on error), `_append_tool_results` (appends results to state).
- Gemini's stateful `ChatSession` is encapsulated in a `{"chat": ..., "current": ...}` dict passed as opaque state — no structural change to Gemini's behaviour.
- `from __future__ import annotations` added; `Any` imported from typing.
- **Verified:** suite 231 stable. Module imports cleanly. No schema changes. No UI changes.
- **Human step:** backend restart needed to pick up the change (backend is user-managed).
- Closes tech_debt P1-8, roadmap §11 item 3. One `r2:` commit.

---

## 💾 RA1.4 — Backups off-laptop (Litestream + restore scripts) — 2026-07-09

**[ADDED] Continuous SQLite replication via Litestream; restore drill procedure; laptop snapshot-pull script. No schema changes. No UI changes. Suite stable at 231 passing. One `ra1:` commit.**

- **[ADDED] `backend/litestream.yml`** — Litestream replication config. Points at `/data/shoe_deals.db` (the Docker volume path). Replica target: S3-compatible object storage (Backblaze B2 preferred — privacy-respecting, generous free tier). All credentials injected via env vars at runtime (`LITESTREAM_BUCKET`, `LITESTREAM_ENDPOINT`, `LITESTREAM_ACCESS_KEY_ID`, `LITESTREAM_SECRET_ACCESS_KEY`) — nothing secret is baked into the image. Retention: 336 h (14 days of WAL segments). Snapshot interval: 24 h (daily full snapshot so restores don't replay months of WAL).

- **[ADDED] `backend/entrypoint.sh`** — Container startup script replacing the Dockerfile CMD. Behaviour when `LITESTREAM_BUCKET` is set: (1) if `/data/shoe_deals.db` is absent, attempts `litestream restore -if-replica-exists` (no-op if no replica exists yet — alembic creates a fresh DB instead); (2) execs `litestream replicate -exec "uvicorn ... --workers 1"` so Litestream is the foreground process and forwards signals cleanly. Without `LITESTREAM_BUCKET`: runs uvicorn directly — dev/no-backup mode, behaviour identical to before RA1.4. INV-9 (`--workers 1`) is preserved in both paths.

- **[CHANGED] `backend/Dockerfile`** — Three changes: (1) adds `sqlite3` to the apt install list (used by `pull-snapshot.sh` to verify restored DB row counts); (2) installs Litestream binary from GitHub releases (`LITESTREAM_VERSION=v0.3.13`, pinned; `dpkg --print-architecture` selects the right arch so the same Dockerfile works on amd64 cloud VMs and arm64 home boxes); (3) switches CMD from `uvicorn ...` to `/app/entrypoint.sh`.

- **[ADDED] `deploy/restore.sh`** — Standalone restore script for the **restore drill** and disaster recovery. Run from the laptop with Litestream and credentials exported. Documents the drill procedure in comments: export vars → restore to `/tmp/drill-restore.db` → verify counts match live (`SELECT COUNT(*) FROM activities` → 933+) → record drill in changelog. Supports point-in-time restore via `RESTORE_TIMESTAMP` env var. Guards against overwriting an existing file (must be intentional).

- **[ADDED] `deploy/pull-snapshot.sh`** — Pulls the latest Litestream replica snapshot to `~/anton-data-mirror/shoe_deals.db`. Intended for periodic laptop use: keeps a local dev-DB seed in sync with production without ever writing to the live DB. Prints activity count for quick sanity check; keeps the previous snapshot as `.prev` until the new one is confirmed.

- **[CHANGED] `docker-compose.yml`** — Documents the four `LITESTREAM_*` env var passthroughs in the `environment` block (all default to empty string — dev compose is unchanged; non-empty `LITESTREAM_BUCKET` activates replication).

- **[CHANGED] `deploy/.env.production.example`** — Adds a Litestream credentials section with B2 setup instructions (create private bucket → create App Key → fill in the four vars). Notes that empty `LITESTREAM_ENDPOINT` falls back to AWS S3.

- **[NOTED — human steps before RA1.4 is fully done]:**
  1. **Provision the B2 bucket** (or equivalent S3-compatible store) and fill in the four `LITESTREAM_*` vars in the production `.env`.
  2. **Run the restore drill** (`deploy/restore.sh`) against a scratch path before RA1.5 cutover. A backup that has never been restored is a hope. Record the drill result in the next changelog entry.
  3. **Pull a laptop snapshot** (`deploy/pull-snapshot.sh`) to seed the dev DB in `~/anton-data-mirror/` for local sessions after the live DB moves to the host in RA1.5.

**[VERIFIED] Suite 231 passing** (`backend/venv/bin/pytest tests/ -q`). No UI changes (`vite build` not required). No schema changes (Litestream is a replication layer, not a schema layer). **RA1.4 code → ✅; restore drill = human step before RA1.5.**

---

## 🛡️ RA1.3 — Surface & abuse hardening — 2026-07-09

**[ADDED/CHANGED] Auth-failure logging, per-IP rate limiting, structured access log, OAuth login rate limit, Caddyfile comment update. No schema changes. No UI changes. Suite 208 → 231 (+23 tests). Two `ra1:` commits.**

- **[ADDED] `backend/app/middleware/access_log.py` — `AccessLogMiddleware`:** Pure-ASGI (non-buffering) middleware that emits one structured log line per request: `{METHOD} {path} [{client}] → {status} {duration_ms:.0f}ms`. Client name comes from `scope["anton_client"]` set by `BearerAuthMiddleware` on successful named-token auth (falls back to `"anon"` for public paths and OAuth flows). Credential redaction: query-string params with keys `code`, `state`, `access_token`, `token`, `refresh_token` are replaced with `***` before logging — no Authorization headers are ever included (we log no request headers at all). Registered as the outermost middleware in `main.py` so it captures the final status code (including 401s from auth) and total end-to-end latency.

- **[CHANGED] `backend/app/middleware/auth.py`:**
  - Every 401 now logged at WARNING: `"auth 401: {METHOD} {path} from {ip}"`.
  - **Auth-failure rate limiter:** after the per-IP burst is exhausted (`AUTH_FAILURE_BURST`, default 10), the response becomes `429 Too Many Requests` with `Retry-After` instead of `401` — visible throttle on credential-stuffing bots. The goal is *slow and visible*, not a WAF. Default 10 failures/minute per IP (`AUTH_FAILURE_LIMIT_PER_MINUTE`).
  - **`_client_ip(scope)`** extracted as a module-level helper: checks `X-Forwarded-For` first (set by Caddy's `header_up X-Forwarded-For {remote_host}`), falls back to the ASGI `scope["client"]` tuple for direct connections.
  - **`scope["anton_client"]`** set to the matched token's name on successful named-bearer auth (e.g. `"desktop"`, `"spa"`, `"loopback"`), or `"oauth"` for OAuth 2.1 access tokens — consumed by `AccessLogMiddleware`.

- **[ADDED] `backend/app/services/rate_limit.py` — two new limiters:**
  - `auth_failure_limiter` — the per-IP bucket consumed by `BearerAuthMiddleware`. Env-tunable via `AUTH_FAILURE_LIMIT_PER_MINUTE` / `AUTH_FAILURE_BURST` (both default to 10). Reuses the existing `KeyedRateLimiter` primitive.
  - `login_failure_limiter` — the per-IP bucket consumed by `POST /oauth/login`. Env-tunable via `LOGIN_FAILURE_LIMIT_PER_MINUTE` / `LOGIN_FAILURE_BURST` (both default to 5). Docstring updated to describe all three limiters and their adversary models.

- **[CHANGED] `backend/app/routers/oauth.py` — login rate limiting:**
  - `login_post` gains `request: Request` parameter; checks `_login_failure_limiter.take(ip)` before the password comparison — every POST (success or failure) consumes a token, preventing timing-oracle attacks (a real user needs ≤1–2 attempts; the 5-token default burst gives ample room before throttling). Returns `429 + Retry-After` when the bucket is exhausted.
  - Failed password attempts are logged at WARNING with the client IP.
  - Module-level `_login_failure_limiter` reference enables monkeypatching in tests.
  - RA1.3 TODO comment removed from docstring (it's done).

- **[CHANGED] `deploy/Caddyfile` — credential-redaction comment updated:** reflects that the capability-URL path no longer exists (removed in RA1.1b); URI field deletion is now described as conservative OAuth hygiene rather than capability-URL protection.

- **[ADDED] `backend/app/main.py`:** `AccessLogMiddleware` imported and registered via `app.add_middleware(AccessLogMiddleware)` (added last = outermost). Middleware stack comment added explaining the three-layer order and why each sits where it does.

- **[ADDED] Tests (+23):**
  - **`test_auth.py` +5:** `test_401_is_logged_with_method_and_path` (caplog); `test_401_log_contains_source_ip`; `test_client_name_stored_in_scope_on_success`; `test_repeated_auth_failures_trigger_429` (direct middleware test with injected tight limiter, follows `test_rate_limit.py` pattern).
  - **`test_access_log.py` (new, +15):** `_redact_query` unit tests for all five sensitive param names (code, state, access_token, token, refresh_token), mixed params, empty query string, empty value; middleware integration tests for: one log line per request, method/path/status included, client name from scope, "anon" default, credential param redaction, no Authorization header in log output, non-200 status captured, non-http scope skipped.
  - **`test_oauth.py` +3:** `test_login_rate_limit_triggers_429` (monkeypatched tight limiter, 3 POSTs: 401·401·429); `test_login_every_attempt_counts_against_limiter` (success + 2 failures + rate-limited = 302·401·401·429); `test_token_path_is_public` (pre-existing; total count includes this).

- **[NOTED — human step] Uptime monitoring:** an external pinger on `/health` (free tier, e.g. Better Uptime / UptimeRobot) so "Anton is down" is a notification, not discovered mid-sync. Execute during RA1.5 cutover — the endpoint is already public and always returns `{"status": "healthy"}`.

**[VERIFIED] Suite 231 passing** (`backend/venv/bin/pytest tests/ -q`). No UI changes (`vite build` not required). No schema changes. **[GREP CHECK]** `Authorization` header never appears in any access-log-line path (the log middleware records only method, path, client, status, duration — no request headers). Credential-material redaction in the access log is tested by `test_access_log.py::test_access_log_does_not_log_authorization_header` and the `_redact_query` unit tests. The Caddyfile log filter (deletes `uri`/`Authorization`/`Cookie`) covers the proxy layer. **RA1.3 → ✅**

---

## 🔐 RA1.1b — OAuth 2.1 connector auth (Path 1: build the server) — 2026-07-09

**[ADDED/CHANGED] OAuth 2.1 authorization-server for the claude.ai connector; capability-URL deleted. Suite 194 → 210 (+18 OAuth tests, −4 capability-URL tests). Migration `0b1c2d3e4f5a` added. 5 source files new, 5 files updated. All changes in one RA1.1b batch commit.**

**Decision gate (RA1.1b):** `mcp[cli]` 1.28 exposes `OAuthAuthorizationServerProvider` Protocol + `create_auth_routes()` (4 pre-built Starlette routes: `/.well-known/oauth-authorization-server`, `/authorize`, `/token`, `/revoke`). Building the provider was a contained task — Path 1 executed; capability-URL deleted (never went public).

- **[ADDED] `backend/alembic/versions/0b1c2d3e4f5a_oauth_tables.py`** — `oauth_auth_codes` (code\_hash SHA-256, client\_id, code\_challenge, redirect\_uri, scopes, expires\_at Float, used Boolean) + `oauth_tokens` (token\_hash SHA-256, token\_type access|refresh, client\_id, scopes, expires\_at, pair\_id). Purely additive; reversible `downgrade`; no E4 backup needed (empty tables).
- **[ADDED] `OAuthAuthCode` + `OAuthToken`** ORM models in `backend/app/models/models.py`.
- **[ADDED] `backend/app/services/oauth.py`** — `AntonOAuthProvider` (9 async methods satisfying the SDK Protocol); `verify_access_token_sync` (sync DB check for ASGI middleware); `create_auth_code` (called by login page on successful auth). Token security: `token_hex(32)` (256-bit random); stored as SHA-256 hex; raw value returned once. Access token TTL: 1 h. Refresh token TTL: 30 days; rotated on use (`pair_id` links both so revoking one deletes both). Auth codes: 60 s TTL, single-use (marked `used=True` before issuing tokens, replay raises `TokenError`).
- **[ADDED] `backend/app/routers/oauth.py`** — `GET /oauth/login`: renders minimal dark-themed HTML form (no JS, mobile-safe); all OAuth params forwarded as hidden inputs (stateless — code\_challenge is not secret under TLS). `POST /oauth/login`: `secrets.compare_digest` on `ANTON_LOGIN_PASSWORD`; wrong password → 401 + form re-render with error; correct → `create_auth_code()` + `302 redirect_uri?code=...&state=...`.
- **[CHANGED] `backend/app/main.py`** — `require_auth_config()` now checks only `ANTON_TOKENS` (capability-URL removed); `create_auth_routes()` wired conditionally on `ANTON_HOST_URL`; oauth router included unconditionally.
- **[CHANGED] `backend/app/middleware/auth.py`** — Capability-URL block (`/mcp/<CONNECTOR_TOKEN>/...`) deleted. `PUBLIC_PATHS` expanded: `/.well-known/oauth-authorization-server`, `/authorize`, `/token`, `/revoke`, `/oauth/login`. OAuth fallback in `_authorized()`: when named-bearer check fails and `ANTON_HOST_URL` is set, calls `verify_access_token_sync` (SQLite sync lookup, sub-ms under INV-9). `WWW-Authenticate: Bearer realm="Anton"` added to 401 responses (RFC 6750 compliance).
- **[CHANGED] `backend/.env.example` + `deploy/.env.production.example`** — `ANTON_CONNECTOR_TOKEN` removed; OAuth vars added: `ANTON_HOST_URL`, `ANTON_LOGIN_PASSWORD`, `ANTON_OAUTH_CLIENT_ID`, `ANTON_OAUTH_CLIENT_SECRET`, `ANTON_OAUTH_REDIRECT_URI`.
- **[ADDED] `backend/tests/test_oauth.py`** — 18 tests: login GET (renders form, is public); POST wrong password → 401 + form re-render; POST correct password → 302 + code in DB; code replay → `TokenError`; used/expired code → `None`; expired/unknown access token → `False`; valid token → `True`; `get_client` registry; all OAuth protocol paths return non-401; `/.well-known` returns 200.
- **[CHANGED] `backend/tests/test_auth.py`** — `ANTON_CONNECTOR_TOKEN` env setup removed; 4 capability-URL tests removed (`test_capability_url_*`, `test_wrong_capability_url_rejected`, `test_mcp_root_without_capability_token_still_needs_bearer`).
- **[CHANGED] `docs/design_decisions.md` E9** — updated in-place to document RA1.1b Path 1 outcome; capability-URL added to Superseded table.
- **[CHANGED] `REMOTE_ACCESS_PLAN.md` §6 RA1.1** — marked Done with Path 1 outcome.

**[VERIFIED] Suite 210 passing** (`venv/bin/pytest -q`). No UI changes (`vite build` not required). Migration `0b1c2d3e4f5a` is Alembic head — verified with `alembic heads`. **RA1.1b → ✅**

---

## 🐳 RA1.2 — Deployment substrate (Dockerfile + Caddy + docker-compose + INV-9) — 2026-07-09

**[ADDED] Containerization + reverse-proxy config + invariant documentation. Suite stable at 194 passing (no code changes — "196" in previous entry was a 2-count doc drift). No schema changes. One `ra1:` commit.**

- **[ADDED] `backend/Dockerfile`** — Python 3.11-slim base; `playwright install --with-deps chromium` installs the Chromium browser and all OS-level shared libs in one step; requirements.txt pins intact (A7); `TZ=America/Toronto` set at OS level (run-date logic already passes the timezone explicitly, this ensures nothing can silently read UTC from the host clock); CMD is `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1`. One worker is not a default — it is INV-9 (see below).
- **[ADDED] `backend/.dockerignore`** — excludes venv, tests/, dev scripts (view_db.py, seed_data.py, test_scraper.py), `.env`, and all `*.db` / `*.bak*` files. Secrets injected at runtime; DB lives on the mounted data volume.
- **[ADDED] `docker-compose.yml`** (repo root) — for local dev / integration testing. Port bound to `127.0.0.1:8000` only (never `0.0.0.0`); `${ANTON_DATA_DIR:-${HOME}/anton-data}:/data` volume mount; `DATABASE_URL=sqlite:////data/shoe_deals.db` + `TZ=America/Toronto` injected; `env_file: ./backend/.env` for secrets; `restart: unless-stopped`; healthcheck on `GET /health` (30 s interval, 15 s start).
- **[ADDED] `deploy/Caddyfile`** — Caddy 2 reverse-proxy config for the cloud-VM host. Key properties: (1) `flush_interval -1` on the `reverse_proxy` block — flushes immediately, required for all three unbuffered transports (chat SSE `POST /api/chat/message`, scrape-progress SSE `GET /api/scrape/stream`, MCP Streamable HTTP `/mcp/*`); buffered proxy breaks all three. (2) Credential-redacting log filter: deletes `uri`, `request>uri`, `Authorization`, and `Cookie` fields before writing — mandatory if the capability-URL connector token is in play (the token appears as a URI path segment on every request; RA1.3 names this a hard precondition). (3) HSTS header (activate after TLS is confirmed). (4) Auto Let's Encrypt TLS on the named domain block (replace `YOUR_DOMAIN` with the actual hostname before deploy).
- **[ADDED] `deploy/.env.production.example`** — production env template covering `DATABASE_URL`, `ANTON_TOKENS`, `ANTON_CONNECTOR_TOKEN`, `CHAT_RATE_LIMIT_*`, `ANTHROPIC_API_KEY`, `MCP_SERVER_URL`, `TZ`, and scraping settings. Every required field has `REPLACE_ME`; notes cite the design decision that owns each setting.
- **[CHANGED] `CLAUDE.md §14` — INV-9 added:** *"exactly one Uvicorn worker must be running — D4's in-process scrape lock and E8's in-process rate limiter each assume a single process; multiple workers give each its own lock state and rate-limit bucket, silently breaking both invariants. Owned by deployment config (`--workers 1` in Dockerfile CMD). Verify in `docker ps` / uvicorn logs on any restart."* Enforcement is config-level, not code-level; if multiple workers are needed, redesign D4/E8 first.
- **[NOTED] Remaining RA1.2 acceptance criteria are human steps** (cannot be verified without a provisioned host): deployed instance serves `/health` over HTTPS; chat SSE + scrape SSE + MCP streaming verified through the live Caddy proxy; exactly one worker confirmed in process list. These execute during RA1.5 cutover.

**[VERIFIED] Suite 194 passing** (`venv/bin/python -m pytest`; no code changes — all new files are deployment artifacts and documentation). Note: project_state previously recorded "196" after RA1.1; the actual count is 194 (a 2-test count drift in the docs, likely from the `test_auth.py` rewrite replacing 2 tests net). No `vite build` needed (no UI work). No migration (no schema changes). **RA1.2 → ✅** (roadmap + `REMOTE_ACCESS_PLAN.md §6`).

---

## 🔐 RA1.0 + RA1.1 — Hosting decision, auth v2 (per-client tokens + capability-URL) — 2026-07-09

**[CHANGED/ADDED] RA1.0 research spikes (S1–S3) answered; hosting decision D0 made; RA1.1 auth v2 shipped. Also: R2.7.2 — activity-tagged past races auto-surface in the Races card + View-all dialogs. Suite 188 → 196 (+8 auth: named-token map, capability-URL; +2 races). One `ra1:` commit + one `r2:` commit.**

- **[RESEARCH] RA1.0 — Three discovery spikes closed the unknowns gating RA1.1/RA1.2:**
  - **S1 (connector auth mechanism):** claude.ai custom connector UI accepts only OAuth 2.0 — bearer-header tokens are not supported (GitHub issues #112 and #411 both closed "not planned"). Decision: use the **capability-URL** approach as an interim connector auth mechanism: mount MCP at `/mcp` and accept requests on `/mcp/<CONNECTOR_TOKEN>/...` with ASGI middleware path-rewriting. No OAuth complexity; acceptable under TLS + rate limiting + failure logging (RA1.3).
  - **S2 (mobile prompt invocability):** Whether MCP prompts are invocable from claude.ai mobile is unconfirmed from docs. Decision: design for the C6 fallback (Claude Desktop agent path remains canonical for `sync_coros_runs`); treat mobile prompts as a bonus once RA1.2 proves the substrate. Recorded as a C6 reference, not a blocker.
  - **S3 (`mcp[cli]` 1.28 server-side auth):** The existing pure-ASGI bearer middleware already handles resource-server token validation correctly; no `mcp[cli]` SDK changes are needed for the bearer paths or the capability-URL approach (the ASGI layer rewrites the path before FastMCP sees it). Full OAuth flows remain deferred.
  - **D0 (hosting):** **Option A — cloud VM** (Hetzner CX22 / Fly.io Shared-CPU-1x, ~$5–8 CAD/mo). Laptop rejected (sleeps). Always-on home box is the documented escape hatch if DC-IP scrape degradation occurs at RA1.5 — no paid bypass will be engaged (D3 stands). Findings and rejected alternatives recorded in `REMOTE_ACCESS_PLAN.md` §4–§5.

- **[CHANGED] RA1.1 — Auth v2: replace single `ANTON_SECRET` with named per-client tokens (`backend/app/middleware/auth.py` — complete rewrite):**
  - `ANTON_TOKENS="name:token,..."` map (e.g. `desktop:...,loopback:...,spa:...`) replaces the single shared secret. Each client is independently revocable. `_parse_token_map()` splits on commas then `partition(":")` so tokens containing `:` are supported; `get_named_token(name)` reads the map on each call (not cached) for use by `chat_service`.
  - Constant-time multi-token comparison without short-circuiting: `result |= secrets.compare_digest(presented, token)` over every entry — no timing oracle even across N tokens.
  - **Capability-URL bypass:** if `path == /mcp/<CONNECTOR_TOKEN>` or starts with `/mcp/<CONNECTOR_TOKEN>/`, the middleware rewrites `scope["path"]` to `/mcp<rest>` and passes it through without a bearer check. Wrong token in the capability path → clean 401 (middleware blocks before rewriting).
  - `main.py`: `require_auth_config()` replaces `require_anton_secret()` — passes if `ANTON_TOKENS` OR `ANTON_CONNECTOR_TOKEN` is set; fails fast if neither is.
  - `chat_service.py` loopback: reads `get_named_token("loopback")` instead of `ANTON_SECRET`.
  - **`backend/.env`:** `ANTON_SECRET` + `VITE_ANTON_SECRET` removed; `ANTON_TOKENS=desktop:...,loopback:...,spa:...` and `ANTON_CONNECTOR_TOKEN=...` added (old secret rotated unconditionally — it was baked into every prior SPA bundle).
  - **`frontend/.env`:** `VITE_ANTON_SECRET` updated to the `spa` token value.
  - **`CLAUDE_DESKTOP_SETUP.md`:** rewritten for the named `desktop` token; added remote URL section (RA1.2) and capability-URL info for the connector.
  - **`.env.example` (backend + frontend):** updated to document the new variable shapes.

- **[ADDED] RA1.1 tests — `backend/tests/test_auth.py` rewritten (+8 net new tests):**
  - `test_first_named_token_accepted` + `test_second_named_token_accepted` — any token in the map passes.
  - `test_unregistered_token_rejected` — a token not in the map gets 401 even if it looks plausible.
  - `test_capability_url_reaches_mcp` + `test_capability_url_path_without_trailing_slash` — correct connector token in the URL clears auth.
  - `test_wrong_capability_url_rejected` — wrong token in the URL → 401.
  - `test_mcp_root_without_capability_token_still_needs_bearer` — `/mcp` directly still requires a bearer.
  - **Key implementation note (lazy middleware):** Starlette builds the middleware stack on the first HTTP request, not at import time. `test_http_smoke.py` was updated to set the identical `ANTON_TOKENS` map before any test fires — so whichever module runs first, both token maps agree and `test_second_named_token_accepted` doesn't fail spuriously.

- **[ADDED] R2.7.2 — Activity-tagged races auto-surface + Races card View-all dialogs (`r2:` commit):**
  - `list_races()` now queries for past activities tagged `Race` or `Parkrun` that aren't already back-linked to a `PlannedRace` row and returns them as `SimpleNamespace` synthetic entries with `from_activity=True`. Negative IDs (`-(activity.id)`) ensure no collision with real rows. `PlannedRace` rows gain `from_activity=False` via `attach_derived`.
  - `PlannedRaceResponse` schema: `from_activity: bool = False` added (no migration — response-shape only; the field is populated at service level, never stored).
  - `PlannedRacesCard`: replaced the "Past races ▾" accordion toggle with inline `VISIBLE_LIMIT=2` previews + "View all · N" dialog buttons for both upcoming and past sections — consistent fixed-height card matching `RecordsCard`/`FitnessCard`. `from_activity=True` items are read-only (no Edit/Done/Delete buttons).
  - Tests: +2 (`test_activity_tagged_race_appears_in_list`, `test_already_linked_activity_not_duplicated`).

- **[VERIFIED] Suite 188 → 196 passing** (`venv/bin/python -m pytest`). No schema migration (RA1.1 is pure `.env`/middleware/config; R2.7.2 schema change is response-shape only). No `vite build` needed (no UI change in RA1.1; R2.7.2 UI change noted — browser pass not yet done this session). **E7 → superseded by E9** (design_decisions); **D0** recorded; **RA1.0 + RA1.1 → ✅** (roadmap). `REMOTE_ACCESS_PLAN.md` §4/§5 updated with spike findings.

---

## 🧭 Roadmap reprioritization — RA (Remote Access & Deployment) added ahead of R3/R4 — 2026-07-09

**[PLANNING — no code] R3 and R4 are parked; a new milestone RA now follows R2, pulling R5.2 (remote access story) forward and executing it. Plan doc written: `REMOTE_ACCESS_PLAN.md` (repo root, sibling of `SECURITY_PASS_PLAN.md`). Goal: sync COROS runs from Claude mobile anywhere — backend (SQLite + `/mcp`) first (RA1); remote/mobile clients later (RA2 → R5.1).**

- **[WHY] Priority call by the runner (2026-07-09):** remote reachability of the platform beats proactive agents right now. R3 agents built after RA1 also inherit the remote substrate (digests readable from a phone anywhere), and R4.1's scheduling is better designed once the process has an always-on home — parking loses little and the resume order (RA1 → R3 → R4) is recorded on the parked sections.
- **[DECISIVE FACTS in the plan (§2):** Claude mobile/web custom connectors are called from *Anthropic's cloud*, so Anton's MCP must be publicly resolvable over HTTPS — a Tailscale-into-the-LAN overlay cannot deliver the mobile-sync goal (Funnel/Tunnel qualify as transport only); and the laptop sleeps, so serving must move to an always-on host. A1 (local-first) is amended, not abandoned: dev stays local, serving becomes hosted single-tenant.]
- **[STRUCTURE] RA1 = RA1.0 hosting decision D0 + spikes S1–S3 (connector auth mechanism · mobile prompt invocability · `mcp[cli]` server-side auth vs the A7 pin triangle) → RA1.1 auth v2 (per-client revocable tokens; `ANTON_SECRET` rotated — it's baked into every SPA bundle) ∥ RA1.2 substrate (container + TLS with unbuffered streaming + one-worker pin, INV-9 candidate) → RA1.3 hardening + RA1.4 off-laptop backups (Litestream + restore drill) → RA1.5 cutover (E4-style count reconciliation; two exit criteria: mobile sync E2E on cellular, and the DC-IP scrape checkpoint measured via R2.5 `scrape_runs` with the home-box escape hatch) → RA1.6 docs. Standing rule added to the spine: **nothing internet-exposed before auth v2 + TLS land together.**
- **[DOCS] `docs/roadmap.md`:** header updated; RA section inserted after §R2.7.1 (table indexes the plan doc); R3/R4 headers marked ⏸ parked with resume conditions; R5.2 marked pulled-forward/executed-by-RA1; dependency spine redrawn with the third rule. **`docs/project_state.md`:** §11 next-step pointer → RA1.0. No source files touched; suite unchanged at 188.

---

## 🔧 R2.7.1 — Training depth follow-ups — Phase 2 Session Q — 2026-07-08

**[ADDED/CHANGED] Four self-contained fixes that close the training milestone honestly before R3: rich COROS field wiring (F1), rolling-365-day volume tile (F2), fitness end-to-end with `sync_fitness` prompt + `running_level` (F3), and Training tab 2×2 card grid (F4). Suite 185 → 188 (+3: +1 F1, +2 F3). One E4-light migration (`f2a3b4c5d6e7`). Four `r2:` commits.**

- **[ADDED] F1 — Rich COROS fields now flow through the MCP write path.** `log_run_to_shoe` lacked the nine per-run fields (`name`, `elevation_gain_m`, `moving_time_s`, `elapsed_time_s`, `avg_cadence`, `calories`, `training_load`, `training_focus`, `activity_tag`) that `rotation.log_run` already accepted — they were supported at the service layer but unreachable via MCP. Added them all as Optional params with `activity_tag` vocabulary validation (matching the `confirm_coros_run` pattern). Root cause of the null landing: `sync_coros_runs` fetched only `querySportRecords` (basic fields only) and never called `getActivityDetail`. Updated prompt Step 6 to call `getActivityDetail(labelId, sportType)` per confirmed run before `confirm_coros_run`. New test: `test_log_run_persists_rich_fields` — all nine fields round-trip through `rotation.log_run`. Suite 185 → 186.

- **[CHANGED] F2 — "Last 12 mo" tile reconciled with the Volume header.** The stat tile computed over 12 calendar-month buckets (`Math.round`) while the header totalled a rolling-365-day range (`.toFixed(1)`) — disagreeing by window boundary and rounding. Fixed in `Training.jsx`: a stable `useMemo` trailing-365-day range drives a dedicated `useTrainingSummary('monthly', trailing365Range)` query so both figures share the same window and precision. No backend change. Suite unchanged.

- **[ADDED] F3 — Fitness metrics end-to-end: `running_level` + `sync_fitness` prompt.** The `athlete_metrics` table, `record_athlete_metrics` MCP tool, `GET /fitness` endpoint, and `FitnessCard` all existed since R2.7 T5, but nothing orchestrated the COROS fetch-confirm-record flow, so no snapshot was ever written and the card stayed hidden. Added: (a) nullable `running_level` Float column on `AthleteMetric` (migration `f2a3b4c5d6e7`, E4-light — pure additive schema, live DB backed up to `~/anton-data/shoe_deals.db.bak-running-level`, down/up round-trip verified); threaded through `services/fitness.record_snapshot`, `FitnessResponse`, and the `record_athlete_metrics` MCP tool return. (b) New `sync_fitness` MCP prompt (sibling of `sync_coros_runs`): calls COROS `queryFitnessAssessmentOverview`, presents VO2max / threshold / running-level / race predictions for runner confirmation (C9), then `record_athlete_metrics`. `FitnessCard` updated: removed race predictions (split into F4's `PredictionsCard`), added running-level tile, added actionable empty state pointing to `sync_fitness`. 2 new tests: `test_running_level_round_trips` + `test_running_level_absent_stays_none`. Suite 186 → 188. Alembic head: `f2a3b4c5d6e7`.

- **[CHANGED] F4 — Training tab 2×2 card grid.** Replaced the vertical full-width stack (conditional Fitness card, full-width Races, inline Records section without a card shell) with `grid grid-cols-1 gap-4 lg:grid-cols-2` — four consistent card-shell components above the Activities list: **Races · Records · Fitness · Predictions**. New `PredictionsCard` (extracted from `FitnessCard`; `PREDICTION_DISTANCES` lookup with loose key matching; empty state tied to `sync_fitness`). New `RecordsCard` (wraps the PBCard grid in the standard `rounded-2xl border border-border bg-card` shell; handles loading/error/empty). Mobile at 380 px stacks to single column. Suite unchanged.

- **[VERIFIED] Suite 188 passing** (`venv/bin/python -m pytest`). `vite build` clean (pre-existing chunk-size warning only). Desktop + ~380 px visual pass on the Training tab: 2×2 card grid renders at 1440 px, cards stack at 380 px, 0 console errors. **[DOCS]** this entry; project_state snapshot → Session Q, §2 suite count → 188, §11 (R2.7.1 done, R3.1 next); roadmap R2.7.1 closed.

---

## 👁️ R2.6 live browser visual pass — Phase 2 Session P — 2026-07-08

**[VERIFIED] The desktop + ~380 px live pass on R2.6 that Session M deferred (the dev backend on `:8000` was down then). Backend + frontend both up this session; no source change — verification only. project_state §11 item 0 → resolved.**

- **[VERIFIED · desktop] Server-persisted chat loads through the real app.** A fresh navigation to `/assistant` (1440 px) pulled the saved conversation *and* its messages from the backend via React Query (`useConversations` → `GET /api/chat/conversations`, messages via `qc.fetchQuery` on select) — the R2.6 core (localStorage → server) working end-to-end in the browser, not just in tests. 0 console errors (the 2 warnings are pre-existing React Router v7 future-flag notices, unrelated to R2.6).
- **[VERIFIED · mobile] The mobile chat surface (ChatDrawer) is clean at 380 px** — full-width, correct empty state with prompt suggestions, input pinned at the bottom. This is the surface a phone actually uses (the app nav collapses to a hamburger; the floating "Open Son of Anton" drawer is the entry point).
- **[VERIFIED · checkpoint substrate] `LogRunDialog` mounts and its R2.6 server read fires cleanly.** Opening Log run from a rotation card mounts `useCheckpointPrompts()` → `GET /api/checkpoint-prompts` returned **200 OK** (confirmed in the network panel), dialog rendered, 0 console errors. The "Checkpoint reached 🎯" prompt branch itself was **not** exercised live because triggering it requires logging a run that crosses a 100 km boundary — a write into the live/production DB, deliberately declined; that branch's logic is covered by `test_checkpoints.py` and the end-to-end ASGI checks (Session M).
- **[FINDING · pre-existing, not a regression] The full-page `/assistant` view does not collapse its `w-[280px]` conversation sidebar at 380 px** — the list takes the full width and the chat panel is squished off the right edge (one word per line). This fixed-width sidebar (`ChatPage.jsx:368`) predates R2.6, which only swapped the data source behind the same layout — so it is **not** an R2.6 defect. On mobile the drawer (verified above) is the intended surface, so this is low-priority responsive debt on a desktop-oriented route, noted for a future pass (project_state §11).
- **[VERIFIED] No source files touched; suite count unchanged at 185.** No `vite build` needed (no code change). Inspection screenshots were captured and discarded; the tree is clean apart from the pre-existing `docs/roadmap.md`/`settings.local.json` edits and the untracked `training-default.png`. **[DOCS]** this entry; project_state §11 item 0 → resolved + snapshot refresh.

---

## 🩹 H2 orphan-guard fix + H1 HTTP-layer smoke tests — Phase 2 Session O — 2026-07-08

**[FIXED/ADDED] Close the two deal-domain findings the Session N tests exposed: fix the B10/H2 partial-failure gap (a routine detail-fetch timeout could orphan a live deal), and add the HTTP-layer smoke slice that completes refactor.md H1. One source-behaviour change (orphan retirement) + one new test module. Suite 172 (+1 xfailed) → 185 passing (the former xfail is now a real pass; +12 smoke).**

- **[FIXED] H2 — orphan retirement no longer retires live deals on a partial detail-fetch failure** (`scrapers/orchestrator.py`). `scrape_retailer_for_shoe` now tracks two URL sets: `searched_urls` (every URL the search returned) and `fetched_urls` (products whose `get_product_details` succeeded), and orphan-retires against their **union**. Previously only successfully-fetched URLs were tracked, so a product still listed in search but whose detail call timed out (a routine 10 s `requests` timeout) had its live deal retired that scrape — under-reporting the feed/Home top-deals/replacement counts until the next successful scrape (days, with manual triggering) and eroding `detected_at` honesty. Fix (a) from refactor.md H2 (the safer of the two); the rename-cleanup behaviour B10 exists for is preserved (a URL that truly vanishes from search is in neither set). B10's "a transient scrape failure can never mass-extinguish deals" is now fully delivered. The Session N `xfail` placeholder became `test_partial_detail_failure_does_not_orphan_a_live_deal` (a real pass).
- **[ADDED] `tests/test_http_smoke.py` (+12) — the HTTP-layer slice of refactor.md H1.** One coherent domain graph (a watched shoe with a live deal + retailer + active promo, an owned shoe with an attributed run, a planned race) is seeded once into a StaticPool in-memory DB, then every router family is driven through the **real ASGI stack** (auth middleware + FastAPI routing + dependency injection + Pydantic `from_attributes` serialization): shoe-types, retailers (nested `active_promo_codes`), deals list (nested retailer), watchlist, owned-shoes list + `/runs` (the **ShoeRun→activity proxy** serialization path, exactly where the one recorded production 500 lived), activities feed + detail, training summary, races, home aggregate, dashboard stats. Assertions are shallow-but-nested (status 200 + a couple of serialized nested fields) — they catch serialization 500s, not schema contracts. Transport/env mirrors `test_auth.py` (shared `ANTON_SECRET` literal so the process-wide middleware secret matches regardless of import order; `httpx.ASGITransport`); an autouse fixture points `get_db` at the seeded engine and restores the prior override so there's no cross-module contamination with `test_auth`. Conftest docstring fixed in passing (it still said "Strava-import test suite").
- **[VERIFIED] Suite 185 passing, 0 xfailed** (`venv/bin/python -m pytest`). Full suite green including `test_auth` (no `get_db`-override contamination). No UI change. **[DOCS]** refactor.md H1 + H2 → ✅ RESOLVED; project_state §2 count + §11; this entry.

---

## 🧪 Deal-domain test gaps closed — Phase 2 Session N — 2026-07-08

**[ADDED] Close the deal-domain test gaps flagged by refactor.md H1/H2 and project_state §11 — the retirement/requalification round-trip, the orphan-retirement non-empty guard (B10), promo manual-beats-scraped (D6), and the MSRP qualification truth table — before R3 agents start leaning on the deal domain. Test-only session (no behaviour change); the known H2 partial-failure gap is captured as an `xfail` so it flips to a pass the day it's fixed. Suite 158 → 172 (+14, +1 xfailed).**

- **[ADDED] `tests/test_deal_store.py` (9 tests)** — the DealStore rules beyond the MSRP money math already in `test_deals.py`: `deactivate_deal` retires an active deal / is a silent no-op when there's nothing to retire (CLAUDE.md §7); requalification after deactivation creates a **fresh** active row while the retired one stays retired (upsert only ever refreshes an *active* deal — `detected_at` honesty preserved); the orphan guard **ignores empty `seen_urls`** (B10 — a transient empty response can't wipe the feed), retires a deal whose URL wasn't seen, keeps one whose URL was; promo upsert creates new / refreshes a re-observed scraped code / **never overwrites a `source='manual'` code's description or discount** (D6 — only `last_seen_at`/`is_active` bookkeeping is touched).
- **[ADDED] `tests/test_orchestrator.py` (5 pass + 1 xfail)** — the B9-v2 qualification truth table via an injected `StubScraper` (registry injection = no network/DOM fixtures): price **below MSRP → deal**, **at MSRP → no deal** (strictly-below boundary), **no MSRP → never a deal**; a price rising to/above MSRP on a re-scrape **deactivates** the stale deal; a deal is **orphan-retired when its URL disappears from search** (the rename case). The 6th test documents the **B10/H2 gap** (refactor.md H2): a partial detail-fetch failure (`get_product_details → None` for one still-searched product) currently orphan-retires that product's live deal, because `seen_urls` only tracks *successful* fetches. Marked `@pytest.mark.xfail(strict=False)` with the H2 reason — it asserts the *desired* behaviour (live deal survives), so it flips to a pass when H2's fix lands (orphan-retire against search-returned URLs) without locking in the bug.
- **[VERIFIED] Suite 158 → 172 passing, 1 xfailed** (`venv/bin/python -m pytest`). No source files touched — pure test addition; the fixed `conftest.py` `db` fixture (in-memory SQLite from ORM metadata) and injected stub scrapers keep it hermetic. No UI change (no `vite build` needed). **[DOCS]** this entry; project_state §11 item 1 resolved (H2 remains as documented debt, now with an xfail marker); refactor.md H1 largely satisfied (the `TestClient` HTTP-layer smoke slice remains the one open piece of H1).

---

## 💬 R2.6 — Server-side chat & memory persistence — Phase 2 Session M — 2026-07-08

**[ADDED/CHANGED] Move Son of Anton conversations *and* the 100 km checkpoint-prompt state off browser localStorage into the backend — memory is now device-independent and (for R3 agents) server-readable. The streaming endpoint stays stateless per request; persistence is a separate CRUD surface. This closes the *last* ⚠️ scheduled-to-change decision (C8 → C10); the design_decisions to-do list is now empty. Four `r2:` commits (§1 schema · §2 services+endpoints+tests · §3–§4 frontend). One additive migration (E4-light). Suite 149 → 158. Executing contract: `CHAT_PERSISTENCE_PLAN.md`.**

- **[ADDED] Two tables + migration `e1f2a3b4c5d6`.** `chat_conversations` (client-UUID PK — preserves the frontend's in-memory-first / persist-on-first-message flow; `title`, `model`, and both message arrays as **JSON columns**: `display_messages` = rich UI shape, `api_messages` = LLM shape) and `checkpoint_prompts` (`owned_shoe_id` FK + `checkpoint_km`, unique pair). **Design call:** JSON columns, not a normalized messages table — `display_messages` carries pure UI concerns (tool-call events, pill previews, dividers) that don't relationally model well, and at single-user scale (cap 50) normalizing is speculative infra (CLAUDE.md §2.5); labelled in the model docstrings. No `user_id` (single-user, no auth identity — deliberate). **E4-light:** live DB backed up (`~/anton-data/shoe_deals.db.bak-chat-persistence`); pure additive schema (no data moved, start-fresh); down→up round-trip verified clean.
- **[ADDED] Services + REST (thin adapters).** `services/chat_history.py` (list summaries / get-full / **upsert-by-id** create-or-replace with server-side cap-50 trim / idempotent delete) and `services/checkpoints.py` (list prompted set / idempotent mark). Routes: `GET/PUT/DELETE /api/chat/conversations[/{id}]` on the existing chat router; new `routers/checkpoints.py` → `GET/POST /api/checkpoint-prompts`. `LookupError → 404`; the client PUTs the full conversation on stream-end (whole-conversation replace, mirroring the old localStorage save).
- **[CHANGED] Frontend on the API (React Query).** `chatHistoryApi` + `checkpointsApi` in `api.js`; `useConversations`/`useUpsertConversation`/`useDeleteConversation` + `useCheckpointPrompts`/`useMarkCheckpointPrompted` in `useApi.js`. `ChatPage` now loads the conversation list from the server, fetches a conversation's messages on select (cached via `qc.fetchQuery`), and persists on stream-end via the upsert mutation — preserving the unsaved-empty / persist-on-first-message / delete-confirm semantics and the drawer-handoff path (now persisted immediately). `lib/conversations.js` reduced to pure helpers (`createConversation`, `generateTitle`); `LogRunDialog` checkpoint state moved to the API; **`lib/checkpoints.js` deleted**.
- **[DECISION] Start-fresh + MCP deferred.** Existing localStorage conversations are *not* migrated up (runner's call) — the server starts empty, old local data is simply no longer read. MCP exposure of chat history is deferred to R3 (the agent-facing read surface); R2.6's only consumer is the SPA. Recorded as **design_decisions C10** (✅ Keep; C8 → 🔁 Superseded).
- **[VERIFIED] Suite 149 → 158** (+6 `test_chat_history.py`: upsert round-trip, replace-not-duplicate, summary+message_count, cap-50 trims oldest keeps newest, 404 on missing, idempotent delete; +3 `test_checkpoints.py`: mark→list, idempotent mark on the unique pair, distinct checkpoints per shoe). **New endpoints exercised end-to-end** through the real ASGI stack (in-process `httpx.ASGITransport`, throwaway DB): list/upsert/get/404/delete + checkpoint mark/idempotency/list all green. `vite build` clean (pre-existing chunk-size warning only). **[NOT DONE] Live browser visual pass** — the local dev backend on `:8000` was unresponsive this session (holding the socket but timing out `/health`; connection refused), and the vite dev server proxies to it, so a live desktop/380 px pass could not run. Flagged for a follow-up once the dev backend is back; no code depends on it. **[DOCS]** design_decisions C8→Superseded + C10 added (⚠️ to-do list now empty), architecture §5 schema table (chat_conversations + checkpoint_prompts; also filled in the previously-missing `scrape_runs`/`athlete_metrics` rows, count → 16 models) + §16.7 marked done, roadmap R2.6 → project_state §3.

---

## 🔭 R2.5 — Scrape observability — Phase 2 Session L — 2026-07-08

**[ADDED] "Is Altitude quietly broken?" becomes a query instead of log archaeology. Persist one durable `scrape_runs` row per retailer per full-catalog scrape attempt (started/finished/status/counts/error), written only by the orchestrator; surface per-retailer health + trend in Settings → Sync & Scraping, with REST + MCP parity. The substrate R4.1 (scheduling) and R4.5 (watchdog) will write into. Suite 141 → 149. One additive migration (E4-light: pure schema add, no data moved).**

- **[ADDED] `ScrapeRun` model + migration `d0e1f2a3b4c5`.** New `scrape_runs` table (FK → `retailers`, cascade-deleted with its retailer — deals-domain telemetry is *disposable*, CLAUDE.md §2.6): `status` (`running`→`success`/`error`), `trigger` (`background`/`manual`; `scheduled` reserved for R4.1), `started_at`/`finished_at`, `shoes_scraped`/`products_found`/`prices_recorded`/`deals_found`, and a truncated human-readable `error` summary. Indexed on `retailer_id` + `started_at`. This is the *durable* trend history — distinct from the in-memory `scrape_state` SSE (current job only, dies on restart). **E4:** live DB backed up (`~/anton-data/shoe_deals.db.bak-scrape_runs`); pure schema add moves no data (nothing to reconcile); down/up round-trip verified clean on a throwaway DB.
- **[ADDED] Single sanctioned write path — `ScrapeOrchestrator.scrape_retailer(retailer, shoes, *, trigger)`.** The per-retailer, full-catalog unit that owns the `scrape_runs` lifecycle: stamps `running` and commits up front (an in-flight/crashed scrape is visible), loops shoes reusing the existing `scrape_retailer_for_shoe` primitive with skip-and-continue error isolation (CLAUDE.md §7), then finalizes to `success`/`error` with aggregate counts + `last_scraped_at`. Wired into both full-catalog flows: the background `POST /scrape/all` path (`_scrape_one_retailer`, `trigger="background"` — replaces its hand-rolled loop) and the synchronous `POST /scrape/retailer/{id}` (`trigger="manual"`; now also 404s on an unknown retailer). *Not yet* instrumented: the shoe-major synchronous `scrape_all_shoes` / single-shoe scrape (MCP `trigger_scrape` without a shoe_id) — its grain is shoe-major, so recording per-retailer runs there is a deliberate follow-on, noted in project_state §11.
- **[ADDED] Read service + endpoint + MCP tool (REST/MCP parity, CLAUDE.md §4.2).** `services/scrape_history.py` derives a per-retailer `health` verdict at read time (derived-never-stored, §7): `ok` / `warning` (finished clean but **zero products** — the quietly-broken signal no error status would show) / `error` / `unknown` (never scraped or currently running). `GET /api/scrape/history` returns per-retailer health + a flat newest-first `recent_runs` log in one round trip; the MCP `scrape_health` read tool serves the same payload over the same service.
- **[ADDED] Settings → Sync & Scraping "Retailer health" card.** A full-width card under the three sync cards: one status-dot row per retailer (success/warning/destructive/muted design tokens) with last product count + relative last-run time, and a header that counts retailers needing attention. `scrapeApi.history()` + `useScrapeHistory()`; the existing scrape-stream `completed` handler's `invalidateQueries()` refreshes it after a scan. Legible at ~380 px (rows wrap, no h-scroll).
- **[VERIFIED] Suite 141 → 149** (+8 in `test_scrape_history.py`, fake-scraper registry injected into the orchestrator: success/empty/error runs record the right status+counts, one run per retailer attempt regardless of shoe count, the four health verdicts incl. `running`→`unknown`, latest-run-wins + newest-first trend, recent-runs span all retailers). `vite build` clean (pre-existing chunk-size warning only). Live end-to-end on the running dev server: `GET /api/scrape/history` returned all 12 retailers `unknown` pre-scrape; a real synchronous JD Sports scrape was observed stamped `running` **mid-flight** (health `unknown`, `finished_at` null — the up-front commit working), then finalized to `success` (49 shoes, 32 products, 27 prices, 1 deal, `finished_at` set) with health flipping to `ok`. Route + MCP tool registration asserted. **[DOCS]** design_decisions gains the single-process-lock decision R2.5 forces (see below); roadmap R2.5 row → project_state §3; project_state §11 advances the active R2 thread to R2.6.

---

## 🏷️ R2.4 — Shoe-type controlled vocabulary — Phase 2 Session K — 2026-07-08

**[ADDED/CHANGED] Promote `shoe_type` from free strings to a backend-owned controlled vocabulary served to the frontend — the cross-domain join key is now validated, not silently typo-prone. Mirrors the R2.7 T1 `activity_tag` pattern. Three `r2:` commits (backend+migration, frontend). One live data migration (E4). Suite 133 → 141.**

- **[ADDED] Backend vocabulary + endpoint.** `app/utils/shoe_types.py` owns the ordered canonical list (`long_distance_racer`, `short_distance_racer`, `long_run`, `tempo`, `intervals`, `daily_trainer`, `trail`, `recovery`) + `is_valid_shoe_type` — pure, importable everywhere. `GET /api/shoe-types` serves it (dedicated router; the vocabulary is the cross-domain join key shared by both `Shoe` and `OwnedShoe`, owned by neither). This is the R2.7 T1 pattern (`app/utils/activity_tags.py` + `/api/activities/tags`) applied to shoe types.
- **[CHANGED] Write-schema validation.** A shared `validate_optional_shoe_type` on `ShoeCreate`/`ShoeUpdate` + `OwnedShoeCreate`/`OwnedShoeUpdate`: `None`/`""` clears; any other value must be in the vocabulary, else **422** with the valid list. Read schemas deliberately left unvalidated so legacy data never breaks a GET. Closes the "a typo fails silently at the replacement-deals join" gap (domain_model §4.3). Verified live: `POST /api/owned-shoes` with `shoe_type:"Race Shoe"` → 422, no row created.
- **[CHANGED] Data normalization (migration `c9d0e1f2a3b4`).** Nine legacy `owned_shoes` rows carried free-text types that predated the vocabulary and broke the join (`Daily Trainer` ×4, `Race Shoe` ×2, `Tempo shoe`/`Tempo Shoe`, `Recovery Shoe`). A **by-id remap guarded on the current value** (idempotent; no-op on a fresh DB) normalizes them; the two `Race Shoe` rows split per shoe (**confirmed with the runner**): Adidas Adios Pro 3 → `long_distance_racer` (marathon super-shoe), Nike Streakfly → `short_distance_racer` (5K/10K racer). **E4:** live DB backed up (`…-pre-r2.4-shoetype-normalize.bak`; originals also live in the R2.3 backup); reversible downgrade restores the exact originals by id (round-trip verified); counts reconciled (23 owned rows unchanged, 0 off-vocabulary remaining). *Note:* the running dev server auto-applied this on file-write (R2.2 startup runs `alembic upgrade head` on reload), so the pre-normalize restore point is the prior R2.3 backup rather than the same-session one.
- **[CHANGED/REMOVED] Frontend fetches the vocabulary; the copy is deleted.** `lib/shoeTypes.js`'s independent `SHOE_TYPES` + `SHOE_TYPE_LABELS` are gone; the file is now presentation-only — `SHOE_TYPE_BADGE_CLASSES` (design-token colours) + a shared `formatShoeType()` that title-cases the canonical value for display. New `shoeTypesApi.list()` + `useShoeTypes()` (staleTime Infinity). Both form dropdowns (`ShoeForm`, `OwnedShoeForm`), the `MyShoes` type filter + by-type grouping/labels, `ShoeTypeBadge`, and `ShoeDetail` all source the list/labels from the backend; `Deals.jsx`'s private `formatShoeType` duplicate was collapsed into the shared one.
- **[VERIFIED] Suite 133 → 141** (+8 in `test_shoe_types.py`: vocabulary membership, endpoint order, create/update accept-valid + clear-empty + reject-off-vocabulary, parametrized over all four write schemas). `vite build` clean (pre-existing chunk-size warning only). **Live visual pass** desktop + ~380 px, 0 console errors: MyShoes groups every type from the fetched vocabulary in order, and the normalized legacy shoes now group under their canonical types (screenshots taken, not committed). **[DOCS]** domain_model §4.3 (vocabulary now backend-owned + validated), ai_context §8 item 9, tech_debt P1-5, roadmap R2.4 → project_state §3. **Next active R2 item: R2.5 scrape observability.**

---

## 🛡️ R2 — Chat rate limiting (the R2.1-adjacent throttle) — Phase 2 Session J — 2026-07-08

**[ADDED] Closes the last R2.1-adjacent gap: R2.1 stopped *anonymous* LLM spend, this stops an *authenticated* client from looping and burning paid credits. One `r2:` commit. Suite 128 → 133. No migration, no UI change.**

- **[ADDED] Token-bucket rate limiter on `POST /api/chat/message`.** New `services/rate_limit.py`: a thread-safe `TokenBucket` (capacity + refill-per-second, injectable clock for deterministic tests) and a `KeyedRateLimiter` (one bucket per client IP, lazily created). A FastAPI dependency `enforce_chat_rate_limit` on the chat endpoint returns **429 + `Retry-After`** before the SSE stream starts when a client exceeds the rate. Default **20 req/min, burst 20**, tunable via `CHAT_RATE_LIMIT_PER_MINUTE` / `CHAT_RATE_LIMIT_BURST` (documented in `.env.example`). Generous for a human, a hard stop for a runaway loop.
- **[DESIGN] In-process by design, not a security boundary.** State lives in memory like the scrape lock and SSE state (single-process assumption — CLAUDE.md §4.6 / design_decisions D4/E5); a second worker would each keep its own bucket, labelled here (DB-level coordination deferred to R4.1, not solved silently). Auth (E7) remains *the* security boundary; this bounds accidental spend/loops under the single-user LAN threat model, where the realistic adversary is a bug, not a flood. Recorded as **design_decisions E8** (🕐 Keep for now).
- **[VERIFIED] Suite 128 → 133** (+5 in `test_rate_limit.py`: bucket allows-to-capacity-then-denies, time-based refill + capacity cap, per-client isolation, the 429 + `Retry-After` dependency contract, null-client key fallback). No frontend change — the 429 is a backend guardrail; a client-side "slow down" surface is a possible follow-up but out of scope. No schema change → no migration. **[DOCS]** SECURITY_PASS_PLAN §6's deferred item is now done; design_decisions gains E8; roadmap/project_state updated (this was project_state §11 item 1). **[FOLLOW-UP]** optional: surface the 429 as a chat toast; consider whether `POST /api/chat/resource/read` (the arbitrary-URI proxy) wants the same throttle (it doesn't spend LLM credits, so lower priority).

---

## ⚡ R2.3 — Indexed reads + watchlist service extraction — Phase 2 Session I — 2026-07-08

**[CHANGED/ADDED] The first non-R2.7 R2 item. Two independent seam-preserving refactors: the `unified_activities` read path moves from a whole-table Python pass to a single indexed SQL query, and the watchlist reduction is extracted out of its fat router into a service. Two `r2:` commits. Suite 127 → 128. One live migration (index-only) — E4 reconciled.**

- **[CHANGED] Part A — indexed SQL read path for `unified_activities`.** The seam used to load *every* activity + *every* `shoe_run` + *every* `owned_shoe` and filter/sort/paginate in Python. It now issues one query — `Activity` LEFT JOIN `shoe_runs` → `owned_shoes` — with all filters (year/month via `strftime`, date range, shoe, min-distance), the newest-first ORDER BY, and LIMIT/OFFSET pushed into the DB. The `UnifiedActivity` dataclass and the `unified_activities(...)` signature are byte-identical, so `home`, `strava_stats`, the `/api/activities` router, and every test are untouched callers (the seam guarantee — proven green by `test_activities_union.py`). The ORDER BY coalesces the two nullable id columns to 0 to reproduce the old `_sort_key` tiebreak exactly; `month=6` still matches June across all years. **New composite index `ix_activities_type_run_date` (activity_type, run_date)** — migration `b8c9d0e1f2a3`, additive/reversible — serves the base filter + order (verified query plan: `SEARCH activities USING INDEX ix_activities_type_run_date`, no temp b-tree sort). **E4:** live DB backed up (`~/anton-data/backups/shoe_deals.db.bak-r2.3-type-run-date-index`); index-only change moves no data (counts trivially unchanged); down/up round-trip clean; auto-applies on the dev server's next reload (R2.2 startup runs `alembic upgrade head` — already applied manually to the live DB this session). +1 test (`test_filter_composes_with_pagination_newest_first` — locks filter + ORDER BY + LIMIT/OFFSET composed in one SQL query).
- **[ADDED] Part B — `services/watchlist.py` extracted from the fat router.** The whole watchlist reduction (active-deal grouping, best-ever + latest-per-retailer single pass, image fallback, on-sale-first ordering) moves out of `routers/watchlist.py` into `build_watchlist(db) -> list[WatchlistEntry]`, returning value-object dataclasses (`WatchlistEntry`/`WatchlistBestDeal`/`WatchlistLastSeen`). The router is now a thin adapter (CLAUDE.md §4.1): its Pydantic response models gained `from_attributes` and read the dataclasses field-for-field. **This unblocks MCP watchlist parity (R3.4)** — a future tool/resource calls the same `build_watchlist` instead of re-deriving it. Behaviour unchanged: the pre-existing `test_watchlist.py` (which calls `get_watchlist` directly) passes as-is because the dataclass field names match its assertions; nested Pydantic `from_attributes` serialization verified separately. The labelled O(N) whole-table pass is preserved deliberately (personal scale — CLAUDE.md §12).
- **[VERIFIED] Suite 127 → 128** (+1 Part-A boundary test; Part B reuses the existing 4 watchlist tests unchanged). No `vite build` needed — no frontend change. No new design_decisions entry: R2.3 is planned execution, not a decision reversal. **[DOCS]** roadmap R2.3 row → project_state §3; project_state §11 advances the active R2 thread to rate-limiting / R2.4.

---

## 🔧 R2.7 Session 3 — Training-tab polish (range/records UX) — Phase 2 Session H — 2026-07-08

**[CHANGED/ADDED] Three user-reported Training-tab fixes after the T7/T8 landing, all verified live (0 console errors). Two `r2:` commits. Suite 126 → 127.**

- **[CHANGED] Date range now drives the *weekly* chart too.** The volume chart was hard-capped at 12 bars (`chartData.slice(0, 12)`), so widening the date range only visibly changed the *monthly* view (12 months = a year) while weekly stayed ~12 weeks regardless — the reported "range makes no difference until you switch to monthly". Dropped the cap: both views now span the full selected range (a 1y range → ~52 weekly bars, confirmed live). `VolumeChart` hides the hollow history markers past 16 points so a year of weeks stays legible; the accent last dot always renders. Month axis labels (T4a) carry the density.
- **[ADDED] Range totals on Trends.** The Volume card header shows `· {km} km · {runs} runs` for the selected range, summed from the ranged summary buckets (each run lands in exactly one bucket, so the total is range-consistent across weekly/monthly). Live example: 1y → "4635.3 km · 410 runs".
- **[ADDED] Records deep-link to the activity editor.** Personal-best records now carry the canonical `activity_id` (the `PersonalBest` dataclass + `/api/training/records` response + the `get_personal_bests` MCP tool), and the PB card's date links to `/activities/:id`. This closes the workflow the runner asked for: a false record — verified live on a "Track Session · 5x1K w/ 1mn rest" currently holding the 5K PB at 15:22 — can be opened and retagged Track/Intervals to exclude it (T3 eligibility). +1 test pins `activity_id` on the record. **Past races already deep-link** (T7) when promoted-from-activity; races completed manually via the dialog have no linked Activity and stay unlinked (no speculative date/distance matching).
- **[VERIFIED] Suite 126 → 127** (+1 `test_pb_carries_canonical_activity_id`). `vite build` clean; live desktop pass on `/training` (weekly 1y span, range totals, PB link → activity editor) with 0 console errors.

---

## 🏁 R2.7 Session 3 — race↔activity link + COROS-name tag inference (T7–T8) — Phase 2 Session H — 2026-07-08

**[ADDED/CHANGED] The final R2.7 session — closes the milestone (all eight sub-items T1–T8 shipped). T7 back-links a completed race to the canonical run it was; T8 suggests an activity tag from the COROS activity name at sync time. Two `r2:` commits. Suite 106 → 126. One live migration (T7) — E4 reconciled.**

- **[ADDED] T7 — `planned_races.activity_id` link.** Reversible additive migration `a7b8c9d0e1f2` adds a nullable `activity_id` FK from `planned_races` to `activities`. `PlannedRace` gains the column + an `activity` relationship (no `back_populates` — activities needn't know). `races.create_completed_from_activity` (the T6 promote-to-race flow) now sets it, so a promoted race deep-links to its run; `PlannedRaceResponse` and `race_to_dict` surface `activity_id`. Frontend: the Races card's **past-race rows become tappable links** to `/activities/:id` when linked (null-guarded — planned/manually-completed races without a link render as before). **E4:** live DB backed up (`shoe_deals.db.2026-07-08-pre-r2.7-t7.bak`) and reconciled — 936 activities / 3 planned_races unchanged, additive column present. The migration was auto-applied to the live DB by the running dev server's reload (R2.2 startup runs `alembic upgrade head`). Fresh up/down round-trips clean. +2 tests.
- **[ADDED] T8 — COROS-name tag inference (suggestion only).** New pure helper `activity_tags.suggest_tag_from_name(name)` beside the vocabulary: ordered case-insensitive keyword rules (`parkrun`→Parkrun · `interval`/`repeat`→Intervals · `track`→Track · `tempo`/`threshold`→Tempo · `long run`/`long`→Long Run · `trail`→Trail · `race`/`marathon`→Race · `recovery`/`easy`/`jog`→Easy · else None), first-match precedence so specificity wins (parkrun before race; long run before easy). The `sync_coros_runs` MCP prompt now spells out the same rules so the agent surfaces the suggested tag in the confirmation table — **never auto-applied** (C9); the runner confirms or overrides. No new endpoint (the tag reaches the DB through the existing T2 `confirm_coros_run` path). +18 test cases (each keyword mapping, case-insensitivity, precedence, no-match/empty/None, and that every suggestion is valid vocabulary).
- **[VERIFIED] Suite 106 → 126** (+2 T7 in `test_races.py`, +18 T8 cases in `test_activity_tags.py`). `vite build` clean (T7's Races-card change; chunk-size warning pre-existing). **T7 UI visual pass:** the change is additive and null-guarded (a link wrapper on completed-race rows that carry a link); build-verified. Recommend an eyeball after promoting an activity to a race — the three pre-existing planned_races rows have no `activity_id`, so the link only appears for newly-promoted races. **[DOCS]** No new design_decisions entry — the tag vocabulary (B15) already covers T8's inference as a schema-grade list; T7 is a plain additive FK. Roadmap §R2.7 marked complete; project_state refreshed. **R2.7 (Training & Activity Depth) is done end-to-end.**

---

## 🏃 R2.7 Session 2 — Training display + fitness + activity edit (T4–T6) — Phase 2 Session G — 2026-07-08

**[ADDED/CHANGED] Second execution session of R2.7. Built the display improvements, the athlete-fitness surface, and the activity edit/reassign workflow: month-labelled volume axis, a shared date-range picker, a COROS fitness card, and a full `/activities/:id` detail page with shoe reassignment (through the mileage ledger) and race promotion. Four `r2:` commits (T4a, T4b, T5, T6). Suite 97 → 106. Two live migrations (T5) — E4 reconciled.**

- **[CHANGED] T4a — month axis on the weekly volume chart.** The weekly view labelled its x-axis by ISO week number (W18…); it now labels by month (May/Jun/Jul), one tick at each month's first week (month derived from the week's ISO-Thursday). Data stays weekly; display-only. `VolumeChart` gained optional `xTicks`/`xTickFormatter`. Verified on the running app.
- **[ADDED/CHANGED] T4b — date-range filtering.** Backend: `unified_activities` and `training_summary` (and `/api/activities`, `/api/training/summary`) take inclusive `date_from`/`date_to` — a superset of the existing year/month filters (the roadmap's claim that `/api/activities` already had these was wrong; corrected). UI: a shared date-range picker in the Trends header (default last 90 days, React state only, 90d/6mo/1y presets) drives the volume chart (via a ranged summary query) and the activities list; the four stat tiles keep their fixed windows on unranged data. The Activities section's **Year select was removed** — the range is now the single time control (avoids a year-vs-range conflict). +1 backend test; desktop + ~380 px verified.
- **[ADDED] T5 — athlete fitness metrics.** New append-only `athlete_metrics` table (migration `f6a7b8c9d0e1`): `vo2max`, `threshold_pace_s_per_km`, `race_predictions` (JSON), server-stamped `captured_at`. `services/fitness.py` (`record_snapshot`/`latest`), `GET /api/training/fitness` (latest, or `has_data=false` — absence isn't an error), and a `record_athlete_metrics` MCP tool. **D1 resolved:** server-side COROS is dormant (C6), so the snapshot is recorded by the Claude-Desktop sync agent — the tool docstring points it at COROS `queryFitnessAssessmentOverview` and requires runner confirmation (C9). A Training-tab Fitness card (VO₂ max, threshold pace, 5K/10K/Half/Full predictions) renders only when a snapshot exists. Verified on the running app with a temporary snapshot (since removed). +2 tests.
- **[ADDED] T6 — activity detail/edit + reassignment + race promotion.** New `rotation.reassign_attribution(activity_id, new_shoe_id)` moves a run's attribution and its distance between both shoes **through the INV-1 ledger** (never a raw ORM write); creates the attribution if the run was unattributed; no-op when already that shoe; leaves the Activity row itself intact (contrast `delete_run`); INV-3 (unique attribution) preserved. `activities.get_activity_detail`/`update_activity` (partial tag/name/description via an `_UNSET` sentinel); `races.create_completed_from_activity` (promote-to-race, prefilling date/distance/result/`status=completed`). Endpoints: `GET /activities/{id}`, `PATCH /activities/{id}` (tag validated), `POST /activities/{id}/reassign-shoe`, `POST /activities/{id}/promote-to-race`. Frontend: a routed `/activities/:id` detail page (view all fields, edit tag/name/notes, shoe-picker reassignment, "Add to races" when tagged Race); activity rows link to it and show the tag. Mutations invalidate activities/owned-shoes/training/home/races. +6 tests; detail page verified desktop + ~380 px, 0 console errors.
- **[VERIFIED] Suite 97 → 106** (+1 T4b, +2 T5, +6 T6, +existing kept green). `vite build` clean; desktop + ~380 px passes for T4a/T4b/T5/T6 with 0 console errors (verified live via the running app). **E4:** the T5 migration was applied to the live DB after a named backup (`…-pre-r2.7-t5.bak`) with count reconciliation (936 activities unchanged; new table only). **[DOCS]** CLAUDE.md §14 INV-1 now lists `rotation.reassign_attribution` as a ledger-mutating path; roadmap §R2.7 Session-2 tasks marked; project_state refreshed. **Remaining R2.7: Session 3 — T7 (race↔activity FK link) + T8 (COROS-name tag inference).**

---

## 🏃 R2.7 Session 1 — Training depth foundation (T1–T3) — Phase 2 Session F — 2026-07-07

**[ADDED/CHANGED] First execution session of R2.7 (Training & Activity Depth), after committing `TRAINING_DEPTH_PLAN.md` (the §-numbered T1–T8 milestone contract). Landed the schema foundation and the PB correctness fix: activity tagging + richer COROS capture + an eligibility filter that stops interval sessions faking distance records. Four `r2:` commits (plan + T1 + T2 + T3). Suite 88 → 97.**

- **[ADDED] Plan — `TRAINING_DEPTH_PLAN.md`.** Grounds the eight roadmap sub-items in the actual code (corrected two roadmap claims: `Activity` already carries name/elapsed/elevation/cadence/calories so T1 adds only 4 columns; `/api/activities` takes `year/month`, **not** `date_from/date_to` as the roadmap stated — T4b now includes adding them). Sequences T1→T2→T3, then T4/T5/T6, then T7/T8 across ~3 sessions; records discovery steps (COROS field coverage) and open questions with recommended defaults.
- **[ADDED] T1 — activity tags + fitness columns.** Reversible migration `e5f6a7b8c9d0` adds four nullable columns to `activities`: `training_load`, `training_focus`, `activity_tag` (indexed — the PB query filters on it), `best_km_pace_s`. The backend-owned tag vocabulary lives in a pure module (`app/utils/activity_tags.py`, `ACTIVITY_TAGS` — Easy · Long Run · Recovery · Tempo · Intervals · Track · Workout · Trail · Parkrun · Race) served at `GET /api/activities/tags` so the frontend keeps no independent copy — the pattern R2.4 will mirror for `shoe_type`. The `UnifiedActivity` seam gains `activity_tag`, `elapsed_time_s`, `activity_id` (needed by T3/T6). **E4:** live DB backed up (`shoe_deals.db.2026-07-07-pre-r2.7-t1.bak`), reconciled — 936 activities / 701 runs / 9091.79 km / 670 attributed unchanged; fresh up/down round-trips clean. +3 tests.
- **[CHANGED] T2 — COROS field population.** The sanctioned write path now stores the per-run fields the sync used to discard: `name`, `elevation_gain_m`, `moving_time_s`, `elapsed_time_s`, `avg_cadence`, `calories`, `training_load`, `training_focus`, plus a confirmed `activity_tag`. Widened `rotation.log_run` (the single run writer — INV-2, no parallel path), `coros.confirm_run`, and the `confirm_coros_run` MCP tool with matching keyword-only optional params; all nullable so manual/Strava callers omit them. **C9:** the tool validates `activity_tag` against the vocabulary (rejects unknown), and the `sync_coros_runs` prompt now tells the agent to surface an unmapped-tag guess for the runner to confirm/override, never apply silently. Idempotent re-confirm unchanged (INV-5). +2 tests.
- **[CHANGED] T3 — PB eligibility fix.** The bug: a stop-heavy interval session could match a race distance at rep pace and register a false "5k record". `strava_stats.personal_bests()` now filters — Intervals/Track always excluded, Race/Parkrun always included, other run tags included, untagged excluded only when stop-heavy (`elapsed_time_s > 1.5 × moving_time_s`, the fallback for the untagged archive). The classifier (`activity_tags.pb_exclusion_reason`) sits beside the vocabulary. The response gained transparency fields: `personal_bests` returns a `PersonalBestsResult` (records + `excluded_count` + `excluded_reason`); `/api/training/records` wraps it (`PersonalBestsResponse` — an object now, not a bare array), the `get_personal_bests` MCP tool surfaces the counts, and the Training Records card shows "N excluded (…) — tag to reconsider". +4 tests (interval exclusion, race-always-in, elapsed guard, its exact 1.5× boundary).
- **[VERIFIED] Suite 88 → 97** (+3 T1, +2 T2, +4 T3, and the existing `test_records_attribute_shoe` updated for the new PB shape). `vite build` clean (T3's Records-card change; chunk-size warning is pre-existing). **Visual pass deferred** — the user's running dev server predates these changes and the R2.2-moved DB; the UI change is additive and null-guarded (recommend an eyeball on the Records card after the pending restart). **T3 changed the `/api/training/records` contract** from an array to `{records, excluded_count, excluded_reason}`; the frontend was updated in the same commit, but any other consumer must adapt. **[DOCS]** design_decisions gains B15 (activity-tag vocabulary) and B16 (PB eligibility rule); roadmap §R2.7 T1–T3 marked done; TRAINING_DEPTH_PLAN Session-1 tasks complete.

---

## 🗄️ R2.2 — Alembic is the sole schema authority — Phase 2 Session E — 2026-07-07

**[CHANGED/REMOVED] The schema now has exactly one authority. Startup stopped calling `Base.metadata.create_all` and instead runs `alembic upgrade head`; `create_all` survives only in the test fixtures. This closes the dual-authority trap (design_decisions A6, CLAUDE.md §9): a model edit without a migration can no longer be silently papered over on a live DB. The nine pre-Alembic `legacy_migrations/` scripts are deleted, and the live DB + all backups moved out of the repo tree to `~/anton-data/`. Three `r2:` commits, one per task. Suite 88 → 88 (unchanged — no behavior change, all-green throughout).** *(design_decisions A6 → 🔁 Superseded.)*

- **[CHANGED] Task 1 — Alembic sole authority.** New `database.run_migrations()` (programmatic `alembic upgrade head`) replaces the `init_db()`/`create_all` boot path in `main.py`'s lifespan; `seed_data.py` and the export-generated seed script call it too. The formerly-**empty** baseline revision (`cf1eccba0a79`) was the reason fresh setups still needed `create_all` — it stamped an already-populated DB and created nothing. It now recreates the exact pre-Alembic schema, captured provably: take the current models, `create_all` them, `alembic downgrade` every later migration back to baseline, dump the resulting schema. **Verified:** a fresh `upgrade head` builds a DB matching the models *table-for-table* (owned_shoes.mileage_limit, activities, planned_races all present via the later migrations); the baseline round-trips (`upgrade head` → `downgrade base` → 0 tables); the live DB (already stamped at head) treats `run_migrations()` as a no-op. `create_all` now lives only in `tests/conftest.py` + `tests/test_auth.py`.
- **[REMOVED] Task 2 — `legacy_migrations/` deleted.** The nine ad-hoc `migrate_add_*.py` scripts (marked "do not run") predated Alembic and had no remaining role once the baseline recreates their schema. Removed from the tree; git history is the archive. No code referenced them (grep-verified — only docs, updated here).
- **[CHANGED] Task 3 — live DB + backups relocated to `~/anton-data/`.** The 15 MB live SQLite file moved via atomic same-filesystem rename (the running dev server's open fd follows the inode — no data-loss window) to `~/anton-data/shoe_deals.db`; the seven historical `.bak` files + a fresh dated pre-relocate backup moved to `~/anton-data/backups/`. `DATABASE_URL` now an absolute path (`.env`); `.env.example` documents the convention and a dated-backup naming scheme (`shoe_deals.db.<YYYY-MM-DD>-<label>.bak`). Untracked the three `.bak` files that had been committed before the ignore rule existed (`git rm --cached`) and added `*.db.bak*` to `backend/.gitignore`. **Verified:** the app boots and reads the relocated live DB (936 activities). **Go-live is a human step:** the running dev server still uses the old path via its open fd — restart it to pick up the new `DATABASE_URL` (this pairs naturally with the R2.1 `ANTON_SECRET` restart still pending from Session D).
- **[VERIFIED] Full suite green at 88** (unchanged — this session changed schema *management*, not schema or behavior). No `vite build` needed (no frontend change). No new migration (the baseline was *populated*, not added — it only ever runs on fresh DBs, never on the live one). **[DOCS]** design_decisions A6 → 🔁 Superseded (entry + table row); architecture.md §5/§16.2 references updated; roadmap R2.2 row moved to project_state §3.

---

## 🔐 R2.1 — the security pass: bearer-token auth on every surface — Phase 2 Session D — 2026-07-07

**[ADDED/CHANGED] Anton's trust model moves from a *network* property ("only things that can reach port 8000 can mutate") to an *application* property ("only requests carrying the shared secret can mutate"). One shared bearer token (`ANTON_SECRET`) now gates `/api/*` and `/mcp`; the default bind is loopback; all three consumers (SPA, Claude Desktop, the Son-of-Anton loopback) send the token. This is the standing gate in front of every exposure-increasing R3–R5 feature. Executed `SECURITY_PASS_PLAN.md` §4 in order, one `r2:` commit per task. Suite 75 → 88.** *(design_decisions E1 → Superseded by new E7.)*

- **[ADDED] §7 pre-work — resolved the plan's three open questions** (`SECURITY_PASS_PLAN.md` §8 addendum, verified first-hand): **Q1** browser token = build-time `VITE_ANTON_SECRET` (rejected the `/api/config` pre-auth endpoint — complexity with no gain under the LAN threat model); **Q2** `mcp-remote --header` **confirmed supported** in the installed/latest `0.1.38` (read `parseCommandLineArgs` in the resolved package — no upgrade needed; noted the orthogonal local Node v19.4.0 `mcp-remote` crash as a non-blocker); **Q3** no hot-rotation — documented the 3-step `.env`-edit + restart procedure. Resolved **Q4** (middleware-vs-mount ordering) during implementation and asserted it in tests.
- **[ADDED] §4.1 — `ANTON_SECRET`/`VITE_ANTON_SECRET` in `.env.example` + startup fail-fast.** `main.require_anton_secret()` runs at lifespan startup and aborts the boot with a clear message if the secret is unset/empty — auth is *not* an optional feature (contrast CLAUDE.md §4.6 graceful degradation), so absence is fatal. Placed in the lifespan (not module import) so scripts/tests that don't serve requests are unaffected.
- **[ADDED] §4.2 — the auth middleware** (`app/middleware/auth.py`). A **pure ASGI** middleware (not `BaseHTTPMiddleware`) so SSE + the `/mcp` Streamable-HTTP transport stream through untouched; constant-time compare (`secrets.compare_digest`); an empty configured secret denies everything; **401 with an empty body** (no reason string, no `WWW-Authenticate`). Exempts `/`, `/health`, `/api/health` (new liveness alias) and all `OPTIONS` (CORS preflight). Registered **before** `CORSMiddleware` so CORS stays the outer wrapper and 401s still carry CORS headers. **One middleware covers the mounted `/mcp` sub-app** — asserted, not assumed (test below).
- **[CHANGED] §4.3 — default bind `0.0.0.0` → `127.0.0.1`** (`run.py`). Loopback-only is now an app property; `API_HOST=0.0.0.0` remains the explicit, now-safe LAN opt-in (documented in `.env.example`).
- **[CHANGED] §4.4 — the SPA sends the token on every request path.** `api.js` reads `VITE_ANTON_SECRET`, an axios request interceptor injects `Authorization` on all axios calls, and an exported `authHeaders()` single-sources the header for the paths that bypass axios: the chat `fetch()` calls (`/chat/message`, `/chat/resources`, `/chat/resource/read`, `/chat/providers`). **The scrape SSE was converted from a native `EventSource` (which can't send an `Authorization` header) to a `fetch()` ReadableStream reader** (frame parsing mirrors `useChatStream`; behavior preserved — retailer-done cache patch, completed→invalidate, drop→connectionLost, reattach-via-replay; `AbortController` replaces `es.close()`). Missing token → one console warning, not a hard failure (dev without `.env`). `vite build` clean.
- **[CHANGED] §4.5 — loopback client sends the token** (`chat_service.py`). Son of Anton is an MCP client of this same process's `/mcp` (the loopback, dependency_graph §8.1); once `/mcp` requires the token this client must send it or the assistant *silently* loses all tools. Added an `auth_loopback` flag on the `MCP_SERVERS` entry and a `_server_headers()` helper that attaches the token **at connect time** (chat_service is imported before `main`'s `load_dotenv`, so import-time `getenv` could capture an empty value) and **only** for the loopback entry (never leak the secret to a future external MCP server). Both `ClientSessionGroup` connect sites use it.
- **[ADDED] §4.6 — `CLAUDE_DESKTOP_SETUP.md`** (QUICKSTART.md is stale from the review): the before/after `mcp-remote` config adding `--header "Authorization: Bearer <ANTON_SECRET>"`, the literal-token-vs-`${ENV}` rationale, the Node-crash caveat, the breaking-change rollout order (**Desktop config before server restart**), and the rotation procedure.
- **[CHANGED] §4.7 — admin force-release endpoint gated.** `POST /api/admin/scrape-lock/release` (M3, Session C) is now behind the token via the middleware; removed its "intentionally unauthenticated for now (E1)" docstring note.
- **[ADDED] §4.8 — `tests/test_auth.py`, the suite's first HTTP-layer tests** (13). Driven via `httpx.ASGITransport` + `asyncio.run` in sync tests — the installed **httpx 0.28 dropped Starlette `TestClient`'s `app=` shortcut**, and the FastAPI/Starlette/sse-starlette pin triple (A7) is untouchable, so this is the robust path (no new dep; `StaticPool` in-memory DB so the threadpool-run route sees the tables). Covers: unauth `/api/owned-shoes`, `/api/chat/message`, `DELETE`, `/api/admin/scrape-lock/release`, and **`/mcp`** all 401; wrong token 401; 401 body empty; `/health`, `/api/health`, `/` open without token; authed `/api/owned-shoes` reaches the route (200, not 401); OPTIONS preflight not blocked.
- **[VERIFIED] Suite 88 passing** (75 → 88; +13 `test_auth.py`). `vite build` clean. Middleware behavior verified end-to-end via `ASGITransport` against the real app (health open, `/api` + `/mcp` 401 unauth, authed passes, OPTIONS open); loopback header injection verified at the `_server_headers()` seam. **Live go-live is a human step** — set `ANTON_SECRET`/`VITE_ANTON_SECRET`, update the Desktop `--header`, then restart the server (fail-fast). The end-to-end live smoke (real Claude Desktop sync, a real chat message spending LLM credits) is **not** run here: the user's dev servers run older code, the secret isn't set yet, and restarting mid-session would break Desktop before its config is updated — the runbook in `CLAUDE_DESKTOP_SETUP.md` §"Rollout order" is the ordered checklist. **Rate limiting on `/api/chat/message` remains a separate R2 item** (plan §6).
- **[DOCS]** design_decisions **E1 → 🔁 Superseded by E7** (new entry: the bearer-token decision, its threat model, and rejected alternatives), Superseded table row added.

---

## 🔒 Safety fixes (C1 + M3) + SECURITY_PASS_PLAN — Phase 2 Session C — 2026-07-07

**[CHANGED/ADDED] The bridge session between R1 (closed) and R2. Two same-day safety fixes from the code review — the writable mileage ledger (C1) and the scrape-lock wedge (M3) — plus the plan doc that gates R2.1, the security pass. No auth code this session (the plan comes first, by design). Three `r2:` commits, one per task. Suite 67 → 75.**

- **[CHANGED] Task 1 — C1: mileage ledger no longer writable via `PUT /owned-shoes/{id}`.** `OwnedShoeUpdate` exposed `current_mileage` (and `starting_mileage`) as writable fields applied through a blind `setattr` loop, so any client could set the counter to an arbitrary value — bypassing `rotation.log_run` and breaking INV-1 (`current_mileage = starting_mileage + Σ attributed distances`). The frontend used this deliberately (the ShoeDetail "Adjust mileage" dialog + an editable field on the edit form), making it an *undocumented invariant exception*. Fix: removed both fields from `OwnedShoeUpdate` (`starting_mileage` is now immutable post-create — the edit form already disabled it); added the sanctioned `rotation.adjust_mileage()` behind **`POST /owned-shoes/{id}/adjust-mileage`**, which records the override as a journal note (`triggered_by="mileage_adjustment"`) so a later COROS/Strava reconciliation can explain the drift — the third blessed exception to the single-write-path rule. Repointed the ShoeDetail adjust dialog to the new endpoint (`useAdjustMileage`); removed the redundant current-mileage field from `OwnedShoeForm` (mileage edits now go through the one dialog). **Verified:** 4 new tests in `tests/test_owned_shoes.py` (PUT drops `current_mileage`/`starting_mileage`; `adjust_mileage` sets the value + writes the note; missing-shoe raises). Updated `CLAUDE.md` §14 INV-1; struck C1 in `refactor.md` and P0-1 in `tech_debt.md`. *(refactor.md C1; domain_model §4.5/§4.6.)*
- **[CHANGED/ADDED] Task 2 — M3: scrape-lock wedge protection.** `scrape_runner.run_scrape_job` ran its setup block (shoe/retailer queries, promo detection) **before** the `try/finally` that releases the process-wide scrape lock, so a transient setup failure exited with the lock held — wedging every subsequent scrape (REST, MCP, background) at 409 until a process restart, with no UI explanation. Fix: the whole body now runs under the lock-releasing `finally`; `release_scrape_lock()` is tolerant of an unheld lock (no more `RuntimeError` on double-release). Added the operational escape hatch **`force_release_scrape_lock()`** behind **`POST /api/admin/scrape-lock/release`** (`{"was_held": bool}`) and a synchronous **`GET /api/scrape/status`** (`{"scrape_running": bool}`) for MCP/admin checks. Docstring on `lock.py` states the in-memory single-process constraint and the R4.1/D4 replacement requirement. *(The other lock sites — the REST `scrape_guard()` paths and MCP `trigger_scrape` — were verified already correct.)* The admin endpoint is **intentionally unauthenticated for now** (E1), and R2.1 gates it. **Verified:** 4 new tests in `tests/test_scrape_lock.py` (force-release false when unheld, true + released when held, tolerant double-release, status reflects the lock). Struck M3 in `refactor.md` / `tech_debt.md`. *(refactor.md M3; design_decisions D4.)*
- **[ADDED] Task 3 — `SECURITY_PASS_PLAN.md` (repo root) gates R2.1.** The session's main output. Covers: scope + the explicit **LAN threat model** (untrusted processes on the same network, not the internet) and non-goals — no multi-tenancy/OAuth/HTTPS/rate-limiting (§1); the full unauthenticated-surface inventory, including the **loopback self-connection** (`chat_service → MCP_SERVER_URL → this same `/mcp`) whose client must also send the token or Son of Anton silently loses its tools — dependency_graph §8.1 (§2); the chosen **single shared bearer token** (`ANTON_SECRET`) with alternatives rejected (§3); an ordered, one-commit-per-task implementation list — auth middleware, `127.0.0.1` default via the existing `API_HOST` env, SPA axios interceptor, loopback header injection at the existing `headers=` seam, `mcp-remote --header`, admin-endpoint gating, and the first `TestClient` HTTP-layer tests (§4); the breaking-change **rollout sequence** for Claude Desktop (§5); explicit scope boundaries (§6); and open questions to resolve first — browser token delivery, `mcp-remote --header` support, middleware-vs-mount ordering for `/mcp` (§7). No R2.1 code written — that is the next session.

- **[VERIFIED] Full suite green at 75** (67 → 75; +4 `test_owned_shoes.py`, +4 `test_scrape_lock.py`). `vite build` clean; the only UI changes are the mileage-edit consolidation in Task 1 (redundant form field removed, adjust dialog repointed to the new endpoint — behavior preserved). Freshness note: `models.py` is now 19,246 bytes (was 18,858 at the `ai_context.md` snapshot) from R1.4's `ShoeRun` WARNING comment — a comment, not a schema change.

---

## 🧹 R1 debt sweep + replacement-deals sizes — Phase 2 Session B — 2026-07-07

**[CHANGED] First implementation session after the documentation program. Closed out all remaining R1 loose ends (R1.3–R1.6): proxy-trap guards, four debt-sweep moves, the APScheduler decision, and the last missing field on the replacement-deals card. Seven `r1:` commits, one per task. Suite 64 → 67.**

- **[CHANGED] R1.4 — ShoeRun proxy traps guarded.** Every run-list seam that reads the `ShoeRun` property proxies (`distance_km`, `run_date`, `source`, `avg_pace`, `avg_hr`, `notes`, `coros_activity_id`) already joined `Activity` but never populated the relationship, so proxy access still fired a per-row lazy load (N+1). Added `.options(contains_eager(ShoeRun.activity))` to all five seams — the four `mcp_server.py` queries (`get_shoe_runs` tool, `draft_shoe_review`, shoe-detail resource, run-history resource) and the `owned_shoes` `/runs` endpoint. Added a `WARNING` comment on the model documenting the lazy-load + `.filter()` hazards. Audited: no surviving `.filter()` on proxied attributes. *(refactor.md H4 step one; tech_debt 5.3 note.)*
- **[CHANGED] R1.5a — Task D done.** `_attach_computed_fields` (owned-shoe response shaping: image match, lifetime stats, cost/km) moved from `routers/owned_shoes.py` to public `rotation.attach_computed_fields` — the last router→router import (`coros_sync` → `owned_shoes`) is gone. Six call sites + `coros_sync` repointed; the dead `CHECKPOINT_INTERVAL_KM` re-export dropped (the constant already lives in `rotation`). *(tech_debt 6.3.)*
- **[REMOVED] R1.5b — `scraper_manager.py` shim deleted.** The pure re-export shim's five consumers (`routers/scraping`, `routers/shoes`, `mcp_server`, `scrape_runner`, `scrapers/__init__`) now import `ScrapeOrchestrator` / `lock` / `registry` directly; the misleading `ScraperManager` alias is retired so the real boundaries are visible. **D7 → Superseded** (design_decisions); tech_debt 5.4/6.5 struck.
- **[ADDED] R1.5c — pure `app/utils/pace.py`.** `seconds_to_pace` / `pace_to_seconds` were implemented three times (rotation, coros_client, and inline in the `ShoeRun.avg_pace` proxy — a layer violation). Now one implementation in a dependency-free module; `rotation` re-exports both names (callers unaffected), coros_client and the model proxy import directly. Unified on `round()` (coros previously truncated with `int()`; its input is already integer seconds/km so behavior is unchanged). *(tech_debt 5.5 struck.)*
- **[CHANGED] R1.5d — chat model catalog single-sourced.** `routers/chat.py` hard-coded the catalog while `chat_service` routed by name prefix (`gpt-*`/`gemini-*`/else). New `chat_service.MODELS` (id, label, description, provider) + `PROVIDERS` metadata + `get_models()` is the one source; `_get_provider` resolves provider by id lookup (no prefix matching, unknown → Anthropic); `/providers` groups `get_models()` and layers on key availability — response shape verified identical. *(tech_debt 5.7 struck.)*
- **[REMOVED] R1.6 — APScheduler dropped.** Declared in `requirements.txt`, imported nowhere; removed. A scheduling note in `scrapers/lock.py` records that scheduled scraping (roadmap R4.1) needs DB-level coordination replacing the in-memory lock before a scheduler returns. Verified: uninstalled from the venv, suite still green, app imports clean. **E5 → Superseded**; tech_debt 1.7 struck.
- **[ADDED] R1.3 — replacement-deals card: size availability.** R1.3's substance (replacing the June "Coming soon" placeholder with a live section) already shipped in PR #9; only the size field the spec calls for was missing. Added `sizes_available` to `GET /owned-shoes/{id}/replacement-deals` and rendered it on `ReplacementDealCard` (guarded — shows only for a non-empty size list). New `test_replacement_deals.py` (3 tests) pins the endpoint's list projection: worst-discount-first, same-model / other-type / inactive / out-of-stock exclusions, the sizes field, and the untyped-shoe empty response.
- **Verified:** backend suite **67 passing** (was 64; +3 replacement-deals tests). `vite build` clean. No schema change — `sizes_available` was already a `Deal` column, so no migration. **Visual-pass caveat:** the interactive desktop/~380 px console pass for R1.3 was *not* run live — ports 8000/5173 were held by the user's own dev servers and the running backend predates the new field and hangs on the endpoint; the frontend change is additive, null-guarded, and build-verified. Recommend an eyeball on a typed shoe with matching in-stock deals when convenient.

---

## 🏁 Documentation completion — R1.1 committed, invariants, skills library, vocab table — 2026-07-06

**[DOCS] The documentation program is committed and its review backlog (§8 steps 2–4) is closed. No application code changed.**

- **[ADDED] R1.1 shipped:** the entire suite (`docs/`, `refactoring/`, `CLAUDE.md`, `documentation_creation.md`, the `claude.md → docs/changelog.md` rename) committed as `docs: complete Phase 1 documentation program`. Verified first: `backend/.gitignore` (`*.db`) + root `.gitignore` (`*.db.bak*`) exclude the live DB and all seven backups — no `.gitignore` change needed.
- **[ADDED] `CLAUDE.md` §14 — Invariants:** the checkable list (INV-1…INV-8), one line each: what must hold → owning code path → covering test (or an explicit "no test / documentation-only" note). Test claims verified against the suite first-hand (e.g. `test_delete_run_keeps_strava_archive` covers INV-4; the ledger round-trip covers INV-1). `ai_context.md` §8 repointed: a lead-in cites §14 as canonical and the five invariant items carry surgical `INV-n` citations — the third "don't break these" list the review warned about (§4.3) now cannot form.
- **[ADDED] `.claude/skills/` implemented — all 13 skill files** per `docs/skills_library.md`, in its specified order (S13 → S01 → S03/S04 → S05/S06/S07 → the rest). Six-section structure, ≤ ~120 lines each, cite-don't-restate. Addendum A4 honored: S07 carries the `sync_coros_runs` step list + external-contract summary with a "the prompt source wins" disclaimer. S05 points at the Retailer Status table's new home (architecture §10). S11 makes "exactly one uvicorn worker" explicit (review §5). One-line index added to `CLAUDE.md` §3.
- **[ADDED] `shoe_type` vocabulary table** (review Addendum A2, completing the reconciliation session's inline enumeration): Value/Meaning table in `domain_model.md` §4.3, marked as-of 2026-07-06 / canonical until R2.4; §7.1 glossary row repointed at it; one sentence added to `design_decisions.md` B3 naming where the list lives.
- **[CHANGED] Bookkeeping:** review §8 steps 2–4 struck with pointers here; roadmap R1.1 row marked done and moved to project_state §3; project_state refreshed (snapshot note, §1/§2/§3/§10, §11 re-ordered — R1.4 now first); ai_context §9 item 1 and §12 skills line updated to reflect committed/implemented state.
- **Noted, not re-done:** session-prompt Tasks 4 (two CLAUDE.md §6 trap lines) and 5 (roadmap "watched shoe") were already executed by the same-day reconciliation session — verified present/clean first-hand.
- **Verified:** no application code touched; suite expected unchanged at **64** (run recorded by the runner at commit time). Committed as `docs: documentation completion — invariants, skills library, vocab table`.

---

## 📚 Documentation program complete — final review + docs reconciliation — 2026-07-06

**[DOCS] All prompts of `documentation_creation.md` are done. The final review (`docs/documentation_review.md` + same-day addendum) audited the suite; this session executed its §8.1 reconciliation backlog. No code changed.**
- **MSRP ripple fixed** across the suite (the 2026-07-06 MSRP change had landed after most docs were written): `domain_model.md` §4.1 rewritten to the B9-v2 rule (`price < msrp`, savings vs MSRP, no-MSRP → no deal) with the old rule kept as a historical note; §2.1/§4.11/§7.1 glossary updated (new **msrp** entry; **target price** demoted); `architecture.md` §5 (shoes/deals rows), §6 qualification invariant, and the §12 pipeline diagram updated; `CLAUDE.md` §9 and `design_decisions.md` B13 now say "qualifying-savings snapshot (MSRP-based since B9-v2)".
- **refactor.md / tech_debt.md re-stamped** to the current tree (`models.py` 18,858 B · suite 64 · `d4e5f6a7b8c9`): rotation-path findings (C1/C2/H2/H3/H4) stand; **H1/P1-4 narrowed** (`test_deals.py` pins the MSRP rules; retirement/orphan/promo + HTTP layer still open); **L2 and tech_debt §9.5 struck** — resolved differently by the MSRP change; **§9.7 flipped** Verify → Resolved.
- **Changelog cleaned up (roadmap R1.2)**: header retitled to "Anton — Session Changelog"; the stale pre-Phase-5 reference tail (old schema with data-bearing `shoe_runs`, target_price deal semantics, retired `/scrape/test/*` endpoints) **amputated** and replaced with a pointer into `docs/` — after first **relocating the Retailer Status table to `architecture.md` §10** (it is S05's required context); the Project Commands table corrected to reality (only `/project:migrate` exists).
- **`claude.md` ghost sweep**: every remaining reference to the deleted root file (architecture §3 tree/§3 note/§14.8/§16.8–.9, design_decisions header/E3/Superseded table, strava_backfill row) now points at `docs/changelog.md` or `CLAUDE.md` as appropriate.
- **Count-drift fixes + anti-drift rule**: 61→64 tests and 4→5 migrations corrected everywhere; henceforth **live counts are authoritative in exactly two places** (this file's newest entry + `project_state.md` §2) and the **authoritative migration list lives only in `architecture.md` §5** — other docs cite, don't count. Backup files are no longer counted in prose ("dated `.bak*` restore points").
- **project_state.md refreshed** to 2026-07-06 (doc program complete; MSRP decision recorded in §3/§9; §7 now defers to tech_debt as ranked authority; §11 re-ordered). **ai_context.md §11 staleness register cleared.**
- **Addendum findings applied**: `shoe_type` vocabulary enumerated in `domain_model.md` §7.1 (8 values, as-of-dated, pending R2.4); two new CLAUDE.md §6 traps (`_effective_moving_s` private import; hand-matched router↔`api.js`/SSE string contracts); stray "watched shoe" → "tracked shoe" in roadmap R3.2.
- **Roadmap**: R1.2 marked done; R1.1 narrowed to "commit the batch." **Next: commit `docs/` + `refactoring/` + `CLAUDE.md` + `documentation_creation.md` as one batch (R1.1)** — until then all of this is one `git clean` from gone. Then the review backlog: INVARIANTS section in CLAUDE.md → skills implementation (S13 + S01 first).

---

## 🆕 MSRP drives deals — replace target_price in all deal math — 2026-07-06

**[CHANGED] A deal is now any retailer price *below the shoe's MSRP*; savings % is measured against MSRP. `target_price` is demoted to an optional personal threshold that no longer affects qualification or savings.**
- **Qualification** (`orchestrator.scrape_retailer_for_shoe`): the old rule (retailer marking down from
  its own compare-at price AND price ≤ target_price) is replaced by a single test — `price < shoe.msrp`.
  The retailer's compare-at/original price is no longer consulted. A shoe with no MSRP can't produce
  deals (nothing to measure against). "On sale" now means "below list price."
- **Savings math** (`deal_store.upsert_deal`): `savings_amount = msrp - price`,
  `savings_percent = (msrp - price)/msrp*100`. Refresh-on-rescrape now triggers on a scraped-price move
  OR a recomputed-savings change (i.e. an MSRP edit "sticks"). Returns `False` (no deal) when msrp unset.
- **Schema / migration** `d4e5f6a7b8c9_msrp_drives_deals`: `shoes.target_price` and `deals.target_price`
  relaxed to nullable (batch mode, reversible). `Deal.target_price` kept as a reference snapshot only.
  Backup `shoe_deals.db.bak-msrp-drives-deals` taken first.
- **One-off data recompute** on the live DB (backed up): existing active deals re-scored against MSRP;
  deals at/above MSRP (or with no MSRP) deactivated. Net: 113 → 112 active deals (only Alphafly 3 @ $375
  = MSRP fell out). Reconciled: 0 active deals remain with `price ≥ msrp`. Prior one-off populated MSRP
  on all 45 remaining active shoes so none is now un-dealable.
- **API/MCP**: `add_shoe` reordered to `(brand, model, msrp=None, target_price=None)` with MSRP documented
  as the deal driver; deal dicts (`_deal_to_dict`, dashboard) now surface `msrp`. Schemas made
  `target_price` optional (`ShoeBase`, `DealBase`, `WatchlistItem`). `export.py` seed-gen emits msrp and
  skips a null target.
- **Frontend**: `ShoeForm` makes MSRP the required, deal-driving field (hint "a sale is any price below
  this") and target optional; `PriceChart` gains a dashed **MSRP (sale below)** reference line;
  target-price displays null-guarded in `DealDetailModal`, `WatchlistRow` ("Set" when unset), and
  `Shoes` price-history subtitle (MSRP shown first).
- **Verified**: pytest **64 passing** (+3 new `test_deals.py` pinning MSRP savings, MSRP-edit refresh,
  and no-MSRP→no-deal); `vite build` clean; live-DB smoke of `/api/watchlist`, `/api/deals`, `/api/home`,
  `/api/dashboard/best-deals` all 200 with MSRP-based savings (e.g. $95 vs $190 MSRP → 50%).

---

## 🆕 Anton redesign Phase 5 — canonical `activities` table (§3 v2) — 2026-07-04

**[CHANGED] The two run stores collapsed into one canonical `activities` table; `shoe_runs` is now a pure attribution row.**
- New `Activity` model (`models.py`) — superset of the old `strava_activities` columns + a `source`
  discriminator (`strava`|`coros`|`manual`) + `coros_activity_id`. Every physical run (Strava export,
  COROS sync, manual log) is one Activity row. `StravaActivity` model + table **removed**.
- `ShoeRun` rewritten to attribution only: `{id, activity_id (FK, unique), owned_shoe_id, created_at}`.
  Read-only proxy properties (`distance_km`, `run_date`, `source`, `avg_pace`, `avg_hr`, `notes`,
  `coros_activity_id`) pull from the joined activity so `ShoeRunResponse` and every reader keep the
  **identical response shape** — no frontend/MCP consumer changes.
- Migration `alembic/versions/c3d4e5f6a7b8_canonical_activities.py` (reversible): migrates
  `strava_activities` → `activities` (source='strava'); linked `shoe_runs` become attribution for the
  matching strava activity (stamping its `coros_activity_id`); unlinked post-export runs mint fresh
  activities; rebuilds `shoe_runs`; drops `strava_activities`. Downgrade reconstitutes both old tables.
  **`current_mileage` counters untouched** — storage restructured, totals unchanged.
- Write path (`rotation.log_run`) now creates an Activity then the attribution row; `delete_run`
  removes the attribution + decrements mileage, deleting the activity too **except** source='strava'
  (frozen archive preserved). `coros.confirm_run`/`is_already_logged` dedup on
  `activities.coros_activity_id`. `activities._build` (the union seam) simplifies to one join — no more
  dedup-by-link. `strava_import` upserts into `activities`; `strava /status` + MCP readers repoint.
- **[REMOVED]** `strava_backfill.py` + its CLI + test — the two-store reconciliation it performed is
  exactly what this migration makes permanent (Strava export is frozen; no new cross-store dups).
- Verified on the live DB: pre/post reconciliation exact (698 runs · 8028.02 km · 667 attributed ·
  0 per-shoe mileage drift; 933 activities), `downgrade -1` round-trips clean, full suite **61 passed**
  (new `tests/test_activities_model.py`), `/training` + `/shoes/:id` + `/` render identical numbers,
  0 console errors. Clean pre-migration backup kept at `backend/shoe_deals.db.bak-pre-activities`.

---

## 🆕 Anton redesign Phase 5 — true app mark for Anton — 2026-07-04

**[ADDED] A real logo mark: a forward-leaning "A" monogram, replacing the placeholder diamond.**
- New `frontend/src/components/layout/BrandMark.jsx` — an italic "A" (apex shifted right of its
  base so the letter leans into a stride) with the crossbar drawn as a motion line that overshoots
  the right leg into a trail. Strokes use `currentColor`, so callers pick the colour.
- Wired into `Layout.jsx` `Brand` (green `bg-primary` tile, `text-background` strokes — same
  negative-space treatment as before, real glyph now) for both the desktop sidebar and mobile top
  bar. Legible at 28px.
- `public/favicon.svg` replaced (was a pulse-line) with the matching mark: green rounded tile +
  dark "A". `index.html` already points at it.
- Nav active/inactive **diamond dots left as-is** — they're a functional indicator motif, not the
  logo. Verified desktop + ~380px, `vite build` clean, 0 console errors.

---

## 🆕 Anton redesign Phase 5 — `/shoes` lifecycle reframe — 2026-07-04

**[ADDED] Retirement pipeline + group-by-type on `/shoes`; shared server-side pipeline computation.**
- New `rotation.retirement_pipeline(db, threshold=0.75)` + `rotation.active_deal_counts_by_type(db)`
  in `app/services/rotation.py` — the single authoritative "which active shoes are ≥75% of their
  `mileage_limit`, worst-first, and how many replacement deals exist" computation. Replacement deals
  are the heuristic §4 bridge: active deals on a tracked `Shoe` of the same `shoe_type` (no FK).
- **[REFACTORED]** `home._shoe_alerts` is now a thin projection over `retirement_pipeline` (dropped
  its duplicated query + local `ALERT_THRESHOLD`), so the Home shoe-alerts module and the Shoes page
  can never disagree about thresholds/ordering/counts.
- New thin endpoint `GET /api/owned-shoes/rotation-overview` → `{threshold, pipeline[]}` where each
  entry is `{owned_shoe_id, pct, current_mileage, mileage_limit, replacement_deals}`. Deliberately
  id-keyed/lightweight — the page already has full shoe rows from `GET /owned-shoes` and groups them
  by type client-side (trivial); the endpoint supplies only the server-computed pieces (API-first §2.1).
- Frontend (`pages/MyShoes.jsx`): active rotation now renders **grouped by shoe type** (groups ordered
  like the type filter, `Uncategorized` last; header = label · count · total km) with a **Retirement
  pipeline** band above it (`RetirementPipeline`/`PipelineRow`, worst-first, red/warning mileage bar,
  pct badge, "N replacement deals" button deep-linking to `/deals`; pipeline shoes still appear in
  their type group — the band is an attention surface, not a move). `useRotationOverview` hook +
  `ownedShoesApi.rotationOverview`. "Add a shoe" is now a full-width button below the groups.
- Tests: `tests/test_rotation_overview.py` (6) — threshold + boundary (exactly 75% included),
  worst-first ordering, replacement-deal counting (type-scoped, active-only, case-insensitive),
  untyped→0, empty pipeline. Full suite 69 passed. Desktop (grouped) + ~380px (stacked) pass, 0
  console errors.

---

## 🆕 Anton redesign Phase 4 — Home rebuilt as an attention surface — 2026-07-03

**[ADDED] `GET /api/home` + a rebuilt Home page (`/`) — four attention modules in one round trip.**
- New `app/services/home.py` (`home_summary(db, today)`) aggregates all four §4 modules; thin
  router `app/routers/home.py` (`GET /api/home`, ~110ms locally). API-first: every number computed
  server-side.
  - **Training pulse**: this-week vs last-week km (Monday-anchored, computed off the unioned run
    feed so an empty week reads 0), + newest run (distance, pace, HR, shoe, source).
  - **Shoe alerts**: active owned shoes at/over 75% of `mileage_limit`, worst-first, each with a
    replacement-deal count (active deals on a tracked `Shoe` of the same `shoe_type` — heuristic,
    no FK). Empty = "Rotation healthy" shown small + proud.
  - **Top deals**: 3 deepest active discounts, biggest savings % first.
  - **Activity strip**: last COROS sync (`app_settings.last_coros_sync_at`), last scrape
    (`max(retailers.last_scraped_at)`), newest active deal detected.
- Frontend: `pages/Home.jsx` (Dashboard convention — inline sub-components), `useHome` hook,
  `homeApi.summary`. Every module deep-links into its tab (`/training`, `/deals?deal=id`, `/shoes`).
- **[REMOVED]** old `pages/Dashboard.jsx` + `components/TrainingVolumeCard.jsx` (+ now-dead
  `useRecentDeals`/`useBestDeals` hooks). `useDashboardStats` kept — still used by Layout + Settings.
- Tests: `tests/test_home.py` (10) — week-over-week math, empty-week-reads-0, last-run selection,
  75% threshold + worst-first ordering + replacement-deal counting, top-deals ranking/cap, strip.
  Full suite 63 passed. Desktop (no-scroll) + ~380px passes clean, 0 console errors.

---

## Project Commands

Only one project command exists on disk: `/project:migrate` (run a DB migration — pattern + existing scripts). A former table here listed four others that were never written; their intent is absorbed by the skills library design (`docs/skills_library.md` — e.g. `add-retailer` → S05). Corrected 2026-07-06.

---

## 🆕 Shoe detail page, purchase price/cost-per-km, notes journal, mileage checkpoints — 2026-06-24

**[ADDED] A full `/my-shoes/:id` detail page, replacing the old quick-view dialog as the permanent home for run history.**
- New route `frontend/src/pages/ShoeDetail.jsx`. Card click target ("Details" button or the
  image/name header) now navigates here instead of opening a dialog; the old `ShoeDetailDialog`
  in `MyShoes.jsx` was removed entirely (run history moved into the new page, nothing duplicated).
- Layout: image/brand/model/nickname header with status badge and purchase-price line → stats row
  (mileage bar, total runs, lifetime avg pace/HR when present) → a **Replacement Deals** placeholder
  card (explicitly empty — "Coming soon" badge, no logic, just holding the layout slot for later) →
  **Shoe Notes Journal** → **Run History**.
- **[ADDED]** `purchase_price` (nullable float) on `owned_shoes` (migration
  `backend/migrate_add_shoe_notes.py`, same idempotent-`ALTER TABLE` pattern as prior owned_shoes
  migrations). Exposed in `OwnedShoeBase`/`Update` and as computed `cost_per_km` on
  `OwnedShoeResponse` (`purchase_price / current_mileage`, rounded 2dp, only when both are set) —
  computed server-side in `_attach_computed_fields` so the REST API, MCP tools, and frontend all
  show the identical number instead of each recomputing it. `OwnedShoeForm` gained a "Purchase
  price ($)" field.
- **[ADDED]** "Adjust mileage" action on the detail page — a small two-step dialog (enter value →
  explicit confirm showing old/new) that PUTs `current_mileage` directly via the existing
  `OwnedShoeUpdate` endpoint. Deliberately not a new endpoint — `current_mileage` was already
  updatable via `PUT /owned-shoes/{id}`; this just gives it dedicated UI with a confirmation step
  since it silently overrides accumulated run mileage rather than logging a run.

**[ADDED] Shoe Notes Journal — replaces the old single free-text `owned_shoes.notes` column.**
- New table `shoe_notes` (`id`, `owned_shoe_id`, `body`, `mileage_at_note`, `triggered_by`
  ["manual"|"checkpoint"], `created_at`) — a timestamped, mileage-anchored history instead of one
  overwritable text blob. `migrate_add_shoe_notes.py` migrates any existing `owned_shoes.notes`
  text into a `triggered_by="manual"` entry (mileage_at_note = current_mileage at migration time),
  then drops the old column. Ran live: 2 existing notes migrated cleanly.
- Endpoints (`routers/owned_shoes.py`): `GET/POST /api/owned-shoes/{id}/notes`,
  `DELETE /api/owned-shoes/notes/{note_id}`. `mileage_at_note` is always set server-side from the
  shoe's current mileage at write time — never client-supplied.
- MCP: `update_shoe_notes` removed (the column it wrote no longer exists); replaced by
  `get_shoe_notes(owned_shoe_id)` and `add_shoe_note(owned_shoe_id, body)`.
- Frontend: vertical timeline in `ShoeDetail.jsx` (date · mileage · checkpoint badge when
  applicable · body), "Add note" button, per-entry delete with confirmation, empty state.

**[ADDED] 100km mileage checkpoints prompt for a journal entry.**
- `POST /owned-shoes/{id}/log-run` now returns `LogRunResponse` (`run_logged`, `updated_mileage`,
  `checkpoint_reached`, `checkpoint_km`, `shoe`) instead of the bare shoe — a breaking response-
  shape change for that one endpoint. Checkpoint crossing is `floor(new_mileage/100) >
  floor(old_mileage/100)`, e.g. 290.06km + 10km run → checkpoint_km=300.
- New shared `frontend/src/components/LogRunDialog.jsx` — logs the run, and if `checkpoint_reached`
  is true and this checkpoint hasn't been prompted before, swaps to a "Your [shoe] just hit Xkm —
  add a note?" view. "Already prompted" is tracked client-side only
  (`frontend/src/lib/checkpoints.js`, localStorage keyed by shoe id + checkpoint km).

---

## 🆕 Run pace/HR, lifetime averages, run deletion — 2026-06-24

**[ADDED] avg_pace/avg_hr wired through properly, lifetime stats, and the ability to remove a logged run.**
- `log_run_to_shoe` (MCP) gained `avg_pace`/`avg_hr` params. New computed fields on
  `OwnedShoeResponse`: `lifetime_avg_pace`, `lifetime_avg_hr`, `total_runs`. Pace strings are
  averaged correctly — converted to seconds, averaged, formatted back (`_pace_to_seconds` /
  `_seconds_to_pace` in `routers/owned_shoes.py`). Computed by `_attach_computed_fields`, called
  from every owned_shoes endpoint that returns a shoe.
- **[ADDED]** `DELETE /api/owned-shoes/runs/{run_id}` — deletes the run and subtracts its
  `distance_km` back out of the parent shoe's `current_mileage` (floored at 0), returns the
  updated shoe. New MCP tool `delete_shoe_run(run_id)` mirrors it. Frontend: Trash icon per row
  with confirmation dialog. `useDeleteShoeRun` optimistically patches the cache in `onMutate`.

---

## 🆕 My Shoes UI polish — 2026-06-24

**[ADDED] Search, active/retired split, compact mileage text, and product images on owned shoe cards.**
- Renamed "Shoes" nav tab to **"Tracked Shoes"** to disambiguate from "My Shoes".
- My Shoes page has a client-side search bar and splits cards into **Active** and **Retired** sections.
- **Images on owned shoe cards**: priority is manual `image_url` (new nullable column on
  `owned_shoes`, migration `backend/migrate_add_owned_shoe_image.py`) → best-effort
  `matched_image_url` (heuristic join against `price_records.image_url` by brand/model substring)
  → placeholder. Never a broken `<img>`.

---

## 🆕 "My Shoes" personal rotation tracker — 2026-06-24

**[ADDED] Track owned shoes (mileage, notes, run history) — separate from deal tracking.**
- New tables `owned_shoes` + `shoe_runs` (`models.py`), created automatically by `init_db()`.
  Deliberately **not** the same table as `Shoe` (deal tracking).
- Backend: `app/routers/owned_shoes.py` — full CRUD + `POST /{id}/log-run` + `GET /{id}/runs`.
  `shoe_runs.source` is `"manual"` for now; `"coros"` is reserved for future COROS sync.
- MCP: 5 tools — `get_owned_shoes`, `get_shoe_runs`, `log_run_to_shoe`, `add_shoe_note`,
  `get_shoe_notes`, `delete_shoe_run`, `retire_shoe`.
- Frontend: `pages/MyShoes.jsx`, `OwnedShoeForm.jsx`, `LogRunDialog.jsx`,
  `MileageProgressBar.jsx` (green <500km / yellow 500–800km / red >800km).

---

## 🆕 Sporting Life investigated — blocked by Cloudflare — 2026-06-22

**[BLOCKED]** Sits behind a Cloudflare managed JS challenge — 403s plain requests AND headless
Playwright. Would need a paid proxy/unblocking service (ScraperAPI, Bright Data). Not added.

---

## 🆕 New retailer — En Route Run — 2026-06-22

**[ADDED] `EnRouteRunScraper`** (`app/scrapers/enroute_run.py`).
- Shopify-backed but headless Astro storefront — `/products.json`, `/products/<handle>.js`,
  `/search/suggest.json` all 404. Bespoke scraper parses inline Astro/Qwik hydration JSON
  (`_parse_variant_blocks()` unescapes HTML-entity-encoded variant data).
- Verified: Adidas Adizero Adios Pro 4 — genuine markdowns found end-to-end.

---

## 🆕 Phase 5 — 2026-06-18 (images, colorway consolidation, +3 retailers)

**Task 2 — Product images + colorway.**
- New nullable columns `image_url` + `colorway` on `price_records` and `deals`
  (migration `backend/migrate_add_images.py`).
- Algolia scrapers: image from S3 CDN URL, colorway from `thumbnails[].color_name`.
- Shopify scrapers: `image`/`featured_image`, protocol-relative normalized to `https:`,
  colorway from the Color option.

**Task 3 — Colorway consolidation UI.**
- `Deals.jsx` groups active deals by `shoe_id` — one card per model.
- `ShoeProductCard.jsx` + `ColorwaySelector.jsx` (thumbnail gallery switching active colorway).

**Task 1 — Automatic Algolia credential rediscovery.**
- `base_scraper.discover_algolia_credentials()` drives the site's own search with headless
  Playwright, intercepts `*.algolia.net` XHR to recover app id/key/index.
- `algolia_scraper._algolia_query` detects 401/403, rediscovers once per session, caches creds.

**Task 4 — +3 Shopify retailers.** Boutique Endurance, Le Coureur, BlackToe Running added.

---

*Reference material moved to `docs/` — see `docs/architecture.md` (the Retailer Status table now lives in its §10). Stale pre-Phase-5 overview sections were removed here 2026-07-06 (R1.2); session changelog entries above are untouched and remain the authoritative history. New session entries go at the top.*
