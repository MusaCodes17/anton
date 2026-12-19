"""
Database models using SQLAlchemy ORM
"""
from datetime import datetime
from sqlalchemy import BigInteger, Column, Index, Integer, String, Float, Boolean, DateTime, Date, ForeignKey, Text, JSON, UniqueConstraint
from sqlalchemy.orm import relationship
from sqlalchemy.sql import false, func
from app.database import Base


class Shoe(Base):
    """
    Model for tracking specific running shoes we want to monitor
    """
    __tablename__ = "shoes"

    id = Column(Integer, primary_key=True, index=True)
    brand = Column(String(100), nullable=False, index=True)  # e.g., "Adidas", "Nike"
    model = Column(String(200), nullable=False, index=True)  # e.g., "Adizero Adios Pro 3"
    shoe_type = Column(String(50), nullable=True)  # e.g. "long_distance_racer"
    # Size intentionally removed: we track a model across ALL sizes so the
    # scraper isn't restricted to one exact size that may be out of stock.
    # MSRP drives deal qualification: a deal exists when a retailer's price is
    # below this list price, and savings % is measured against it (see
    # DealStore.upsert_deal / orchestrator). Nullable so a shoe can be tracked
    # before its MSRP is known — but such a shoe can't produce deals until set.
    msrp = Column(Float, nullable=True)  # Manufacturer's list price — the deal reference
    # target_price is now an optional personal "ping me at this price" threshold.
    # It no longer affects qualification or savings — MSRP does. Kept nullable so
    # it can be omitted entirely.
    target_price = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)  # Any additional notes
    is_active = Column(Boolean, default=True)  # Whether to actively monitor this shoe
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    price_records = relationship("PriceRecord", back_populates="shoe", cascade="all, delete-orphan")
    deals = relationship("Deal", back_populates="shoe", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Shoe {self.brand} {self.model}>"


class Retailer(Base):
    """
    Model for trusted Canadian retailers to scrape
    """
    __tablename__ = "retailers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False, unique=True)  # e.g., "The Last Hunt"
    base_url = Column(String(500), nullable=False)  # e.g., "https://www.thelasthunt.com"
    is_active = Column(Boolean, default=True)  # Whether this retailer is enabled
    scraping_enabled = Column(Boolean, default=True)  # Whether to scrape this retailer
    # Platform backing this retailer's storefront. "shopify"/"algolia" retailers get a
    # generic scraper built automatically (see registry.build_dynamic_scraper);
    # "custom" means no scraper exists yet and scraping stays disabled. Existing rows
    # default to "custom" — they keep working via their hardcoded subclass scrapers,
    # which are looked up by name first regardless of this column.
    platform = Column(String(20), nullable=False, default="custom", server_default="custom")
    last_scraped_at = Column(DateTime(timezone=True), nullable=True)
    # Platform-specific scraper settings. In practice only platform="algolia"
    # rows populate it, holding the credential payload the dynamic scraper needs:
    # algolia_app_id / algolia_api_key / algolia_index / algolia_product_path.
    # (Shopify rows need nothing here; the retired CSS-selector scrapers that once
    # stored selectors/patterns are long gone.) NULL for shopify/custom.
    scraper_config = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    price_records = relationship("PriceRecord", back_populates="retailer", cascade="all, delete-orphan")
    deals = relationship("Deal", back_populates="retailer", cascade="all, delete-orphan")
    promo_codes = relationship("PromoCode", back_populates="retailer", cascade="all, delete-orphan")
    scrape_runs = relationship("ScrapeRun", back_populates="retailer", cascade="all, delete-orphan")

    @property
    def active_promo_codes(self):
        """Active promo codes only, newest first — used in API responses."""
        return sorted(
            [c for c in self.promo_codes if c.is_active],
            key=lambda c: c.detected_at or datetime.min,
            reverse=True,
        )

    def __repr__(self):
        return f"<Retailer {self.name}>"


class PriceRecord(Base):
    """
    Historical price records for shoes at different retailers
    """
    __tablename__ = "price_records"

    id = Column(Integer, primary_key=True, index=True)
    shoe_id = Column(Integer, ForeignKey("shoes.id"), nullable=False, index=True)
    retailer_id = Column(Integer, ForeignKey("retailers.id"), nullable=False, index=True)
    product_url = Column(Text, nullable=False)  # Direct link to the product
    price = Column(Float, nullable=False)
    original_price = Column(Float, nullable=True)  # Original price if on sale
    in_stock = Column(Boolean, default=True)
    size_available = Column(Boolean, default=True)  # Whether at least one size is in stock
    sizes_available = Column(JSON, nullable=True)  # e.g. ["8", "8.5", "9", "10"] — None for pre-migration rows
    image_url = Column(Text, nullable=True)  # Product image (direct CDN URL)
    colorway = Column(String(200), nullable=True)  # e.g. "Black / White - Grey"
    scraped_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    # watchlist window queries (perf 2026-10-10)
    __table_args__ = (
        Index("ix_price_records_shoe_price_id", "shoe_id", "price", "id"),
        Index("ix_price_records_shoe_retailer_scraped_id", "shoe_id", "retailer_id", "scraped_at", "id"),
    )

    # Relationships
    shoe = relationship("Shoe", back_populates="price_records")
    retailer = relationship("Retailer", back_populates="price_records")

    def __repr__(self):
        return f"<PriceRecord {self.shoe_id} @ {self.retailer_id}: ${self.price}>"


class Deal(Base):
    """
    Active deals when a retailer's price drops below the shoe's MSRP.

    savings_amount / savings_percent are measured against MSRP (msrp - price).
    target_price is a reference snapshot of the shoe's optional threshold at
    detection time; it no longer affects qualification or savings.
    """
    __tablename__ = "deals"

    id = Column(Integer, primary_key=True, index=True)
    shoe_id = Column(Integer, ForeignKey("shoes.id"), nullable=False, index=True)
    retailer_id = Column(Integer, ForeignKey("retailers.id"), nullable=False, index=True)
    current_price = Column(Float, nullable=False)
    target_price = Column(Float, nullable=True)  # optional threshold snapshot (not used in math)
    savings_amount = Column(Float, nullable=False)  # msrp - price
    savings_percent = Column(Float, nullable=False)  # (msrp - price) / msrp * 100
    product_url = Column(Text, nullable=False)
    in_stock = Column(Boolean, default=True)
    sizes_available = Column(JSON, nullable=True)  # e.g. ["8", "8.5", "9", "10"] — None for pre-migration rows
    image_url = Column(Text, nullable=True)  # Product image (direct CDN URL)
    colorway = Column(String(200), nullable=True)  # e.g. "Black / White - Grey"
    is_active = Column(Boolean, default=True, index=True)  # Whether deal is still valid
    detected_at = Column(DateTime(timezone=True), server_default=func.now())
    # When a scrape or external report last confirmed this deal (naive UTC).
    # NULL for deals not re-confirmed since the column was added; readers fall
    # back to detected_at. Drives expiry of external deals (D9a).
    last_seen_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    shoe = relationship("Shoe", back_populates="deals")
    retailer = relationship("Retailer", back_populates="deals")

    def __repr__(self):
        return f"<Deal {self.shoe_id} @ {self.retailer_id}: ${self.current_price} (Save {self.savings_percent}%)>"


class PromoCode(Base):
    """
    Discount / coupon codes for a retailer (e.g. "Extra 20% off with 20FOR200").

    Codes are either auto-detected from a retailer's site during scraping
    (source="scraped") or added manually by the user (source="manual").
    """
    __tablename__ = "promo_codes"

    id = Column(Integer, primary_key=True, index=True)
    retailer_id = Column(Integer, ForeignKey("retailers.id"), nullable=False, index=True)
    code = Column(String(50), nullable=False)  # e.g. "20FOR200"
    description = Column(Text, nullable=True)  # e.g. "Extra 20% off orders over $200"
    discount_percent = Column(Float, nullable=True)  # e.g. 20.0
    discount_amount = Column(Float, nullable=True)  # flat dollar discount, if any
    source = Column(String(20), default="scraped")  # "scraped" | "manual"
    source_url = Column(Text, nullable=True)  # page the code was found on
    is_active = Column(Boolean, default=True, index=True)
    detected_at = Column(DateTime(timezone=True), server_default=func.now())
    last_seen_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    retailer = relationship("Retailer", back_populates="promo_codes")

    def __repr__(self):
        return f"<PromoCode {self.code} @ {self.retailer_id}>"


class ScrapeRun(Base):
    """
    Observability record for a single retailer's scrape attempt (R2.5).

    Grain is **one row per retailer per scrape attempt**. Two writers:
    - `ScrapeOrchestrator.scrape_retailer()` (trigger="background"|"manual"|
      "scheduled") — full-catalog runs; the signal that answers "is Altitude
      quietly broken?" A `success` run with `products_found == 0` is the
      tell-tale. These drive the health/watchdog computation.
    - `ScrapeOrchestrator.scrape_shoe()` (trigger="shoe-sync") — per-shoe
      targeted sync; one row per retailer per call. Excluded from health and
      watchdog so a shoe not stocked at a retailer (0 products) doesn't look
      like a broken retailer. Visible in the flat recent-runs log.

    Read by `services/scrape_history.py`. Disposable deals-domain telemetry —
    cascade-deleted with its retailer (history is sacred in training,
    disposable in deals, CLAUDE.md §2.6).
    """
    __tablename__ = "scrape_runs"

    id = Column(Integer, primary_key=True, index=True)
    retailer_id = Column(Integer, ForeignKey("retailers.id"), nullable=False, index=True)
    # A run is stamped "running" on creation and committed immediately so an
    # in-flight (or crashed-mid-scrape) attempt is visible, then finalized to
    # "success" | "error" when the retailer's shoe list is exhausted.
    status = Column(String(20), nullable=False, default="running", server_default="running")
    # How the scrape was triggered — "background" (POST /scrape/all),
    # "manual" (POST /scrape/retailer/{id}), "scheduled" (APScheduler nightly),
    # or "shoe-sync" (POST /scrape/shoe/{id} and MCP trigger_scrape per shoe).
    trigger = Column(String(20), nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    shoes_scraped = Column(Integer, nullable=False, default=0)
    products_found = Column(Integer, nullable=False, default=0)
    prices_recorded = Column(Integer, nullable=False, default=0)
    deals_found = Column(Integer, nullable=False, default=0)
    # Joined per-item error strings (truncated) when status == "error"; NULL on
    # a clean run. Not a stack trace — a human-readable "what went wrong".
    error = Column(Text, nullable=True)

    # Relationships
    retailer = relationship("Retailer", back_populates="scrape_runs")

    def __repr__(self):
        return f"<ScrapeRun {self.retailer_id} {self.status} products={self.products_found}>"


class OwnedShoe(Base):
    """
    A shoe in the user's personal rotation — separate from `Shoe` (which is
    for deal-tracking). Owning a shoe and watching it for deals are
    independent: an owned shoe may have no corresponding tracked `Shoe` row,
    and vice versa.
    """
    __tablename__ = "owned_shoes"

    id = Column(Integer, primary_key=True, index=True)
    brand = Column(String(100), nullable=False, index=True)
    model = Column(String(200), nullable=False, index=True)
    nickname = Column(String(100), nullable=True)  # e.g. "Race day Adios"
    shoe_type = Column(String(50), nullable=True)  # e.g. "Tempo shoe"
    purchase_date = Column(Date, nullable=True)
    starting_mileage = Column(Float, nullable=False, default=0)  # km already on the shoe when added
    current_mileage = Column(Float, nullable=False, default=0)  # starting_mileage + sum(runs)
    status = Column(String(20), nullable=False, default="active")  # active | retired | for_sale
    purchase_price = Column(Float, nullable=True)  # what was paid; cost-per-km is derived, not stored
    purchase_retailer = Column(String(100), nullable=True)  # R5.3: where it was bought — a recorded string, never an FK to deals/retailers (B1)
    purchase_url = Column(Text, nullable=True)  # R5.3: the product page it was bought from — recorded fact, not a link to a tracked deal (B1)
    mileage_limit = Column(Float, nullable=True)   # km at which this shoe should be retired (user-set)
    image_url = Column(Text, nullable=True)  # manually-set product image; overrides any auto-matched image
    # R3.3: runner-authored (or LLM-drafted + runner-edited) review stored alongside the shoe.
    # Written by rotation.store_shoe_review; null until the review workflow runs.
    review_draft = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    runs = relationship("ShoeRun", back_populates="owned_shoe", cascade="all, delete-orphan")
    notes_entries = relationship("ShoeNote", back_populates="owned_shoe", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<OwnedShoe {self.brand} {self.model} ({self.current_mileage}km)>"


class Activity(Base):
    """
    Canonical record of a single physical activity — the one place every run
    lives (§3 Phase-5). Supersedes the old two-store split of
    `strava_activities` + data-bearing `shoe_runs`: a Strava-export run, a
    COROS-synced run, and a manually-logged run are all just Activity rows,
    distinguished by `source`. `shoe_runs` now merely *attributes* an activity
    to an owned shoe.

    Columns are a superset of the old `strava_activities` schema so the frozen
    bulk-export archive survives intact (raw_json, fit_filename, cadence, ...).
    External ids are the dedup/idempotency keys: `strava_activity_id` for
    re-imports, `coros_activity_id` for COROS sync. Pace is stored as
    seconds-per-km (int); formatting to "M:SS/km" happens at the boundary.
    """
    __tablename__ = "activities"
    # R2.3: composite index serving the unified_activities read path — every
    # feed query filters activity_type == "Run" and orders/ranges on run_date.
    __table_args__ = (
        Index("ix_activities_type_run_date", "activity_type", "run_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String(20), nullable=False, index=True)  # strava | coros | manual
    activity_type = Column(String(50), nullable=True, index=True)  # Run / Ride / Walk / ...
    name = Column(String(500), nullable=True)
    description = Column(Text, nullable=True)  # also holds per-run manual notes
    started_at_utc = Column(DateTime, nullable=True)
    started_at_local = Column(DateTime, nullable=True)
    run_date = Column(Date, nullable=True, index=True)  # local calendar date — dedup/match key
    distance_km = Column(Float, nullable=True)
    moving_time_s = Column(Integer, nullable=True)
    elapsed_time_s = Column(Integer, nullable=True)
    avg_hr = Column(Integer, nullable=True)
    max_hr = Column(Integer, nullable=True)
    avg_pace_s_per_km = Column(Integer, nullable=True)
    elevation_gain_m = Column(Float, nullable=True)
    avg_cadence = Column(Float, nullable=True)
    calories = Column(Float, nullable=True)
    # Training depth (R2.7 T1). All nullable — existing rows stay untagged/unscored.
    training_load = Column(Float, nullable=True)  # COROS training-load score; null if unavailable
    training_focus = Column(String(50), nullable=True)  # coaching label, e.g. "Aerobic base"
    # Start location (R5.4.1): rounded to ~100 m (app/utils/location.py); never a track.
    start_lat = Column(Float, nullable=True)
    start_lng = Column(Float, nullable=True)
    location_label = Column(String(200), nullable=True)  # human label, e.g. "Montreal Run"
    # R5.4.2: from the Strava export's weather (raw_json); null for COROS/manual
    weather_temp_c = Column(Float, nullable=True)
    apparent_temp_c = Column(Float, nullable=True)
    humidity_pct = Column(Float, nullable=True)
    wind_speed_m_s = Column(Float, nullable=True)
    # Controlled vocabulary (app/utils/activity_tags.py, ACTIVITY_TAGS) — the
    # governing input for PB eligibility (R2.7 T3), race promotion (T6), and the
    # weekly-summary agent (R3.1). Indexed: the PB query filters on it.
    activity_tag = Column(String(30), nullable=True, index=True)
    best_km_pace_s = Column(Integer, nullable=True)  # best consecutive-km pace within the run (s/km); null if <1km
    # R11.4: removes the run from DERIVED analytics only (readiness, block
    # comparison, load/form trends, best-effort records) -- never from the
    # mileage ledger, shoe attribution, or volume totals (INV-1/INV-2).
    # exclude_reason is from app/utils/exclusion_reasons.py (EXCLUDE_REASONS);
    # reason + note are cleared whenever the flag is cleared.
    exclude_from_analysis = Column(Boolean, nullable=False, default=False, server_default=false())
    exclude_reason = Column(String(30), nullable=True)
    exclude_note = Column(String(200), nullable=True)
    strava_activity_id = Column(BigInteger, nullable=True, unique=True, index=True)
    coros_activity_id = Column(String(100), nullable=True, index=True)
    gear_name = Column(String(200), nullable=True, index=True)
    fit_filename = Column(String(300), nullable=True)
    grade_adjusted_distance_m = Column(Float, nullable=True)
    raw_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # One attribution at most (a run is worn by one shoe).
    attribution = relationship(
        "ShoeRun", back_populates="activity", uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self):
        return f"<Activity {self.id} {self.source} {self.activity_type} {self.run_date}>"


class ShoeRun(Base):
    """
    Attribution row (§3 Phase-5): links a canonical `Activity` to the owned
    shoe it was run in. Run data (distance, date, pace, HR, source) lives on
    the Activity — this table answers only "which shoe ran it". `activity_id`
    is unique: an activity is attributed to at most one shoe.

    Retained as `shoe_runs` (not renamed) so the many owned-shoe relationships,
    mileage accounting, and response shapes keep working; readers join through
    to the activity for the run fields.
    """
    __tablename__ = "shoe_runs"

    id = Column(Integer, primary_key=True, index=True)
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=False, unique=True, index=True)
    owned_shoe_id = Column(Integer, ForeignKey("owned_shoes.id"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    owned_shoe = relationship("OwnedShoe", back_populates="runs")
    activity = relationship("Activity", back_populates="attribution")

    # Run data lives on `activity`; read `shoe_run.activity.<field>` (proxies retired 2026-10-10, B5 superseded).
    # Eager-load `ShoeRun.activity` (contains_eager) at every list seam; filter on `Activity` columns.

    def __repr__(self):
        return f"<ShoeRun activity={self.activity_id} shoe={self.owned_shoe_id}>"


class ShoeNote(Base):
    """
    A journal entry about an owned shoe — replaces the old single `notes`
    free-text column with a timestamped, mileage-anchored history. Entries
    are either written by hand (`triggered_by="manual"`) or prompted by a
    100km mileage checkpoint (`triggered_by="checkpoint"`).
    """
    __tablename__ = "shoe_notes"

    id = Column(Integer, primary_key=True, index=True)
    owned_shoe_id = Column(Integer, ForeignKey("owned_shoes.id"), nullable=False, index=True)
    body = Column(Text, nullable=False)
    mileage_at_note = Column(Float, nullable=False)  # shoe's current_mileage when the note was written
    triggered_by = Column(String(20), nullable=False, default="manual")  # manual | checkpoint
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    owned_shoe = relationship("OwnedShoe", back_populates="notes_entries")

    def __repr__(self):
        return f"<ShoeNote shoe={self.owned_shoe_id} @ {self.mileage_at_note}km>"


class AppSettings(Base):
    """
    Simple key/value store for app-level state that doesn't belong in a
    dedicated table. Currently used to track `last_coros_sync_at`.
    """
    __tablename__ = "app_settings"

    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=True)

    def __repr__(self):
        return f"<AppSettings {self.key}={self.value!r}>"


class PlannedRace(Base):
    """
    A race the user is training toward (P3.4). The next upcoming race is the
    most time-sensitive thing on the Training page, so it sits above the
    trends. Derived fields (days/weeks remaining, target pace) are computed at
    the API boundary, never stored.
    """
    __tablename__ = "planned_races"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    race_date = Column(Date, nullable=False, index=True)
    distance_km = Column(Float, nullable=True)
    target_time_s = Column(Integer, nullable=True)   # goal finish time in seconds
    location = Column(String(200), nullable=True)
    planned_shoe_id = Column(Integer, ForeignKey("owned_shoes.id"), nullable=True)
    notes = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="planned", server_default="planned")  # planned | completed | skipped | dnf
    result_time_s = Column(Integer, nullable=True)   # actual finish time, set on completion
    # R2.7 T7: the canonical run this race *was*, set on completion/promotion so the
    # past-race row deep-links to the activity's full stats. Nullable — planned and
    # manually-completed races have no linked Activity.
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships (no back_populates — neither owned_shoes nor activities needs to know)
    planned_shoe = relationship("OwnedShoe")
    activity = relationship("Activity")

    def __repr__(self):
        return f"<PlannedRace {self.name!r} @ {self.race_date}>"


class StravaGearMapping(Base):
    """
    Maps an exact (stripped) Strava gear string to an owned shoe.

    `owned_shoe_id` is nullable: NULL means "known but unmapped" — e.g. a shoe
    owned before the tracker existed, retired-and-deleted, or deliberately
    skipped. Unmapped gear still imports into strava_activities; it just
    doesn't backfill a shoe run.
    """
    __tablename__ = "strava_gear_mappings"

    id = Column(Integer, primary_key=True, index=True)
    gear_name = Column(String(200), nullable=False, unique=True)  # exact stripped Strava string
    owned_shoe_id = Column(Integer, ForeignKey("owned_shoes.id"), nullable=True)

    # Relationship (no back_populates — owned_shoes doesn't need to know)
    owned_shoe = relationship("OwnedShoe")

    def __repr__(self):
        return f"<StravaGearMapping {self.gear_name!r} -> shoe {self.owned_shoe_id}>"


class AthleteMetric(Base):
    """
    A periodic snapshot of COROS athlete-level fitness (R2.7 T5) — not per
    activity, but per sync. Append-only: each row is one point in time, so the
    Training-tab fitness card reads the newest and the history is preserved for
    future trend views. Written by the COROS poller when the reading changes
    (R8.4.1, design decisions C13) or by hand via `record_athlete_metrics`;
    never computed by Anton.
    """
    __tablename__ = "athlete_metrics"

    id = Column(Integer, primary_key=True, index=True)
    vo2max = Column(Float, nullable=True)                        # ml/kg/min
    threshold_pace_s_per_km = Column(Integer, nullable=True)     # lactate threshold pace
    race_predictions = Column(JSON, nullable=True)               # {"5.0": 1234, "10.0": 2468, ...} distance_km → predicted_s
    running_level = Column(Float, nullable=True)                 # COROS running level score (F3)
    captured_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    def __repr__(self):
        return f"<AthleteMetric vo2max={self.vo2max} @ {self.captured_at}>"


class ChatConversation(Base):
    """
    A persisted Son of Anton conversation (R2.6) — memory moved off browser
    localStorage so it's device-independent and (later, R3) readable by
    server-side agents. The streaming endpoint stays stateless per request;
    this table is written by a separate CRUD surface on stream-end.

    The two message arrays are stored as JSON, not a normalized messages
    table: `display_messages` carries pure UI concerns (tool-call events, pill
    previews, dividers) that don't relationally model well, and at single-user
    scale (cap 50 conversations) normalizing would be speculative infra
    (CLAUDE.md §2.5). `id` is the client-generated UUID — keeping it preserves
    the frontend's in-memory-first / persist-on-first-message flow.
    """
    __tablename__ = "chat_conversations"

    id = Column(String(36), primary_key=True, index=True)  # client crypto.randomUUID()
    title = Column(String(200), nullable=True)
    model = Column(String(60), nullable=True)
    display_messages = Column(JSON, nullable=False, default=list)  # rich UI message array
    api_messages = Column(JSON, nullable=False, default=list)      # LLM-facing message array
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<ChatConversation {self.id} {self.title!r}>"


class CheckpointPrompt(Base):
    """
    Records that the 100 km-checkpoint note prompt was already shown for a shoe
    (R2.6) — UI-state persistence moved off localStorage so it doesn't
    re-prompt on a second device. Not a mileage-ledger fact: the checkpoint
    itself is derived from `current_mileage`; this row only remembers that we
    asked. The (shoe, km) pair is unique — "mark prompted" is idempotent.
    """
    __tablename__ = "checkpoint_prompts"
    __table_args__ = (
        UniqueConstraint("owned_shoe_id", "checkpoint_km", name="uq_checkpoint_prompt_shoe_km"),
    )

    id = Column(Integer, primary_key=True, index=True)
    owned_shoe_id = Column(Integer, ForeignKey("owned_shoes.id"), nullable=False, index=True)
    checkpoint_km = Column(Integer, nullable=False)
    prompted_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f"<CheckpointPrompt shoe={self.owned_shoe_id} @ {self.checkpoint_km}km>"


class OAuthAuthCode(Base):
    """
    Short-lived PKCE authorization code issued by the OAuth 2.1 login flow (RA1.1b).

    The raw code is shown to the client once and never stored — only the
    SHA-256 hex digest is persisted here. `used` is set to True when
    `exchange_authorization_code` consumes it, preventing replay.
    """
    __tablename__ = "oauth_auth_codes"

    id = Column(Integer, primary_key=True)
    code_hash = Column(String(64), unique=True, nullable=False, index=True)
    client_id = Column(String(255), nullable=False)
    code_challenge = Column(String(255), nullable=False)  # PKCE S256 challenge
    redirect_uri = Column(String(2048), nullable=False)
    redirect_uri_provided_explicitly = Column(Boolean, nullable=False)
    scopes = Column(String(500), nullable=True)   # space-separated
    resource = Column(String(2048), nullable=True)
    expires_at = Column(Float, nullable=False)
    used = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f"<OAuthAuthCode client={self.client_id} used={self.used}>"


class OAuthToken(Base):
    """
    OAuth 2.1 access and refresh tokens (RA1.1b).

    Only the SHA-256 hex digest of each token is stored; the raw value is
    returned to the client once. `pair_id` links an access+refresh pair so
    revoking either token deletes both.

    token_type: 'access' | 'refresh'
    expires_at: Unix timestamp (float); NULL for non-expiring refresh tokens.
    """
    __tablename__ = "oauth_tokens"

    id = Column(Integer, primary_key=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    token_type = Column(String(20), nullable=False)   # 'access' | 'refresh'
    client_id = Column(String(255), nullable=False)
    scopes = Column(String(500), nullable=True)
    expires_at = Column(Float, nullable=True)
    resource = Column(String(2048), nullable=True)
    subject = Column(String(255), nullable=True)
    pair_id = Column(String(32), nullable=True, index=True)  # random hex shared by access+refresh pair
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f"<OAuthToken type={self.token_type} client={self.client_id}>"


class AuthSession(Base):
    """
    SPA session issued after a password login (RA2.1).

    The SPA authenticates by password once and receives an httpOnly session
    cookie; this row is the server side of that cookie. Mirrors the OAuth-token
    hashing discipline: only the SHA-256 hex digest of the ≥256-bit random
    session id is stored — the raw value lives only in the browser cookie, so a
    DB leak can't be replayed as a live session.

    This is the SPA's transport auth (a *third* credential type alongside named
    bearer tokens and OAuth 2.1 access tokens); it does not touch the MCP or
    OAuth-connector paths.

    expires_at: Unix timestamp (float); the session is dead once it passes.
    """
    __tablename__ = "sessions"

    id = Column(Integer, primary_key=True)
    session_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self):
        return f"<AuthSession id={self.id} expires_at={self.expires_at}>"


class CorosConnection(Base):
    """
    The runner's OAuth connection to the COROS MCP server (COROS direct sync §2).

    Single row (id = 1) — there is no users table. Domain meaning: "is Anton
    allowed to read the runner's COROS data right now, and until when". Tokens
    are Fernet ciphertext and never leave the server (never serialized to the
    frontend, logs, SW cache or RQ persister). `status`:
    connected | reauth_required | disconnected.
    COROS rotates the refresh token on every refresh, so refreshes are
    serialized by a lock in services/coros_connection.py.
    """
    __tablename__ = "coros_connection"

    id = Column(Integer, primary_key=True)
    client_id = Column(String(255), nullable=True)            # from Dynamic Client Registration
    registered_redirect_uri = Column(String(2048), nullable=True)
    region_endpoint = Column(String(2048), nullable=True)     # the MCP URL, e.g. https://mcpus.coros.com/mcp
    access_token_enc = Column(Text, nullable=True)
    refresh_token_enc = Column(Text, nullable=True)
    expires_at = Column(Float, nullable=True)                 # unix seconds, access token
    scopes = Column(String(500), nullable=True)
    status = Column(String(20), nullable=False, default="disconnected", server_default="disconnected")
    connected_at = Column(DateTime(timezone=True), nullable=True)
    last_refresh_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)


class CorosOAuthState(Base):
    """
    Short-lived, single-use `state` + PKCE verifier for an in-flight COROS
    connect flow. The callback is unauthenticated (it's a browser redirect from
    COROS), so this row IS its authorization: no matching live state, no exchange.
    """
    __tablename__ = "coros_oauth_states"

    state = Column(String(100), primary_key=True)
    code_verifier_enc = Column(Text, nullable=False)
    expires_at = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PendingCorosRun(Base):
    """
    A COROS run the poller has found but the runner has not yet resolved (COROS
    direct sync §4) — the "New runs" inbox. NOT a run record: it holds the
    normalized COROS data (detail prefetched) until the runner confirms it
    through the sanctioned writer (confirm_coros_run -> rotation.log_run) or
    dismisses it. `label_id` is UNIQUE: that is what makes the poller exactly-once
    across overlapping lookbacks and restarts. `suggested_shoe_id` is a
    suggestion only (C9) — the runner decides.
    status: pending | confirmed | dismissed.
    """
    __tablename__ = "pending_coros_runs"

    id = Column(Integer, primary_key=True)
    label_id = Column(String(40), nullable=False, unique=True)
    sport_type = Column(Integer, nullable=False)
    run_date = Column(Date, nullable=False)                  # COROS-printed (Toronto local) date
    distance_km = Column(Float, nullable=False)
    moving_time_s = Column(Integer, nullable=False)
    elapsed_time_s = Column(Integer, nullable=True)
    avg_pace_s_per_km = Column(Integer, nullable=False)
    avg_hr = Column(Integer, nullable=True)
    calories = Column(Float, nullable=True)
    elevation_gain_m = Column(Float, nullable=True)
    avg_cadence = Column(Float, nullable=True)
    training_load = Column(Float, nullable=True)
    training_focus = Column(String(50), nullable=True)
    # Start location (R5.4.1): rounded to ~100 m (app/utils/location.py); never a track.
    start_lat = Column(Float, nullable=True)
    start_lng = Column(Float, nullable=True)
    location_label = Column(String(200), nullable=True)  # human label, e.g. "Montreal Run"
    start_timestamp = Column(Integer, nullable=False)
    end_timestamp = Column(Integer, nullable=False)
    suggested_shoe_id = Column(Integer, ForeignKey("owned_shoes.id", ondelete="SET NULL"), nullable=True)
    suggestion_reason = Column(String(200), nullable=True)
    status = Column(String(20), nullable=False, default="pending", server_default="pending", index=True)
    first_seen_at = Column(DateTime(timezone=True), server_default=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class CorosSyncState(Base):
    """Single-row (id = 1) summary of the COROS poller's last run, for the UI and
    the get_coros_sync_status MCP tool. Honest staleness: failures are recorded
    here rather than leaving the app quietly out of date."""
    __tablename__ = "coros_sync_state"

    id = Column(Integer, primary_key=True)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_trigger = Column(String(20), nullable=True)         # scheduled | manual
    runs_found = Column(Integer, nullable=False, default=0, server_default="0")  # new runs queued by the last attempt
    last_error = Column(Text, nullable=True)


class ActivityBestEffort(Base):
    """
    The fastest stretch of one run at a standard distance (R8.2) — e.g. the 5k
    inside a 10k race — found from the run's per-second stream on the elapsed
    clock. Derived data: rebuilt by re-scanning the run's FIT/GPX file
    (services/best_efforts), never hand-edited, and it dies with its activity
    (ON DELETE CASCADE). One row per (activity, distance).
    """
    __tablename__ = "activity_best_efforts"
    __table_args__ = (UniqueConstraint("activity_id", "distance_label", name="uq_best_effort_activity_distance"),)

    id = Column(Integer, primary_key=True)
    activity_id = Column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), nullable=False, index=True)
    distance_label = Column(String(10), nullable=False, index=True)  # utils.best_efforts.EFFORT_DISTANCES label
    elapsed_s = Column(Integer, nullable=False)                      # elapsed time over exactly that distance
    start_offset_m = Column(Integer, nullable=False)                 # where in the run the stretch starts
    source = Column(String(10), nullable=False)                      # fit | gpx


class ActivityEffortScan(Base):
    """
    That a run's stream has been scanned for best efforts (R8.2), so scans
    aren't repeated: a run shorter than 1 km has a scan but no effort rows.
    status: ok | no_stream | failed. `failed` (download or parse error) is
    retried up to MAX_SCAN_ATTEMPTS times; COROS FIT downloads have a daily cap.
    `attempts` counts tries for the current `scan_version`: a settled scan resets
    it to 1, and a failed upgrade of an `ok` row leaves it `ok` and adds a try.
    `scan_version` records which engine version produced the scan, so a scan that
    predates newly derived data (per-km splits, R5.4.3) is re-scanned once.
    """
    __tablename__ = "activity_effort_scans"

    activity_id = Column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), primary_key=True)
    status = Column(String(20), nullable=False)
    source = Column(String(10), nullable=True)                       # fit | gpx when a stream was read
    attempts = Column(Integer, nullable=False, default=1, server_default="1")
    error = Column(String(300), nullable=True)
    # Which engine version produced the scan: 1 = best efforts (+ start point),
    # 2 = + per-km splits (R5.4.3). services/best_efforts.SCAN_VERSION is current.
    scan_version = Column(Integer, nullable=False, default=1, server_default="1")
    scanned_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ActivitySplit(Base):
    """
    One kilometre (or the trailing partial) of one run (R5.4.3, R11.6), from the
    run's per-second FIT/GPX stream. Derived data: rebuilt by re-scanning the run
    (services/best_efforts), never hand-edited, and it dies with its activity
    (ON DELETE CASCADE). The same INV-7 exception as best efforts (B19): the
    source files are not in the DB, so the result is stored. `moving_s` excludes
    time below the engine's STOP_SPEED_M_S heuristic. `avg_hr` is the average
    heart rate weighted by moving time (heart rate drops during stops); the
    elevation columns are the split's climb and descent, raw sums without
    smoothing. Each is NULL when the file carried no such data. One row per
    (activity, km).
    """
    __tablename__ = "activity_splits"
    __table_args__ = (UniqueConstraint("activity_id", "split_index", name="uq_split_activity_index"),)

    id = Column(Integer, primary_key=True)
    activity_id = Column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), nullable=False, index=True)
    split_index = Column(Integer, nullable=False)                    # 1-based
    distance_m = Column(Integer, nullable=False)                     # 1000, or the remainder for the last partial
    elapsed_s = Column(Integer, nullable=False)                      # wall-clock time in the split
    moving_s = Column(Integer, nullable=False)                       # time above the stop-speed heuristic
    source = Column(String(10), nullable=False)                      # fit | gpx
    avg_hr = Column(Integer, nullable=True)                          # bpm, moving-time weighted
    elev_gain_m = Column(Float, nullable=True)                       # metres climbed in the split
    elev_loss_m = Column(Float, nullable=True)                       # metres descended in the split (positive)
