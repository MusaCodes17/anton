# Anton — Design Decisions

**Companion to:** `docs/architecture.md`, `docs/domain_model.md`, `docs/dependency_graph.md`.
**Generated:** 2026-07-04 (post-`canonical_activities`). Sources: the codebase itself, inline decision comments, and the `docs/changelog.md` session log (formerly root `claude.md`) — several rationales below are recorded verbatim in those places; where a rationale is inferred rather than recorded, it says so.
**Purpose:** The historical record. Before reversing anything here, read its entry; if a decision is reversed, don't delete the entry — mark it superseded and say why.

**Verdict scale:** ✅ **Keep** (sound, load-bearing) · 🕐 **Keep for now** (right at current scale; revisit trigger named) · ⚠️ **Scheduled to change** (already acknowledged as transitional) · 🔁 **Superseded** (kept as history).

---

## A. Platform & Stack

### A1. Local-first, single-user, single-process
**Chosen:** One FastAPI process + SQLite file on the runner's own machine; no hosting, no tenancy, no accounts.
**Why:** Anton is a personal platform for exactly one person; operational simplicity maximizes iteration speed and the data (running history, purchases) stays on-device.
**Advantages:** Zero infra cost/ops; full-fidelity local data; refactors like `canonical_activities` can be verified against *the* production DB directly; backups are file copies.
**Trade-offs:** Concurrency and scale ceilings (see A2, F3); no access away from the machine except via LAN; "production" and "dev" are the same database.
**Verdict:** ✅ Keep the *dev posture*. **Amended 2026-07-09 (RA1.0 — D0):** serving is moving to an always-on cloud VM (Hetzner CX22 / Fly.io Shared-CPU-1x, ~$5–8 CAD/mo) so the MCP endpoint is publicly reachable over HTTPS — required because claude.ai connectors are called from Anthropic's cloud, making a Tailscale/LAN overlay insufficient for the mobile-sync goal. Local-first remains the *dev* posture; the live DB now lives on the hosted VM. The one-worker pin (D4/E8) continues to hold; the single-process assumption is not relaxed. Rejected: laptop (sleeps), always-on home box (datacenter-IP scrape risk — documented escape hatch if RA1.5 detects material degradation). See REMOTE_ACCESS_PLAN (retired) §4 for the full D0 record. **Executed and validated 2026-08-29 (RA1.5):** the VM is live at `anton.musasouled.com`, DC-IP scrape comparison showed no degradation (the home-box escape hatch was never invoked), and mobile sync was confirmed end-to-end off WiFi. This amendment is no longer a plan — it describes the deployed reality.

### A2. SQLite with `check_same_thread=False`, default pooling, no WAL config
**Chosen:** SQLite as the only store, accessed from request threads and scraper worker threads.
**Why:** Right-sized for one user; zero administration; trivially backed up.
**Advantages:** The whole DB is one inspectable, copyable file; Alembic batch mode handles its ALTER limitations.
**Trade-offs:** Write concurrency limits (scrape workers + requests share one writer); the safety flags lean on "one process, low contention" being true; silently invalid under multiple Uvicorn workers.
**Verdict:** 🕐 Keep for now. Revisit trigger: scheduled scraping, multi-worker serving, or any second concurrent writer pattern. A WAL pragma would be a cheap hedge before then.

### A3. Services layer with thin adapters (the 2026 refactor)
**Chosen:** Business logic extracted into `app/services/`; routers and MCP tools are adapters; one sanctioned write path per invariant (`rotation.log_run`, `DealStore`).
**Why (recorded):** Pre-refactor drift bugs — the same computation implemented differently in two places disagreeing on screen.
**Advantages:** REST/MCP parity is nearly free; invariants have single owners; the Phase-5 migration touched services and left adapters untouched.
**Trade-offs:** Older routers (`deals`, `dashboard`, `watchlist`) predate the pattern and still hold inline logic — two generations coexist; discipline is by convention, not enforced.
**Verdict:** ✅ Keep, and finish: the remaining fat routers should migrate on the schedule in `dependency_graph.md` §11.

### A4. API-first: every number computed server-side
**Chosen:** All derived figures (cost/km, retirement %, countdowns, weekly volume) computed in services; clients only render. Aggregate-per-page endpoints (`/home`, `/watchlist`).
**Why (recorded):** A future native mobile client must show identical numbers without reimplementing math; embedded as a first-class requirement.
**Advantages:** Web, MCP, assistant, and future mobile cannot disagree; frontends stay thin.
**Trade-offs:** Chattier server work per request; aggregate endpoints do more in one call (accepted deliberately at personal scale).
**Verdict:** ✅ Keep. This is the platform's most valuable standing discipline.

### A5. React 18 + Vite, JSX without TypeScript
**Chosen:** Plain JSX SPA with React Query, Tailwind/shadcn-style components.
**Why (inferred):** Solo-developer velocity; the API-first rule (A4) moves correctness-critical logic server-side, lowering the payoff of frontend typing.
**Advantages:** Fast iteration; no build-type friction; React Query centralizes server state.
**Trade-offs:** The API contract exists only as matching string literals and shape knowledge on both sides; refactors of response shapes are grep-verified, not compiler-verified.
**Verdict:** 🕐 Keep for now. Revisit trigger: the mobile client — a second consumer is the moment a generated/typed API contract starts paying for itself.

### A6. Alembic (batch mode) **plus** startup `create_all`
**Chosen:** Alembic owns migrations (`render_as_batch` for SQLite), while `init_db()` still runs `create_all` at boot; pre-Alembic scripts retained in `legacy_migrations/`.
**Why:** `create_all` predates Alembic and was kept as a convenience (fresh setups work with zero steps); legacy scripts kept as history.
**Advantages:** Fresh clones boot instantly; migration history exists and is now high quality (D1).
**Trade-offs:** Two authorities over the schema — a model edit without a migration "works" on fresh DBs and diverges on real ones; ambiguity about the canonical path.
**Verdict:** 🔁 **Superseded — executed r2: 2026-07-07** (R2.2). Alembic is now the sole schema authority: startup runs `alembic upgrade head` (`database.run_migrations()`) instead of `create_all`, which now lives only in the test fixtures. The formerly-empty baseline revision (`cf1eccba0a79`) recreates the exact pre-Alembic schema, so a fresh DB builds entirely from Alembic (verified table-for-table against the models; round-trips to base). `legacy_migrations/` was **deleted** (git history is the archive), and the live DB + backups moved to `~/anton-data/` (backups under `~/anton-data/backups/`, dated-backup convention). See changelog 2026-07-07.

### A7. The pinned dependency triangle
**Chosen:** FastAPI 0.109 + Starlette 0.35.1 + sse-starlette 1.8.2 pinned together, with the reason documented in `requirements.txt`.
**Why (recorded):** `mcp[cli]` 1.28.0's transitive requirements conflict with newer/older combinations; this triple is the verified-working resolution.
**Advantages:** Reproducible environment; the *reason* traveling with the pin prevents well-meaning upgrades from breaking MCP transport.
**Trade-offs:** Frozen off the FastAPI/Starlette upgrade path until the MCP SDK moves; security patches to pinned versions need manual watching.
**Verdict:** ✅ Keep the practice (pin + documented reason); revisit the specific pins whenever `mcp` is upgraded.

---

## B. Domain Modeling

### B1. Tracked Shoe and Owned Shoe are separate entities with **no relationship**
**Chosen:** `shoes` (watchlist) and `owned_shoes` (rotation) share no FK; buying is not modeled as a transition.
**Why (recorded in code):** Wanting and owning are independent facts with independent lifecycles.
**Advantages:** Each domain evolves freely; deleting watchlist interest can't damage run history; no forced purchase workflow.
**Trade-offs:** The domains can only meet heuristically (B3); "I bought the shoe I was tracking" is untracked knowledge.
**Verdict:** ✅ Keep. The single most load-bearing *absence* in the schema — see `domain_model.md` §5.1 before ever "fixing" it.

### B2. Size-less shoe tracking
**Chosen:** A tracked shoe is brand+model across **all** sizes.
**Why (recorded):** Restricting to one size hides deals whenever that size is out of stock; size availability is captured per-observation instead.
**Advantages:** Far higher deal recall; simpler matching.
**Trade-offs:** A deal may exist only in unusable sizes — triage moves to the human reading `sizes_available`.
**Verdict:** ✅ Keep. (A "my sizes" filter would be a *view* refinement, not a model change.)

### B3. Cross-domain bridge via `shoe_type` strings, not foreign keys
**Chosen:** "Replacement deals" for a wearing-out shoe = active deals on tracked shoes with the same free-string `shoe_type`.
**Why:** Preserves B1's independence while still connecting retirement to shopping; honest about being a heuristic (labeled so in code).
**Advantages:** Domains stay decoupled; zero migration cost; degrades silently rather than erroring.
**Trade-offs:** Stringly-typed — a typo yields zero hints with no signal; vocabulary duplicated in three places (backend, frontend `shoeTypes.js`, MCP docstrings).
**Verdict:** 🕐 Keep the bridge; formalize the vocabulary (controlled list served by the backend — architecture.md §16.5). The *no-FK* principle stands; the *free-string* part is the debt. The current value set is enumerated in `domain_model.md` §4.3 (as-of 2026-07-06, mirrored in `frontend/src/lib/shoeTypes.js`) — the canonical list until R2.4 formalizes it.

### B4. Canonical `activities` table; `shoe_runs` reduced to attribution (Phase 5)
**Chosen:** One row per physical run regardless of source; shoe attribution is a separate row; the old `strava_activities`/data-bearing-`shoe_runs` split and its reconciliation machinery removed.
**Why (recorded):** The two-store union required permanent dedup-by-link logic; the seam (`activities.py`) was explicitly designed so this swap could happen invisibly — and did.
**Advantages:** "Never double-count" enforced structurally; one pace representation (seconds/km); COROS/manual/archive runs are uniform; backfill service deleted outright.
**Trade-offs:** See B5; also `strava_gear_mappings` becomes dormant history.
**Verdict:** ✅ Keep. Also a *process* precedent: reversible migration, pre/post reconciliation, backup, suite green — the bar for future structural changes.

### B5. Compatibility via `ShoeRun` property proxies instead of renaming/reshaping
**Chosen:** `shoe_runs` kept its name and its old field names as read-only properties resolving through the joined Activity, so every response shape and consumer survived Phase 5 unchanged.
**Why (recorded):** Zero frontend/MCP churn during a deep storage restructure; continuity of meaning over naming purity.
**Advantages:** The migration shipped in one day with no consumer changes; API stability honored.
**Trade-offs:** Hidden N+1 on un-eager-loaded run loops; proxied attributes silently unusable in `filter()`; pace formatting duplicated into the ORM class.
**Verdict:** 🔁 **Superseded 2026-10-10.** The proxies are retired: readers use `shoe_run.activity.<field>` (eager-loaded at list seams), and the run payload comes from one projection, `rotation.shoe_run_payload`. Parity on a DB copy for REST, MCP and resource output was exact. The text above is kept as the history of the bridge.

### B6. Mileage as a maintained counter, not a derived sum
**Chosen:** `current_mileage = starting_mileage + Σ attributed distances`, updated on every write/delete, never recomputed on read.
**Why (recorded):** `starting_mileage` honors pre-tracking wear; displayed totals are a promise (Phase 5 shipped under an explicit "counters untouched" guarantee); reads stay trivial.
**Advantages:** Cheap reads; totals stable through storage restructures; the invariant is testable.
**Trade-offs:** A ledger can drift if any writer bypasses the sanctioned path — which is exactly why B7 exists; reconciliation checks are manual (the migration ran one).
**Verdict:** ✅ Keep, paired inseparably with B7.

### B7. One sanctioned write path for runs (`rotation.log_run`)
**Chosen:** Every run — manual, COROS, (historically) backfill — enters through one function that creates the Activity, the attribution, updates the ledger, and detects checkpoints; escape hatches (`increment_mileage`, `commit`) exist for batch callers rather than parallel paths.
**Why (recorded):** The counter invariant (B6) is only defensible with a single writer.
**Advantages:** Whole classes of drift bugs impossible; checkpoint detection can't be forgotten on a new ingestion path.
**Trade-offs:** The function accumulates flags as callers diversify; discipline is conventional.
**Verdict:** ✅ Keep. This is the domain's strongest guarantee.

### B8. Append-only price history; deals as qualified snapshots
**Chosen:** `price_records` never edited/deleted; a `Deal` snapshots the savings that qualified it (refreshed on change) rather than joining live. As of B9-v2 the snapshot is measured against MSRP; `target_price` is retained on the row only as a reference threshold.
**Why:** Price *history* is the product (best-ever, trends); the snapshot records *why this qualified* at detection.
**Advantages:** Honest analytics; deal rows are self-explanatory historical records.
**Trade-offs:** Unbounded (slow) growth; the denormalized savings are a second copy requiring the refresh rule.
**Verdict:** ✅ Keep. Growth is glacial at personal scale.

### B9. Deal qualification requires *both* a genuine markdown *and* target hit
**Chosen:** `original_price > price` **and** `price ≤ current target`; targets read fresh each evaluation; `msrp` stored separately from `target_price`.
**Why (recorded):** "At my number but full price" isn't an opportunity; "big markdown, still too expensive" isn't either; and list-price vs willingness-to-pay must never be conflated.
**Advantages:** High-precision alerts — the deal feed means something; target edits take effect immediately.
**Trade-offs:** Misses genuine price drops the retailer doesn't flag as sales (rare on these platforms).
**Verdict:** 🔁 **Superseded by B9-v2 (2026-07-06).**

### B9-v2. Deal qualification is *price below MSRP*; target_price is an optional threshold
**Chosen:** a deal is any `price < shoe.msrp` (MSRP read fresh each evaluation); savings % is measured against MSRP (`(msrp - price)/msrp`). The retailer's own compare-at/markdown flag is no longer consulted, and `target_price` no longer affects qualification or savings — it is demoted to an optional personal "ping me at" threshold (both `target_price` columns made nullable).
**Why (recorded):** The runner wants a single, self-evident meaning of "on sale" — below list price — and a savings % anchored to a real reference (MSRP) rather than a private willingness-to-pay number. MSRP was populated on every active shoe first, so nothing became silently un-dealable.
**Advantages:** One honest number everywhere ("% off retail"); no dependence on retailers correctly flagging compare-at prices; higher recall.
**Trade-offs:** Lower precision than B9 — a retailer that habitually prices below MSRP will always read as "on sale"; shoes without an MSRP produce no deals at all. Reverses B9's markdown-required guard (e.g. the Adios Pro 4 full-price-at-target false positive is now handled by MSRP instead).
**Verdict:** 🔁 **Refined by B9-v3 (2026-09-04)** — the "any price below MSRP" clause is superseded by a minimum-discount floor; MSRP-anchored savings otherwise unchanged.

### B9-v3. Minimum-discount floor for deal qualification (`MIN_DEAL_DISCOUNT_PCT`)
**Chosen:** a deal requires the price to be at least `MIN_DEAL_DISCOUNT_PCT` (default **5.0%**, read from the env at import) below MSRP — `(msrp - price)/msrp*100 >= MIN_DEAL_DISCOUNT_PCT` — replacing B9-v2's strict `price < msrp`. Everything else in B9-v2 stands: MSRP read fresh, savings measured against MSRP, `target_price` still irrelevant, `and is_stocked` (D8) unchanged. Implemented at the single qualification chokepoint in `orchestrator.scrape_retailer_for_shoe`; the `else` branch already calls `deactivate_deal`, so sub-threshold deals retire on the next scrape with no migration or backfill.
**Why (recorded):** Retailers price at `$X.99` while MSRP is recorded as a round `$X.00`, so nearly every in-stock product qualified by one to five cents and rendered as a "0% OFF" deal (Puma Deviate Nitro Pure $189.99 vs $190.00; Mizuno Hyperwarp Pro $309.99 vs $310.00; norda 005 $324.95 vs $325.00). This is the noise-escape-hatch B9-v2 anticipated. 5% cleanly separates penny artifacts from genuine single-size clearances — the scraper reports the cheapest in-stock variant (`_money(pick_min=True)`), so a real ~39%-off clearance (Deviate Nitro Elite 4 at $189.99 vs ~$310 MSRP) still qualifies.
**Advantages:** The deal feed means "meaningfully on sale" again; one env knob tunes precision/recall without code change; no downstream filter needed (the R3.2 deal-alert agent and MCP `get_deals` read the `deals` table directly, so a chokepoint filter — not a serving filter — is the only correct place).
**Trade-offs:** A genuine but small (<5%) markdown is now invisible; the floor is a single global number, not per-retailer.
**Verdict:** ✅ Keep (current). If a below-MSRP-always retailer or an over-aggressive floor emerges, tune `MIN_DEAL_DISCOUNT_PCT` or make it per-retailer.

### B10. Orphan retirement with the non-empty-search guard
**Chosen:** Deals whose URLs vanish from a *successful, non-empty* search are deactivated; empty/failed scrapes retire nothing.
**Why (recorded):** Renamed/delisted products left zombie deals; but a transient outage must never mass-extinguish the feed.
**Advantages:** Self-cleaning feed with a safety interlock.
**Trade-offs:** A retailer legitimately dropping to zero matching products delays cleanup until a manual pass.
**Verdict:** ✅ Keep.

### B11. The frozen archive rule
**Chosen:** `source='strava'` activities are the immutable 8-year record: deleting a run attribution deletes the underlying activity *except* archive rows, which merely un-attribute.
**Why (recorded):** The bulk export is irreplaceable history; attribution is an opinion, the run is a fact.
**Advantages:** History can be re-curated without risk of destruction.
**Trade-offs:** Asymmetric delete semantics that every future writer must know (documented in `domain_model.md` §4.8).
**Verdict:** ✅ Keep.

### B12. Journal notes: timestamped, mileage-anchored, append-only
**Chosen:** `shoe_notes` rows with server-stamped `mileage_at_note` and `triggered_by`, replacing an earlier single free-text column.
**Why (recorded):** "How it felt at 400 km" is only meaningful anchored to 400 km; checkpoint prompts (every 100 km) create the anchors.
**Advantages:** A genuine wear diary; the raw material MCP's review-drafting consumes.
**Trade-offs:** No edit story (append-only by convention).
**Verdict:** ✅ Keep.

### B13. Derived values never stored (races, cost/km, pipeline %)
**Chosen:** Countdowns, required paces, cost/km, retirement % computed at read time, attached at the boundary.
**Why (recorded on `planned_races`):** Time-relative values stored are values guaranteed stale.
**Advantages:** Can't go stale; one computation shared by REST and MCP.
**Trade-offs:** Recomputed per request (trivial at scale). The two stored exceptions are deliberate: the mileage ledger (B6) and the deal's qualifying-savings snapshot (MSRP-based since B9-v2; see B8).
**Verdict:** ✅ Keep.

### B14. America/Toronto as the calendar
**Chosen:** Run dates are local dates in a hard-coded home timezone; UTC and local timestamps stored under explicit names.
**Why (recorded):** 145 evening runs in the Strava export shift calendar days if UTC dates are used naively.
**Advantages:** Dates match lived experience; dedup-by-date works.
**Trade-offs:** Hard-coded home zone (travel racing logs to Toronto dates); acceptable and known.
**Verdict:** ✅ Keep. Revisit only if multi-timezone life becomes real.

### B15. Activity-tag controlled vocabulary (R2.7 T1)
**Chosen:** `activity_tag` is a small closed set (Easy · Long Run · Recovery · Tempo · Intervals · Track · Workout · Trail · Parkrun · Race) owned by the backend in one pure module (`app/utils/activity_tags.py`) and served to the frontend (`GET /api/activities/tags`), not a free-text string.
**Why:** the tag governs PB eligibility (B16), race promotion (T6), and the weekly-summary agent (R3.1) — a load-bearing set where a typo would fail silently. One served source avoids the three-copies problem that `shoe_type` still has (R2.4 will mirror this pattern).
**Advantages:** typed/validated at the MCP boundary; one edit point; frontend never drifts.
**Trade-offs:** growing the list is a schema-grade change (a test pins the exact set), deliberately — tags must not proliferate casually.
**Verdict:** ✅ Keep. This is the reference pattern for R2.4's `shoe_type` vocabulary.

### B16. PB eligibility: tag exclusion + elapsed-time guard (R2.7 T3)
**Chosen:** personal bests exclude Intervals/Track tags always, include Race/Parkrun always, include other run tags, and for untagged runs apply an elapsed-time guard (`elapsed > 1.5 × moving` ⇒ stop-heavy ⇒ excluded). The dropped count + reason ride along in the response.
**Why:** the PB algorithm bands *whole-activity* times, so a stop-heavy interval session could fake a record at its rep distance. The tag is the clean intentional signal; the ratio is the honest fallback for the untagged 8-year archive.
**Advantages:** removes false records without hiding legitimate fast efforts; transparent (the UI can prompt tagging).
**Trade-offs:** untagged history relies on a heuristic ratio (1.5× is a judgment call); tagging improves accuracy over time. These are still whole-activity bests, not segment PBs (unchanged).
**Verdict:** 🔁 **Superseded by B18 (R8.1, 2026-10-09).** The tag rule held for exclusions but was "eligible unless excluded", so a race re-tagged as training stayed a record; the elapsed clock made the ratio guard unnecessary.

### B17. Planned races that were never run are pruned at read time (PWA feedback, 2026-10-08)
**Chosen:** `races.prune_unrun_races`, called from `list_races` (the seam REST, MCP, the weekly summary and the race advisor all read through), deletes a race that is still `planned`, has no linked activity, is ≥ `UNRUN_RACE_GRACE_DAYS` (3) past, and has neither an `Activity` nor a *pending* `pending_coros_runs` row on its date.
**Why:** a dropped race (the Parkrun Time Trial on 2026-07-18) otherwise sits in "Past races" as un-done forever. The runner asked for it to disappear when there is nothing to sync for that day.
**Advantages:** no scheduler or new job (CLAUDE.md §4.6); works with COROS disconnected; positive-evidence guard (no run *and* nothing in the inbox) rather than a timer alone; the 3-day grace equals the poller's default lookback, so a late watch sync lands first.
**Trade-offs:** a write on a read path (GET `/races` can delete). Any activity that day, even an easy jog, keeps the race. A race run with no recording is lost unless marked done within the grace window. `skipped` and `completed` are never touched. Plans are intentions, not history, so this does not breach "history is sacred".
**Verdict:** 🕐 Keep for now. If a read-path write ever bites, move the call into the scheduled COROS tick.
**Update (R8.3, 2026-10-09):** the "any activity that day keeps the race" trade-off bit on the case it was named for: a normal run on 2026-07-18 kept the skipped Parkrun Time Trial. Kept the cautious rule (the runner chose it over linked-only pruning or auto-`skipped`) and added the human tiebreaker the rule was missing: past races still `planned` get Link the run / Mark skipped / Delete on the card (`races.link_activity`).


### B18. Records: Race PBs + Best efforts, on elapsed time (R8.1, 2026-10-09)
**Chosen:** `strava_stats.personal_bests` returns two lists per distance band. **Race PBs**: runs tagged Race/Parkrun, or linked to a planned race (`planned_races.activity_id`). **Best efforts**: any run except Intervals/Track, races included. Both are timed on **elapsed** time (moving time only when a run has no elapsed time, flagged `clock="moving"`); pace is derived from that time. Race results taken from runs (`races._activity_result_s`, synthetic past races) use the same clock. T3's untagged `elapsed > 1.5 × moving` guard is retired.
**Why:** the runner expected a re-tagged race to stop being a record; under B16 every non-interval tag stayed eligible. Elapsed (gun) time is what race results and Strava best efforts mean, and it penalises a stop-heavy session on its own — the job the ratio guard did heuristically.
**Advantages:** the tag means what the runner expects (computed live, so re-tagging takes effect on the next load); one clock across records and race results; no heuristic constant. Completed races with no run can be linked from the Races card (R8.3 actions) so they count.
**Trade-offs:** Race PBs depend on tagging or linking — most of the 8-year archive is untagged, so that list starts sparse. Still whole-activity times; segments inside longer runs are R8.2. A typed race result with no linked run is not a Race PB.
**Verdict:** ✅ Keep for Race PBs. Best efforts moved to segments in R8.2 (B19), and the Intervals/Track exclusion went with it.

### B20. The Training page's "Now" answers are labelled heuristics computed at read time (R8.4, 2026-10-09)
**Chosen:** three verdicts, each from one service function, served on REST + MCP and shown as the "Now" strip (`NowStrip.jsx`):
- **Load** (`training_trends.load_trend`): last 7 days' km ÷ the prior 28 days' average week. Above 1.10 building, 0.90–1.10 holding, below 0.90 easing; easing within 21 days of a planned race reads taper. Km, not COROS training load (only ~10 runs carry it).
- **Form** (`training_trends.form_trend`): median metres per heartbeat over steady runs (untagged / Easy / Long Run, ≥ 5 km, HR present, elapsed ≤ 1.2× moving), last 42 days vs. the 84 before. Above +3% improving, below −3% slipping; fewer than 5 steady runs in either window → not_enough_data. m per beat beat pace-in-an-HR-band on the archive: the same ~2.9% monthly noise, but it keeps every steady run (the band dropped about half) and correlates 0.15 with effort vs. −0.76 for pace. Median because 703 of 710 runs are untagged, so workouts sit among the "steady" ones.
- **Readiness** (`race_advisor.race_readiness`): a checklist with numbers, never a score. Block = 16 / 12 / 10 / 8 weeks ending in race week (marathon / half / 10k / 5k); long runs ≥ 28 / 16 / 12 / 8 km, 3 needed; longest-run targets 32 / 18 / 15 / 10 km; key effort = the best effort at ~half the race distance in the last 8 weeks vs. target pace.

Exact thresholds read the conservative way (1.10 and 0.90 are holding; ±3.0% is steady; 28.0 km counts). Every response carries its thresholds and `heuristic: true`, so each surface labels the verdict. Nothing is stored (INV-7).
**Why:** the runner asked for answers, not totals. Read-time verdicts over the canonical feed can't drift from the Records card or the Volume chart; the shared `strava_stats.best_efforts_among` keeps the Records card, the 90-day bests and readiness on one rule.
**Trade-offs:** all thresholds are judgment calls, tuned on one runner's archive. Heat and hills move HR, so m per beat dips in summer, uncorrected. Where runs aren't scanned yet, the whole-run fallback can put an easy run in as a "recent best" (a 10k at 9:00/km reads 160% off the all-time best); scanning (R8.2) fixes this as the backfill and COROS FITs fill in.
**Update 2026-10-20 (PR #91, Training UI polish):** at the runner's request the strip is now plain stat tiles under question headings. The small charts and the on-page "Heuristic:" footers are gone. The API still returns `heuristic: true` and the thresholds, so MCP and claude.ai surfaces keep labelling the verdicts; only the app's tile view drops the label.
**Verdict:** ✅ Keep. 🔁 Revisit thresholds after a season of real use; revisit form if COROS exposes a usable training-load or HRV history.

### B19. Best efforts are segments, stored per run, scanned off the request path (R8.2, 2026-10-09)
**Chosen:** the Best efforts list is the fastest stretch inside any run at 1k, mile, 5k, 10k, half and full, found by a sliding window over the run's per-second stream (`app/utils/best_efforts`). The results are **stored** in `activity_best_efforts`, one row per (run, distance), with `activity_effort_scans` recording which runs were scanned. Sources:
- the Strava archive, via a one-off backfill against the bulk export (`scripts/backfill_best_efforts`);
- COROS runs, whose FIT file comes from the COROS MCP server, 5 per poll tick after polling, never on the confirm path.

Intervals and Track **count** (the runner's call). A stretch is continuous running on the elapsed clock, so a rep is a real effort. A run with no scanned stream competes with its whole time in 5k → full. Race PBs (B18) stay whole race results.
**Why stored (an INV-7 exception):** the efforts can't be computed at read time, because the source files aren't in the database. The archive lives in the export folder; a COROS FIT is a rationed download whose URL must not be kept. Recomputing them means re-reading the files, which the backfill and the scan log make cheap and idempotent. They are derived, never hand-edited, and cascade-deleted with their run.
**Advantages:** a 5k inside a 10k race, or a half inside a marathon, finally counts. The confirm path stays fast and network-free (INV-8 untouched). A COROS outage or a bad file costs only "no efforts yet" for that run.
**Trade-offs:**
- A third stored derived value.
- Production needs a one-time backfill where the export lives.
- COROS efforts appear a tick (≤ 15 min) after a run is confirmed.
- The COROS FIT URL is an unsigned link to the GPS track, so it's parsed in memory and never stored or logged; scan errors keep only the exception type.
- GPX streams (33 old runs) get a jump filter (8 m/s); FIT distance is trusted as recorded.
**Verdict:** ✅ Keep. Revisit storage if a source of streams appears that can be read at request time.
*Extended 2026-10-20 by B28: the same scan also stores per-km splits (`activity_splits`) and is versioned.*
### B21. Purchase provenance is a recorded fact, not a relationship (R5.3, 2026-10-10)
**Chosen:** `owned_shoes.purchase_retailer` and `purchase_url` are plain strings, written once when the owned shoe is saved. No FK to deals or retailers, no "converted" state on a deal, and no link from the owned shoe to the watchlist entry. The purchase draft (`services/purchase_draft`) is read-only; saving goes through the existing owned-shoe create path. "Stop watching" is an explicit prompt that defaults to no and calls the existing watchlist delete.
**Why:** B1 (wanting ≠ owning) forbids entangling the two domains. A purchase is a historical fact about a pair, so it should survive the deal or watchlist entry being deleted. The watchlist dies with the interest; the owned shoe is a record.
**Advantages:** Deleting a deal or a watchlist entry can never touch an owned shoe. No state change on deals. Cost per km is available from the first run.
**Trade-offs:** The retailer name and URL are copied, so they can drift from the live deal. Price paid is typed by the runner, not linked to the deal's price, which is intended (coupons, sizes, in-store prices differ). Saving is app-only: no MCP tool creates an owned shoe, so Son of Anton can draft a purchase but cannot save it.
**Verdict:** ✅ Keep. 🔁 Revisit only if a purchase needs a structured order (several pairs, receipts).

### B22. Run location is a rounded start point and label; coordinates stay out of MCP (R5.4.1, 2026-10-10)
**Chosen:** `start_lat` and `start_lng` rounded to 3 decimals (about 100 m), plus `location_label`, on `activities` and `pending_coros_runs`. Two sources: the COROS run list (`Location:` and `Start Coordinates:`, parsed with anchored regexes) and the archive's first GPS fix, read from the FIT or GPX file by the R8.2 best-efforts scan. Never a track or a polyline.
**Why:** Most runs start at home, and 100 m is enough for "where I run" and for weather, but not for an address. The data lives on a VPS and is readable by LLM clients, so the stored value is the least precise useful one. MCP outputs expose the label only.
**The scan exception:** R8.2 said the scan never touches runs. Location is the one exception: the scan writes its effort rows and, for location, exactly two columns on the activity row. It still never writes distance, time, attribution or mileage (INV-1, INV-2).
**Advantages:** Archive and COROS runs get a start point with no new service and no outbound call. Coordinates reach the app's detail page, not the LLM surfaces.
**Trade-offs:** Rounding to 3 decimals can merge two starts about 100 m apart. Runs with no GPS have no location, which is absence, not an error. A COROS coordinates line that doesn't parse is a contract error, so a COROS format change shows up loudly until the fixtures are refreshed.
**Verdict:** ✅ Keep. Runner-named places (clustering start points) are the later step, not reverse geocoding. 🔁 Revisit the precision if rounding ever misplaces a home loop.

### B23. Strava weather is projected from `raw_json` into typed columns; the outside lookup is gated (R5.4.2, 2026-10-10)
**Chosen:** `weather_temp_c`, `apparent_temp_c`, `humidity_pct` and `wind_speed_m_s` are projected from the Strava export's `raw_json`. The migration backfills archive rows, and the importer fills the columns on re-import. The external historical lookup (Open-Meteo, keyed on start coordinates and time) is not built.
**Why:** The data was already in the database, unused, inside `raw_json`. The units were checked on real values rather than assumed: °C; humidity as a 0–1 fraction, stored ×100; wind in m/s.
**Not INV-7 derived data:** the projection copies the run's own recorded values into typed columns. Nothing is recomputed from other rows, so no exception to INV-7 is needed (CLAUDE.md §14).
**Advantages:** 215 archive runs get weather with no outbound call, no new service and no secret. The reconciliation was exact.
**Trade-offs:** Only the archive has weather. COROS runs carry none until a lookup exists. The lookup would be Anton's first outbound historical-data call, so it needs a spike and a decision entry before any build. Missing weather stays null.
**Verdict:** ✅ Keep the projection. 🕐 The lookup waits on a question: build it only if heat analysis on the 215 archive runs shows something worth having for new runs. It depends on R5.4.1's start coordinates.
**2026-10-10 follow-up:** the heat analysis found no effect once fitness is controlled (roadmap §R5.4.2), so the external lookup stays parked; see roadmap §Parked & gated.

---

### B24. A DNF is a race status, set by one path; it is never a result (R10.3, 2026-10-20)
**Chosen:** `planned_races.status` gains `dnf` (no migration: a free `String(20)`, no DB constraint). It is set only by `races.mark_dnf` (REST `POST /api/races/{id}/dnf`, MCP `mark_race_dnf`), which clears `result_time_s` and **keeps** `activity_id`. The generic PATCH can't set `dnf` but can revert one to completed or planned. A run linked to a DNF race is never a Race PB, even if the run is tagged Race; its best efforts still count. A DNF counts as "done" wherever completed does (`races.DONE_STATUSES` for the next race; readiness skips it like skipped). `mark_dnf` refuses a future race and defaults "today" to the Toronto date.
**Why:** The runner DNF'd the Beneva Marathon (2026-10-11) at ~14 km. Before this, the only honest options were "completed" (which showed a 51-minute marathon "result" and made the 14 km run a race-linked PB candidate) or "skipped" (false: the race was started), or deleting the race (loses the record of the attempt).
**Advantages:** The attempt stays on record and deep-links to its run; records and readiness can't mistake it for a finish; one write path, on REST and MCP.
**Trade-offs:** Another status for every status check to consider. Synthetic races from Race-tagged runs can't be DNF'd (they're not rows); retag the run instead.
**Verdict:** ✅ Keep.

---

### B25. The race-block comparison reuses readiness' block window (R10.2, 2026-10-20)
**Chosen:** `race_advisor.block_comparison(db, *, race_class, as_of)` lists every race of one class — completed or DNF before `as_of`, plus a planned race on or after it (`in_progress`, cut at `as_of`) — each with its block: the same `block_window` readiness uses (16 Monday-aligned weeks for a marathon, ending the day before the race). Per block: weeks by offset from race week (0 = race week, zero-km weeks included), total and average week km, peak week (a tie picks the later week), longest run, long runs at the class threshold, and steady-run medians (training_trends' steady rule). Races come from `races.race_entries`, a new read-only seam (`list_races` = prune + it). Blocks may overlap. REST `GET /api/races/blocks`, MCP `get_block_comparison`.
**Why:** The runner asked on 2026-10-20 to compare marathon builds (Toronto 2025, Ottawa 2026, Beneva 2026). This **reverses R8.4's "not chosen: block-vs-block comparison"** (2026-10-09). One block definition means the readiness checklist and the comparison can never disagree about what "the block" was.
**Trade-offs:** A fixed window, not "since the previous race": a marathon 16 weeks after another shares weeks with it. Classes come from distance only, so a 30 km race counts as a marathon (the RACE_CLASSES floor).
**Verdict:** ✅ Keep.

---

### B26. An activity can be excluded from analysis; the flag touches analytics only (R11.4, 2026-10-20)
**Chosen:** `activities.exclude_from_analysis` (bool, default false) with a controlled `exclude_reason` (`app/utils/exclusion_reasons.py`) and a short `exclude_note`. Read through one seam, `unified_activities(..., for_analysis=True)`. Excluded runs are skipped by readiness, block comparison, past builds, load trend, form trend and best efforts (`strava_stats.best_efforts_among`, the one place). **Race PBs keep excluded runs.** The mileage ledger, attribution, weekly volume, training summary and home ignore the flag. Set through `PATCH /api/activities/{id}`; excluding needs a reason, un-excluding clears reason and note.
**Why:** The runner needs a bad file (GPS error, wrong sport, duplicate, treadmill calibration) out of the estimates without lying about what was run. It lands before any finish-time estimate so one bad recording can't move one. A race result is an official record, so the PB list keeps it.
**Advantages:** Shoe wear and weekly km stay as logged (INV-1/INV-2); one seam and one best-efforts function mean consumers can't disagree.
**Trade-offs:** Two weekly numbers can differ: volume counts an excluded run, readiness peak week does not. Readiness peak and current week are now bucketed from the filtered runs instead of `training_summary`. A wrong distance is still fixed by an activity edit, not by exclusion.
**Verdict:** ✅ Keep.

---

### B27. Finish-time range + evidence grade: a labelled range with its own measured error, not a score (R11.7, 2026-10-20)
**Chosen:** a finish-time estimate for the next half or marathon, built by `race_readiness`-style reads and labelled `heuristic`. It is built after the spike (`git show fa14554:docs/spike_r11_7_finish_estimate.md`; the file is deleted, its findings are here) recommended not building one. The runner read that recommendation on 2026-10-20 and chose to build the range anyway.
- **Method "a-fast":** the fastest Riegel equivalent, `T2 = T1 × (D2/D1)^1.06`, taken across the 10k and half sources (race results and best-effort segments) from the last 8 weeks (`RECENT_EFFORT_WEEKS`) ending the day before the race. Runs flagged `exclude_from_analysis` (B26) are skipped.
- **Range:** estimate × (1 ± band). The band is the largest absolute % error the same method made on the runner's own past scored races (completed halves and marathons whose recorded distance is within 5% of nominal and whose pace is plausible; DNF excluded). It is recomputed live on every read and never stored (INV-7). Fewer than 3 scored past races → "not enough history", and no range is shown. A **thin** grade widens the band ×1.5 (heuristic).
- **Evidence grade**, with the reasons given in words. Strong: the longest source is at least 45% of race distance, no more than 42 days old, spans at least two bands, and the equivalents agree within 4%. Thin: the equivalents disagree by more than 10%, or the newest 10k+ source is more than 56 days old. Moderate: otherwise. No 10k or half source → "not enough evidence", which names what is missing, and no range.
- **Distances:** only half and marathon get an estimate. Other races show "unsupported distance".
- **Not a score:** no single ready/not-ready number. The output is a range with its own historical error shown beside it. The other readiness dimensions (long runs, block, key effort) stay separate checklist items. This extends B20's labelled read-time heuristics.
- **COROS `race_predictions`** is shown beside the range as a separate, labelled source. It cannot be backtested, because no scored race follows its first snapshot.

**Post-hoc caveats (stated plainly):**
1. The a-fast rule was chosen after seeing the spike's misses. The "longest source" rule let easy long runs understate fitness by up to 28%, so "fastest equivalent" was added. The rule is untested out of sample. The sample is n = 6, with 2 marathons.
2. The "thin" line at 10% disagreement was set after seeing the data, not derived in advance.

**Why:** the runner wants an honest answer to "how likely is my target?" and chose a range over waiting for more data. A range whose width is the method's own measured error is the least misleading form available at n = 6. The a-fast choice comes from the spike's mechanism: a best-effort segment inside an easy long run can only understate fitness.
**Advantages:** the band is computed from the runner's own record, so a wider or narrower error shows up on the page without a code change. The evidence grade says why a range is wide. Nothing is stored, so it can't drift from the history it is built on.
**Trade-offs:** the range is only as good as n = 6 allows. A ±8–10% band on a marathon is ±16–19 min, which is too wide to answer "is 3:00 realistic" on its own. The thin ×1.5 and the 10% line are judgment calls. The COROS prediction can't be checked against the runner's results.
**Verdict:** ✅ Keep as a labelled heuristic. 🔁 Revisit when 4 or more marathons are scored, or when effort evidence restricted to Race/Workout-tagged runs has been tested.

---

## C. AI Layer

### C1. MCP as the single AI substrate; the assistant is a client of its own server
**Chosen:** All AI capability defined once as MCP tools/resources/prompts; Son of Anton connects as an MCP client to the app's own `/mcp` over loopback and discovers tools dynamically (`list_tools`, not Python imports).
**Why (recorded):** One tool registry for Claude Desktop *and* the embedded chat; a new `@mcp.tool()` becomes a chat capability with zero further wiring; an earlier direct-import coupling was deliberately removed in favor of discovery.
**Advantages:** Perfect capability parity across AI surfaces; the assistant can never do what the platform can't; dogfoods the MCP server continuously.
**Trade-offs:** A runtime self-dependency over TCP (`MCP_SERVER_URL` must reach the app itself — the hidden loop in `dependency_graph.md` §7.3); per-conversation connection overhead.
**Verdict:** ✅ Keep the architecture. The transport part is settled by C14 (2026-10-10): the assistant reaches the MCP server in-process by default, and HTTP loopback is an opt-in.

### C2. Multi-provider chat via strategy pattern, routed by model-name prefix
**Chosen:** Anthropic/OpenAI/Gemini providers implementing one streaming agentic-loop contract; availability driven by which API keys exist.
**Why:** Freedom to compare/switch models; key-presence-as-feature-flag keeps config zero-touch.
**Advantages:** Model experimentation is a dropdown; no provider lock-in.
**Trade-offs:** The loop is implemented three times (~100 lines each) and must change in triplicate; model catalogs hard-coded in the router drift from prefix routing in the service.
**Verdict:** 🕐 Keep the strategy; consolidate the catalog (single source) and consider whether three loops still pay rent at next protocol change.

### C3. Resources return markdown **with** embedded JSON
**Chosen:** Every MCP resource renders human-readable markdown plus a machine-parseable JSON payload in one body.
**Why:** The same resource serves a human skimming Claude Desktop and a model needing structured data.
**Advantages:** No dual-endpoint maintenance; resources are self-documenting.
**Trade-offs:** Bigger payloads; two renderings to keep consistent within one function.
**Verdict:** ✅ Keep.

### C4. Context priming + trust rules in the system prompt
**Chosen:** Rotation and active-deals resources are pre-read into the chat system prompt as "live context," with explicit rules for when to trust it vs. re-query, plus behavioral guardrails (verify-before-claiming, check-before-adding).
**Why (recorded):** Cuts redundant tool calls for the two most-referenced datasets while preventing stale-context assertions.
**Advantages:** Faster, cheaper conversations; fewer hallucinated states.
**Trade-offs:** Prompt-encoded policy is invisible to type systems and easy to forget when resources change shape.
**Verdict:** ✅ Keep.

### C5. `MAX_AGENTIC_TURNS = 25` + isolated-task/queue streaming
**Chosen:** A hard loop cap independent of model behavior; the agentic loop runs in one isolated asyncio task communicating over a queue so anyio cancel scopes never cross the SSE generator.
**Why (recorded):** Loop termination must be a *server* guarantee; a real class of cancel-scope bugs was confined this way.
**Advantages:** No runaway loops or hung streams regardless of model/provider behavior.
**Trade-offs:** Very long legitimate tool chains truncate at 25 (unobserved in practice).
**Verdict:** ✅ Keep.

### C6. COROS sync as a **client-side agent prompt**, not a backend integration
**Chosen:** The `sync_coros_runs` MCP prompt instructs Claude Desktop to read the *external* COROS MCP connector, dedup, propose, wait for confirmation, then write via this server's tools. A prior direct backend integration of the COROS MCP was **removed**.
**Why (recorded):** COROS blocks Open-API keys for individuals, and the COROS MCP's OAuth is desktop-client-managed — un-drivable from backend code. The server-side `coros_client` path remains, dormant, behind env credentials.
**Advantages:** Works today with zero credential access; the protocol is versioned prose, editable without deploys; human confirmation is built into the script.
**Trade-offs:** Depends on a third party's tool names/schemas (a rename breaks silently); requires Claude Desktop in the loop; two parallel sync paths exist (one dormant).
**Verdict:** 🔁 **Partly superseded by C11 (R5.7, 2026-10-07).** The logging path is now backend-mediated (OAuth client + poller + inbox); the premise "COROS's MCP can't be driven from backend code" no longer holds. What survives: the Claude connector as a secondary read/analysis path, and the `sync_coros_runs` prompt, now reading the shared queue instead of the connector. The text above is kept as the history of why it was once the optimum.

### C7. MCP sampling for review drafting
**Chosen:** `draft_shoe_review` asks the *connected client's* LLM (server→client `create_message`) to draft from journal notes, degrading gracefully when unsupported.
**Why:** The client already has a paid, user-chosen model; the server shouldn't spend its own tokens or hardcode a model for a generative nicety.
**Advantages:** Zero server-side LLM cost/config; exercises the rarest MCP primitive.
**Trade-offs:** Capability varies by client; output quality is client-dependent.
**Verdict:** ✅ Keep.

### C8. Chat history in browser localStorage
**Chosen:** Conversations (cap 50) and checkpoint-prompt state live only client-side; the backend is stateless per chat request.
**Why (inferred):** Simplest possible persistence during the assistant's build-out; avoided premature schema for conversations.
**Advantages:** Zero backend surface; privacy-by-locality.
**Trade-offs:** Device-bound memory at odds with the multi-client trajectory (A4); quota-trimming silently discards history; invisible to future server-side agents.
**Verdict:** 🔁 **Superseded by C10 (R2.6, 2026-07-08).** Conversations and checkpoint-prompt state now live in the backend (`chat_conversations`, `checkpoint_prompts`); localStorage is no longer read (existing local data was abandoned, not migrated — start-fresh, confirmed with the runner). This was the last ⚠️ scheduled-to-change decision.

### C10. Server-side chat & memory persistence (JSON columns, start-fresh)
**Chosen (R2.6, 2026-07-08):** Son of Anton conversations and the 100 km checkpoint-prompt state persist in two backend tables (`chat_conversations`, `checkpoint_prompts`, migration `e1f2a3b4c5d6`). The streaming endpoint (`POST /chat/message`) stays stateless per request; a separate CRUD surface (`GET/PUT/DELETE /chat/conversations[/{id}]`, `GET/POST /checkpoint-prompts`) does persistence. The client PUTs the full conversation on stream-end (whole-conversation replace, mirroring the old localStorage save); the server caps the store at 50, trimming oldest-updated.
**Why:** Device-bound memory contradicted the API-first multi-client principle (A4); server-side agents (R3) need shared context; R2.1 auth (E7) made the chat endpoints no longer anonymous, which was the precondition.
**Key sub-decisions:**
- **Message arrays as JSON columns, not a normalized messages table** — `display_messages` carries pure UI concerns (tool-call events, pill previews, dividers) that don't relationally model well; at single-user scale (cap 50) normalizing is speculative infra (CLAUDE.md §2.5). Labelled in the model docstring.
- **`chat_conversations.id` is the client-generated UUID** — preserves the frontend's in-memory-first / persist-on-first-message flow (an unsaved conversation isn't written until its first message) and avoids remounting the keyed chat area mid-stream.
- **Start-fresh** — existing localStorage conversations are *not* migrated up; the server starts empty (runner's call). Old local data is simply no longer read.
- **MCP exposure deferred to R3** — R2.6's only consumer is the SPA; the agent-facing read surface for chat history is R3 work.
**Advantages:** Memory is device-independent; history survives a browser clear; server-side agents can read it later.
**Trade-offs:** No per-user scoping (single-user, no auth identity — deliberate); the whole-conversation PUT on stream-end re-sends the full arrays (fine at personal scale). In-process still (single-process assumption, D4).
**Verdict:** ✅ Keep.

### C9. Human confirmation gates all AI/synced writes
**Chosen:** No externally-sourced run is auto-logged; assistants present suggestions (pace-primary, distance-secondary, active shoes, low-mileage tiebreak) and wait. Retirement is advised, never enacted.
**Why (recorded everywhere — prompt text, service docstrings, memories):** The runner is the tiebreaker; automation prepares, the human disposes.
**Advantages:** Trust in the data stays absolute; wrong suggestions are cheap.
**Trade-offs:** Sync is never fully hands-free — by design.
**Verdict:** ✅ Keep. This is Anton's automation posture, not a missing feature.

---

### C11. Direct COROS sync: Anton's backend is an OAuth client of the COROS MCP server (R5.7, 2026-10-02 plan → shipped 2026-10-07)
**Chosen:** The backend connects to the COROS MCP server (`https://mcpus.coros.com/mcp`) as an ordinary OAuth 2.1 client — Dynamic Client Registration (public client, PKCE S256, `offline_access`) — and a scheduled **poller** (default 15 min) queues new runs into `pending_coros_runs`. The runner confirms them in the app ("New runs" inbox) or through Claude; confirmation goes through `coros.confirm_run` → `rotation.log_run`, the single writer. **No LLM is in the data path.** Claude stays connected for analysis and can still review/confirm the same queue via the Anton MCP tools.
**Why:** In September 2026 COROS published "Build on COROS MCP": a self-service path where an app runs OAuth against the MCP endpoint and reads the user's own data, with no partner application or approval (verified by the §1 spike: open DCR, rotating refresh tokens, no approval gate; the coros_mcp_client spike report (retired)). Webhook push remains Partner-API-only, so this polls; a 15-minute poll is near-push for one runner.
**Why this does not reverse the retired "COROS direct API" decision (C6 history):** that decision rejected the *Open API* (`open.coros.com`), which is gated — COROS won't issue credentials to individuals. This is a different door: the MCP server, self-service, no approval, no individual-credential gate. What is *not* gained is push (still Partner-only) — hence polling. The old premise "COROS's MCP OAuth is desktop-managed and un-drivable from backend code" was true of the claude.ai/Desktop connector setup; COROS now explicitly supports app backends as MCP clients.
**Key sub-decisions:**
- **The poller is not a writer.** It writes only `pending_coros_runs` and `coros_sync_state`; INV-1 (ledger) and INV-9 (single run writer) are untouched, and a test asserts it. C9 holds: every run is confirmed by the runner against live state, online only (E11); the poller may *suggest* a shoe (`services/coros_suggestion.py`, a port of the Claude-prompt heuristic) and never decides. Auto-confirm is explicitly **not** built and must not be without a new decision (it would weaken C9).
- **Confirm is idempotent on COROS `label_id`** (`activities.coros_activity_id`), and `confirm_run` resolves the matching pending row, so the app and Claude can't double-log and neither leaves the other's inbox stale.
- **Tokens:** Fernet-encrypted at rest (`COROS_TOKEN_KEY`), decrypted only in `services/coros_connection.py`, never sent to the frontend, logged, cached by the SW or persisted by React Query. COROS **rotates the refresh token on every refresh**, so refresh is serialized by a process lock that re-reads the row inside it (valid under INV-9's single process); a 4xx on refresh → `reauth_required` and polling stops (no retry storm; surfaced in the UI, not silent).
- **COROS answers in prose, not JSON** (no `outputSchema`): `services/coros_mcp_client.py` is an anchored-regex parser with fixture contract tests and loud failure (missing field / count mismatch / unit change / the "anomalies detected" advisory returned as HTTP 200) — never silent nulls.
- **Lookback self-heals** (max of 3 days and the gap since the last success, capped at 30; first sync 14), so outages and disconnects don't lose runs.
**Advantages:** Runs appear within ~15 min with no Claude session; one tap to log; failures show as "reconnect needed" / "last sync failed" instead of a quietly stale app; the connector-mediated path survives as a second reader of the same queue.
**Trade-offs:** Depends on a third party's tool names and *prose* formats (a COROS rewording breaks parsing — caught by contract tests only if fixtures are refreshed; the live smoke test `COROS_LIVE=1` is the early warning). Unattended multi-week refresh was proven by one same-day refresh plus the spike's token lifetimes (access ~30 days; refresh lifetime unadvertised) — the `reauth_required` path is the honest backstop. COROS's revocation endpoint may not accept a public client, so disconnect revokes best-effort and always deletes locally. Two renderings of the suggestion rule exist (module + `sync_coros_runs` prompt text). (Resolved by C15, 2026-10-31.) (The legacy Open-API path — `coros_client.py`, `/owned-shoes/sync-coros/*` — was deleted 2026-10-08, the day after C11 shipped.)
**Verdict:** ✅ Keep. 🔁 Reversal candidates, deliberately not built under this banner: auto-confirm; "new run waiting" push notification (the natural trigger to revisit R3.5); Partner-API webhooks (only if COROS opens them to single-user apps); FIT/lap-split downloads; health/recovery ingestion.

---

### C12. Son of Anton's write tools are held as proposals and run only from a confirmation card (R7.2, 2026-10-09)
**Chosen:** In the embedded assistant, a tool call that changes data is not run by the chat loop. `services/chat_proposals` holds the exact tool name and arguments, the SSE stream emits a `proposal` event and ends the turn, and the app renders a card. `POST /api/chat/proposals/{id}/confirm` runs the held call once, through the same MCP tool (a loopback session), so the same sanctioned service path writes. Cancel runs nothing; Edit (log runs only) opens the app's own form prefilled. The decision goes back to the model as a hidden follow-up user turn, written server-side (`followup_message`).
**Why:** C9's gate was prose: the model asked, the runner typed "yes". Prose can be misread, and what the model then called wasn't guaranteed to match what it described. The card makes the gate a control: the client sends only the proposal id, so what runs is exactly what was shown.
**Key sub-decisions:**
- **Hold by ending the stream, not by keeping it open.** An SSE stream waiting minutes for a tap doesn't survive a backgrounded phone PWA. The stream ends at the proposal; the follow-up turn resumes the conversation from text history (the R2.6 stateless-stream design is unchanged).
- **Default-deny gating.** Every tool not named `get_*` or listed in `READ_ONLY_TOOLS` is held, so a new MCP write tool is gated without anyone remembering to list it. A `confirm=False` call (onboarding preview) runs, since it writes nothing.
- **In-memory registry, 30-min TTL.** Valid under INV-9 (one worker). A restart or the TTL turns a pending card into "expired — ask again"; nothing runs. No table, no migration.
- **Idempotent confirm.** Check-and-set on the event loop; a repeat confirm waits on the same execution or returns the stored result. A tool that outlives 20 s (a full scrape) returns `executing` and the card polls.
- **Scope: Son of Anton only.** Claude Desktop and the claude.ai connector call the same MCP tools directly and keep their own client-side confirmation; the MCP server is unchanged.
**Advantages:** INV-8 is enforced by structure in the app's own assistant, not by prompt-following; wrong proposals are visible before they land (the live check caught a model-guessed date this way).
**Trade-offs:** Every confirmed write costs one extra LLM turn (the follow-up summary). A turn that mixes reads and a write still runs the reads, but their results are discarded with the ended turn. Edit exists only for log-run; other proposals are confirm-or-cancel.
**Verdict:** ✅ Keep. 🔁 Revisit if MCP clients gain a standard elicitation/confirmation primitive the server could use for every client.

---

### C13. COROS fitness snapshots are saved by the poller without confirmation (R8.4.1, 2026-10-09)
**Chosen:** The COROS poll tick (`coros_poller.run_tick`, scheduled and **Sync now**) reads `queryFitnessAssessmentOverview` and appends an `athlete_metrics` row through `fitness.record_if_changed` — only when a value differs from the newest snapshot. It reads when the tick queued a new run (COROS recomputes fitness after a run), on a manual sync, and on the first tick of a Toronto day; not every 15 minutes. No confirmation step.
**Why:** The runner's call: there is nothing to decide about a reading COROS computed. INV-8 / C9 gate *runs* because a run moves the mileage ledger and a wrong one double-counts; a fitness snapshot touches no ledger, no attribution and no run, and the runner can't correct it anyway — COROS is the source of truth. Without automatic capture there is no VO₂ max / threshold history for R8.4.3 (one manual row in three months).
**Key sub-decisions:**
- **Only-if-changed** keeps the history's steps real. A metric COROS stops reporting counts as a change and is stored as None — nothing is carried forward.
- **Never fails the poll:** like the R8.2 best-effort scan, a fetch/parse failure is logged and the tick stays a success; the day counts as checked, so a broken parser logs once a day. An auth failure still marks `reauth_required`.
- **Son of Anton / Claude trigger it with `sync_coros_now`** (MCP twin of Sync now), which skips the confirmation card (`chat_proposals.NO_CONFIRM_TOOLS`, a narrow exception to C12's default-deny): it only fills the inbox and saves this reading; every run is still confirmed on its own card.
- **"Checked today" is in memory** (INV-9, one process): a restart costs at most one extra call — not worth a column.
- The prose parser follows C11: anchored regexes, fixture-pinned (`fitness_overview.json`); a missing line is None, a garbled present line is a `CorosContractError`.
**Advantages:** Fitness stays current with no Claude session; the card and the coming trend chart read the same rows.
**Trade-offs:** One more COROS prose format to track. COROS reports whole numbers, so the history moves in 1-point steps. Supersedes the "written via the Claude-Desktop agent" wording of R2.7 T5 (the manual `record_athlete_metrics` path stays).
**Verdict:** ✅ Keep. 🔁 Revisit if COROS exposes fitness history (backfill) or if a reading ever needs runner judgement.

### C14. Son of Anton reaches Anton's MCP server in-process, not over HTTP loopback (2026-10-10)
**Chosen:** `chat_service` connects to the app's own FastMCP server through an in-memory session (`mcp.shared.memory.create_connected_server_and_client_session`, joined to a `ClientSessionGroup` with `connect_with_session`). Tool discovery is unchanged (`list_tools`). `ANTON_MCP_TRANSPORT=http` restores the old path: Streamable HTTP to `MCP_SERVER_URL` with the `loopback` bearer from `chat_service._server_headers`.
**Why:** The loopback made the assistant's whole toolset depend on three things nobody checks at startup: the bind address, the port in `MCP_SERVER_URL`, and the bearer. Changing any one of them, or dropping the bearer, stripped every tool with a "No tools available" message and no error. The app also depended on reaching itself over TCP to answer a chat message. An in-process session removes all three. No tool reads HTTP request or auth context, so the in-memory path behaves the same.
**Advantages:** No port, bind or bearer on the chat path. The C1 capability promise (one registry, automatic discovery) is kept. Tool-level failures are logged and skipped per server, as before.
**Trade-offs:** No transport-level test of the real `/mcp` HTTP path from chat (the HTTP mount is still exercised by Claude Desktop and claude.ai, and the http mode keeps its own test). Errors raised inside the session block surface wrapped in an anyio `ExceptionGroup`; this predates the change. Each conversation still opens its own session (cheaper in memory, same per-request cost shape).
**Verdict:** ✅ Keep. 🔁 Revisit if the in-process session starts diverging from the HTTP surface (for example, a tool that needs request context). The HTTP mode is the escape hatch, kept on purpose until that happens.

---

### C15. The sync prompt relays the server's shoe suggestion instead of restating the heuristic (R12, 2026-10-31)
**Chosen:** The `sync_coros_runs` MCP prompt no longer carries the pace/distance bands or the resolution rules. `services/coros_suggestion.py` is the only rendering of the heuristic; the prompt tells Claude to present `suggestion_reason`, differing only with a stated reason. Confirmation is batched by `pending_id` (`confirm_pending_coros_runs`) as the MCP default, in one call per sync. `owned_shoe_id` stays explicit per item, so nothing defaults to the suggestion.
**Why:** C11 left two copies of one rule (module and prompt text) that had to be edited together, and the prompt spent most of its length on them. The server already attaches the suggestion and its reason to every queued run, so the prompt's copy added tokens and a drift risk, not information. One call replaces a per-run `confirm_coros_run` loop.
**Advantages:** The prompt is under a third of its former length (guarded by a test at 2,500 characters). Changing a band is a one-file edit. The app inbox and Claude cannot disagree about the rule.
**Trade-offs:** Claude can no longer re-derive a suggestion from the prompt alone when the server returns none; it asks the runner to pick. A test pins the absence of band text, so reintroducing it is a deliberate act.
**Verdict:** ✅ Keep. C9 and INV-8 are unchanged: the prompt waits for the runner's reply, and a suggestion is never a default.

---

## D. Scraping

### D1. Platform base classes + bespoke subclasses + DB-driven dynamic registry
**Chosen:** Generic `AlgoliaScraper`/`ShopifyScraper` bases; eight named subclasses for quirks; unknown retailers get a dynamic scraper built from `Retailer.platform` + `scraper_config`, with platform auto-detected at creation.
**Why:** Retailer frontends are the highest-churn boundary; shared mechanics belong in one place, quirks in named files, and adding a mainstream retailer shouldn't require code.
**Advantages:** New Shopify/Algolia retailers are a DB row; fixes to shared logic (price parsing, stock phrases) propagate everywhere.
**Trade-offs:** Bespoke subclasses accumulate; `custom` platforms (En Route's headless Astro) always need real code; two retailers remain unscrapable behind Cloudflare.
**Verdict:** ✅ Keep.

### D2. Algolia credential self-rediscovery
**Chosen:** On 401/403, headless Playwright drives the retailer's own search box and intercepts `*.algolia.net` XHR to recover fresh app-id/key/index (stripping sort-replica suffixes).
**Why (recorded):** Retailers rotate public search credentials; manual re-harvesting was toil.
**Advantages:** Self-healing against the most common Algolia breakage.
**Trade-offs:** Playwright as a hard operational dependency; rediscovery itself breaks if the search UI changes.
**Verdict:** ✅ Keep.

### D3. Politeness by construction; no bot-evasion arms race
**Chosen:** 2–3 s sleeps per request, sequential shoes within a retailer, configurable honest User-Agent; an explicit decision **against** paid Cloudflare-bypass services (two retailers simply marked unreachable).
**Why (recorded):** Personal-scale scraping should be a good citizen; the arms race costs money and ethics for marginal coverage.
**Advantages:** Low ban risk; clean conscience; predictable load.
**Trade-offs:** Full scrapes take 20–30+ minutes; two retailers' prices are invisible.
**Verdict:** 🔁 **Amended 2026-12-07 by D3a**

### D3a. Free browser-like fetching per retailer; politeness unchanged
**Chosen:** Free, open-source browser-like fetching is allowed per retailer: TLS impersonation, and solving JS challenges with no human or CAPTCHA step. The following still hold: politeness sleeps, robots.txt, no paid unblockers, no residential proxies, no CAPTCHA-solving services, and no spoofing as other companies' bots.
**Why (recorded):** R15 probe (2026-12-07, from Hetzner, the production IP): every protected retailer returns 403 to production's `requests` session, while `curl_cffi` browser impersonation passes Cloudflare (ssense, Sport Experts) and Akamai (SportChek) at zero cost and no extra RAM.
**Advantages:** Two retailers (ssense, Sport Experts) become scrapable with one fetch-layer change; no paid service, no browser process.
**Trade-offs:** The arms race D3 avoided is now partly entered: fingerprints can change and break scrapers. Impersonation fetchers (`curl_cffi`) are a new dependency. Note a discrepancy found, not fixed: D3 records a "configurable honest User-Agent", but `base_scraper.py` (~line 96) sends a Chrome desktop UA string, and `USER_AGENT` in `.env.example` is not what the session uses.
**Verdict:** ✅ Keep.

**R15.1 (2026-12-07):** `fetch_backend` (`requests` | `impersonate`, per retailer on `ScraperConfig`) is the mechanism. robots.txt is enforced in code for the impersonate backend via `scrapers/robots.py` (RFC 9309 wildcard matcher; per host, 404/410 = allow all, other failure = disallow). The R15 spike's robots readings were wrong because stdlib `robotparser` ignores `*`: ssense disallows `/*?q=*` and `/*?page=*`, and Sport Experts disallows `/en-CA/Search*` in a second `User-agent: *` group.

### D4. One process-wide scrape lock; refuse rather than queue
**Chosen:** A single `threading.Lock` guards *every* scrape entry point; concurrent triggers get 409/`started:false`, never a queue. The background job owns release in `finally`.
**Why (recorded):** Stacked triggers once meant "scraping forever"; refusing is legible, queuing hides cost.
**Advantages:** At most one scrape exists; trivially reasoned about.
**Trade-offs:** In-memory ⇒ single-process assumption (invalid under multi-worker); coarse — a one-shoe scrape blocks everything.
**Verdict:** ✅ Keep the in-memory lock. **Resolved by R4.1 (2026-07-10):** scheduled scraping arrived and the lock was *not* replaced — deliberate. APScheduler `max_instances=1` prevents scheduler-level stacking; the in-memory `threading.Lock` remains the cross-path guard (manual trigger vs. scheduler vs. MCP). Both layers together mean at most one scrape runs at a time under INV-9 single-process. Persist coordination only if multi-worker is ever introduced (remains a red-line — see INV-9 and D4 trade-offs above).

### D5. Background scrape = per-retailer threads over the same primitive; SSE with full-history replay
**Chosen:** `/scrape/all` runs retailers concurrently (one thread + one DB session each; shoes sequential within), publishing progress to an in-memory pub/sub whose late subscribers receive the full event history. Documented as an *additional* path over the same per-(shoe, retailer) unit, not a replacement.
**Why (recorded):** Wall-clock relief without touching per-retailer politeness; replay so a refreshed browser doesn't lose the picture.
**Advantages:** ~8× wall-clock; progress UX survives reconnects; one scraping primitive.
**Trade-offs:** In-memory state shares D4's single-process assumption; no persisted scrape history (observability gap flagged in architecture.md §15.8).
**Verdict:** ✅ Keep the shape. The persistence gap is **closed by R2.5** (D8) — durable per-retailer runs now live in `scrape_runs`, alongside the transient SSE state, not replacing it.

### D6. Kids filtering and promo heuristics centralized in `BaseScraper`
**Chosen:** Junior/kids exclusion applied once in `search_products_filtered`; promo codes found by regex pairing codes with nearby "% off" text; **manual promo codes never overwritten by scraped ones**.
**Why:** Every subclass inherits hygiene it can't forget; human-entered knowledge outranks a crawl.
**Advantages:** Uniform catalog cleanliness; safe manual curation.
**Trade-offs:** Regex promo detection has inherent precision limits (accepted).
**Verdict:** ✅ Keep.

### D7. `scraper_manager.py` retained as a compat shim post-refactor
**Chosen:** The monolith's names re-exported from a shim while orchestrator/registry/lock/deal_store became real modules; all four consumers still import the shim.
**Why (recorded in the shim itself):** Decompose without touching every call site in the same change.
**Advantages:** The refactor landed safely in one session.
**Trade-offs:** Real module boundaries invisible at call sites; the "temporary" is aging.
**Verdict:** 🔁 **Superseded — shim deleted r1: 2026-07-07** (R1.5b, debt sweep #1). All five consumers (`routers/scraping`, `routers/shoes`, `mcp_server`, `scrape_runner`, `scrapers/__init__`) now import `ScrapeOrchestrator` / `lock` / `registry` directly; the misleading `ScraperManager` alias is gone. See changelog 2026-07-07.

### D8. Durable scrape observability in `scrape_runs`, written by one orchestrator path (R2.5)
**Chosen:** One `scrape_runs` row per retailer per full-catalog scrape attempt (status/counts/error), written **only** by `ScrapeOrchestrator.scrape_retailer` — stamped `running` and committed up front, finalized to `success`/`error`. Health (`ok`/`warning`/`error`/`unknown`) is derived at read time by `services/scrape_history`, never stored. The `warning` verdict (finished clean, zero products) is the "quietly broken" signal that no error status carries.
**Why (recorded):** "Is Altitude quietly broken?" was log archaeology; D5's SSE state is transient (current job only). R4.1 (scheduling) / R4.5 (watchdog) need a durable place to record per-retailer outcomes, and this is it.
**On the single-process lock (the decision R2.5 was said to "force"):** R2.5 records history but deliberately **does not** change D4's in-memory lock. Observability is orthogonal to coordination: a durable `scrape_runs` table does not require durable *locking*. The single-process lock stays as-is (🕐); the forcing function for replacing it is R4.1's *scheduled/unattended* execution, not R2.5's *record-keeping*. Naming it here so a future session doesn't re-open D4 prematurely.
**Advantages:** Health is a query; up-front `running` commit makes in-flight/crashed scrapes visible (verified live); one write path keeps the invariant (CLAUDE.md §2.2); cascade-deleted with its retailer (disposable deals-domain telemetry, §2.6).
**Trade-offs:** Only the two full-catalog flows (background `/scrape/all`, synchronous `/scrape/retailer/{id}`) emit runs so far; the shoe-major `scrape_all_shoes` / single-shoe path (MCP `trigger_scrape` sans shoe_id) doesn't yet — deliberate, its grain is wrong for a per-retailer run.
**Verdict:** ✅ Keep. **R4.1 (2026-07-10):** `trigger="scheduled"` is now live — `ScrapeOrchestrator.scrape_retailer` accepts the trigger arg and stamps each row; `GET /api/admin/schedule` queries the last 5 scheduled runs for quick health-at-a-glance. Watchdog trend reads remain future work (R4.5).

### D9. External prices: a scheduled Claude task covers retailers Anton can't scrape (2026-12-18)
**Chosen:** A scheduled Claude task (outside Anton) reads `get_external_scrape_targets` (active retailers marked unscrapable or with no working scraper, plus active watchlist shoes), visits those retailers' own sites, and pushes what it finds through `record_external_prices`. `services/external_prices.py` validates each item and writes only through `DealStore`, qualifying deals only through `orchestrator.deal_qualifies` (the INV-6 rule, extracted so both paths share it).
**Why:** Some retailers (adidas.ca behind Akamai, The Running Room with no scraper) are invisible to Anton, and a bespoke scraper per site isn't worth it. A model reading pages covers the long tail at the cost of a run's usage.
**Rules:** Accepted **only** for external retailers, so it never overwrites data from a working scraper. No confirmation gate: this is deals-domain, disposable data, treated like a scraper result (INV-8 covers runs only). Validation guards against model misreads: price 1–2000 CAD and not under 15% of MSRP (heuristic), `original_price ≥ price`, https URL on the retailer's own domain. Batches are capped at 200, and each item is skip-and-continue. Orphan retirement runs only for (shoe, retailer) pairs present in a batch, the same non-empty guard as B10. D3/D3a still bind the agent: robots.txt respected, polite pacing, no CAPTCHA solving or paid unblockers; a page behind a human check is skipped.
**Trade-offs:** A model can misread a page, and the validation narrows but can't eliminate that. External prices aren't tagged by source (retailer identity implies it; no migration). No `scrape_runs` row is written for external runs. (The original "a deal the agent stops reporting stays active until a later batch reports that pair" is closed by D9a.)
**Verdict:** ✅ Keep, amended by D9a. **2026-12-19:** "external" now means *no working scraper*, nothing else: a stale `unscrapable` flag on a retailer that has a scraper is ignored (Sport Experts kept its R7.3 flag after R15.1 shipped its scraper, because re-enabling scraping doesn't clear the flag, so both paths were covering it).

### D9a. External prices carry their observation time and external deals expire (2026-12-19)
**Problem:** The first live run (2026-12-19) recorded 41 prices, several read from the agent's page-fetch cache (1–13 days old), and Anton stamped each as fresh: `PriceRecord.scraped_at` defaulted to insert time and there was nothing to reject on. Separately, an external deal no later batch confirms never retired.
**Chosen:** (1) Items take an optional `observed_at` (ISO 8601). It becomes the price record's `scraped_at` and the deal's `last_seen_at`; older than `MAX_OBSERVATION_AGE` (48 h) or in the future (beyond 10 min skew) rejects that item. Missing means "read now" (backward compatible; the task prompt always sends it). (2) New nullable `deals.last_seen_at`, stamped by every `DealStore.upsert_deal` (scrapers too). (3) `expire_unconfirmed_external_deals` retires active deals at external retailers not confirmed for `EXTERNAL_DEAL_TTL` (3 days; NULL `last_seen_at` falls back to `detected_at`); it runs after every batch and daily at 04:30 Toronto on the shared scheduler (INV-9), so expiry happens even if the task stops. Scraped retailers are untouched: their scrape retires orphans. (4) `archive_deals` (service + `POST /api/deals/archive` + MCP tool, dry run by default, at least one filter) bulk-retires deals by age and/or retailer for a clean re-scrape.
**Trade-offs:** `observed_at` is self-reported by the agent: it stops honest staleness, not a model that misreports the date. A 3-day TTL means a retailer the task can't reach for three runs loses its deals until it's reached again; that's the intended direction (no deal beats a stale one).
**Verdict:** ✅ Keep.

---

## E. Operations & Process

### E1. No authentication anywhere (deferred, not forgotten)
**Chosen:** REST, MCP, and the chat LLM-proxy are all open; trust = network posture (with a `0.0.0.0` default bind). The backlog explicitly holds "security pass: API auth, rate limiting, MCP endpoint auth."
**Why:** Single user on a trusted machine; auth earlier would have taxed every iteration of every surface.
**Advantages:** Frictionless development of three parallel interfaces.
**Trade-offs:** Anyone reaching port 8000 can mutate data and spend LLM credits; every exposure-increasing feature is gated on fixing this.
**Verdict:** 🔁 **Superseded by E7 (R2.1 bearer-token auth, 2026-07-07).** The security pass shipped: a shared bearer token now gates `/api/*` and `/mcp`, the default bind moved to `127.0.0.1`, and the loopback client sends the token. The SECURITY_PASS_PLAN (retired) threat model, alternatives, and rollout are the historical record. See E7 and changelog 2026-07-07.

### E2. Live DB + manual `.bak` copies in the working tree; `export.py` as code-as-backup
**Chosen:** `shoe_deals.db` and five point-in-time `.bak*` siblings live beside the code; separately, `/api/export` regenerates `seed_data.py` from live retailers/shoes so a fresh DB can be reseeded to current curation.
**Why:** File-copy backups are the honest SQLite recovery story at this scale; the seed export solved recorded drift (UI-added shoes lost on reset).
**Advantages:** Every risky migration had a named restore point (`.bak-pre-activities`); curation survives DB resets via version-controlled code.
**Trade-offs:** Backups jumbled with source; "which file is canonical" ambiguity; large binaries near git.
**Verdict:** 🕐 Keep the *practices* (pre-migration backups, seed export); relocate the files out of the tree with a naming convention (architecture.md §16.2).

### E3. The session changelog (`docs/changelog.md`, formerly root `claude.md`) as decision log + §-referenced planning docs
**Chosen:** A living changelog file (now `docs/changelog.md`; originally at the root as `claude.md`), with code comments citing planning-doc sections (`§3 Phase-5`, `P3.4`) as an internal citation system.
**Why:** Solo, AI-assisted development across many sessions needs durable institutional memory more than most teams do.
**Advantages:** Rationales are recoverable (this document is largely built from them); every AI session starts with real context; plans and code cross-reference.
**Trade-offs:** The log's *overview* sections drift from reality between sweeps; discipline is manual.
**Verdict:** ✅ Keep — arguably the project's defining practice. The `docs/` suite generated by this workflow is its extension, not its replacement.

### E4. Migration discipline as demonstrated by `canonical_activities`
**Chosen (as precedent):** Structural migrations are reversible, preceded by an explicit backup, verified by pre/post reconciliation against live data (counts, totals, zero drift), and land with the suite green and UI spot-checks recorded.
**Why:** The live DB is the only DB (A1); there is no staging to save you.
**Advantages:** Deep restructures are survivable and provably lossless.
**Trade-offs:** Costly ceremony — appropriate exactly because of A1.
**Verdict:** ✅ Keep as the standing bar for any migration that moves data, not just adds columns.

### E5. APScheduler declared, unused
**Chosen (implicitly):** The dependency was added ahead of a scheduled-scraping feature that hasn't been designed; all scraping remains manual-trigger.
**Why (inferred):** Anticipatory install.
**Advantages:** None yet.
**Trade-offs:** A dependency without an architecture invites drive-by wiring that would collide with D4's lock assumptions.
**Verdict:** 🔁 **Superseded — dropped r1: 2026-07-07** (R1.6). Removed from `requirements.txt`; a scheduling note was added to `scrapers/lock.py`. Reinstate only when scheduled scraping (roadmap R4.1) has a real design — persisted job state + DB-level coordination replacing the in-memory lock. See changelog 2026-07-07.

### E6. The rebrand carries old names in code
**Chosen:** The platform is **Anton** (assistant: **Son of Anton**). The **in-code product strings** — FastAPI title, root message, chat `SYSTEM_PROMPT`, the COROS-sync agent prompt, the MCP server name, the READMEs, and `package.json` — were flipped to **Anton** in R1 (2026-07-14); the **GitHub repo and local folder** were renamed to `anton` in R2/R3 (2026-07-14). Only the **`shoe_deals.db` filename** deliberately retains the old name.
**Why:** Renaming the DB filename mid-flight is churn with near-zero user value and real risk — the Litestream replica path keys off the DB filename. The in-code strings, the repo, and the folder had no such coupling (a repo rename is a redirect; a folder rename is a `mv`), and the identity was user-visible.
**Advantages:** Zero breakage; identity now reads "Anton" everywhere a human or connector sees it, while the one load-bearing path name (the DB file) stays stable.
**Trade-offs:** Mild residual mismatch that the on-disk DB file is still `shoe_deals.db` — mitigated by the glossary (`domain_model.md` §7.1) and the comment on `DATABASE_URL`.
**Verdict:** 🔁 **Superseded — rename executed 2026-07-14** (MAINTENANCE_PLAN (retired) §4). R1 (in-repo strings), R2 (GitHub repo → `MusaCodes17/anton`), and R3 (local folder → `anton`) are all done; the local git remote was repointed to the new URL. The only surviving retained name is the `shoe_deals.db` filename, kept for the Litestream coupling above.

### E7. Single shared bearer token for all surfaces (R2.1 — supersedes E1)
**Chosen:** One random secret (`ANTON_SECRET` in `.env`); every request to `/api/*` and the mounted `/mcp` must carry `Authorization: Bearer <ANTON_SECRET>` (constant-time compare in one app-wide ASGI middleware), with a tiny public allowlist (`/`, `/health`, `/api/health`) and OPTIONS preflight exempt. Default bind moved to `127.0.0.1` (`API_HOST=0.0.0.0` is the explicit, now-safe LAN opt-in); the app fails fast if the secret is unset. All three consumers send the token: the SPA (baked-in `VITE_ANTON_SECRET`, on the axios interceptor **and** the raw chat `fetch`/scrape SSE paths), Claude Desktop (`mcp-remote --header`), and the loopback client (Son of Anton, injected at connect time — scoped so the secret never reaches an external MCP server).
**Why:** Zero UX friction for one user, uniform across all three consumers, symmetric-secret verification with no cert/JWT lifecycle. The threat model is an untrusted process/person on the same LAN — not the internet, not local root. Full rationale and rejected alternatives (per-client keys, cookies+login, mTLS, OAuth, reverse-proxy-only): SECURITY_PASS_PLAN (retired) §3 + §8.
**Advantages:** No anonymous mutations, no anonymous LLM spend; the precondition for every exposure-increasing R3–R5 feature. Middleware is pure-ASGI so SSE and the `/mcp` stream pass through untouched.
**Trade-offs:** One static secret in cleartext on the trusted LAN (accepted — §1); rotation is a deliberate `.env`-edit + restart, not hot-rotation (§8 Q3); no rate limiting yet (separate R2 item, §6); `/docs`/`/openapi.json` now require the token too.
**Verdict:** 🔁 **Superseded by E9 (RA1.1 — 2026-07-09).** The shared-secret model was sound for the trusted LAN but incompatible with the internet threat model (no per-client revocation; `ANTON_SECRET` was baked into every SPA bundle ever built). The ASGI middleware shape (`BearerAuthMiddleware`, pure-ASGI, constant-time compare, empty 401) is **kept** — E9 changes what is compared, not how. Historical rationale: SECURITY_PASS_PLAN (retired) §3 + §8.

### E8. In-process token-bucket rate limit on `POST /api/chat/message` (R2 — completes the R2.1 spend story)
**Chosen:** A token-bucket limiter (`services/rate_limit.py`) capping the request rate on the chat endpoint, keyed by client IP, enforced by a FastAPI dependency that returns **429 + `Retry-After`** before the SSE stream starts. State is in-memory; default 20 req/min with a burst of 20, tunable via `CHAT_RATE_LIMIT_PER_MINUTE` / `CHAT_RATE_LIMIT_BURST`.
**Why:** E7/R2.1 stopped *anonymous* LLM spend but left an authenticated client free to loop and burn paid credits (SECURITY_PASS_PLAN §6, the explicitly-deferred item). Under the single-user LAN threat model the realistic adversary is a *bug* (retry storm, runaway agent), not a hostile flood — so the goal is bounding accidental spend, not hardening against DoS. A token bucket allows normal bursty human use while hard-capping sustained rate.
**Advantages:** Closes the last R2.1-adjacent gap; no new dependency; deterministic to test (injectable clock); pure request-time dependency so the SSE stream is untouched.
**Trade-offs:** In-process only — like the scrape lock (D4/E5), it assumes one worker; a second process would each keep its own bucket (labelled, not silent; DB-level coordination deferred to whenever a scheduler/worker arrives, R4.1). Per-IP keying means all requests behind one NAT share a bucket, and the bucket dict is unevicted (bounded by the owner's device count at single-user scale). Not a security boundary — auth (E9) is; this is a spend guardrail.
**Verdict:** 🕐 Keep for now. Revisit (shared store, per-token quotas, or eviction) only if a second worker or remote/multi-client access appears (R5.2).

### E9. Named per-client bearer tokens + OAuth 2.1 connector auth (RA1.1 + RA1.1b — supersedes E7)

**RA1.1 (2026-07-09):** `ANTON_TOKENS="name:token,..."` replaces the single `ANTON_SECRET`. The ASGI middleware (`app/middleware/auth.py`) reads the map at `__init__` time, constant-time OR-compares (`result |= secrets.compare_digest(presented, token)`) every entry without short-circuiting, and forwards unchanged — pure ASGI so SSE + MCP streaming pass through untouched. `get_named_token(name)` re-reads `ANTON_TOKENS` on each call (not cached) for `chat_service`. The capability-URL bypass (`ANTON_CONNECTOR_TOKEN`) shipped simultaneously as a fallback path but was explicitly held dark pending the RA1.1b decision.

**RA1.1b (2026-07-09) — Path 1 chosen; capability-URL deleted:**  
The half-day timebox confirmed that `mcp[cli]` 1.28 provides complete OAuth 2.1 authorization-server plumbing (`OAuthAuthorizationServerProvider` Protocol, `create_auth_routes()` returning 4 Starlette routes including `/.well-known/oauth-authorization-server`, `/authorize`, `/token`, `/revoke`). Building the provider was a contained 5-file task, not hand-rolling OAuth from scratch — so Path 1 executed.

What shipped (RA1.1b):
- `backend/alembic/versions/0b1c2d3e4f5a_oauth_tables.py` — `oauth_auth_codes` + `oauth_tokens` tables; purely additive; reversible `downgrade`.
- `backend/app/models/models.py` — `OAuthAuthCode` + `OAuthToken` ORM classes.
- `backend/app/services/oauth.py` — `AntonOAuthProvider` (9 async methods); `verify_access_token_sync` (sync DB check for ASGI middleware); `create_auth_code` (called by login page). Token security: 256-bit random (`token_hex(32)`); stored as SHA-256 hex; access tokens 1 h TTL; refresh tokens 30 days; rotated on use. Revocation by `pair_id` (random hex linking access + refresh pair).
- `backend/app/routers/oauth.py` — `GET/POST /oauth/login`; password form (stateless — all OAuth params in hidden inputs / query string); `secrets.compare_digest` on `ANTON_LOGIN_PASSWORD`; on success writes auth code and redirects to `redirect_uri?code=...&state=...`.
- `backend/app/main.py` — `require_auth_config()` now requires only `ANTON_TOKENS`; `create_auth_routes()` wired conditionally on `ANTON_HOST_URL` (the OAuth issuer URL); `ANTON_CONNECTOR_TOKEN` removed from all config paths.
- `backend/app/middleware/auth.py` — capability-URL block deleted; `PUBLIC_PATHS` expanded to cover all OAuth protocol paths; OAuth access token fallback: when named-bearer check fails and `ANTON_HOST_URL` is set, calls `verify_access_token_sync` (sync SQLite lookup, sub-ms, acceptable under INV-9).
- `backend/tests/test_oauth.py` — 18 new tests: login form, wrong password → 401, correct password → redirect with code, code replay rejected, expired code rejected, expired/unknown token rejected, public OAuth paths, `get_client` registry.
- `ANTON_CONNECTOR_TOKEN` removed from env examples + `test_auth.py` capability-URL tests removed.

**Why:** The connector UI requires OAuth (GitHub issues #112/#411 — no bearer-header support). Capability-URL leaked into every log line (path segment = credential → RA1.3 log redaction would have been mandatory AND the gap between shipping the path and hardening logs was a window of exposure). Deleting dark code over keeping it was the right call.  
**Trade-offs:** `ANTON_TOKENS` change still requires a restart (same as E7/RA1.1). The test suite sets `ANTON_HOST_URL` in `test_oauth.py` module-level setup, so OAuth routes are wired for those tests; `test_auth.py` does not set it (keeps middleware tests focused on named-bearer behavior). SQLite sync calls in the async middleware path are acceptable under INV-9 (single-process, single-user).  
**Verdict:** ✅ Keep. Named bearer tokens (desktop/loopback/spa) + OAuth (claude.ai connector) are now the complete auth surface for RA1.

---

### C11. R3.5 notification channel deliberately deferred, not built speculatively
**Chosen (2026-07-10):** the outbound notification channel (R3.5 — email or a digest endpoint) is not built now, even though R4.2/R4.3/R4.5 all name it as a dependency. R3.1/R3.2 already ship pull-based agent output (`get_weekly_summary`, `get_deal_alerts` MCP tools, live and invocable on demand); R3.5 would only add *unprompted* delivery, and nothing yet exists that needs to push — R4 (the unattended/scheduled work) hadn't started when this was decided.
**Why:** designing a channel ahead of real usage means guessing at requirements — email vs. pull digest, trigger conditions, noise tolerance — with nothing to check the guess against. The runner's own call: build R4.1 (scheduled scraping) first, which has no R3.5 dependency, and let it surface whether unattended output actually needs pushing before designing for it.
**Advantages:** avoids building infrastructure for a need that might not materialize in the assumed shape; the eventual channel gets designed against a felt problem instead of a hypothetical one.
**Trade-offs:** R4.2, R4.3, and R4.5 stay blocked until this is revisited — a known, accepted cost, not an oversight.
**Precedent:** the same judgment as C10 (declined to normalize the chat schema — "speculative infra" at single-user scale) and A5 (typed API contract waits for "a second consumer exists," not built ahead of need).
**Verdict:** 🔁 **Retired, not merely deferred (2026-08-29).** The revisit trigger (R4.2/R4.3/R4.5 surfacing a felt "this fired and I never saw it") was reached *and answered in the negative*: RA1 shipped a working claude.ai mobile connector, which makes "unattended delivery to my phone" equivalent to "ask Claude on my phone from anywhere" — the pull tools (`get_deal_alerts`, `get_weekly_summary`, `get_race_block_context`) already deliver on that surface. The runner confirmed pull-on-mobile is sufficient and explicitly declined a push channel (email/SMS). So R3.5 is **retired**: the original push-channel design is not built, because the need it was meant to serve is met by the connector. **Revisit trigger (narrowed):** only if Anton gains other users, or a genuinely *unprompted* alert (something the runner would want to know without ever thinking to ask) becomes a felt gap — neither is true at single-user scale with a working mobile connector. Consequently R4.2 and R4.3 are re-scoped to their pull-only forms (see roadmap R4.2/R4.3, 2026-08-29) rather than waiting on a channel that won't be built.

---

### E10. SPA session-cookie auth as a third credential type (RA2.1 — extends E9)

**Chosen (2026-07-20):** the SPA authenticates with an httpOnly `anton_session` cookie issued after a password login (`POST /api/auth/session`), retiring the baked-in `spa` bearer token. This is an *addition* to E9, not a replacement — named bearer tokens (desktop/loopback) and OAuth 2.1 (the claude.ai connector) are unchanged; the auth middleware now has three branches (named-bearer → OAuth → session-cookie), checked in that order.

What shipped:
- `sessions` table (migration `1a2b3c4d5e6f`, down_revision `a2b3c4d5e6f7`); `services/sessions.py` mirrors `services/oauth.py`'s hashing discipline (256-bit id, stored SHA-256 hex, `verify_session_sync` sync DB call under INV-9). TTL `SESSION_TTL_DAYS` (14).
- `routers/session.py` (`/api/auth/session`): login (password via `secrets.compare_digest`, `login_failure_limiter` reused), logout, and a public `{authenticated}` probe. Cookie is httpOnly + Secure + SameSite=Lax + Path=/.
- `middleware/auth.py`: cookie branch + a CSRF guard that applies **only** to cookie-authenticated mutating `/api/*` requests — `Origin` must equal `ANTON_HOST_URL` (SameSite=Lax is the first line, the Origin check is defence-in-depth). Bearer/OAuth requests carry no cookie and are exempt; GET/HEAD/SSE exempt; skipped in dev when `ANTON_HOST_URL` is unset.
- Frontend drops `VITE_ANTON_SECRET` (axios `withCredentials`, `credentials:'include'` on the fetch/SSE paths), adds an AuthGate + LoginView + logout.
- `deploy/Caddyfile` serves the built SPA via `file_server` with **no basic_auth** and reverse-proxies only the enumerated backend paths.

**Why:** a public bundle must not ship a bearer secret (the RA1 non-goal). A password-login cookie keeps the secret server-side; hashing the session id keeps a DB leak from being replayable; SameSite=Lax + an Origin check covers the CSRF surface that cookies (unlike bearer headers) introduce.
**Trade-offs:** cookie auth introduces CSRF risk that bearer auth doesn't — handled with SameSite=Lax + the Origin check, and confined to cookie clients so the MCP/connector paths keep their header-only model. The CSRF Origin check is skipped in dev (no `ANTON_HOST_URL`); acceptable because dev is loopback and SameSite=Lax still applies. Single shared `ANTON_LOGIN_PASSWORD` now gates both the OAuth login page and the SPA login — one owner, one password.
**Verdict:** ✅ Keep. Completes the RA1 goal of a publicly-servable SPA with no baked credential; E9's bearer/OAuth model is preserved beneath it.

---

### E11. PWA offline READ, but writes require connectivity (RA2.2)

**Chosen (2026-08-31):** Anton ships as an installable PWA (`vite-plugin-pwa`: manifest + Workbox service worker) whose offline behaviour is deliberately *asymmetric* — **reads work offline, writes do not.** The service worker precaches the app shell and runtime-caches same-origin GET `/api/*` responses (`NetworkFirst`, excluding `/api/auth/session`); React Query is persisted to IndexedDB so a cold offline launch shows last-loaded data. Every mutating request is **rejected before it fires when offline** (an axios request-interceptor, plus an inline guard on the chat `fetch()` which bypasses axios) — no offline queue, no deferred replay.

What shipped:
- `frontend/vite.config.js` VitePWA (`registerType: 'autoUpdate'`); manifest with tokens `#0e0f11`; `navigateFallback` mirroring Caddy's `try_files` with a backend-path denylist; one `NetworkFirst` runtime-cache rule for GET `/api/*` (auth endpoint excluded).
- Icons generated by `@vite-pwa/assets-generator` (`frontend/pwa-assets.config.js`) from `public/icon.svg`; iOS meta/link tags in `index.html`.
- `frontend/src/lib/queryClient.js`: IndexedDB-persisted React Query (`idb-keyval`), 7-day `gcTime`, successful-GET-only dehydration, and `clearOfflineData()` (wipes memory + IndexedDB + the `anton-api-reads` SW cache) fired on logout / any 401.
- `frontend/src/hooks/useOnline.js` (GET `/health` real-connectivity probe) + `components/pwa/OfflineIndicator.jsx` banner.
- `services/api.js` write-guard + `hooks/useChatStream.js` inline guard; `AuthGate.jsx` enters the app optimistically on an *offline* probe failure (session cookie still on device) rather than bouncing to login.
- `deploy/Caddyfile`: `no-cache` on `sw.js`/`registerSW.js`/`workbox-*.js`, `application/manifest+json` on the manifest.

**Why:** an offline write-queue would have to replay confirmation-gated mutations (C9) that were confirmed against state which may since have changed — the exact thing that breaks the mileage ledger (INV-1) and the single-writer assumption (INV-9). Doing it correctly needs idempotency keys + replay conflict-detection + re-confirmation of stale actions; the need is also thin (the primary run-logging path is connector-mediated COROS sync, which can't be queued offline anyway). So the honest boundary is: cache reads, refuse writes, and say so in the UI.
**Amendment (2026-10-15): server unreachable while online.** A phone with signal but no Anton (deploy restart, crash) gets a 5xx from Caddy, which NetworkFirst counted as a network success — the app showed errors over a perfectly good cache, and a reload landed on the login screen because the session probe failed. Now:
- The `anton-api-reads` rule carries Workbox plugins (`vite.config.js`): `fetchDidSucceed` throws on status ≥ 500 so NetworkFirst falls back to the last cached 200; that fallback is marked `X-Anton-Cache-Fallback: 1`; with nothing cached, `handlerDidError` returns the original 5xx (kept in the plugin's per-request `state`), so the app sees the server's status, not a synthetic network error. 401 and every other 4xx pass straight through, so an expired session still reaches login.
- `AuthGate` keeps the user `authed` when the session probe fails with a 5xx or no response at all (it was offline-only); a real answer (a 4xx, or 200 `authenticated:false`) still shows login. The session endpoint stays uncached.
- `useOnline` gains a third state, `unreachable` (`/health` answered ≥ 500), and the offline banner says "Can't reach Anton — showing last synced data". api.js turns cache-fallback reads and 5xx/no-response failures into a hint event that makes `useOnline` re-probe, so the banner appears mid-session, not only on resume; while it shows, `/health` is re-probed every 30 s so it clears on its own.
- Writes are unchanged: still online-only and never queued. `online` keeps meaning network connectivity, so write controls stay enabled while the server is down — a write then fails and toasts, as a flaky connection always has.
**Accepted cost:** a genuine backend 500 on a read that has a cached copy now serves the stale copy instead of the error. The banner shows only if `/health` also fails, so a single broken endpoint can hide behind its cache until the next deploy fixes it — the server log still records it.
**Trade-offs:** the runner cannot log a run with no signal — accepted, and made explicit in the UI so it reads as intentional, not broken. `autoUpdate` can in principle refresh the SW mid-session; acceptable for a single-user app (revisit if it causes a mid-session reload). Auth caching risk (cached personal data surviving a logout on a shared/lost device) is handled by `clearOfflineData()` + never caching the session probe.
**Reversal candidate:** the offline WRITE-QUEUE is a separate, gated R5.x item — build only on a felt "I needed to log off-grid and couldn't" need. Doing it correctly needs: **idempotency keys** on every mutation (a replay must never double-apply — critical for the mileage ledger); **conflict detection on replay** (the shoe may have been retired, or the same run synced from COROS meanwhile); and **re-confirmation of stale queued actions** (C9 can't be met by a confirmation made against state that no longer holds). The need is thin: COROS sync is the main logging path and runs server-side, so only a manual log with no signal would use it.
**Verdict:** ✅ Keep. Makes the SPA feel like an app and useful with no signal without touching any invariant; it's also the honest test of whether R5.1 (native) is ever needed.

### E12. Scrape schedule is DB-configurable with an env fallback, applied at runtime (#7 — extends R4.1)

**Chosen (2026-09-04):** the nightly scrape schedule (R4.1) became editable from the Settings UI. Config now resolves with precedence **DB (`AppSettings`) → env (`SCRAPE_SCHEDULE_*`) → hardcoded default**, *per field*. `PUT /api/admin/schedule` persists the two keys and then reschedules the **live** APScheduler job in-process (`apply_config`) — no restart. The env vars are deliberately **kept as a working fallback**, not removed: the schedule can still be governed (or disabled) from the server if the DB/UI is ever wedged. A DB row simply doesn't exist until the first save.

Supporting choices:
- **Cron is the single storage format.** The UI offers a friendlier time picker on top, but only the crontab string is persisted (`scrape_schedule_cron`); the daily picker generates `M H * * *` and anything else uses the raw-cron advanced field.
- **Validate before store.** `schedule.validate_cron` (wrapping `CronTrigger.from_crontab`) gates the write schema → a bad expression is a 422 and never reaches storage. A stored-but-unparseable cron would let the job silently fail to register — the exact failure this prevents.
- **No confirmation gate.** C9 governs destructive/data mutations; a schedule change is reversible config. The response surfaces the resulting next-run time instead of gating.
- **One apply path.** Boot (`start(db)`) and runtime edits both go through `apply_config`, and `get_status` reports `applied_cron` (from the live job's trigger) alongside the resolved `cron`, so a config/job divergence is visible rather than silent.

**Why runtime-apply is safe:** the scheduler is an in-process singleton and INV-9 guarantees exactly one process, so mutating the live job affects the only scheduler that exists. Restart-to-apply would mean SSHing into the server just to change a scrape time.
**Trade-offs:** DB-over-env means the env var can look ignored once a row exists (documented; `source` in the status response makes provenance visible). The whole design still rests on INV-9 — if multi-worker is ever introduced, per-process schedulers would each read the same DB config but hold independent jobs (redesign alongside D4/E8).
**Verdict:** ✅ Keep. Removes the last "edit .env + restart" chore from the deal-freshness loop without weakening validation or the single-process guarantees.

### E13. Standalone-iOS safe-area top inset + fixed app shell with an internal-scroll `<main>` (RA2.2 R5.2 — corrects R5.1's header handling)

**Chosen (2026-09-10):** the mobile app shell is a **fixed-height flex column** (`flex h-[100dvh] flex-col`) whose header and offline banner are **static `shrink-0` children outside the scroll region**, and whose `<main>` is the **single scroll container** for every route (`min-h-0 flex-1 overflow-y-auto`). Two coupled fixes to two real-phone bugs:
- **Top safe-area inset (1a).** `index.html` sets `apple-mobile-web-app-status-bar-style="black-translucent"` with `viewport-fit=cover`. Under iOS standalone that means *paint web content under the status bar; the app must inset the top itself via `env(safe-area-inset-top)`.* Nothing did — so the `h-16` header rendered at `y=0` with ~50px behind the Dynamic Island on every route (the "header missing/unreachable" report). Fix: `pt-[env(safe-area-inset-top)]` on the shell wrapper (both banner and header clear the notch). The bottom inset was already handled on `<main>` (`env(safe-area-inset-bottom)` for FAB/home-indicator clearance) — this makes the top symmetric. A **no-op wherever the inset is 0** (desktop browsers, non-notched devices), so it's safe everywhere.
- **Fixed shell over document-scroll + `sticky` header (1b).** R5.1 kept a `min-h-[100dvh]` document-scroll column with a `sticky top-0` header and a `h-[calc(100dvh-4rem)]` special-case height for the full-bleed chat route. `position: sticky` inside a scrolling flex column **intermittently fails in iOS standalone mode** (the header scrolls off), which is the fragile path this replaces. Moving the header *out of* the scroll container makes it structurally unable to scroll away — no `sticky` needed. It also collapses the full-bleed special case: with an internal-scroll `<main>`, the `/assistant` branch is just `flex-1 min-h-0` and `ChatPage`'s own `h-full` fills it; the `h-[calc(100dvh-4rem)] md:h-[100dvh]` magic (a symptom of the document-scroll approach) is gone.

**Why:** `black-translucent` is an explicit contract that the app owns the top inset; leaving it unhandled is a latent bug that only manifests on an installed standalone launch (never in the browser, never in Chromium emulation — which reports `env(safe-area-inset-*)` as 0). And a scroll-owning `<main>` is the robust way to pin chrome on iOS, versus `sticky`, which the platform honours inconsistently in standalone PWAs.
**Trade-offs:** making `<main>` the scroll container moves where any in-page `position: sticky` resolves (now relative to `main`, not the viewport) — audited: only `Layout.jsx` used `sticky` (grep clean across `pages/`), so nothing depended on viewport-sticky. The mobile slide-down menu is now a static `shrink-0` sibling above `<main>` (was `sticky top-16`); since main scrolls internally the menu is never pushed off or scrolled away.
**Verification limit:** Chromium (Playwright / the in-app browser) reports `env(safe-area-inset-*)` as 0, so automated tooling can confirm the **fixed-shell structure (1b)**, the 2-up grid, and zero horizontal overflow, but **cannot** confirm the **top-inset (1a)** — that is a by-hand check on the installed iOS home-screen app after deploy (remove + re-add the PWA so a stale service worker / cached shell doesn't mask it).
**Verdict:** ✅ Keep. Corrects R5.1 (which is now superseded on the header point): the header can no longer scroll off, and content no longer hides under the status bar.

---

### E14. Mobile primary nav is a bottom tab bar; the shell follows the iOS keyboard via `visualViewport` (UI pass 2026-10-08 — extends E13)

**Chosen (2026-10-08):**
- **Tab bar.** Below `md`, primary navigation is a five-tab bottom bar (Home · Training · Shoes · Deals · Anton). It replaces the hamburger + slide-down menu and the Son of Anton FAB on phones. Settings stays plumbing: a gear in the mobile top bar, Sign out on the Settings page.
- **Static, not fixed.** The bar is a static `shrink-0` child of E13's fixed shell, below `<main>`, not `position: fixed`. So it owns the bottom safe-area inset and pages need no clearance padding.
- **Keyboard-aware shell.** While the iOS keyboard is up, `useKeyboardViewport` sets `--app-height` on `<html>` to `visualViewport.height` (the shell is `h-[var(--app-height,100dvh)]`), adds `html.keyboard-open` (the tab bar hides) and pins scroll at 0. Android gets `interactive-widget=resizes-content` instead.
- **One bar in chat.** The chat route hides the mobile top bar; its own 52px header replaces it.

**Why:**
- The PWA is used one-handed after runs, and five destinations fit thumb reach better than a top hamburger.
- iOS doesn't shrink `100dvh` for the keyboard: it pans the page, which pushed E13's fixed header off-screen and floated the chat composer. `visualViewport` is the only API that reports the space actually left.
- A static bar can't overlap content, unlike the FAB's `pb-24` clearance pattern.

**Trade-offs:**
- The 150px threshold for "keyboard open" is a heuristic, and pinch-zoom is excluded via `vv.scale`.
- Five tabs at 380px leave ~76px each, so "Son of Anton" shortens to "Anton".
- Settings is one tap further on mobile (a gear, not a menu row).

**Verification limit:** as with E13, Chromium can't emulate the iOS keyboard or the safe-area insets. The keyboard path is a by-hand check on the installed iPhone PWA.
**Verdict:** ✅ Keep.


### E15. CI: GitHub Actions runs the backend suite and `vite build` on every PR and push to `main` (2026-10-09)

**Chosen (2026-10-09):** `.github/workflows/ci.yml`, two parallel jobs:
- **`backend (pytest)`**: Python 3.11 (the Dockerfile's version, not the laptop venv's 3.10), `pip install -r requirements.txt`, `pytest -q`. No `backend/.env`, no secrets, no `playwright install` (no test launches a browser).
- **`frontend (vite build)`**: Node 20, `npm ci`, `npm run build`. No `npm run lint`: the script exists, but ESLint isn't installed or configured.
- **No path filters**, so both jobs can be required status checks without leaving docs-only PRs pending forever. A full run takes about a minute.
- **Tests are hermetic about import-time env.** `main.py` reads `ANTON_HOST_URL` once, at import, to decide whether the OAuth routes exist. `test_auth` imports the app before `test_oauth` sets the variable, so without a local `.env` two OAuth tests failed. `tests/conftest.py` now sets the OAuth env before anything is imported. The CI workflow carries no env workaround.

**Why:**
- Until now "the suite is green" was something a session reported about itself. CI makes it a fact attached to each PR, checked on a clean machine.
- The clean runner immediately found a test-order dependency that every local run had hidden.
- It is the test half of RA3 (push-to-deploy) and answers RA3's D4 question (does the suite run on a clean `ubuntu-latest` runner?), without committing to automated deploys.

**Trade-offs:**
- CI covers only what a machine can check. CLAUDE.md §10's "0 console errors + desktop/380 px visual pass" stays manual.
- No coverage, lint or migration-against-real-DB checks. Add each when it is wanted, not speculatively (§12).
- Making the checks **required** on `main` is a repository setting (Settings → Branches), not code. It is a human step and isn't enforced by anything in the repo.

**Verdict:** ✅ Keep.

### E16. Training section layout is a server-side UI preference with no MCP counterpart (PWA UI pass, 2026-10-09)

**Chosen:**
- The Training page's section order and hidden set live in `app_settings` (`training_layout`, JSON) behind `PUT /api/preferences/training-layout`. They're read with `GET /api/preferences`.
- `TRAINING_SECTIONS` in `services/settings.py` is the closed id set and the default order; the frontend's `lib/trainingLayout.js` mirrors it.
- Writes are strict (unknown or duplicate ids, or everything hidden → 422). Reads are lenient: corrupt data → the default, and missing ids are appended so a new section always shows.

**Why:**
- The runner uses the PWA and the laptop, and expects the same layout on both. Browser storage would split per device.
- **Exception to REST/MCP parity (CLAUDE.md §4.2), deliberately:** this is presentation state for one page. No assistant question needs it, and an MCP tool would only add surface.

**Trade-offs:** the id list exists twice, backend and frontend, and the two must be kept in step. The server validates, so drift shows up as a 422, never as silent corruption.
**Verdict:** ❌ Superseded by E25 (2026-10-20). The frontend stopped using the layout in R10.6; the backend pieces were deleted in R10.7.
---

### E17. MCP payloads render through the REST response schemas; deals keep a flat MCP projection (§7 debt phase, 2026-10-10)

**Chosen:**
- MCP owned shoes, runs, notes and watchlist entries are `OwnedShoeResponse` (after `rotation.attach_computed_fields[_bulk]`), `ShoeRunResponse`, `ShoeNoteResponse` and `WatchlistItem`, dumped with `model_dump(mode="json")` by the helpers in `mcp_server/_shared.py`. `tests/test_mcp_parity.py` pins MCP == REST.
- `_deal_to_dict` stays hand-written: a flat brand/model/retailer-name row reads better for an LLM than `DealResponse`'s nested shoe and retailer.
- `mcp_server/` and `models/schemas/` are packages split by domain; `app.mcp_server` and `app.models.schemas` re-export everything.

**Why:** the hand-written MCP dicts were a second rendering of the same aggregates, kept in step by hand (CLAUDE.md §2.1 "correct numbers, once").

**Trade-offs:** MCP payloads grew (superset keys such as `created_at`, `review_draft`). The deal projection is still two renderings; its docstring says to add new deal fields in both places.
**Verdict:** ✅ Keep.
---

### E18. "Signal" design system: the runner's template is the visual source of truth (redesign, 2026-10-15)

**Chosen:**
- The look is extracted from `frontend/template/redesign-template.html`: ink ground, one signal-blue accent, Bricolage Grotesque light display, Hanken Grotesk body, IBM Plex Mono for data. Panels glow from behind the top edge, and the primary action is a "lit" pill. Tokens live in `index.css`; components keep using them through Tailwind (`token()` colour-mix helper, unchanged).
- Colour jobs are strict. Signal blue is for actions, links, active nav and chart lines. Green, amber and red are only for ok, warn and alert. Strava orange is the one third-party exception.
- Navigation does not change: the sidebar and the phone tab bar stay (E14). The template's full-screen menu was offered and declined.
- Effects are "signature moments" only. The WebGL iridescence runs only behind Home's header band, with a CSS fallback, phone DPR and fps caps, an off-screen pause and a reduced-motion still frame. A pulse means live activity, never decoration.
- House rules: no eyebrow kicker above a heading; no nested cards inside panels (use hairline-divided rows); no hex in components.

**Why:** the runner asked for the template's design language across the app with every route, behaviour and number preserved. Keeping the change at the token and primitive layer, plus one sweep, made that possible without touching data flow.

**Trade-offs:**
- The shader tint can't read CSS tokens, so it is hard-coded in `Iridescence.jsx` (commented).
- Grain uses normal blending, not the template's overlay, because overlay disappears on near-black.
- Product photos keep a near-white backdrop, the one light surface in a dark system.
- The design record files (`DESIGN.md`, `PRODUCT.md`, `.impeccable/`) are not committed, per the runner's 2026-10-09 request (`5ae53bb`). This entry and the `index.css` comments are the record.

**Verdict:** 🔁 **Superseded by E22 (2026-10-17).** The palette, type and panel look above are replaced by Horizon. The text is kept as the history of the redesign. It had superseded the unnamed-in-this-file "Velocity" look (green accent, Archivo heavy display).

### E19. Light theme as a per-device, token-only variant of Signal; dark stays the default (2026-10-15 — extends E18)

**Chosen:**
- `:root[data-theme='light']` in `index.css` redefines every token. Layout, type, radii and motion are unchanged. On paper the white panels sit *above* the ground (lift); in dark they sink *below* the ink. Signal blue deepens to `--signal-deep` (#2b56c9), and the status and chart hues darken, so text clears 4.5:1 on white.
- Component colours that used to be literals are now tokens: panel glow, drop shadows, glass bars, scrims, stripes, scrollbar, selection, grain opacity and the Home shader's blend and strength. The hero blends with `multiply` in light because `screen` vanishes on white.
- The toggle is a row in the sidebar footer and a sun/moon icon in the phone header (`hooks/useTheme.js`). The preference is stored in `localStorage` (`lib/theme.js`). An inline script in `index.html` applies it before first paint, so the page never flashes dark first.
- There is no "follow system" mode. The runner asked for dark by default with a manual switch.

**Why:** the runner wants to read in daylight sometimes without losing the Signal look. Doing it entirely at the token layer means no component forks.

**Trade-offs:**
- The preference is per device, not server-side (unlike E16's layout preference). It's a viewing convenience, and the boot script has to read it synchronously.
- The installed iOS app reads the status-bar style only at launch, so after a theme change it needs a cold start for status-bar text to be readable. Not verified on a device.
- The manifest `theme_color` stays dark: it's static and only shapes the splash screen.
- `--iridescence-*` and the shader tint are retuned by hand; nothing checks them automatically.

**Verdict:** ✅ Keep. Since E22 the light variant re-tones Horizon's daylight palette; the mechanism is unchanged.

---

### E27. MCP read tools default to brief LLM projections; `detail=True` returns the REST record; lists are paged (R14, 2026-11-01)

**Chosen:**
- Every MCP read tool or resource that carries owned shoes, runs, watchlist entries, scrape health or deals returns a brief LLM projection by default. The builders sit in `mcp_server/_shared.py` beside the existing ones: `_owned_shoe_brief`, `_shoe_run_brief`, `_watchlist_brief`, `_scrape_health_brief`, `_deal_brief`. The R14 follow-up adds `_tracked_shoe_brief`, `_price_record_brief`, `_coupon_opportunities_brief`, `_rotation_insights_brief` and `_race_block_brief` beside them.
- `detail=True` returns the full record: the REST schema for owned shoes, runs, notes and watchlist entries, and the flat `_deal_to_dict` for deals.
- Lists are paged or capped. `get_shoe_runs` takes `limit` and `offset` (max 200) and returns `has_more`. `get_watchlist` returns `{"entries", "total", "has_more"}`. `shoes://owned/{id}/runs` embeds the newest 50, and `shoes://deals/{brand}` is capped at 50; both carry a footer that points at the paged tool.
- REST schemas are unchanged. REST and `detail=True` return the same record, so REST/MCP parity stays capability parity: every REST field is still reachable from MCP, just not by default.
- Measure first. A tool or resource is a candidate for a brief projection when `backend/scripts/mcp_payload_sizes.py` shows it over about 1,500 tokens (characters ÷ 4) on a DB copy.
- To apply this to the next tool: add a brief builder in `_shared.py`, add `detail: bool = False`, keep the REST schema as the `detail=True` path, add a test in `tests/test_mcp_projections.py`, and record a before/after row from the script.

**Why:** read results go straight into the client's context and are paid on every call. Before R14 `get_watchlist` returned about 24,239 tokens, and `shoes://rotation` and `shoes://deals/active` are read into Son of Anton's system prompt. Retired shoes were 43.9% of the owned-shoe payload (T0 measurement), and the full run history was returned whole.

**Advantages:** measured defaults are about 600 to 4,100 tokens, down from as much as 25,000. The full record is one flag away, and each projection is the single place that decides what a client sees.

**Trade-offs and known limits:**
- A brief drops fields on purpose. Check the field list in `_shared.py` before a question depends on a field a brief lacks. `include_retired` was left out because retired shoes did not dominate the payload (43.9%).
- `get_watchlist` changes shape with `detail`: the brief is a dict with `entries`, and `detail=True` is the old plain list. A client must read `["entries"]` by default.
- `get_deals` stays a plain list without `total` or `has_more`: it was already bounded, and `list_deals` has no count seam.
- `get_block_comparison` stays full by default (R14 follow-up). The claude.ai Training dashboard reads its fields live with no `detail` argument, so a brief default would break that page. A client that reads a tool as a data source counts as a consumer: check dashboards before trimming a tool.
- `get_shoes` carries `is_active` only with `is_active=None`, so its key set depends on the filter.
- Not verified against the claude.ai or Claude Desktop clients; the new shapes were checked in-process and through Son of Anton only.

**Verdict:** 🔁 Provisional until the claude.ai and Claude Desktop clients have been checked against the new shapes after deploy.

---

### E26. Verification hooks are local and silent on success; CI stays authoritative (R13, 2026-10-31)

**Chosen:**
- The hooks are committed in `.claude/settings.json` with scripts in `.claude/hooks/`, so every session and worktree gets them. They run affected tests after each edit, guard the live DB, migrations and pins, and gate Stop and SubagentStop.
- A passing check prints nothing. A failure shows only the tail of the output.
- Stop runs the affected tests. It runs the full suite only when a core file changed (`models/models.py`, `database.py`, `tests/conftest.py`, `requirements.txt`, `alembic/**`). The full suite otherwise stays with session wrap-up and CI.
- The count guard uses `pytest --collect-only` (about 9 s, whole suite), not the `N passed` line, because an affected run reports only a subset. The baseline is per branch.
- `stop_hook_active` alone does not stand the gate down, or a fix after a block would go unverified. The stand-down limbs are a per-tree fail counter (2) and a consecutive cap (4).
- Stop stands down silently while `background_tasks` holds a subagent, so an orchestrator paused with workers mid-edit is not tested on a half-changed tree.

**Why:** the orchestrator spent tokens reasoning about whether code runs, which a machine can answer for free. The full suite (54–68 s here at T0) straddles a one-minute Stop budget, so Stop takes the affected set and the full run stays with wrap-up and CI.

**Advantages:** no context cost on a pass. `test_claude_hooks.py` (63 tests, run in CI) proves the guards and the loop guard with real git, so the hooks cannot rot silently.

**Trade-offs and known limits:**
- `affected_tests` follows imports in test files only. A test that reaches a module only through HTTP is not selected (a `coros_inbox` change does not select `test_coros_connection.py`); CI catches those.
- Parallel subagents' SubagentStop gates see each other's edits. The loop guard bounds this, not removes it.
- `background_tasks` comes from the hook docs and has not yet been seen in a live session.
- The hook tests use real git and add 8–13 s to the local run (79 s total after the change).

**Verdict:** 🔁 Provisional. Stop and SubagentStop have fired live and passed silently; PreToolUse, PostToolUse, the `asyncRewake` wake and a real block have not been seen live.

---

### E25. The Training page is three fixed tabs; the section Customize is retired (2026-10-20 — supersedes E16)

**Chosen:**
- `/training` has three tabs, held in the URL (`?tab=races`, `?tab=activities`; Overview carries no param, an unknown value falls back to Overview):
  - **Overview** follows the claude.ai Training dashboard's first page: Now strip, Volume (stat row + chart with its own date range, default 1y), then Fitness and Records side by side.
  - **Races**: Planned races and Predictions side by side, then Race blocks full width.
  - **Activities**: the run list with its own date range (default 1y), shoe and distance filters.
- Each tab is a page-local component, so a tab's queries run only while it is shown.
- The layout is fixed. The reorder/hide dialog, `lib/trainingLayout.js` and `useUpdateTrainingLayout` are deleted from the frontend.

**Why:** with eight sections in one scroll the page was too busy (runner, 2026-10-20). The dashboard's grouping already read well, so the app adopts it. With three short tabs, a reorder control has little left to do.

**Trade-offs:**
- The backend `training_layout` setting, `PUT /api/preferences/training-layout`, `TRAINING_SECTIONS` and their tests were deleted in R10.7 (2026-10-20). A stored `training_layout` row may remain in `app_settings`; nothing reads it.
- The Volume chart and the activities list no longer share one range. They are set separately.

**Verdict:** ✅ Keep.

---

### E24. The race-block class choice is per device; the section is full-width (R10.4, 2026-10-20)

**Chosen:**
- The Marathon/Half/10k switch on `RaceBlocksCard` is stored in `localStorage` (`anton.raceBlocks.class`, read and written inside try/catch), not in the server-side training layout preference.
- `blocks` is a **full-width** Training section, not a 2-up card, because the weekly-km chart and the side-by-side table need the width.

**Why:** the class is a view toggle, like the theme; a server round trip per tap isn't worth it, and nothing server-side reads it. The chart has up to six lines with end labels, and the table has up to nine columns, so a half-width card would not fit either on desktop.

**Trade-offs:**
- The class can differ between phone and desktop, while the section order and hidden state are synced across devices through the layout preference.
- In the default order, Races now sits alone on its row on desktop, because cards pair only when adjacent. The runner can reorder in Customize. *(Moot since E25: Race blocks lives on the Races tab, and the layout is fixed.)*

**Verdict:** ✅ Keep.

---

### E23. Savanna header replaces the black hole (2026-10-17 — amends E22)

**Chosen:**
- Every page-header band's backdrop is now a Maasai savanna at the horizon (`components/layout/SavannaHeader.jsx`), recomposed in SVG and CSS from `frontend/template/maasai-template.html`. That is INSTALANDING.AI's "Maasai-Inspired Event Landing Page" (MIT), whose hero recreates the Rive Marketplace "Maasai-Inspired Event Hero Banner Concept". The credit stays in the component. `EventHorizon.jsx` is deleted.
- It is a recomposition, not a crop. The template is a 1672×940 stage and the band is a wide strip, so the layers are sized to the band:
  - a sky gradient;
  - a low sun with a glow, at 74%;
  - drifting clouds;
  - the template's ridges and ground, stretched across the bottom of the band;
  - three acacias;
  - a small bird flock;
  - the warriors standing on the ground line;
  - a scrim on the left, so the title and the meta line keep their contrast.
- **Warriors:** four between the title and the actions from `sm` up. On phones, two stand in whatever space is left between the title and the action buttons (`SavannaWarriorsInline`), and are clipped rather than drawn over either.
- **Dropped from the template:** the MAASAI word, reeds, grass, grain, parallax and the frieze.
- **Theming by tokens only:** every scene colour is a `--sv-*` token, defined for both themes.
  - Dark is "night": a warm-black sky, a Horizon Amber sun and dark ridges.
  - Light is "dusk", close to the template.
  - The warriors keep their own fills. Dark only dims them a little (`--sv-warrior-filter`).
  - The theme toggle repaints the scene with no React state.
- **Calm motion:**
  - The sun pulses, and the clouds and the flock drift.
  - The template's adumu leap (Web Animations) plays once per app load, left to right, and when a warrior is tapped. The lift is scaled down to stay inside the band.
  - There are no ambient leaps.
  - Reduced motion stops the loops and the load leap; a tap still plays one leap.
  - The warriors are a decorative easter egg: buttons kept out of the tab order, inside an `aria-hidden` backdrop.

**Why:** the black hole was a night object. It did not render at all in the daylight theme, and on phones it ran a cut-down ray-march at reduced quality. The savanna is a few kilobytes of SVG and CSS that is sharp at any size, works in both themes, and costs no GPU budget.

**Alternatives considered:**
- Keep the black hole and add a daylight variant. Rejected: an accretion disc on paper reads as a stain, and the phone cost stays.
- Crop the template stage as one SVG. Rejected: at band height the warriors are either too small or cut off.

**Trade-offs:**
- The Maasai and the adumu are a real people and a real ceremony. They are drawn as the template draws them, with no gimmicks, and the credit is kept.
- `--sv-*` colours are tuned by eye, and nothing checks them automatically.

**Verdict:** ✅ Keep.

---

### E22. "Horizon" design system replaces Signal (2026-10-17 — supersedes E18 and E21; keeps E19's mechanism)

**Chosen:**
- The runner did not take to Signal's cool blue-on-slate look. A new template, `frontend/template/redesign-template.html` (an "Event Horizon" landing page, MIT, fictional brand), is the visual source of truth. Only its visual language is taken. Routes, content, logic and app architecture are unchanged.
- Dark is the default. The ground is warm black (`#070605` in the template, lifted to `#141210`, see below), panels `#1a1714`, ink `#efebe2`. There is one accent, amber `#ffb45e`, used for actions, links, active nav and chart lines. The filled primary button is `--lit`. Ice blue `#a9caff` (`--ice`) is for secondary readouts and the first chart series. Amber is left out of retailer series, because it is the accent and the Target line.
- Status colours are ok `#8be0a4`, warn `#f2d16b` and alert `#ff6f61`. Warn moved off amber, which is now the accent. Hairlines are warm alpha.
- Light ("Horizon, daylight") stays the per-device option. It uses paper `#f4f1ea`, cards `#fffdf8`, ink `#1a1712`, and a deeper accent `#9a5200` for 4.5:1 text. The E19 mechanism is unchanged.
- Token names are kept (`--signal-deep`, `--signal-16`, `--panel-glow*`), so no call site changed. "Signal" in a token name now means "the accent". New tokens: `--ice`, `--lit*`, and the panel set (`--panel-fill`, `--mesh-ink`, `--mesh-1..3`, `--panel-inset*`, `--rim-a/b`, `--sweep`, `--sweep-hot`, `--panel-text-shadow`).
- Type: Archivo for body and UI, and page titles at 800 uppercase. Archivo Narrow 700 uppercase is the display voice for card titles, dialog titles and stat figures. JetBrains Mono is for labels, nav, buttons, tags and figure meta. This replaces Bricolage Grotesque, Hanken Grotesk and IBM Plex Mono.
- `.panel` is the template's "signature glass": a warm six-radial mesh, an inset bottom glow, a deep shadow and a 1px gradient rim. The amber light that sweeps the rim runs only on `.panel-sweep` (the login card), and on hover for hover-capable pointers. `.panel-interactive` gives clickable cards the hover lift. Panels have no `backdrop-filter`.
- Buttons have a 10px radius and mono uppercase labels. Default is filled amber with a bloom. Outline is amber-edged. Secondary is ghost glass. Inputs have a 10px radius; focus shows an amber border and no ring glow.
- The sidebar and the phone tab bar use mono uppercase labels. The active item is marked by a glowing amber dot, not a raised pill. The brand is a mono "ANTON" wordmark beside the mark.
- Motion: `rise` on page titles, a `latido` pulse on live dots, and the rim sweep as above. All motion stops under `prefers-reduced-motion`. The header band's background was the template's black hole, superseded by the savanna in E23 (`components/layout/EventHorizon.jsx`, replacing `Iridescence.jsx`): the template's `FRAG_SIM` ray-march ported to one raw-WebGL pass (no three.js, no bloom passes; the composite grade is applied inline), framed right of the title and cropped by the band. It keeps the old effect's phone budget (90 steps and 0.75 scale on touch, ~30 fps, pause off-screen or hidden, adaptive step-down then freeze if under 28 fps, one still frame under reduced motion). It does not render in the daylight theme, where only the CSS glow shows. Each mount creates its own canvas, because React StrictMode's dev remount otherwise reuses a context the cleanup already lost.
- The app icons change too, unlike E21, because the brand colour itself changed. `theme-color`, `lib/theme.js`, `public/theme-boot.js` and the manifest use `#070605` (dark) and `#f4f1ea` (light). The favicon, icon and six generated PNG/ICO files are re-toned to amber on warm black.
- Same day, the runner found the near-black a touch too dark, so the dark ground was lifted about 7% in lightness with the same warm hue: ground `#070605` → `#141210`, panels `#0e0b09` → `#1a1714`, surface `#16120e` → `#221e1a`, rails `#0a0907` → `#161411`, and the panel mesh base to `rgba(26,23,20,…)`. `--faint` moves to `#908b80` to keep 4.5:1 on the lighter surface. `theme-color` and the manifest follow; the icons keep the template ink because they are brand marks.

**Why:** the runner wanted the new template's look across the app, not a retune of Signal's palette. The change sits mostly at the token and primitive layer, so no data flow or route changed.

**Alternatives considered:**
- Keep Signal and re-tone it. Rejected: the runner wanted the template's look, not a palette tweak.
- Run the rim sweep on every panel, as the template does. Rejected: a data page has dozens of panels, and constant repaint drains the phone.

**Trade-offs:**
- Only the login card and hovered panels have the animated rim. Other panels are static.
- An installed iOS PWA keeps the old icon and splash until it is reinstalled. Not verified on an installed iPhone.
- Stat figures are sized per breakpoint. The bold narrow face is wider, so review found "3642.9km" truncated at 1024 px, and Training figures were reduced at sm and lg.
- Light is re-toned by hand. Nothing checks its contrast automatically.
- The frontend has no working ESLint config, so `npm run lint` was not run.

**Verdict:** ✅ Keep.

---

### E21. Dark theme lifted from near-black to a dim slate (2026-10-16 — amends E18/E19)

**Chosen:** the dark `:root` tokens in `index.css` move up one step and keep the Signal hue family and depth order: panels below the ground, surfaces and popovers above it. Ground `#070a13` → `#131a29`, panels and rails `#05070d` → `#0f1522`, surface/muted/popover `#0c1121` → `#1a2131`, raised control fill `#121933` → `#222b44`. Secondary text is re-checked against the lighter surfaces: `--muted-foreground` → `#8d94ad` (5.3:1 on surface) and `--faint` → `#868da7` (4.9:1). The panel glow, the drop-shadow strength and the grain are softened to match. Browser-chrome colours (`theme-color` meta, `lib/theme.js`, the PWA manifest) follow the new ground. The app icons keep the original ink because they are brand marks, not UI.

**Why:** after a few days on the redesign, the runner found the template's near-black too dark to live with. The light theme (E19) answers daylight viewing, not this. A palette lift costs one token block, whereas a reskin would re-verify every page.

**Alternatives considered:** a third "dim" theme beside dark and light. Rejected for now: it adds a three-way toggle to keep a look the runner wants to leave. If the original ink is ever missed, it can come back as that third option from this entry's old values.

**Verdict:** 🔁 **Superseded by E22 (2026-10-17).** The slate lift was built on `dark-lift` and never merged to main. Horizon replaces it.

---

### E20. The first public data surface: one allowlisted path, a route-coverage ratchet, and sign-out-everywhere (R9, 2026-10-15 — extends E9/E10)

**Chosen:**
- **Exactly one public data path.** `GET /api/public/deals` (`routers/public.py`) is added to `PUBLIC_PATHS` as that exact string — no prefix match, so nothing else under `/api/public` is public. Everything else stays behind the E9/E10 credentials. It is a plain read: no query parameters, no scrape or sync work, `Cache-Control: public, max-age=300`, per-IP `public_limiter` (60/min, `PUBLIC_RATE_LIMIT_*`).
- **The payload is a field allowlist, never `from_attributes`.** `PublicDeal` is built field by field in `deals.list_public_deals`, a projection over the existing deal list (one computation, CLAUDE.md §6). A new column on `Shoe`, `Deal` or `Retailer` therefore cannot reach the public by accident; it has to be added to the schema on purpose. `tests/test_public_deals.py` seeds `notes`, `target_price` and a preferred size and asserts none of them appear anywhere in the body.
- **The route-coverage test is the ratchet.** `tests/test_public_surface.py` pins `PUBLIC_PATHS` to a literal set and walks every registered route (API, plain, the `/mcp` mount, OAuth) asserting a logged-out request gets 401. Adding a public path, or a route that forgets the gate, now fails a test. Friction by design: it shows up in the PR diff. Recorded as INV-10 in CLAUDE.md §14. The same task capped `KeyedRateLimiter` (`max_keys`, default 10 000, `RATE_LIMIT_MAX_KEYS`): when full it evicts only buckets that have refilled to capacity, which are indistinguishable from fresh ones, so a throttled IP is never reset. It is a soft cap: if every bucket is mid-throttle, the new key is admitted over the cap (logged as a WARNING) rather than forgetting a throttled key.
- **Sign out everywhere ends sessions and OAuth tokens, not bearers.** `services/auth_admin.py` deletes all `sessions` rows, all OAuth access/refresh tokens and pending auth codes. Named bearer tokens (`ANTON_TOKENS`: Desktop, loopback) don't come from the password and rotate through env as before. Reach: `POST /api/auth/sign-out-everywhere`, `GET /api/auth/security` (counts only), the Settings → Security card, and the CLI `python -m app.scripts.sign_out_everywhere` for use over SSH.
- **Deliberate exception to REST/MCP parity (CLAUDE.md §4.2).** Sign out everywhere has no MCP tool. Auth administration is not an AI-callable capability, and an LLM (or anything holding a connector token) being able to end the owner's sessions or the connector itself is the wrong direction for the trust model. Same family as E16's exception.
- **A password change purges automatically.** At boot (lifespan, after migrations) `check_password_rotation` compares a scrypt fingerprint of `ANTON_LOGIN_PASSWORD` with `AppSettings["login_password_fingerprint"]`. Mismatch, or a stored value that doesn't parse, counts as a change: sign out everywhere, store the new fingerprint, log a WARNING. First boot with nothing stored: store it, don't purge.
- **The password stays in env (v1).** One owner for the secret, as in E10.
- **A global login-failure ceiling.** On top of the per-IP limiter, both password endpoints (`POST /api/auth/session` and `/oauth/login`) share a ceiling of 50 wrong passwords per hour across all IPs (`LOGIN_GLOBAL_FAILURE_LIMIT_PER_HOUR`). Only wrong passwords spend it.

**Why:** the runner wants to share a link to the deals page with the run club. That moves Anton from "public host, bots probe it" to "a known URL that will be forwarded and poked at by curious people", so the gate had to become a checked property rather than a belief, the public payload had to be incapable of leaking personal fields, and a leaked password or lost phone needed a one-step answer. Today logout only ended the current device, and someone who knew the password could also hold OAuth tokens that survive a session wipe.

**Alternatives considered:**
- *Hashed password in the DB with "change password" in Settings (requires the current password).* Rejected for v1: with the password in env, a stolen session can never change it and lock the owner out. The cost is that changing it needs SSH and a recreate. Revisit only if changing it from the phone becomes a felt need.
- *Plain SHA-256 for the fingerprint.* Rejected: the DB is replicated to B2 by Litestream, and a fast hash of a passphrase sitting in a backup is crackable offline. scrypt (stdlib, random salt, N=2^14) makes that slow. The fingerprint is a change detector, never used to authenticate a login.
- *`from_attributes` on a trimmed ORM response.* Rejected: allowlists fail closed, denylists fail open.

**Trade-offs:**
- The global ceiling is soft: each login peeks at it before the password check and spends a token only on a wrong password, so a burst of concurrent wrong guesses can overshoot slightly. And an attacker can lock the login form for up to an hour. Accepted: existing sessions (14 days), the Desktop bearer and the connector keep working.
- A device that is offline keeps showing cached reads until it next reaches the server (then 401, then wipe). Same as E11.
- The `sessions`, OAuth and limiter state are in-process or single-DB, so INV-9 (one worker) still holds.
- The CSP ships as `Content-Security-Policy-Report-Only` and switches to enforcing after a clean week. The repo `deploy/Caddyfile` is a template; the live one is on the host and must be reconciled by hand (R9.5).

**Verdict:** ✅ Keep.

---

## Superseded Decisions (kept as history)

| Decision | Was | Superseded by | When |
|---|---|---|---|
| Two run stores (`strava_activities` + data-bearing `shoe_runs`) with dedup-by-link union | The Phase-3 accommodation of a frozen import beside live logging | B4 — canonical `activities` (`c3d4e5f6a7b8`) | 2026-07-04 |
| `strava_backfill` MATCH/BACKFILL reconciliation (plan-then-execute, mileage policies) | The bridge between the two stores | Made permanent, then deleted with them (its *process* pattern lives on in E4) | 2026-07-04 |
| Direct backend integration of the external COROS MCP in `chat_service` | First attempt at watch sync | C6 — client-side agent prompt (OAuth constraint) | recorded in `docs/changelog.md` |
| Single free-text `notes` column on owned shoes | Original journal | B12 — `shoe_notes` timestamped/mileage-anchored rows | recorded in `docs/changelog.md` |
| Scraper monolith (`scraper_manager` as implementation) | Pre-refactor | D1/D7 — decomposed modules behind a shim | 2026 refactor |
| `scraper_manager.py` compat shim (`ScraperManager` alias) | Post-refactor transition scaffolding | D7 — deleted; consumers import `ScrapeOrchestrator`/`lock`/`registry` directly | 2026-07-07 (R1.5b) |
| APScheduler dependency (declared, unused) | Anticipatory install for scheduled scraping | E5 — dropped from `requirements.txt`; reinstate with an R4.1 design | 2026-07-07 (R1.6) |
| Per-size shoe tracking | Original watchlist shape | B2 — size-less tracking | recorded in code comment |
| E16 — Training section order/visibility as a synced preference (Customize) | One long Training page the runner could reorder and hide | E25 — three fixed tabs (Overview · Races · Activities) | 2026-10-20 |
| No authentication anywhere (`0.0.0.0` default bind) | Trust = network posture, single trusted machine | E7 — shared bearer token on `/api`+`/mcp`, `127.0.0.1` default bind | 2026-07-07 (R2.1) |
| Single shared `ANTON_SECRET` for all clients (E7) | One baked-in secret; acceptable for trusted LAN; no per-client revocation | E9 — named per-client tokens + OAuth 2.1; `ANTON_SECRET` rotated | 2026-07-09 (RA1.1) |
| Capability-URL connector auth (`ANTON_CONNECTOR_TOKEN`) — RA1.1 Path 2 | URL as credential (`/mcp/<token>/...`); shipped as dark fallback | E9 RA1.1b Path 1 — OAuth 2.1 chosen; capability-URL code deleted from middleware, tests, env examples; never went public | 2026-07-09 (RA1.1b) |
| Dual schema authority (`create_all` + Alembic + `legacy_migrations/`) | `create_all` boot path kept for zero-step fresh setups | A6 — Alembic sole authority; baseline recreates the schema; legacy scripts deleted; DB moved to `~/anton-data/` | 2026-07-07 (R2.2) |
| Chat history + checkpoint state in browser localStorage | Simplest persistence during assistant build-out | C10 — server-side `chat_conversations` + `checkpoint_prompts`; start-fresh, no migration | 2026-07-08 (R2.6) |
| R5.2 — "Remote access story" as an open long-term-roadmap question | The original framing: private overlay (Tailscale/LAN) vs. hosted, undecided, gated behind R2.1/R2.2 | **Pulled forward and executed as RA1** (2026-07-09 – 2026-08-29). The deciding fact, found at RA1.0 (D0): claude.ai connectors call from Anthropic's cloud infrastructure, not the user's device, so a private overlay cannot satisfy the mobile-sync goal — a public HTTPS endpoint is required. RA1.0–RA1.6 (hosting, auth v2, OAuth 2.1, deployment substrate, hardening, backups, cutover, docs) collectively answer what R5.2 asked; RA1.5's two exit criteria (mobile sync E2E on cellular, DC-IP scrape comparison) both closed 2026-08-29 with no degradation and a fully working connector. R5.2 as a distinct open roadmap item is retired — its content now lives in the RA milestone and REMOTE_ACCESS_PLAN (retired), not as a future decision to make. | 2026-07-09 (opened) → 2026-08-29 (closed via RA1.5) |
| COROS sync is connector-mediated (C6: "client-side agent prompt, not a backend integration") | Claude Desktop reads the COROS MCP connector and calls Anton's tools; a human-plus-LLM in the data path | C11 — backend OAuth client + poller + pending queue; the connector becomes optional | 2026-10-07 (R5.7) |
| Learning: "MCP servers can't be called from app backends; an LLM mediator is required" | True of the Claude-connector setup (desktop-managed OAuth) | C11 — COROS now explicitly supports self-service app backends as MCP clients (open DCR, PKCE, refresh tokens) | 2026-10-07 (R5.7) |
| B16 — PB eligibility by tag exclusion + untagged 1.5× elapsed/moving guard, timed on moving time | R2.7 T3: "eligible unless excluded" | B18 — Race PBs + Best efforts on elapsed time | 2026-10-09 (R8.1) |
| B5 — `ShoeRun` property proxies as the compatibility bridge after the canonical-activities migration | Read-only properties resolving through `shoe_run.activity`, so response shapes and consumers survived the migration | Readers use `shoe_run.activity`; one projection `rotation.shoe_run_payload` (B5's "shrink the surface" verdict, done) | 2026-10-10 (perf + debt batch) |
| C1 transport — Son of Anton reaches the MCP server over HTTP loopback (`MCP_SERVER_URL`, bearer) | Streamable-HTTP client to the app's own `/mcp` | C14 — in-process memory session by default; HTTP kept behind `ANTON_MCP_TRANSPORT=http` | 2026-10-10 (perf + debt batch) |
| "Signal" palette, type and panel look (E18) | Cool blue-on-slate accent, Bricolage Grotesque / Hanken Grotesk / IBM Plex Mono, glowing panels | E22 — "Horizon": warm black, one amber accent, Archivo / Archivo Narrow / JetBrains Mono | 2026-10-17 |
| Dim-slate dark ground (E21, built on `dark-lift`, never merged) | Dark `:root` lifted to `#131a29` | E22 — "Horizon" dark ground `#070605` | 2026-10-17 |

---

*Maintenance note: add an entry when a decision is made that a future session might reasonably reverse; move reversed decisions to the Superseded table with the succeeding entry named. The ⚠️ scheduled-to-change to-do list is now **empty** — C8 (chat memory) was executed 2026-07-08 (R2.6 → C10), the last one; A6 was executed 2026-07-07 (R2.2 → Superseded) and E1 by R2.1 (→ E7). (D7 shim and E5 APScheduler were executed 2026-07-07, R1.5b/R1.6.)*

### B28. Per-km splits stored per run; long-run finishes from them (R5.4.3, R11.6, 2026-10-20)
**Chosen:** the same stream scan that finds best efforts (B19) also writes per-km splits to a new `activity_splits` table, one row per run-km: elapsed time, moving time, `avg_hr`, `elev_gain_m`, `elev_loss_m` (the last three nullable). `activity_splits` is cascade-deleted with its run. Readiness then reports `long_run_finishes` for each long run in the block: first-half vs second-half moving pace (halves by split count, k = n // 2), the last full km vs the run's average, and the second half vs target pace. A `fast_finish` info item says "N of M long runs had a faster second half", with `no_data` when no long run has splits. A run that hasn't been scanned says "not scanned yet", never "no fast finish". REST and MCP both carry it; the `race_block_advisor` prompt describes the facts and gives no verdict. This extends B19.
- **Engine** (`app/utils/best_efforts.km_splits`, pure): splits come from the cleaned stream, so the GPX jump filter applies. Moving time counts sample intervals at or above `STOP_SPEED_M_S` (0.5 m/s). A trailing partial km is kept if it is at least 50 m. Average HR is weighted by moving time. Elevation gain and loss use a 2 m hysteresis (`ELEV_HYSTERESIS_M`). `fit_records` / `gpx_records` read HR and altitude aligned with the stream.
- **Scan versioning:** `activity_effort_scans.scan_version` (`SCAN_VERSION = 2`). An `ok` scan below the current version is re-scanned once by the normal path. `attempts` counts tries for the current version; the migration resets settled rows to 1. A failed upgrade keeps an `ok` row `ok` with its efforts. COROS runs re-download their FIT at the existing ration (5 per tick, newest first). The archive needs `python -m app.scripts.backfill_best_efforts --export-dir <export>` once; `--rescan` is not needed.
**Why:** the R11.6 spike found that one fastest segment per distance can't show a fade or "the last km": it finds the fastest stretch, not the end of the run. Splits can. HR and elevation were included in the same build, at the runner's choice (2026-10-20), so there is one rescan. A single moving-time clock keeps pace comparable across halves; elapsed time would punish a stop at a light.
**Why stored (an INV-7 exception, like B19):** the source files aren't in the database. The archive lives in the export folder and a COROS FIT is a rationed download.
**Evidence:** the hysteresis was tuned on 40 archive runs against Strava's recorded elevation gain: 2 m gave a median 0.92x of Strava's number, where raw sums gave 1.29x. Archive backfill on a DB copy: 694 runs scanned, 0 failed, 8,347 splits (97% with HR, 98% with elevation), about 11 min. Split moving times sum to Strava's moving time within about 1% on the marathon long runs (8,722 vs 8,842 s on one). On real data the splits show what the spike said was invisible: Toronto Marathon 2025-10-19 second half +0:21/km, last km +0:43 vs average; 2026-05-10 progression -0:43/km.
**Trade-offs:**
- A fourth stored derived value, and about 8,000 more rows.
- Three heuristics are labelled as such: the stop speed, the 2 m hysteresis, halves by split count.
- COROS runs cost a re-download each, spread over several poll ticks.
- GPS-only altitude is still noisy; the hysteresis is tuned on Strava's number, not on COROS's.
- HR drift / aerobic decoupling is not built. It is a future R5.5 phase-2 view over this table, now unblocked.
**Verdict:** ✅ Keep. 🔁 Revisit the hysteresis if COROS altitude disagrees with the archive's.
