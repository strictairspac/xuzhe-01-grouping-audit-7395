from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from src.repositories.deliveries import (
    DeliveryAlreadyOpen, NoOutstandingSlips, get_delivery, list_deliveries, open_delivery,
    pull_batch, receive,
)
from src.schemas.deliveries import DeliveryOpen, ReceiptBatch
from src.security.access import Actor, actor, can_write


router = APIRouter(prefix="/api/deliveries", tags=["difference slips"])


@router.get("", dependencies=[Depends(actor)])
def index(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": list_deliveries(limit, offset), "limit": limit, "offset": offset}


@router.post("", status_code=201)
def open(body: DeliveryOpen, current: Actor = Depends(can_write)):
    try:
        return open_delivery(current.email, body.batch_size)
    except NoOutstandingSlips:
        raise HTTPException(409, "No outstanding difference slips to deliver")
    except DeliveryAlreadyOpen:
        raise HTTPException(409, "A delivery was opened concurrently; retry to share its progress")


def require_delivery(delivery_id: UUID, include_slips: bool = False):
    row = get_delivery(str(delivery_id), include_slips=include_slips)
    if row is None:
        raise HTTPException(404, "Delivery not found")
    return row


@router.get("/{delivery_id}", dependencies=[Depends(actor)])
def detail(delivery_id: UUID):
    return require_delivery(delivery_id, include_slips=True)


@router.post("/{delivery_id}/batches")
def pull(delivery_id: UUID, current: Actor = Depends(can_write)):
    result = pull_batch(str(delivery_id), current.email)
    if result is None:
        raise HTTPException(404, "Delivery not found")
    return result


@router.post("/{delivery_id}/receipts")
def acknowledge(delivery_id: UUID, body: ReceiptBatch, current: Actor = Depends(can_write)):
    result = receive(str(delivery_id), [receipt.model_dump() for receipt in body.receipts], current.email)
    if result is None:
        raise HTTPException(404, "Delivery not found")
    return result
