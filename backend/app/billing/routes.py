import json

import stripe
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.exc import IntegrityError

from app.billing.stripe_service import NotReady, handle_event
from app.core.config import get_settings
from app.core.db import PublicSession
from app.public.models import StripeEvent

router = APIRouter(prefix="/api/billing")


@router.post("/webhook")
async def stripe_webhook(request: Request) -> dict[str, str]:
    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")
    try:
        stripe.Webhook.construct_event(payload, signature, get_settings().stripe_webhook_secret)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise HTTPException(status_code=400, detail="Invalid signature") from exc

    event = json.loads(payload)
    with PublicSession() as session:
        if session.get(StripeEvent, event["id"]) is not None:
            return {"status": "duplicate"}

    # Handle first, record after: if handling crashes, Stripe retries and we try again.
    # Handlers are idempotent, so a retry after a partial run is safe.
    try:
        handle_event(event)
    except NotReady as exc:
        # Not recorded as processed: Stripe redelivers it once the company exists.
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        with PublicSession.begin() as session:
            session.add(StripeEvent(id=event["id"], type=event["type"]))
    except IntegrityError:
        pass  # a concurrent delivery of the same event recorded it first
    return {"status": "ok"}
