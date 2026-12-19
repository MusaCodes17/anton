"""
Main FastAPI application
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import logging
import os
from dotenv import load_dotenv

from app.database import run_migrations, SessionLocal
from app.mcp_server import mcp
from app.middleware.access_log import AccessLogMiddleware
from app.middleware.auth import BearerAuthMiddleware
from app.routers import shoes, retailers, deals, dashboard, scraping, export, owned_shoes, coros_connect, chat, admin, training, strava, watchlist, activities, races, home, shoe_types, checkpoints, insights, preferences, external_prices, oauth as oauth_router, session as session_router, public as public_router
from app.services import schedule as schedule_svc
from app.services.auth_admin import check_password_rotation

# Load environment variables
load_dotenv()

# Root logging is configured once, here at app assembly (CLAUDE.md §8). It used
# to happen as a side effect of importing scrapers/base_scraper.py; uvicorn only
# configures its own loggers, so without this the app's INFO lines vanish.
logging.basicConfig(level=logging.INFO)


def require_auth_config() -> None:
    """
    Fail fast if no auth credentials are configured (RA1.1).

    Auth is *not* an optional feature: absence is fatal, never a silently
    unauthenticated server. `ANTON_TOKENS` must be non-empty. An empty-but-present
    env var is treated as unset. Raises RuntimeError so uvicorn aborts with a
    clear message.

    Note: `ANTON_CONNECTOR_TOKEN` (capability-URL) was removed in RA1.1b when
    OAuth 2.1 replaced it (design_decisions E9). Do not re-add that fallback.
    """
    tokens = os.getenv("ANTON_TOKENS", "").strip()
    if not tokens:
        raise RuntimeError(
            "No auth credentials configured. Set ANTON_TOKENS (RA1.1) in backend/.env. "
            "Example: ANTON_TOKENS=\"desktop:$(python3 -c 'import secrets; print(secrets.token_hex(32))')\""
            ",loopback:$(python3 -c 'import secrets; print(secrets.token_hex(32))')\""
            " — see docs/design_decisions.md E9 (RA1.1). (The `spa` token was retired in "
            "RA2.1; the SPA uses the ANTON_LOGIN_PASSWORD session cookie.)"
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Validate the auth secret, upgrade the DB to Alembic head (R2.2 — the sole
    schema authority), start the nightly scrape scheduler (R4.1), then run the
    MCP server's session manager for the lifetime of the app. Streamable HTTP
    transport needs that session manager's task group active — mounting
    mcp.streamable_http_app() alone doesn't run a sub-app's lifespan, so it's
    merged in here instead.
    """
    require_auth_config()
    run_migrations()
    print("✅ Database migrated to head")
    # Short-lived read-only session so the scheduler can resolve its config from
    # AppSettings (DB → env → default, #7) at boot through the same apply_config path.
    _boot_db = SessionLocal()
    try:
        check_password_rotation(_boot_db)  # R9.2: changed login password -> sign out everywhere
        schedule_svc.start(_boot_db)
    finally:
        _boot_db.close()
    try:
        async with mcp.session_manager.run():
            yield
    finally:
        schedule_svc.shutdown()


# Create FastAPI app
app = FastAPI(
    title="Anton",
    description="Anton — personal running platform (deal watching + rotation/training) for Canadian retailers",
    version="1.0.0",
    lifespan=lifespan,
)

# Middleware stack (Starlette: last-added = outermost):
#
#  AccessLogMiddleware   ← outermost — measures total latency, logs final status
#  CORSMiddleware        ← adds CORS headers so 401s are browser-visible
#  BearerAuthMiddleware  ← innermost — enforces auth; sets scope["anton_client"]
#
# Auth is innermost so 401s still get CORS headers (browser can read them).
# AccessLog is outermost so it sees the complete status + total duration.

app.add_middleware(BearerAuthMiddleware)

allowed_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# RA1.3: structured access log — one line per request. Added last = outermost.
app.add_middleware(AccessLogMiddleware)

# Include routers
app.include_router(shoes.router, prefix="/api")
app.include_router(retailers.router, prefix="/api")
app.include_router(deals.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(scraping.router, prefix="/api")
app.include_router(export.router, prefix="/api")
app.include_router(coros_connect.router, prefix="/api")  # R5.7 §2 — direct COROS OAuth connection
app.include_router(owned_shoes.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(preferences.router, prefix="/api")
app.include_router(training.router, prefix="/api")
app.include_router(strava.router, prefix="/api")
app.include_router(watchlist.router, prefix="/api")
app.include_router(activities.router, prefix="/api")
app.include_router(races.router, prefix="/api")
app.include_router(home.router, prefix="/api")
app.include_router(shoe_types.router, prefix="/api")
app.include_router(checkpoints.router, prefix="/api")
app.include_router(insights.router, prefix="/api")
app.include_router(external_prices.router, prefix="/api")

# OAuth 2.1 login page — always registered (needed even when OAuth is not
# fully configured so the route exists for graceful "not configured" handling).
app.include_router(oauth_router.router)

# SPA session-cookie auth (RA2.1). Router owns its own /api/auth prefix. The
# login (POST) and probe (GET) paths are public in the auth middleware; the
# cookie gates every other /api call.
app.include_router(session_router.router)
# R9.3 — the only public data endpoint (GET /api/public/deals); owns its full prefix.
app.include_router(public_router.router)

# OAuth 2.1 protocol routes (/.well-known, /authorize, /token, /revoke).
# Registered only when ANTON_HOST_URL is set — that var is the issuer URL and
# its presence signals that the OAuth server should be active.
_host_url = os.getenv("ANTON_HOST_URL", "").strip()
if _host_url:
    from mcp.server.auth.routes import create_auth_routes
    from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
    from pydantic import AnyHttpUrl
    from app.services.oauth import get_provider as _get_oauth_provider

    _oauth_routes = create_auth_routes(
        _get_oauth_provider(),
        issuer_url=AnyHttpUrl(_host_url),
        client_registration_options=ClientRegistrationOptions(enabled=False),
        revocation_options=RevocationOptions(enabled=True),
    )

    # RA1.1c: the SDK's build_metadata hard-codes token_endpoint_auth_methods_supported
    # to the two confidential-client methods only. The claude.ai connector is a PUBLIC
    # PKCE client (auth method "none"), so we rebuild the metadata via the SDK's own
    # build_metadata (no forking its logic), append "none", and swap ONLY the
    # /.well-known/oauth-authorization-server route — /authorize, /token, /revoke stay
    # exactly as the SDK produced them.
    from mcp.server.auth.routes import build_metadata, cors_middleware
    from mcp.server.auth.handlers.metadata import MetadataHandler
    from starlette.routing import Route

    _meta = build_metadata(
        AnyHttpUrl(_host_url),
        None,
        ClientRegistrationOptions(enabled=False),
        RevocationOptions(enabled=True),
    )
    _methods = ["client_secret_post", "client_secret_basic", "none"]
    _meta.token_endpoint_auth_methods_supported = _methods
    if _meta.revocation_endpoint_auth_methods_supported is not None:
        _meta.revocation_endpoint_auth_methods_supported = _methods

    _patched = []
    for _r in _oauth_routes:
        if getattr(_r, "path", None) == "/.well-known/oauth-authorization-server":
            _patched.append(Route(
                "/.well-known/oauth-authorization-server",
                endpoint=cors_middleware(MetadataHandler(_meta).handle, ["GET", "OPTIONS"]),
                methods=["GET", "OPTIONS"],
            ))
        else:
            _patched.append(_r)
    app.router.routes.extend(_patched)

# Mount the MCP server (Streamable HTTP transport) at /mcp
app.mount("/mcp", mcp.streamable_http_app())


# Root endpoint
@app.get("/")
def read_root():
    """Root endpoint - API information"""
    return {
        "message": "Anton API",
        "version": "1.0.0",
        "docs": "/docs",
        "status": "running"
    }


# Health check endpoint. Accepts HEAD as well as GET (both public via
# PUBLIC_PATHS) — belt-and-suspenders for any HEAD-based liveness probe or
# uptime monitor. FastAPI auto-serves HEAD for a GET route, but declaring it
# explicitly keeps the contract obvious and stable.
@app.api_route("/health", methods=["GET", "HEAD"])
def health_check():
    """Health check endpoint"""
    return {"status": "healthy"}


# API-namespaced liveness alias — exempt from auth (see app/middleware/auth.py
# PUBLIC_PATHS) so a monitor or the SPA can probe liveness without the token.
@app.get("/api/health")
def api_health_check():
    """Liveness probe under the /api prefix. Public (no token required)."""
    return {"status": "healthy"}


# To run this application, use: python run.py from the backend directory
# Or use: uvicorn app.main:app --reload
