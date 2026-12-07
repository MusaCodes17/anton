# Anton — Architecture Reference

**Repository:** `anton` (renamed from `running-shoe-deals` on 2026-07-14)
**Document status:** Technical due-diligence audit. First written 2026-07-04; **refreshed 2026-07-04 after the §3 Phase-5 canonical-`activities` migration landed** (revision `c3d4e5f6a7b8`). This document describes the post-migration architecture.
**Companion:** `docs/dependency_graph.md` (full import-edge audit, coupling and layer-violation analysis).
**Scope:** Descriptive reference. No implementation changes are proposed here; the final section lists architectural directions only.
**Framing assumption:** Anton is a long-term personal platform (web + MCP + assistant today; mobile client anticipated), not a single-purpose app.

---

## 1. High-Level Architecture

Anton is a **single-user, locally-hosted personal platform** composed of one Python backend process and one React SPA, joined by three interface surfaces that all sit on the same FastAPI application:

```
                         ┌────────────────────────────────────────────────┐
                         │            FastAPI process (port 8000)         │
                         │                                                │
 React SPA (5173) ──────▶│  /api/*        REST routers (17 routers)       │
   (Vite dev proxy)      │  /api/chat/*   SSE chat (Son of Anton)         │
                         │  /mcp          MCP server (Streamable HTTP)    │
 Claude Desktop ────────▶│                                                │
   (via mcp-remote)      │  ┌──────────── Services layer ──────────────┐ │
                         │  │ rotation · activities · home · races      │ │
 Son of Anton ──┐        │  │ coros · strava_* · settings · chat        │ │
 (chat_service  │        │  └──────────────────┬────────────────────────┘ │
  is an MCP     └───────▶│                     │ SQLAlchemy ORM           │
  *client* of            │  ┌──────────────────▼────────────────────────┐ │
  its own MCP server    │  │ SQLite (shoe_deals.db)                    │ │
  in-process)            │  └───────────────────────────────────────────┘ │
                         │                                                │
                         │  Scraper subsystem (registry → orchestrator   │
                         │  → deal store), sync + background/SSE modes   │
                         └───────┬───────────────────────────┬───────────┘
                                 │                           │
                        Retailer sites (8)          External APIs:
                        Algolia / Shopify /         COROS MCP (OAuth),
                        headless-Astro storefronts  Anthropic / OpenAI / Google
```

Three architectural principles show up consistently across the codebase (and are documented inline as such):

1. **API-first / server-computed numbers.** Every derived figure (cost/km, lifetime pace, retirement pct, week-over-week volume, race countdowns) is computed server-side in the services layer so the web UI, MCP tools, and a future mobile client render identical numbers. Frontend components render; they do not recompute.
2. **One sanctioned write path per invariant.** `rotation.log_run()` is the only code that creates run records — manual REST, MCP, and COROS confirm all route through it (and the retired Strava backfill did too). Similarly, `rotation.retirement_pipeline()` is the single source of the 75%-of-limit computation shared by Home and the Shoes page.
3. **MCP parity with REST.** The MCP server's tools are thin adapters over the same services and models the REST routers use; adding a service capability generally means adding both a router endpoint and an MCP tool over the same function.

As of Phase 5 a fourth principle is now realized in the schema itself: **one canonical store per physical fact.** Every physical run — Strava export, COROS sync, manual log — is exactly one row in the `activities` table, discriminated by `source`; shoe attribution is a separate concern (`shoe_runs`). The earlier two-store split (frozen `strava_activities` + data-bearing `shoe_runs`) and its dedup-by-link machinery are gone.

The system is also **self-referential by design**: the embedded assistant (Son of Anton) is an MCP *client* that connects to the MCP server in the same process (an in-memory session by default; HTTP loopback is opt-in via `ANTON_MCP_TRANSPORT=http`), so the assistant's capabilities are exactly the MCP tool surface — tool discovery is automatic and there is no second tool registry to maintain.

---

## 2. Technology Stack

### Backend
| Concern | Choice | Notes |
|---|---|---|
| Language / runtime | Python 3.11+ | |
| Web framework | FastAPI 0.109 (Starlette 0.35.1, pinned) | Pin exists to resolve an `mcp[cli]` ↔ `sse-starlette` ↔ Starlette version triangle (documented in `requirements.txt`) |
| ASGI server | Uvicorn 0.34 (`reload=True` dev mode via `run.py`) | Binds `127.0.0.1:8000` by default (R2.1); `API_HOST=0.0.0.0` opts into LAN |
| ORM / DB | SQLAlchemy 2.0.25 → SQLite (`~/anton-data/shoe_deals.db`, out of tree since R2.2) | `check_same_thread=False`; `DATABASE_URL` absolute path |
| Migrations | Alembic 1.13 (batch mode for SQLite) — **sole schema authority (R2.2)** | Startup runs `alembic upgrade head` (`database.run_migrations()`); `create_all` is test-fixture-only; the baseline recreates the pre-Alembic schema. Authoritative list in §5. (`legacy_migrations/` deleted R2.2.) |
| MCP | `mcp[cli]` 1.28.0 — FastMCP server, `ClientSessionGroup` client | Streamable HTTP transport, mounted at `/mcp` |
| AI SDKs | `anthropic`, `openai`, `google-generativeai` | Provider strategy pattern in `chat_service.py` |
| Scraping | `requests`, Playwright 1.41 (sync API), BeautifulSoup4/lxml | Playwright used for JS-heavy pages and Algolia credential rediscovery |
| Data import | pandas ≥ 2.0 (Strava CSV), `zoneinfo` | |
| SSE | `sse-starlette` 1.8.2 | Chat stream + scrape progress stream |
| Scheduling | APScheduler 3.10.4 is a declared dependency | **No scheduler is wired up anywhere in the code** — scraping is manual-trigger only |
| Testing | pytest — one module per feature area; suite green (64 passing as of 2026-07-06 — the live count is authoritative in `docs/changelog.md`'s newest entry and `project_state.md` §2) | |

### Frontend
| Concern | Choice |
|---|---|
| Framework | React 18.3, Vite 5, JSX (no TypeScript) |
| Routing | react-router-dom 6 |
| Server state | TanStack React Query 5 (`hooks/useApi.js`) |
| HTTP | axios with a response interceptor normalizing FastAPI error shapes |
| Styling / UI | Tailwind 3.4, shadcn-style components over Radix primitives (`components/ui/`), lucide-react icons; custom `BrandMark` logo component |
| Charts | recharts |
| Chat rendering | react-markdown; manual `fetch` + SSE frame parsing in `useChatStream.js` |
| Persistence | Server-side for anything shared between devices: chat conversations and checkpoint prompts (R2.6), the Training section layout (E16). The React Query cache is persisted to IndexedDB for offline reads (RA2.2, `lib/queryClient.js`): GETs only, busted on every build (`__APP_VERSION__` = git hash), 24 h max age, writes throttled to 5 s; deals, prices and watchlist queries opt out (`meta: { persist: false }`). Nothing uses `localStorage`; `sessionStorage` only carries the chat drawer → full-page handoff. |

Dev-time coupling: the Vite dev server proxies `/api` to `127.0.0.1:8000` (explicitly IPv4 to dodge Node 18's `localhost` → `::1` resolution). Production expects `VITE_API_URL` to be set; there is no production deployment configuration in the repo.

---

## 3. Folder Structure

```
anton/
├── CLAUDE.md                    # Claude development guide (conventions); the session log is docs/changelog.md
├── docs/                        # The documentation suite (this file, domain_model, design_decisions, …)
│   │                            #   + changelog.md — the session log (authoritative history, formerly root claude.md)
│                                #   + CLAUDE_DESKTOP_SETUP.md (MCP client setup)
│                                #   Completed plans, spike reports and the old READMEs were deleted 2026-10-09;
│                                #   the "§N"/"P3.4" references in code comments resolve in git (see CLAUDE.md §3)
├── .claude/commands/            # Claude Code project commands (/project:migrate etc.)
├── .playwright-mcp/             # Browser-testing session artifacts (logs/snapshots; not app code)
│
├── backend/
│   ├── run.py                   # Uvicorn entrypoint
│   ├── seed_data.py             # DB seed (retailers + tracked shoes); export.py can regenerate it
│   ├── requirements.txt
│   ├── alembic/ + alembic.ini   # Sole schema authority (R2.2) — authoritative list in §5
│   │                            # (latest: d4e5f6a7b8c9 msrp_drives_deals, 2026-07-06)
│   │                            # legacy_migrations/ deleted R2.2; live DB moved to ~/anton-data/
│   ├── tests/                   # pytest suite — one module per feature area
│   └── app/
│       ├── main.py              # App assembly, CORS, router includes, /mcp mount, lifespan
│       ├── database.py          # Engine, SessionLocal, get_db, init_db
│       ├── mcp_server/          # FastMCP server package: 39 tools, 12 resources, 7 prompts
│       │   ├── _core.py         # FastMCP instance, allowed hosts, get_session
│       │   ├── _shared.py       # payload helpers + formatters
│       │   ├── deals.py shoes.py coros.py training.py onboarding.py   # tools by domain
│       │   └── __init__.py      # re-exports mcp and every tool/resource/prompt
│       ├── scrape_runner.py     # Background concurrent scrape job
│       ├── scrape_state.py      # In-memory pub/sub for scrape SSE
│       ├── models/
│       │   ├── models.py        # 12 SQLAlchemy models
│       │   └── schemas/         # Pydantic request/response schemas, per domain
│       │                        # (_common, deals, rotation, training, chat, settings, watchlist)
│       ├── routers/             # 21 thin REST router modules (see §8)
│       ├── services/            # Domain logic (see §7)
│       ├── scrapers/            # Scraper subsystem (see §10)
│       └── scripts/             # CLI wrappers: import_strava, seed_gear_mappings
│                                # (backfill_strava removed in Phase 5 — its job is done)
│
└── frontend/
    └── src/
        ├── App.jsx              # Route table incl. legacy-bookmark redirects
        ├── pages/               # Home, Training, Deals, MyShoes, ShoeDetail, ShoePipeline,
        │                        # ActivityDetail, NewRuns, ChatPage, Shoes, Retailers,
        │                        # Settings + SettingsSync
        ├── components/          # Feature components + auth/, chat/, icons/, layout/, pwa/,
        │                        # shoes/, training/ (NowStrip, VolumeChart, RecordsCard, FitnessCard,
        │                        # RaceBlocksCard — R10.4, …), ui/ subfolders
        ├── hooks/useApi.js      # ALL React Query hooks, per API family
        ├── hooks/               # + useChatStream, useKeyboardViewport, useMediaQuery, useOnline
        ├── services/api.js      # Single axios API client, grouped per domain
        └── lib/                 # pure helpers: queryClient, pipeline, forecast,
                                 # conversations, shoeTypes, runSource, utils
```

Notable: `docs/changelog.md` (formerly root `claude.md`) functions as an architecture-decision log. Code comments still cite "§N" sections of the retired planning docs; those resolve in git history (CLAUDE.md §3).

---

## 4. Request Lifecycle

### REST (web UI)
1. Browser → Vite dev proxy (`/api/*` → `127.0.0.1:8000`) or direct in production.
2. FastAPI middleware: CORS (origins from `ALLOWED_ORIGINS`, defaults to localhost:3000/5173).
3. Router handler with `db: Session = Depends(get_db)` — **session per request**, opened and closed by the dependency.
4. Router delegates to a service function (thin-router convention; aggregation/derivation never lives in routers on the newer surfaces — `home`, `activities`, `training`, `races`, `rotation-overview`).
5. Service queries via SQLAlchemy; derived fields computed at this boundary.
6. Pydantic response model serializes (several models use `from_attributes` and read attributes attached dynamically by services, e.g. `attach_derived` on races, `_attach_computed_fields` on owned shoes — and, post-Phase-5, `ShoeRunResponse` reads `ShoeRun`'s property proxies, which resolve through the joined `Activity`).

Most routers are synchronous `def` handlers (FastAPI runs them on a threadpool). The chat, scrape-all, and SSE endpoints are `async`.

### MCP tool call
1. MCP client (Claude Desktop via `mcp-remote`, or Son of Anton's in-process client) → `POST /mcp/` Streamable HTTP. The mount required two deliberate fixes recorded in code: `streamable_http_path="/"` on the FastMCP instance (to avoid `/mcp/mcp`), and running `mcp.session_manager.run()` inside the FastAPI lifespan (mounting a sub-app does not run its lifespan).
2. FastMCP dispatches to the tool function. Tools cannot use FastAPI DI, so each opens its own session via a local `get_session()` context manager mirroring `get_db`'s lifecycle.
3. Tool calls the same service functions as REST, returns plain dicts/lists (with explicit `{"success": bool, ...}` envelopes on write tools).

### Chat message (Son of Anton)
1. `POST /api/chat/message` with the full message history (client-managed state; the server is stateless per request).
2. `stream_chat()` spawns `_run_chat` as an isolated asyncio Task communicating over an `asyncio.Queue` — a deliberate structure to confine anyio cancel scopes inside one task so they never cross the SSE generator boundary.
3. `_run_chat` opens an MCP `ClientSessionGroup` and connects to the app's own server in-process (an in-memory session; `MCP_SERVER_URL` is used only with `ANTON_MCP_TRANSPORT=http`), discovers tools, pre-reads the `shoes://rotation` and `shoes://deals/active` resources and appends them to the system prompt as "live context".
4. The provider (Anthropic/OpenAI/Gemini, routed by model-name prefix) runs an agentic stream/tool-call loop, capped at `MAX_AGENTIC_TURNS = 25`, pushing `{text | tool_call | tool_result | proposal | done | error}` events onto the queue.
   Data-changing tool calls are not run here (R7.2, design_decisions C12): `services/chat_proposals` holds the exact call, a `proposal` event is emitted and the turn ends. The app renders a confirmation card; `POST /api/chat/proposals/{id}/confirm` runs the held call once over a loopback MCP session (`chat_service.call_tool_once`), `…/cancel` runs nothing, and the decision goes back to the model as a hidden follow-up user turn. Held calls live in memory (30-min TTL; single worker, INV-9).
5. The router wraps the queue in an `EventSourceResponse`; the frontend's `useChatStream` parses SSE frames by hand and renders text + tool indicators incrementally.

### Background scrape (`POST /api/scrape/all`)
1. Handler tries a **non-blocking acquire of a process-wide `threading.Lock`**; returns `{"started": false}` if a scrape of any kind is running.
2. Schedules `run_scrape_job` via FastAPI `BackgroundTasks` and returns immediately. The job — not the handler — owns releasing the lock in a `finally`.
3. The job runs promo detection sequentially, then scrapes **retailers concurrently** (one worker thread each via `asyncio.to_thread`, each with its own DB session; shoes within a retailer stay sequential for rate-limiting and per-scraper credential caching).
4. Progress events are published to `scrape_state` (in-memory pub/sub with full-history replay for late SSE subscribers) and relayed by `GET /api/scrape/stream`.

Single-shoe and single-retailer scrapes remain synchronous request-scoped calls guarded by the same lock (`scrape_guard()` context manager → HTTP 409 on conflict).

---

## 5. Database Architecture

**Engine:** SQLite, single file `backend/shoe_deals.db`, accessed with `check_same_thread=False` and SQLAlchemy's default pooling. No WAL/pragma configuration is set in code.

**Schema management is single-authority (R2.2, 2026-07-07):**
- Alembic is the sole schema source. Startup runs `alembic upgrade head` (`database.run_migrations()`); `Base.metadata.create_all` lives only in the test fixtures. The baseline revision (`cf1eccba0a79`) recreates the exact pre-Alembic schema, so a fresh DB builds entirely from the migration chain — a model edit without a migration no longer silently diverges on the live DB.
- Alembic runs in batch mode (`render_as_batch=True` for SQLite ALTER) with the baseline plus five incremental migrations — **this is the authoritative migration list; other documents cite it rather than counting independently**: `mileage_limit`, the Strava import tables, `planned_races`, `canonical_activities` (`c3d4e5f6a7b8`), and `msrp_drives_deals` (`d4e5f6a7b8c9`, 2026-07-06 — `target_price` relaxed to nullable on `shoes` and `deals`). `canonical_activities` is the model for how structural migrations should be done here: **reversible** (downgrade reconstitutes both old tables), verified against the live DB with pre/post reconciliation (698 runs · 8,028.02 km · 667 attributed · zero per-shoe mileage drift · 933 activities), and preceded by an explicit backup (`shoe_deals.db.bak-pre-activities`).
- The former `legacy_migrations/` pre-Alembic scripts were deleted in R2.2 (git history is the archive).

**The live DB and backups live outside the repo tree** (R2.2): `~/anton-data/shoe_deals.db`, with dated `.bak*` restore points under `~/anton-data/backups/` (convention `shoe_deals.db.<YYYY-MM-DD>-<label>.bak`; see design_decisions E2/A6) — manual file copies taken before each structural migration, an informal but real recovery mechanism. **Production** is protected twice: Litestream streams the DB to B2 continuously (RA1.4 — daily snapshots, 14-day point-in-time window, `backend/litestream.yml`), and since 2026-10-15 a laptop launchd agent (`deploy/backup-prod.sh` + `deploy/com.anton.prod-backup.plist`, installed copy under `~/anton-data/bin/`) pulls a `sqlite3 .backup` snapshot over SSH every other day into `~/anton-data/backups/shoe_deals.db.<date>-prod-auto.bak`, keeping the newest 15 (≈30 days) — an offline copy that outlives Litestream's 14-day window and needs no B2 credentials to read. Since 2026-10-20 a second agent (`deploy/refresh-local-db.sh` + `deploy/com.anton.local-db-refresh.plist`) copies the newest of those snapshots over the local test DB every Monday at 10:00, after keeping the old one as `<date>-local-pre-refresh.bak` (newest 4 kept); it refuses while the DB is open or when the local `.env` sets `COROS_TOKEN_KEY` (a local poller able to decrypt prod's tokens would rotate them).

### Tables (16 models)

**Deal-tracking domain**
- `shoes` — tracked models to monitor. Key fields: `brand`, `model`, `shoe_type`, `msrp` (**the deal driver** since B9-v2 — a deal is any price below it; a shoe without an MSRP cannot produce deals), `target_price` (optional personal threshold, nullable, no longer part of qualification), `is_active`. **Deliberately size-less** — a model is tracked across all sizes.
- `retailers` — `platform` (`shopify` | `algolia` | `custom`) drives dynamic scraper construction; `scraper_config` JSON holds Algolia credentials/selectors; `last_scraped_at`.
- `price_records` — append-only price history per (shoe, retailer, product_url): `price`, `original_price`, `in_stock`, `sizes_available` (JSON list), `image_url`, `colorway`, `scraped_at`.
- `deals` — qualified active deals: prices, savings (measured against MSRP since B9-v2), `sizes_available`, `is_active`, `detected_at`. `target_price` retained as a nullable reference snapshot only — it no longer drives qualification or savings.
- `promo_codes` — per-retailer discount codes, `source` = scraped | manual (manual never overwritten by scraped data).
- `scrape_runs` — durable scrape observability (R2.5): one row per retailer per full-catalog attempt (`status`, counts, `error`), written only by `ScrapeOrchestrator.scrape_retailer`; per-retailer health derived at read time.

**Rotation / training domain (post-Phase-5)**
- `activities` — **the canonical record of every physical activity.** One row per activity regardless of origin, discriminated by `source` (`strava` | `coros` | `manual`); `activity_type` (Run/Ride/Walk/…). Columns are a superset of the old `strava_activities` schema so the frozen bulk-export archive survives intact (`raw_json`, `fit_filename`, cadence, calories, grade-adjusted distance, UTC + America/Toronto timestamps, `run_date` local-date key). External IDs are the dedup/idempotency keys: `strava_activity_id` (unique) for re-imports, `coros_activity_id` for COROS sync. **Pace is stored as integer seconds-per-km**; formatting to `"M:SS/km"` happens only at boundaries. Per-run manual notes live on `description`.
- `shoe_runs` — now a **pure attribution row**: `{id, activity_id (FK, unique), owned_shoe_id, created_at}`. It answers only "which shoe ran this activity"; an activity is attributed to at most one shoe. The table name and the old field names were deliberately retained: read-only **property proxies** (`distance_km`, `run_date`, `source`, `avg_pace`, `avg_hr`, `notes`, `coros_activity_id`) pull from the joined activity so `ShoeRunResponse` and every existing reader keep the identical response shape with zero frontend/MCP changes. (Trade-offs of the proxies are noted in §15 and `dependency_graph.md` §8.)
- `owned_shoes` — personal rotation, **deliberately not the same table as `shoes`**; owning and watching are independent. `starting_mileage`, `current_mileage` (a **stored counter**: starting + Σ attributed distances — explicitly untouched by the Phase-5 restructure), `mileage_limit`, `status` (active | retired | for_sale), `purchase_price` (cost/km derived, never stored), `image_url` override.
- `shoe_notes` — timestamped, mileage-anchored journal (`mileage_at_note` always captured server-side; `triggered_by` = manual | checkpoint).
- `strava_gear_mappings` — exact stripped gear string → owned shoe; nullable `owned_shoe_id` encodes "known but deliberately unmapped". (Historical: consumed by the one-time backfill; retained as the record of those decisions.)
- `planned_races` — races with target time; countdown/target-pace derived at the boundary, never stored.
- `athlete_metrics` — COROS athlete-level fitness snapshots (R2.7 T5): `vo2max`, `running_level`, `threshold_pace_s_per_km`, `race_predictions` JSON; newest read for the Training fitness card. Since R8.4.1 the COROS poll tick appends one whenever COROS's reading changes (C13), so the rows are a history; `record_athlete_metrics` remains the manual path.
- `checkpoint_prompts` — records which 100 km-checkpoint note prompts have been shown per owned shoe (R2.6), unique `(owned_shoe_id, checkpoint_km)`. Moved off browser localStorage so a second device doesn't re-prompt; UI-state, not a mileage fact.

**AI / assistant**
- `chat_conversations` — persisted Son of Anton conversations (R2.6): client-UUID PK, `title`, `model`, and both message arrays (`display_messages` = rich UI shape, `api_messages` = LLM shape) as JSON columns. The streaming endpoint stays stateless; a CRUD surface writes here on stream-end. Replaces the former localStorage store (design_decisions C10 ← C8).

**Removed in Phase 5:** the `strava_activities` table and `StravaActivity` model (contents migrated into `activities` with `source='strava'`), and the `strava_backfill` service — the two-store reconciliation it performed is exactly what the migration made permanent.

**Infrastructure**
- `app_settings` — generic key/value store: `last_coros_sync_at`, the scrape schedule (`scrape_schedule_enabled`/`_cron`), the size preference (`preferred_shoe_size`, `hide_other_sizes`). (A legacy `training_layout` row may remain in existing databases; nothing reads it — R10.7.)
- `coros_connection` (R5.7) — single row: Fernet-encrypted OAuth tokens, expiry, scopes, DCR `client_id`, `status` (`connected`/`reauth_required`/`disconnected`). `coros_oauth_states` — single-use `state` + encrypted PKCE verifier (10-min TTL) for the callback. `pending_coros_runs` — the inbox: normalized COROS run + detail, `label_id` UNIQUE, `suggested_shoe_id`, `status` (`pending`/`confirmed`/`dismissed`); **not a run record**. `coros_sync_state` — single row: last attempt/success/error for the UI and MCP status tool.
- `activity_best_efforts` (R8.2, B19) — the fastest stretch of each run at 1k/mile/5k/10k/half/full (`elapsed_s`, `start_offset_m`, `source` fit|gpx), UNIQUE (activity, distance); derived from FIT/GPX streams, cascade-deleted with the run. `activity_effort_scans` — one row per scanned run (`ok`/`no_stream`/`failed`, attempts) so scans aren't repeated. `scan_version` lets a newer engine re-scan older `ok` rows once; `attempts` counts tries for the current version.
- `activity_splits` (R5.4.3, B28) — one row per run-km (`elapsed_s`, moving time, nullable `avg_hr`, `elev_gain_m`, `elev_loss_m`), cascade-deleted with the run; feeds readiness `long_run_finishes`.

### Cross-domain relationships
There is **no foreign key between the deal domain and the rotation domain**. The bridge is a documented heuristic: a "replacement deal" for an owned shoe is any active deal on a tracked `Shoe` whose `shoe_type` string matches. Image matching from `price_records` to owned shoes is likewise a case-insensitive substring heuristic. Both are explicitly labeled as heuristics in code.

---

## 6. Domain Model

Two aggregates, one canonical run store, several enforced invariants:

**Watchlist aggregate** (`Shoe` → `PriceRecord*`, `Deal*`; `Retailer` → `PromoCode*`)
- *Deal qualification invariant* (orchestrator, B9-v2 since 2026-07-06): a deal exists iff the scraped price is **strictly below the shoe's MSRP** (read fresh each scrape so MSRP edits take effect immediately); savings = MSRP − price. A shoe without an MSRP cannot produce deals; the retailer's own compare-at price is no longer consulted.
- *Deal retirement*: two mechanisms — per-URL deactivation when a re-scraped price no longer qualifies, and orphan retirement when a URL stops appearing in a successful non-empty search (guards against renamed shoes leaving zombie deals; a transient empty response cannot wipe deals).

**Rotation aggregate** (`OwnedShoe` → `ShoeRun*` (attributions), `ShoeNote*`; each attribution → one `Activity`)
- *Canonical-run invariant (new)*: every physical run is exactly one `Activity` row; `shoe_runs.activity_id` is unique, so an activity has at most one shoe attribution. There is no dedup-by-link anymore because there is nothing to deduplicate — the old MATCH/BACKFILL machinery retired with the migration.
- *Mileage invariant*: `current_mileage = starting_mileage + Σ(attributed activity distances)`, maintained as a stored counter. All mutations flow through `rotation.log_run` (creates the Activity, then the attribution, in one flow) and `rotation.delete_run`.
- *Archive-preservation rule (new)*: `delete_run` removes the attribution and decrements mileage, and deletes the underlying activity too — **except** `source='strava'`, whose activities are the frozen bulk-export archive; deleting the attribution merely un-attributes that historical run.
- *Checkpoint semantics*: crossing each 100 km boundary flags `checkpoint_reached` so the UI can prompt a journal entry (prompt-shown state is client-side only, in localStorage).
- *Retirement pipeline*: active shoes at ≥ 75% of `mileage_limit`, worst first — one shared computation (`rotation.retirement_pipeline`) backing both Home alerts and the Shoes page. The 600/700/800 km end-of-life advisory is computed once in `rotation.log_run` / `reassign_attribution` (`RunLogResult.threshold_crossed/threshold_message`) and surfaced by REST `log-run`, MCP `log_run_to_shoe`, `confirm_coros_run`, `confirm_pending_coros_runs` and the COROS inbox confirm.
- *Dedup invariants*: `activities.strava_activity_id` unique (import idempotency); COROS dedup on `activities.coros_activity_id` with a date+distance-within-0.1 km fallback for pre-feature manual logs.

**Unified activity feed** (`services/activities.py`) — still the single read seam the whole app (web + MCP + future mobile) goes through, and the Phase-5 payoff is visible here: `_build` is now **one pass over `activities` (runs only) LEFT-joined to its optional attribution** for shoe info. No union, no double-count risk by construction. `UnifiedActivity` kept its shape, so `strava_stats`, `home`, and the routers were unchanged by the migration — exactly the seam working as designed.

**Conventions worth knowing**
- Pace now has **one persisted representation**: integer seconds-per-km on `activities`, formatted to `"M:SS/km"` only at boundaries (`rotation.seconds_to_pace`). Residual duplication: the `ShoeRun.avg_pace` property proxy re-implements the formatting inline (models can't import services), and `coros_client` carries a third copy — see §15.
- Records (R8.1, B18) come as two lists — **Race PBs** (Race/Parkrun-tagged or race-linked runs) and **Best efforts** (any run except Intervals/Track) — both whole-activity *elapsed* times within a distance band, not segments inside a longer run; the code insists this be described accurately downstream.
- Timezone: America/Toronto is the canonical local zone for run dates (hard-coded in the Strava importer; COROS sync protocol passes it explicitly).

---

## 7. Services Layer

Extracted during the 2026 refactor; the stated rule is that routers and MCP tools are thin adapters and business logic lives here exactly once.

| Service | Responsibility |
|---|---|
| `rotation.py` | The rotation domain's core: `log_run` — the only run-record writer, which now creates the canonical `Activity` (pace converted to seconds, notes onto `description`) then the `ShoeRun` attribution, with `increment_mileage`/`commit` escape hatches for batch callers; `delete_run` (with the strava archive-preservation rule); `add_note`; `adjust_mileage` (the one manual ledger override) and `set_mileage_limit` (a number, or `None` = reset to the type default; never touches the ledger); checkpoint detection; lifetime stats — now a plain mean over `Activity.avg_pace_s_per_km` via the attribution join, no string parsing — with bulk variants (`compute_lifetime_stats_bulk`, `find_matched_images_bulk`, `attach_computed_fields_bulk`) for list seams, parity-checked against the per-shoe functions; `cost_per_km`; `retirement_pipeline`; `active_deal_counts_by_type` (the cross-domain bridge); image matching heuristic; pace conversion helpers. |
| `activities.py` | The canonical run feed (see §6): one query over `activities` runs + attribution join, with year/month/shoe/min-distance filters and stable pagination (deterministic tiebreak key). Selects columns, not ORM entities (2026-10-09: ~65 → ~17 ms over the live DB); still filtered and sorted in Python over all rows. |
| `strava_import.py` | CSV → **`activities` (source='strava')** upsert. Encodes hard-won export facts as executable assumptions: duplicate `Distance` headers (km vs meters) with a self-check assertion, UTC→Toronto conversion (145 evening runs shift days), gear-string stripping. Idempotent on `strava_activity_id`. |
| `strava_gear.py` | Pure-function gear→shoe auto-matcher; deliberately conservative (exact normalized match only; ambiguous/unmatched left for a human). Its one-time consumer (backfill) has retired; retained for any future re-import. |
| *(removed)* `strava_backfill.py` | The two-store MATCH/BACKFILL reconciliation, its CLI, and its tests were deleted in Phase 5 — the migration made its work permanent. Its design (plan-then-execute, per-shoe mileage policies, human-gated ambiguity) remains documented in `docs/changelog.md` and the planning docs as precedent. |
| `strava_stats.py` | Weekly/monthly training summaries (distance-weighted pace via total moving time; weekly buckets carry a 4-week rolling km average, R8.4.2) and distance-band bests, over the canonical feed. |
| `training_trends.py` | The Training page's "Now" verdicts (R8.4): `load_trend` — last 7 days' km vs. the prior 28 days' average week → building / holding / easing / taper / no_baseline; `form_trend` (R8.4.3) — steady-run efficiency in metres per heartbeat, last 6 weeks vs. the 12 before → improving / steady / slipping / not_enough_data, plus 12 monthly values, 90-day vs. all-time 5k/10k bests and the fitness-snapshot step series. Labelled heuristics (B20). Read-only; served by `GET /api/training/trends` (`{load, form}`) and `get_training_trends`. |
| `race_advisor.py` | Race-block context for the advisor prompt (R3.6) and, since R8.4.4, `race_readiness` — the next race's checklist (weeks to go, peak week, longest run, long-run count, key effort vs. target pace), never a score. Served by `GET /api/races/readiness` and inside `get_race_block_context`. Since R10.2, `block_comparison` — the blocks before every race of one class side by side (weekly km by offset from race week, peak week, long runs, steady-run medians), on the same `block_window` as readiness; served by `GET /api/races/blocks` and `get_block_comparison`. Since R11, readiness items carry `no_data` status, period and evidence runs; the payload adds `past_builds` (same-class past races cut at the same days-before-race), consistency/taper info items and the `race_shoe` item; runs flagged `exclude_from_analysis` (B26) are skipped. Since R11.7, `finish_estimate.py` (`finish_estimate()`) — the finish-time range for the next half or marathon, attached as `estimate` on the readiness payload and so reaching `get_race_block_context` and the advisor prompt; a labelled heuristic (B27), with its backtest recomputed on every read, never stored. |
| `coros_connection.py` · `coros_mcp_client.py` · `coros_poller.py` · `coros_suggestion.py` · `coros_inbox.py` (R5.7) | Direct COROS sync. `coros_connection`: OAuth connect (DCR + PKCE), encrypted token storage, lock-serialized refresh (the refresh token rotates), best-effort revoke. `coros_mcp_client`: the only module speaking MCP to COROS — typed `CorosRun`, prose parsers, retry on network/5xx only. `coros_poller`: one tick lists runs, drops queued/logged ones, prefetches detail + suggestion, inserts `pending_coros_runs`; never raises; **writes no runs or mileage**. `coros_suggestion`: deterministic shoe suggestion. `coros_inbox`: list/confirm/dismiss over the single writer. The poll job lives on `schedule.py`'s shared scheduler. REST under `/api/coros/*`; the Anton MCP tools read the same queue. After polling, the tick also scans up to 5 confirmed COROS runs for best efforts (R8.2: `coros_mcp_client.fit_url` → download → `services/best_efforts`). |
| `best_efforts.py` (R8.2) | Scans runs' per-second streams into `activity_best_efforts`: the Strava archive from the bulk export (`scripts/backfill_best_efforts`, idempotent) and COROS runs from their FIT URL (never stored or logged). The pure engine (FIT/GPX parsing, GPX jump filter, sliding window, and since R5.4.3 `km_splits` with HR and elevation) is `app/utils/best_efforts`. The same scan writes per-km `activity_splits` (B28). Scans are versioned (`activity_effort_scans.scan_version`, `SCAN_VERSION = 2`): an `ok` scan below the current version is re-scanned once. |
| `coros.py` | The shared COROS confirm path: `confirm_run` → `rotation.log_run(source="coros")` (idempotent on `coros_activity_id`, stamps `last_coros_sync_at`, and resolves the matching `pending_coros_runs` row — used by the app inbox, the `confirm_pending_coros_runs` batch tool (through `coros_inbox.resolve_batch`) and the `confirm_coros_run` MCP tool), plus the two-tier `is_already_logged` dedup the poller uses. (The legacy Open-API fetch and `coros_client.py` were removed 2026-10-08.) |
| `home.py` | Assembles the four Home attention modules (training pulse, shoe alerts, top deals, activity strip) in one pass; explicitly budgeted (< 200 ms target) as the future mobile launch screen. |
| `races.py` | Derived race fields (countdown, target pace) attached at the boundary; shared by router and MCP so both report identical numbers. |
| `settings.py` | Thin key/value accessor over `app_settings`, plus the runner preferences built on it: the size preference (the Training section layout was removed in R10.7). Setters deliberately do not commit (caller owns the transaction). |
| `chat_service.py` | The AI layer (see §9). |

Transaction ownership is heterogeneous by design: `rotation` functions commit themselves (with opt-outs), `DealStore` methods each own commit/rollback, `set_setting` never commits.

---

## 8. API Layer (REST)

Twenty-one router modules: nineteen under `/api`, all behind the shared bearer token (R2.1 — see §11), plus the OAuth and session-login routers mounted at the root. Grouped by maturity/pattern:

**Newer, service-backed, aggregate-per-page endpoints** (the "API-first" pattern):
- `GET /api/home` — all four Home modules in one round trip.
- `GET /api/watchlist` — every tracked shoe with best active deal, best-ever price, and last-seen price per retailer, pre-sorted for the Deals page split; deliberately one endpoint, with the in-Python reduction justified by personal scale.
- `GET /api/activities` — canonical run feed with filters/pagination.
- `GET /api/training/summary|records|trends`, `GET /api/races` (+ CRUD, `GET /api/races/readiness`, `GET /api/races/blocks`, `POST /api/races/{id}/dnf`), `GET /api/owned-shoes/rotation-overview` (id-keyed, lightweight — the page merges it with full shoe rows client-side).
- `GET /api/strava/status` — import health for Settings; post-Phase-5 it reports over `activities` filtered to `source='strava'`.
- `GET /api/preferences` and `PUT /api/preferences` (size preference + hide-other-sizes only; the `training-layout` endpoint and `training_layout` field were removed in R10.7, after E25 made the Training page three fixed tabs).

**Domain CRUD**: `shoes` (incl. scrapability dry-run test), `retailers` (incl. promo CRUD), `deals` (list/deactivate), `owned-shoes` (CRUD + log-run + runs + notes + replacement-deals + `adjust-mileage`; `PUT` with `mileage_limit: null` resets the limit to the type default, and every shoe response carries the derived `recommended_limit_km`; the list endpoint attaches lifetime stats and images in bulk — 4 queries, not 1 + 11 per shoe); COROS connection, sync and inbox under `/api/coros/*` (`routers/coros_connect.py`).

**Operations**: `scraping` (sync per-shoe/per-retailer, background `/all` + `/stream` SSE, promo detection, three no-DB scraper smoke-test endpoints), `admin` (one-off kids-shoe cleanup), `export` (regenerates `seed_data.py` from the live DB — a code-as-backup mechanism), `dashboard` (legacy stats still used by Layout/Settings).

**Chat**: `/api/chat/providers` (availability driven by API-key presence; model catalogs hard-coded here), `/chat/resources` (@-mention picker data), `/chat/resource/read` (proxy to MCP resource read), `/chat/message` (SSE stream).

Response-shape conventions: Pydantic response models on most endpoints; a few newer ones (`rotation-overview`, `replacement-deals`) return shaped dicts. Run-shaped responses (`ShoeRunResponse`) survived the Phase-5 restructure unchanged because they now read through `ShoeRun`'s activity proxies. One documented breaking change remains on the books: `POST /{id}/log-run` returns a `LogRunResponse` envelope rather than the bare shoe (it now also carries `threshold_crossed` / `threshold_message`). Deal responses embed a compact `DealRetailerBrief` (id, name, active promo codes), not the full `RetailerResponse`; `services/deals._deal_query` eager-loads shoe, retailer and promo codes. `Retailer.scraper_config` input is validated by the typed `ScraperConfig` schema (422 on bad config).

---

## 9. AI Layer

Two complementary AI surfaces share the MCP server as their common substrate:

### The MCP server (`app/mcp_server/`)
A package (split from one 3,063-line module, 2026-10-10): domain modules register tools on the shared FastMCP instance in `_core.py`; `__init__.py` re-exports everything, so `app.mcp_server.mcp` and the tool names are unchanged. Owned shoes, runs, notes and watchlist entries render through the same Pydantic schemas as REST (`OwnedShoeResponse`, `ShoeRunResponse`, `ShoeNoteResponse`, `WatchlistItem`) when `detail=True`. By default the owned-shoe, run, watchlist, scrape-health and deal tools and resources return brief LLM projections from `_shared.py`, and lists are paged or capped (R14, `design_decisions.md` E27). The R14 follow-up adds tracked shoes, price history, coupons, rotation insights and race context to that set; `get_block_comparison` stays full. `_deal_to_dict` stays a deliberate flat projection for LLMs.
All four MCP primitives are implemented:
- **Tools (45 as of 2026-10-31; the list below is by family, not exhaustive):** deals (get/get-by-shoe), tracked shoes (list/add/delete), retailers, `trigger_scrape` (real synchronous scrape, lock-aware, refuses concurrency rather than queueing), dashboard stats, price history, full rotation suite (owned shoes, runs, log/confirm/delete, notes, retire, `set_shoe_mileage_limit`), COROS sync (`fetch_unsynced_coros_runs` / `confirm_pending_coros_runs` / `confirm_coros_run`), training analytics (`get_training_summary`, `get_personal_bests`, `get_planned_races`), and `draft_shoe_review` — which uses **MCP sampling** (server → client `create_message`) to have the *client's* LLM draft a review from journal notes, degrading gracefully when the client doesn't support sampling.
- **Resources (7):** static (`shoes://rotation`, `shoes://deals/active`, `shoes://retailers`) and templated (`shoes://owned/{id}`, `/{id}/runs`, `/{id}/notes`, `shoes://deals/{brand}`, `strava://runs/{year}/{month}` — the last designed so a chat can pull one month without flooding context; post-Phase-5 these read the canonical `activities` rows). Each resource returns **markdown + embedded JSON payload** — human-readable and machine-parseable in one body.
- **Prompt (1):** `sync_coros_runs` — an agent protocol that reads the shared "New runs" queue (`fetch_unsynced_coros_runs`, populated by the backend COROS poller — see C11), with a `rotation` block of active shoes, presents the server's shoe suggestion as-is (no heuristic in the prompt; `services/coros_suggestion.py` is the only rendering, C15), waits for the runner's reply, makes one `confirm_pending_coros_runs` batch call, and reports the server-computed summary (per-shoe km, 600/700/800 km thresholds, errors). The COROS connector is no longer part of the logging path. `get_coros_sync_status` reports poller/connection state.
- **Logging/Context:** tools use `ctx.log` to push advisory notifications (scrape completion, mileage thresholds) through the protocol.

### Son of Anton (embedded assistant)
- Multi-provider via a strategy pattern (`AnthropicProvider` / `OpenAIProvider` / `GeminiProvider`, routed by model-name prefix; default model `claude-haiku-4-5-20251001`). Each provider implements the same streaming agentic loop contract against a shared `call_mcp_tool` closure and event queue.
- **Tool discovery is fully automatic**: the chat service connects as an MCP client to its own server in-process (`MCP_SERVER_URL` only with `ANTON_MCP_TRANSPORT=http`); a new `@mcp.tool()` becomes a chat capability with zero registry changes.
- Context priming: rotation + active-deals resources are read at conversation start and appended to the system prompt, with explicit system-prompt rules telling the model when to trust that context vs. re-query. The system prompt also encodes behavioral guardrails (verify-before-claiming, check-before-adding, verify tool success, resolve shoe identity by lookup).
- Robustness measures with documented rationale: `MAX_AGENTIC_TURNS` cap (loop-termination guarantee independent of model behavior), isolated-task/queue architecture (anyio cancel-scope confinement), silent-fallback resource loading.
- Conversation state lives entirely in the **browser's localStorage** (50-conversation cap, empty-conversation pruning, quota-overflow trimming). The backend is stateless with respect to chat history.
- A superseded integration is worth recording: an earlier attempt to call the external COROS MCP (`https://mcpus.coros.com/mcp`) directly from `chat_service` was removed because its OAuth was desktop-managed and couldn't be driven from backend code. **R5.7 (2026-10) reversed the premise** (design_decisions C11): COROS now supports self-service app backends as MCP clients, so the *backend* — not the chat service, and with no LLM in the loop — is an OAuth client of that server (`services/coros_connection.py`, `coros_mcp_client.py`, `coros_poller.py`).

---

## 10. Scraper Architecture

Decomposed (during the refactor) from one monolithic manager into four modules with a backward-compat shim (`scraper_manager.py`) re-exporting the old names:

```
registry.py ──builds──▶ {retailer name → BaseScraper instance}
     │  bespoke subclasses by name first; else dynamic by Retailer.platform
     ▼
orchestrator.py (ScrapeOrchestrator, aliased ScraperManager)
     │  search → detail → qualify (on_sale AND ≤ target) → retire stale/orphans
     ▼
deal_store.py (DealStore) — all PriceRecord/Deal/PromoCode writes,
                            each method owns commit/rollback
lock.py — process-wide threading.Lock guarding every scrape entry point
```

**Class hierarchy:**
- `BaseScraper` (abstract): requests session + sync-Playwright fetching with per-request sleeps (2–3 s politeness), price/size parsing, stock heuristics (English + French phrases), **kids/junior filtering** applied once in `search_products_filtered` so every subclass inherits it, promo-code extraction (regex heuristics pairing codes with nearby "% off" text), a per-retailer `fetch_backend` (`requests`, or `impersonate` = curl_cffi chrome TLS impersonation, D3a) where the impersonate backend checks robots.txt before every fetch via `scrapers/robots.py` (RFC 9309 wildcards; stdlib `robotparser` ignores `*`), and **Algolia credential rediscovery** — headless Playwright drives the retailer's own search box and intercepts `*.algolia.net` XHR to recover app id/key/index (stripping sort-replica suffixes), enabling self-healing on 401/403.
- `AlgoliaScraper` and `ShopifyScraper`: generic platform bases (Algolia search API; Shopify `/products.json` catalogs).
- Eight bespoke subclasses: The Last Hunt, Altitude Sports (Algolia); JD Sports, Boutique Endurance, Le Coureur, BlackToe Running, ForeRunners (Shopify, with locale quirks); En Route Run (bespoke — headless Astro storefront with all standard Shopify JSON endpoints 404'd; parses inline hydration JSON).
- `platform_detection.py`: on retailer creation, probes `/products.json` to auto-classify shopify vs custom; validates Algolia credential presence; failures never block creation.

**Execution modes:**
1. Synchronous request-scoped (single shoe / single retailer / MCP `trigger_scrape`) — guarded by `scrape_guard()`, 409 on conflict; the frontend gives these calls a 35-minute axios timeout.
2. Background concurrent (`/scrape/all`): per-retailer worker threads, per-thread DB sessions, SSE progress with full-history replay. Documented as an *additional* path reusing the same per-(shoe, retailer) primitive, not a replacement.

Known operational constraints recorded in project docs: full scrapes take 20–30+ minutes and the MCP `trigger_scrape` full-catalog path reliably times out client-side (workaround: per-shoe calls or the web UI); two retailers are unreachable (Cloudflare-protected, custom platform).

**Retailer Status** (relocated here from the changelog's reference tail, 2026-07-06 — this table is S05's required context; update it whenever a retailer is added, fixed, or goes dark):

| Retailer | Platform | Scraper | Notes |
|---|---|---|---|
| The Last Hunt | Algolia | ✅ | index `PRODUCTS_TLH_en-CA` |
| Altitude Sports | Algolia | ✅ | index `PRODUCTS_ALS_en-CA` |
| JD Sports Canada | Shopify | ✅ | |
| Boutique Endurance | Shopify | ✅ | `/en` locale required |
| Le Coureur | Shopify | ✅ | `/en` locale; some titles stay French |
| BlackToe Running | Shopify | ✅ | English-only |
| ForeRunners | Shopify | ✅ | `shop.forerunners.ca` |
| En Route Run | Shopify (headless Astro) | ✅ | inline variant hydration JSON |
| Boutique Courir | WooCommerce (WordPress) | ✅ | bespoke (R7.4, 2026-10-09): Store API closed to anonymous callers, so search HTML + product JSON-LD; French prices; no sizes listed online |
| Champs Sports Canada | Foot Locker SSR storefront (Express), not Shopify/Algolia | ❌ blocked | marked unscrapable (2026-11-01); bespoke `champs_sports.py` (2026-10-15): server-rendered search tiles + PDP `productLdJson`; men's only (women's excluded); page 1 only (`currentPage` is robots-disallowed); Queue-it script present but no queue seen at probe; from Hetzner (Finland) the site geo-redirects to `footlocker.eu/gdpr`, so production gets no products; works from Canada (2026-11-01) |
| Sport Experts | FGL (Orckestra Composer), Cloudflare-protected | ✅ built (R15.1, 2026-12-07; pending production un-mark) | bespoke `sport_experts.py`, `fetch_backend: "impersonate"`: PDP URLs from the 20 en-CA product sitemaps (search is robots-disallowed), slug heuristic, up to 6 PDPs per search, brand verified on PDP JSON-LD. Real domain `sportsexperts.ca`; row's `base_url` must be `https://www.sportsexperts.ca`. Dry-run only from a residential IP; Hetzner run unverified |
| Sporting Life | Cloudflare-protected | ❌ blocked | R15 (2026-12-07): even `/robots.txt` sits behind a Cloudflare managed JS challenge, so L0 and L1 get 403 and the probe won't fetch without robots.txt. D3a allows trying; L2 (JS challenge pass) untried. Stays dark |
| SportChek | FGL, Akamai-protected | ❌ blocked | R15 (2026-12-07): L1 passes Akamai, but the PDP is a client-rendered shell with no price until JS runs; real browser (L3) untested. Unscrapable; production mark is a runner step |
| ssense | Cloudflare-protected | ✅ built (R15.1, 2026-12-07; pending production onboarding #15) | bespoke `ssense.py`, `fetch_backend: "impersonate"`: men's designers index -> `/en-ca/men/designers/<slug>/shoes` first page only (search and paging are robots-disallowed, so big brands truncate); JSON-LD price, PDP for original price and sizes; uncarried brands return []. Hetzner run unverified |

_Removed: RunAsYouAre (custom front-end), Adidas & Nike (bot-protected)._

---

## 11. Authentication & Security Posture

**Anton is internet-facing (RA1, deployed on Hetzner) with three independent, layered credential types — design_decisions E9 (RA1.1/RA1.1b/RA1.1c) and E10 (RA2.1).** All three are checked in one app-wide **pure-ASGI** middleware (`app/middleware/auth.py`) — pure-ASGI so SSE and the `/mcp` Streamable-HTTP stream pass through untouched — in this order: named bearer → OAuth 2.1 access token → session cookie. This superseded R2.1's single shared `ANTON_SECRET` (E7, LAN-trust model) once the goal became "reachable from Claude mobile anywhere," which requires a public HTTPS endpoint and per-client revocation that a shared cleartext token can't provide.

**1. Named bearer tokens (`ANTON_TOKENS="name:token,..."`).** Each REST/MCP client — `desktop` (Claude Desktop via `mcp-remote --header`), `loopback` (Son of Anton's internal MCP client, used only when `ANTON_MCP_TRANSPORT=http`; scoped so the secret never reaches an external server) — has its own revocable token, compared with a constant-time, no-short-circuit OR across all entries. The `spa` token was **retired in RA2.1** (see credential 3).

**2. OAuth 2.1 + PKCE, for the claude.ai connector (web + mobile).** claude.ai's connector calls Anton from **Anthropic's cloud infrastructure**, not from the user's device — the reason the endpoint must be public HTTPS at all (a Tailscale/LAN overlay cannot satisfy this). Implementation (`services/oauth.py`, `AntonOAuthProvider`, `routers/oauth.py`): a full OAuth 2.1 authorization server (`mcp[cli]`'s SDK plumbing) with a password-gate login page (`ANTON_LOGIN_PASSWORD`, `secrets.compare_digest`), 256-bit auth codes and tokens stored as SHA-256 hex, 1-hour access / 30-day refresh tokens rotated on use. As of **RA1.1c**, Anton registers as a **public PKCE client** (`token_endpoint_auth_method="none"` when no client secret is configured) rather than requiring a shared confidential secret — the standard, lower-maintenance posture for a single personal connector; a confidential-client path (`client_secret_post`) remains available if a secret is set. Discovery requires **both** `/.well-known/oauth-authorization-server` (RFC 8414, SDK-provided) **and** `/.well-known/oauth-protected-resource` (RFC 9728, added in `routers/oauth.py` — the connector fetches this *first* to learn which authorization server protects the MCP resource; omitting it makes discovery fail silently against whatever the Caddy fallback route serves).

**3. Session cookie, for the SPA (RA2.1).** The SPA is served publicly (`https://anton.musasouled.com`, via Caddy `file_server` over the built `dist/` — see the Caddy split below) and authenticates with an httpOnly `anton_session` cookie issued by `POST /api/auth/session` after a password check against the same `ANTON_LOGIN_PASSWORD`. This retired the baked-in `VITE_ANTON_SECRET` — the built bundle now carries **no credential at all**, closing the RA1 non-goal of shipping a full-access token in a publicly downloadable JS file. Cookies introduce CSRF exposure that bearer auth doesn't: mutating `/api/*` requests authenticated by the cookie require `Origin == ANTON_HOST_URL` (exact match) in addition to `SameSite=Lax`; bearer- and OAuth-authenticated requests carry no cookie and are exempt; GET/HEAD/SSE are always exempt.

**The Caddy split (RA2.1, `deploy/Caddyfile`, live on the host at `/etc/caddy/Caddyfile` — the repo copy is a template, not the running config):** an explicit `@backend` matcher (`/api`, `/api/*`, `/mcp`, `/mcp/*`, `/authorize`, `/token`, `/revoke`, `/oauth/login`, both `.well-known` OAuth paths, `/health`) reverse-proxies to Uvicorn with `flush_interval -1` (unbuffered, streaming-safe) and forwarded headers; everything else falls through to `file_server` over the built SPA with `try_files {path} /index.html` for client-side routing — **no basic_auth**, since the login page + cookie is the gate. Uvicorn is launched with `--proxy-headers --forwarded-allow-ips="*"` (`entrypoint.sh`) so it honors Caddy's `X-Forwarded-Proto: https`; without this, Starlette's own trailing-slash redirects downgrade to `http://`, which OAuth-aware clients correctly refuse to follow (a real bug hit and fixed during RA1.5 cutover).

**The public tier (R9, design_decisions E20).** There is exactly **one public data path**: `GET /api/public/deals` (`routers/public.py`), served to logged-out visitors of `/deals` (the run-club link, "Musa's picks"). It is in `PUBLIC_PATHS` as that exact string (no prefix match), returns a `PublicDeal` projection built field by field from an allowlist (never `from_attributes`; no `notes`, `target_price`, `size_fit` or watchlist data), takes no query parameters, does no scrape work, is rate-limited per IP (`public_limiter`, 60/min) and sent with `Cache-Control: public, max-age=300`. The logged-out SPA calls only that endpoint plus the `/api/auth/session` probe. `tests/test_public_surface.py` pins `PUBLIC_PATHS` and asserts every other registered route answers 401 logged-out (INV-10). Caddy adds `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options DENY`, `X-Robots-Tag: noindex, nofollow`, a minimal `Permissions-Policy` and a report-only CSP site-wide, and `robots.txt` disallows all. On top of the per-IP login limiter, a global ceiling of 50 wrong passwords per hour across all IPs (`LOGIN_GLOBAL_FAILURE_LIMIT_PER_HOUR`) covers both password endpoints.

**Leaked-password / lost-device playbook (R9.2; lives here only, deliberately not shown in the app so a holder of a leaked password isn't handed recovery steps).** "Sign out everywhere" deletes every browser session and every OAuth token and auth code (the claude.ai connector); named bearer tokens are untouched. It is available from Settings → Security (`POST /api/auth/sign-out-everywhere`), and over SSH as `python -m app.scripts.sign_out_everywhere`. It is deliberately not an MCP tool. If the password itself may be compromised: (1) change `ANTON_LOGIN_PASSWORD` in the server's `.env`; (2) run `docker compose up -d --force-recreate` (not `restart`, which does not re-read `env_file`); (3) at boot `check_password_rotation` compares a scrypt-salted fingerprint stored in `AppSettings` (`login_password_fingerprint`) and signs everyone out on a mismatch; (4) sign in again and reconnect the claude.ai connector. If a bearer token leaked, rotate it in `ANTON_TOKENS` as before. A device that is offline keeps its cached reads until it next reaches the server.

Facts a due-diligence review must state plainly:

- **Public allowlist (no token):** `GET /`, `GET /health`, `GET /api/health`, `GET /api/public/deals` (R9.3), both `.well-known` OAuth discovery paths, `/authorize`, `/token`, `/revoke`, `/oauth/login`, `POST/GET/DELETE /api/auth/session` (each validates internally — safe to expose; can't require the cookie it's about to issue), the SPA's static assets (served by Caddy, never by this backend), and all CORS `OPTIONS` preflight. Everything else — every destructive REST endpoint, the scrape triggers, the **MCP write tools**, and `POST /api/chat/message` (the paid-LLM proxy) — requires one of the three credentials above.
- The server **binds loopback inside the container**; Caddy is the only public listener, terminating TLS and reverse-proxying to `127.0.0.1:8000`. The app **fails fast** at startup if `ANTON_TOKENS` is unset (`require_auth_config()`).
- Secrets live in `backend/.env` on the **server** (never committed, never synced from a laptop `.env`) — gitignored. The SPA bundle now carries **zero** secrets (RA2.1); provider API keys still never ship to the frontend (the chat proxy pattern holds, unchanged since R2.1).
- Every 401 is logged at WARNING with source IP; per-IP rate limiting applies to both auth failures (`auth_failure_limiter`) and login attempts (`login_failure_limiter`), returning 429 + `Retry-After` after the burst (RA1.3).
- Scraper-side: a distinct, honest User-Agent is configurable; rate-limiting sleeps are baked into the base scraper. The system deliberately declined to add paid Cloudflare-bypass services.

**Deliberately not (yet) covered:** rate limiting is per-IP and in-process (single-worker, INV-9 — a second worker would need a shared store); OAuth/session token revocation is DB-row deletion, not a hot-rotation UX; Dynamic Client Registration is disabled (the connector is one statically-registered client in `.env`, by design — no self-registration surface).

Net: the security architecture is now "public internet, single tenant, three layered credential types, no shared secret ships in any client artifact." This is the substrate every further exposure-increasing step (a second MCP client such as ChatGPT, a native mobile app) builds on — adding a client generally means extending the static OAuth client registry, not re-architecting auth.

---

## 12. Data Flow

### Deal pipeline
```
seed_data.py / UI ──▶ shoes, retailers
trigger (UI/REST/MCP) ─▶ lock ─▶ registry ─▶ per-(shoe,retailer):
   search_products_filtered ─▶ get_product_details
   ─▶ DealStore.record_price (append price_records)
   ─▶ qualify: price < msrp (no MSRP → no deal; B9-v2)
        yes ─▶ upsert_deal (refresh image/sizes; re-price on price/target change)
        no  ─▶ deactivate_deal (per-URL)
   ─▶ deactivate_orphaned_deals (URLs absent from this non-empty search)
   ─▶ stamp retailer.last_scraped_at
promo detection (homepage regex heuristics) ─▶ promo_codes upsert
Consumers: Deals page (via /watchlist), Home top-deals, MCP deal tools,
           replacement-deal hints in the retirement pipeline
```

### Run data — every ingestion path converges on `activities`
All three sources produce the same two rows via `rotation.log_run`: one canonical `Activity` (`source` discriminated) + one `ShoeRun` attribution.

1. **Manual**: UI LogRunDialog → `POST /log-run` → `rotation.log_run(source="manual")` → Activity + attribution → checkpoint flag → optional journal prompt.
2. **COROS** (two variants):
   - *Backend direct sync* (R5.7, **the primary path**): `coros_poller` (scheduled, default 15 min, on the shared scheduler) → `coros_mcp_client` (OAuth'd MCP, prose parsing) → `pending_coros_runs` (deduped on `label_id` and against logged runs; shoe suggestion attached) → runner confirms in the app inbox **or** via Claude (`confirm_pending_coros_runs`) → `coros.confirm_run` → `rotation.log_run(source="coros")`, which also resolves the pending row. The poller never writes runs or mileage.
   - *Claude-mediated* (secondary since R5.7): the `sync_coros_runs` prompt now reads the same pending queue via `fetch_unsynced_coros_runs`, so Claude and the app see one inbox; the COROS connector remains installed for analysis (reviews, planning), not logging.
3. **Strava historical** (completed, one-time): export CSV → `import_strava.py` → activities with `source='strava'` (idempotent on `strava_activity_id`, `raw_json` preserved). The original gear-mapping + backfill reconciliation ran against the old two-store layout and its results were made permanent by the `canonical_activities` migration; re-running the importer against a fresh export remains supported and updates rows in place.

### Read-side convergence
All training-facing reads flow through `activities.unified_activities` — now a single query over the canonical table (runs + attribution join) → Training page, `/training/summary`, `/training/records`, Home training pulse, and the equivalent MCP tools — one seam, one set of numbers.

### Chat data flow
Browser (localStorage history) → `/api/chat/message` → provider loop ↔ MCP tools (in-process) ↔ services ↔ SQLite → SSE back to browser. Resources are additionally pre-injected at conversation start and readable on demand via @-mention pills.

---

## 13. External Integrations & Major Dependencies

| Integration | Direction | Coupling / failure mode |
|---|---|---|
| 8 retailer storefronts (Algolia ×2, Shopify ×5, headless Astro ×1) | outbound scrape | Highest-churn boundary in the system. Mitigations: platform base classes, Algolia self-rediscovery, dynamic scrapers from DB config, per-retailer error isolation, dry-run scrapability testing. Per-retailer status: the table in §10. |
| External COROS MCP (`mcpus.coros.com/mcp`) | **consumed by this backend** (R5.7, OAuth 2.1 client: DCR + PKCE + rotating refresh tokens) and, separately, by Claude Desktop for analysis | Tokens Fernet-encrypted in `coros_connection`; absence of `COROS_TOKEN_KEY` disables the feature (not an error). Results are prose — `coros_mcp_client` parses them against fixture contract tests and fails loudly on drift. |
| Anthropic / OpenAI / Google APIs | outbound (chat) | Provider strategy isolates SDK differences; availability surfaced per-key in `/chat/providers`; hard-coded model catalogs are a drift point. |
| Strava bulk export | offline file input | No live Strava API dependency; import now targets `activities` directly; import assumptions (duplicate headers, UTC dates, gear whitespace) codified with a self-checking assertion. |
| Claude Desktop | inbound MCP client via `mcp-remote` | Consumes tools/resources/prompts/sampling. |

Critical library pins with recorded reasons: FastAPI 0.109 + Starlette 0.35.1 + sse-starlette 1.8.2 (dependency-triangle resolution around `mcp[cli]` 1.28.0); uvicorn/httpx bumped to satisfy `mcp[cli]`. Playwright is both a scraping dependency and an operational one (browser binaries required). APScheduler is declared but unused — a dependency without an architecture behind it yet.

---

## 14. Current Strengths

1. **Genuine layering with single-authority logic.** The refactor produced a real services layer; the "one sanctioned write path" for runs and the shared retirement-pipeline computation eliminate whole classes of drift bugs (Home and Shoes literally cannot disagree). Routers and MCP tools are demonstrably thin on the newer surfaces.
2. **API-first, multi-client-ready contracts.** Server-computed derived fields, aggregate-per-page endpoints, and identical numbers across web/MCP position the platform well for the anticipated mobile client — this discipline is the most valuable long-term asset in the codebase.
3. **The seam pattern, proven.** The `activities.py` read seam was designed so its internals could be swapped without callers noticing — and Phase 5 did exactly that: the two-store union became a single canonical-table query while `strava_stats`, `home`, the routers, and every response shape stayed untouched. Designing seams and then cashing them in is now demonstrated practice here, not aspiration.
4. **Migration discipline.** The `canonical_activities` migration is a reference example: reversible downgrade, pre-migration backup, live pre/post reconciliation (run counts, total km, attribution counts, zero per-shoe mileage drift), full test suite green, and UI verification across the affected pages — all recorded in the decision log.
5. **A serious, complete MCP implementation.** All four primitives, sampling, resource templates with dual markdown/JSON payloads, and the self-consuming chat client make the AI surface automatically congruent with the app's capabilities. This is architecture, not a bolt-on.
6. **Data-integrity engineering on ingestion.** Idempotent upserts keyed on stable external IDs, two-tier COROS dedup, raw_json escape hatches, a CSV self-check assertion, and (historically) plan-before-write backfill with human-gated ambiguity — the pipelines are designed around "never silently double-count," and the canonical table now enforces it structurally.
7. **Deliberate concurrency design.** The scrape lock's rationale (unbounded stacked scrapes → "scraping forever"), the replay-on-subscribe SSE state manager with its atomicity comment, per-thread DB sessions, and the cancel-scope-confining chat task are all correct solutions with the reasoning written down.
8. **Institutional memory.** `docs/changelog.md` (the session log) as a decision log, §-referenced planning docs, and unusually explanatory comments make the codebase auditable — this document was possible largely because of that habit.
9. **Graceful degradation as a pattern.** Missing COROS creds disable a feature cleanly; failed resource preloading falls back to tools; missing scrapers skip with warnings; sampling-unsupported clients get an actionable error.

---

## 15. Architectural Weaknesses

Ordered roughly by how much they constrain the "long-term platform" ambition. (Import-level detail for several of these lives in `dependency_graph.md` §§7–10.)

1. ~~**Zero authentication across three mutation surfaces**~~ **RESOLVED (R2.1, 2026-07-07; superseded by RA1.1/RA1.1b/RA1.1c and RA2.1).** Three layered credential types now gate all mutation surfaces — named bearer tokens, OAuth 2.1 for the claude.ai connector, session cookie for the SPA — see §11 and design_decisions E9/E10. TLS is live (Caddy, Let's Encrypt) and the SPA carries no baked secret. The item is kept here (struck through) rather than deleted so the "this dominated everything" history stays visible.
2. **Single-process assumptions baked into operational state.** The scrape lock is a `threading.Lock`; scrape progress is in-memory pub/sub; both silently break under multiple Uvicorn workers or any horizontal move. Fine now, but it's an invisible constraint — nothing enforces or documents "must run with one worker."
3. **The run feed is canonical now, but still computed whole-table in Python.** Phase 5 removed the union/dedup cost, yet `unified_activities` still loads every run row (933 activities and growing) and filters/sorts in Python on every call — and Home calls it too, against its own <200 ms budget. The watchlist endpoint similarly reduced all price records in Python until 2026-10-10; it now reduces them in SQL. Both remain explicitly justified at personal scale; the next step is indexed date-range queries against the table that now exists.
4. **The `ShoeRun` proxy layer is a compatibility asset with hidden costs.** The property proxies preserved every response shape through the migration (a real win), but: each proxied "column" read is a lazy `Activity` load — an N+1 pattern in any un-eager-loaded loop over runs; the attributes silently stopped working in SQLAlchemy `filter()` expressions (query-site code must use `Activity` columns — `coros.py` was migrated correctly, future code must know to); and `avg_pace` re-implements pace formatting inside the ORM class, the third copy of that logic (`rotation`, `coros_client`, the proxy).
5. **Dual schema-management tracks.** `create_all` at startup + Alembic + retained legacy scripts means the schema's source of truth is ambiguous: a model edit without a migration "works" on fresh tables and silently diverges on existing ones. The canonical-activities migration shows the right discipline, but the mechanism doesn't require it. The live DB and five backup copies in the working tree compound the ambiguity about what state is canonical.
6. **Stringly-typed cross-domain bridge.** `shoe_type` free strings link owned shoes to replacement deals; brand/model substring heuristics link images. Both are honestly labeled, but as the platform grows they're the classic silent-mismatch surface (a typo'd type yields zero replacement hints with no error). The vocabulary also exists in three places (backend strings, frontend `lib/shoeTypes.js`, MCP docstrings).
7. **Client-held state that arguably belongs to the platform.** Chat conversations (localStorage, device-bound, 50-cap, quota-trimmed) and checkpoint-prompt history live only in one browser — at odds with the multi-client trajectory everything else is designed for.
8. **Scraper fragility is structural, not incidental.** The highest-value data source depends on eight third-party frontends, sync Playwright inside request threads, and regex promo heuristics. The architecture mitigates well (isolation, rediscovery, dry-runs) but there is no scrape-run history table or failure-trend observability — degradation is only visible in logs and `last_scraped_at`.
9. **Drift-prone duplications at the edges.** Hard-coded model catalogs in `chat.py` vs. prefix routing in `chat_service`; the `scraper_manager` compat shim and the `coros_sync → owned_shoes` router-to-router import lingering past their refactors ("Task D"); APScheduler declared but unused. Individually trivial, collectively the tax of a fast-moving solo project.
10. **Mixed transaction-ownership conventions.** Per-method commits (DealStore), self-committing service calls with opt-out flags (rotation), caller-owned commits (settings, import) coexist. Each is locally reasoned, but a scrape is not atomic (partial results persist on failure — arguably desirable, but it's implicit), and the conventions must be held in the head.

Uncertainty note: this audit read all services, the MCP/chat layer, the scraper framework and orchestration, models, representative routers, and the frontend shell in full (re-verifying every module the Phase-5 migration touched); individual retailer subclass internals, every page component, `schemas.py`, and the test bodies were reviewed structurally rather than line-by-line. Nothing observed suggests those areas deviate from the patterns described.

---

## 16. Recommended Long-Term Improvements

Directional, in dependency order — no implementation detail intended. (Item 3 from the original audit — build the canonical `activities` table — **shipped on 2026-07-04** and has been replaced by its follow-ons.)

1. **Do the security pass before any exposure-increasing feature.** A single shared bearer token covering `/api` and `/mcp`, plus defaulting the bind to loopback, converts the trust model from "network posture" to "application property." Everything on the wishlist that involves remote transports, ChatGPT integration, or mobile sits behind this.
2. ~~**Resolve schema authority.**~~ **Done (R2.2, 2026-07-07):** Alembic is the single source of truth (startup runs `alembic upgrade head`, `create_all` demoted to test fixtures, baseline recreates the pre-Alembic schema), `legacy_migrations/` deleted, and the live DB + backups moved to `~/anton-data/` with a dated-backup convention. design_decisions A6 → Superseded.
3. **Cash in the canonical table on the read side.** `unified_activities` (and Home through it) can now be indexed date-range queries instead of whole-table Python passes; the seam guarantees callers won't notice. Same treatment eventually for the watchlist reduction.
4. ~~**Shrink the `ShoeRun` proxy surface deliberately.**~~ *(done 2026-10-10: the proxies are deleted, B5 superseded; the seam is `shoe_run.activity` plus `rotation.shoe_run_payload`.)* Original text: Treat the proxies as a migration bridge, not a permanent API: eager-load the attribution→activity join at every list seam now (killing the N+1), single-source pace formatting in a pure module importable by both models and services, and over time move readers onto `UnifiedActivity`/`Activity` directly so the filter-vs-attribute trap disappears.
5. **Promote the shoe-type bridge from string to reference.** A small controlled vocabulary (lookup table or enum) shared by `shoes` and `owned_shoes` — and served to the frontend — keeps the deliberate no-FK independence between domains while eliminating silent string-mismatch failures in replacement-deal logic.
6. **Make scraping an observable job system.** A persisted scrape-run/attempt record (per retailer: started, finished, products, errors) turns "is Altitude quietly broken?" from log archaeology into a queryable trend — and is the natural substrate if the unused APScheduler dependency ever becomes real scheduled scraping. This also forces a decision on the single-process lock (either document one-worker as a hard invariant or move coordination into the DB).
7. **Move Anton's memory server-side.** ✅ **Done (R2.6, 2026-07-08).** Chat conversations and checkpoint-prompt state now persist in `chat_conversations` / `checkpoint_prompts` (design_decisions C10 ← C8); the assistant is aligned with the API-first, multi-client principle and the backlogged agents (R3) can share conversational context.
8. **Retire the transition scaffolding on a schedule.** The `scraper_manager` shim and hard-coded chat model catalogs are each one-session cleanups; batching them into an explicit "debt sweep" keeps the decision-log habit trustworthy. (`dependency_graph.md` §11 sequences these. The changelog's stale overview tail, formerly on this list, was pruned 2026-07-06.)
9. **Codify the invariants this document describes.** The strongest properties here — single run write path, canonical-activity uniqueness, deal-qualification rule, mileage counter identity, the strava archive-preservation rule — are currently enforced by convention plus tests. A short INVARIANTS section (in `CLAUDE.md`, per the final review §3.1) that future work must check against is cheap insurance for a platform intended to outlive any one refactor.

---

*Maintenance note: this document is Anton's primary technical reference, with `docs/dependency_graph.md` as its import-level companion. Update both when a §-numbered plan phase ships, when a table or router is added, and whenever an invariant in §6 changes. Last structural event reflected: the `msrp_drives_deals` migration (2026-07-06; docs reconciled same day).*
