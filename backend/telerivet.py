"""Telerivet inbound-message webhook for OMNIA PAY.

Incoming messages are stored as unverified receipts in Telerivet's data table.
This endpoint never confirms a payment or credits crypto automatically.
"""
from __future__ import annotations

import hmac
import logging
import os
from urllib.parse import parse_qs

import httpx
from fastapi import APIRouter, HTTPException, Request

logger = logging.getLogger("omnia.telerivet")
router = APIRouter()

TELERIVET_API_BASE = "https://api.telerivet.com/v1"


def _form_value(values: dict[str, list[str]], key: str) -> str:
    items = values.get(key) or []
    return items[-1] if items else ""


def _safe_text(value: str, limit: int = 4000) -> str:
    """Limit a text field to Telerivet's 4096-byte custom-variable ceiling."""
    encoded = value.encode("utf-8")[:limit]
    return encoded.decode("utf-8", errors="ignore")


def _timestamp(value: str) -> int | str:
    try:
        return int(value)
    except (TypeError, ValueError):
        return value[:32]


@router.post("/api/webhooks/telerivet/incoming-message")
async def receive_telerivet_incoming_message(request: Request) -> dict[str, object]:
    """Verify a Telerivet webhook and store the receipt with idempotent upsert."""
    webhook_secret = os.getenv("TELERIVET_WEBHOOK_SECRET", "")
    api_key = os.getenv("TELERIVET_API_KEY", "")
    project_id = os.getenv("TELERIVET_PROJECT_ID", "")
    table_id = os.getenv("TELERIVET_RECEIPTS_TABLE_ID", "")

    if not all((webhook_secret, api_key, project_id, table_id)):
        logger.error("Telerivet webhook configuration is incomplete")
        raise HTTPException(status_code=503, detail="Telerivet webhook is not configured.")

    raw_body = await request.body()
    if len(raw_body) > 64 * 1024:
        raise HTTPException(status_code=413, detail="Webhook payload too large.")

    try:
        decoded_body = raw_body.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Invalid webhook encoding.") from None

    values = parse_qs(decoded_body, keep_blank_values=True)
    supplied_secret = _form_value(values, "secret")
    if not supplied_secret or not hmac.compare_digest(supplied_secret, webhook_secret):
        raise HTTPException(status_code=403, detail="Invalid webhook secret.")

    event = _form_value(values, "event")
    incoming_project_id = _form_value(values, "project_id")
    if incoming_project_id and incoming_project_id != project_id:
        raise HTTPException(status_code=403, detail="Unexpected Telerivet project.")

    if event != "incoming_message":
        return {"ok": True, "ignored": True, "reason": "unsupported_event"}

    message_id = _form_value(values, "id")
    if not message_id or len(message_id) > 34:
        raise HTTPException(status_code=400, detail="Missing or invalid Telerivet message ID.")

    from_number = _form_value(values, "from_number")
    content = _form_value(values, "content")
    message_type = _form_value(values, "message_type") or "sms"

    row_vars: dict[str, str | int] = {
        "telerivet_msg_id": message_id,
        "source": "TELERIVET",
        "event": event,
        "message_type": _safe_text(message_type, 32),
        "message_content": _safe_text(content),
        "from_number": _safe_text(from_number, 80),
        "from_e164": _safe_text(_form_value(values, "from_number_e164"), 80),
        "to_number": _safe_text(_form_value(values, "to_number"), 80),
        "received_at": _timestamp(_form_value(values, "time_created")),
        "sent_at": _timestamp(_form_value(values, "time_sent")),
        "contact_id": _safe_text(_form_value(values, "contact_id"), 34),
        "phone_id": _safe_text(_form_value(values, "phone_id"), 34),
        "service_id": _safe_text(_form_value(values, "service_id"), 34),
        "verification_status": "PENDING_REVIEW",
    }

    table_url = f"{TELERIVET_API_BASE}/projects/{project_id}/tables/{table_id}/rows"
    row_payload = {
        "from_number": from_number or None,
        "vars": row_vars,
    }

    try:
        timeout = httpx.Timeout(6.0, connect=3.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            # Telerivet retries webhooks when an earlier delivery did not receive
            # a timely 2xx response. Query by the provider's unique message ID
            # before inserting, so ordinary retries do not create duplicate rows.
            existing_response = await client.get(
                table_url,
                auth=(api_key, ""),
                params={
                    "vars[telerivet_msg_id]": message_id,
                    "page_size": "1",
                },
            )
            existing_response.raise_for_status()
            existing_result = existing_response.json()
            existing_rows = (
                existing_result.get("data", [])
                if isinstance(existing_result, dict)
                else []
            )
            existing_row = (
                existing_rows[0]
                if isinstance(existing_rows, list)
                and existing_rows
                and isinstance(existing_rows[0], dict)
                else None
            )
            if existing_row and existing_row.get("id"):
                return {
                    "ok": True,
                    "stored": True,
                    "duplicate": True,
                    "receipt_row_id": existing_row["id"],
                    "verification_status": existing_row.get("vars", {}).get(
                        "verification_status", "PENDING_REVIEW"
                    ),
                    "automatic_crypto_credit": False,
                }

            response = await client.post(
                table_url,
                auth=(api_key, ""),
                json=row_payload,
            )
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Telerivet receipt persistence failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Receipt storage is temporarily unavailable.") from None

    row_id = result.get("id") if isinstance(result, dict) else None
    if not row_id:
        logger.warning("Telerivet receipt persistence returned no row ID")
        raise HTTPException(status_code=503, detail="Receipt storage did not confirm the row.")

    return {
        "ok": True,
        "stored": True,
        "receipt_row_id": row_id,
        "verification_status": "PENDING_REVIEW",
        "automatic_crypto_credit": False,
    }
