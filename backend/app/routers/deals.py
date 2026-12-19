"""
Deals API — thin adapter over services/deals.py.
"""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import DealResponse
from app.models.schemas import PurchaseDraftResponse
from app.services import deals as deals_svc
from app.services import purchase_draft as purchase_draft_svc

router = APIRouter(prefix="/deals", tags=["deals"])


@router.get("/", response_model=List[DealResponse])
def get_deals(
    skip: int = 0,
    limit: int = 500,
    is_active: bool = True,
    min_savings_percent: Optional[float] = Query(None, ge=0, le=100),
    brand: Optional[str] = None,
    db: Session = Depends(get_db),
):
    return deals_svc.list_deals(
        db,
        is_active=is_active,
        min_savings_percent=min_savings_percent,
        brand=brand,
        skip=skip,
        limit=limit,
    )


@router.get("/{deal_id}", response_model=DealResponse)
def get_deal(deal_id: int, db: Session = Depends(get_db)):
    deal = deals_svc.get_deal(db, deal_id)
    if not deal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Deal {deal_id} not found")
    return deal


@router.get("/{deal_id}/purchase-draft", response_model=PurchaseDraftResponse)
def get_purchase_draft(deal_id: int, db: Session = Depends(get_db)):
    """R5.3 "Bought it" prefill. Read-only; saving is POST /owned-shoes/."""
    try:
        draft = purchase_draft_svc.purchase_draft_from_deal(db, deal_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return PurchaseDraftResponse(**asdict(draft))


@router.put("/{deal_id}/deactivate", response_model=DealResponse)
def deactivate_deal(deal_id: int, db: Session = Depends(get_db)):
    try:
        return deals_svc.deactivate_deal(db, deal_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


class ArchiveDealsIn(BaseModel):
    """Bulk archive filters (AND-combined; at least one required)."""
    older_than_days: Optional[int] = Field(None, ge=1, le=3650)
    retailer_ids: Optional[List[int]] = None
    dry_run: bool = True


@router.post("/archive")
def archive_deals(body: ArchiveDealsIn, db: Session = Depends(get_db)):
    """Retire active deals detected more than N days ago and/or at the given
    retailers (MCP parity: archive_deals). Dry run by default."""
    detected_before = (
        datetime.now(timezone.utc) - timedelta(days=body.older_than_days)
        if body.older_than_days else None
    )
    try:
        return asdict(deals_svc.archive_deals(
            db, detected_before=detected_before, retailer_ids=body.retailer_ids,
            dry_run=body.dry_run,
        ))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/shoe/{shoe_id}", response_model=List[DealResponse])
def get_deals_for_shoe(
    shoe_id: int,
    is_active: bool = True,
    db: Session = Depends(get_db),
):
    return deals_svc.get_deals_for_shoe(db, shoe_id, is_active=is_active)


@router.get("/retailer/{retailer_id}", response_model=List[DealResponse])
def get_deals_for_retailer(
    retailer_id: int,
    is_active: bool = True,
    db: Session = Depends(get_db),
):
    return deals_svc.get_deals_for_retailer(db, retailer_id, is_active=is_active)
