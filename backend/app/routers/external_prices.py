"""
External price ingest API (REST parity for the MCP tools
get_external_scrape_targets / record_external_prices, AGENTS.md §4.2).

Prices come from a scheduled agent that reads retailers Anton cannot scrape
itself (e.g. Akamai-protected sites). Thin adapter over
`services/external_prices.py`: this router only translates HTTP <-> service
calls; validation and persistence live in the service.
"""
from dataclasses import asdict
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import external_prices as external_prices_svc

router = APIRouter(prefix="/external-prices", tags=["external-prices"])


class ExternalPricesIn(BaseModel):
    """Request body: a batch of price observations (validated by the service)."""
    items: List[dict]


@router.get("/targets")
def get_external_targets(db: Session = Depends(get_db)):
    """External retailers (not scrapable by Anton) and active shoes to look up."""
    return external_prices_svc.external_targets(db)


@router.post("")
@router.post("/")
def post_external_prices(body: ExternalPricesIn, db: Session = Depends(get_db)):
    """Record a batch of external prices. Bad items are skipped and reported in
    `errors`; an oversize batch or non-list payload is rejected with 400."""
    try:
        return asdict(external_prices_svc.record_external_prices(db, body.items))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
