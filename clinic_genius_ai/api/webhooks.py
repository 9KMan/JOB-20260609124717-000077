"""
VAPI webhook receiver.

VAPI signs requests with HMAC-SHA256; we verify before processing.
All events are persisted to audit log; state changes hit the
CallSession table.
"""
from fastapi import APIRouter, Request, Header, HTTPException, status
from sqlalchemy.orm import Session
from fastapi import Depends

from database import get_db
from services.vapi import verify_webhook_signature, handle_webhook

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/vapi")
async def vapi_webhook(
    request: Request,
    x_vapi_signature: str = Header(None, alias="x-vapi-signature"),
    db: Session = Depends(get_db),
):
    raw = await request.body()
    if not verify_webhook_signature(raw, x_vapi_signature or ""):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")
    payload = await request.json()
    result = handle_webhook(db, payload)
    return result
