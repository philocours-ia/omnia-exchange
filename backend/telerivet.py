"""Telerivet WhatsApp Business messaging and OMNIA PAY webhooks.

WhatsApp messages are kept separate from incoming Mobile Money receipts.
This module never confirms a payment or credits crypto automatically.
"""
from __future__ import annotations

import hmac
import logging
import os
import re
from urllib.parse import parse_qs

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from backend.guide import SlidingWindowLimiter, generate_whatsapp_reply

logger = logging.getLogger("omnia.telerivet")
router = APIRouter()

TELERIVET_API_BASE = "https://api.telerivet.com/v1"
WHATSAPP_PUBLIC_NUMBER = "+261 38 55 283 49"
WHATSAPP_CONTACT_URL = "https://wa.me/261385528349"
_E164_PATTERN = re.compile(r"^\+[1-9][0-9]{7,14}$")


class WhatsappSendRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=20)
    message: str = Field(min_length=1, max_length=4096)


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


def _valid_webhook_secrets() -> list[str]:
    """Return configured webhook secrets without exposing them."""
    return [
        value
        for value in (
            os.getenv("TELERIVET_WEBHOOK_SECRET", "").strip(),
            os.getenv("TELERIVET_WHATSAPP_WEBHOOK_SECRET", "").strip(),
        )
        if value
    ]


def _require_internal_key(provided: str | None) -> None:
    expected = os.getenv("OMNIA_INTERNAL_API_KEY", "").strip()
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Authentification interne requise.")


def _normalize_whatsapp_number(value: str) -> str:
    number = re.sub(r"[\s().-]", "", value.strip())
    if number.startswith("00"):
        number = "+" + number[2:]
    if not _E164_PATTERN.fullmatch(number):
        raise HTTPException(
            status_code=422,
            detail="Utilisez un numéro au format international, par exemple +26134XXXXXXX.",
        )
    return number


@router.get("/api/notifications/whatsapp/status")
async def whatsapp_status() -> dict[str, object]:
    """Expose WhatsApp readiness and public contact details, never credentials."""
    configured = all(
        os.getenv(name, "").strip()
        for name in (
            "TELERIVET_API_KEY",
            "TELERIVET_PROJECT_ID",
            "TELERIVET_WHATSAPP_PHONE_ID",
        )
    )
    ai_reply_configured = all(
        os.getenv(name, "").strip()
        for name in (
            "TELERIVET_WHATSAPP_WEBHOOK_TOKEN",
            "GEMINI_API_KEY",
            "GEMINI_MODEL",
        )
    )
    return {
        "provider": "Telerivet WhatsApp Business",
        "configured": configured,
        "phone_number": WHATSAPP_PUBLIC_NUMBER,
        "contact_url": WHATSAPP_CONTACT_URL,
        "outbound_messaging": configured,
        "inbound_webhook_mode": (
            "Authenticated WhatsApp webhook with Gemini guide replies"
            if ai_reply_configured
            else "WhatsApp contact link; automated replies not configured"
        ),
        "inbound_messages_forwarded_to_ai": ai_reply_configured,
        "conversation_storage": "disabled",
        "free_form_window": "24 hours after the customer's last message",
        "template_messages_required_outside_window": True,
    }


@router.post("/api/notifications/whatsapp")
async def send_whatsapp_message(
    payload: WhatsappSendRequest,
    x_omnia_internal_key: str | None = Header(
        default=None,
        alias="X-Omnia-Internal-Key",
    ),
) -> dict[str, object]:
    """Send a WhatsApp chat message via the configured Telerivet Business route.

    Free-form messages are subject to WhatsApp's 24-hour customer-service
    window. Approved templates are required for business-initiated messages
    outside that window; this endpoint deliberately does not bypass that rule.
    """
    _require_internal_key(x_omnia_internal_key)
    api_key = os.getenv("TELERIVET_API_KEY", "").strip()
    project_id = os.getenv("TELERIVET_PROJECT_ID", "").strip()
    phone_id = os.getenv("TELERIVET_WHATSAPP_PHONE_ID", "").strip()
    if not all((api_key, project_id, phone_id)):
        raise HTTPException(
            status_code=503,
            detail="Le canal WhatsApp Telerivet n'est pas configuré côté serveur.",
        )

    to_number = _normalize_whatsapp_number(payload.phone_number)
    endpoint = f"{TELERIVET_API_BASE}/projects/{project_id}/messages/send"
    request_body = {
        "message_type": "chat",
        "to_number": to_number,
        "content": payload.message.strip(),
        "route_id": phone_id,
    }

    try:
        timeout = httpx.Timeout(8.0, connect=4.0)
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
        ) as client:
            response = await client.post(
                endpoint,
                auth=(api_key, ""),
                json=request_body,
            )
            response.raise_for_status()
            result = response.json()
    except httpx.TimeoutException:
        logger.warning("Telerivet WhatsApp send timed out")
        raise HTTPException(
            status_code=504,
            detail="Telerivet WhatsApp ne répond pas à temps.",
        ) from None
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning("Telerivet WhatsApp send rejected status=%s", status)
        if status in {400, 404, 422}:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Telerivet n'a pas accepté le message. Vérifiez le numéro, "
                    "la session WhatsApp de 24 heures ou le modèle autorisé."
                ),
            ) from None
        raise HTTPException(
            status_code=503,
            detail="Le service WhatsApp est momentanément indisponible.",
        ) from None
    except httpx.HTTPError as exc:
        logger.warning(
            "Telerivet WhatsApp transport error type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Impossible de joindre Telerivet WhatsApp.",
        ) from None
    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="Réponse Telerivet WhatsApp invalide.",
        ) from None

    if not isinstance(result, dict) or not result.get("id"):
        logger.warning("Telerivet WhatsApp response did not contain a message ID")
        raise HTTPException(
            status_code=502,
            detail="Telerivet n'a pas confirmé la création du message.",
        )

    provider_status = result.get("status")
    status_name = (
        provider_status
        if isinstance(provider_status, str)
        else "accepted_for_processing"
    )
    return {
        "accepted": True,
        "channel": "WhatsApp",
        "message_id": result["id"],
        "provider_status": status_name,
        "delivery_confirmed": status_name.lower() == "delivered",
    }


async def _send_whatsapp_reply(to_number: str, message: str) -> bool:
    """Send one reply in the customer's open WhatsApp service window."""
    api_key = os.getenv("TELERIVET_API_KEY", "").strip()
    project_id = os.getenv("TELERIVET_PROJECT_ID", "").strip()
    phone_id = os.getenv("TELERIVET_WHATSAPP_PHONE_ID", "").strip()
    if not all((api_key, project_id, phone_id)):
        return False

    endpoint = f"{TELERIVET_API_BASE}/projects/{project_id}/messages/send"
    request_body = {
        "message_type": "chat",
        "to_number": to_number,
        "content": _safe_text(message, 3500),
        "route_id": phone_id,
    }
    try:
        timeout = httpx.Timeout(3.0, connect=1.5)
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
        ) as client:
            response = await client.post(
                endpoint,
                auth=(api_key, ""),
                json=request_body,
            )
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Telerivet WhatsApp auto-reply failed type=%s", type(exc).__name__)
        return False

    if not isinstance(result, dict) or not result.get("id"):
        logger.warning("Telerivet WhatsApp auto-reply was not accepted")
        return False
    return True


_whatsapp_limiter = SlidingWindowLimiter(5, window_seconds=60.0)
_WHATSAPP_FALLBACK_REPLY = (
    "Merci pour votre message. Le guide automatique d’OMNIA rencontre actuellement "
    "une difficulté. Vous pouvez aussi consulter notre guide en ligne : "
    "https://omnia-exchange-topaz.vercel.app/chat"
)


async def _handle_telerivet_incoming_message(
    request: Request,
    webhook_token: str | None = None,
) -> dict[str, object]:
    """Authenticate incoming events and keep chats separate from payment receipts."""
    api_key = os.getenv("TELERIVET_API_KEY", "").strip()
    project_id = os.getenv("TELERIVET_PROJECT_ID", "").strip()
    table_id = os.getenv("TELERIVET_RECEIPTS_TABLE_ID", "").strip()

    if not api_key or not project_id:
        logger.error("Telerivet webhook configuration is incomplete")
        raise HTTPException(
            status_code=503,
            detail="Telerivet webhook is not configured.",
        )

    raw_body = await request.body()
    if len(raw_body) > 64 * 1024:
        raise HTTPException(status_code=413, detail="Webhook payload too large.")
    try:
        decoded_body = raw_body.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="Invalid webhook encoding.",
        ) from None

    values = parse_qs(decoded_body, keep_blank_values=True)
    supplied_secret = _form_value(values, "secret")
    event = _form_value(values, "event")
    incoming_project_id = _form_value(values, "project_id")
    if incoming_project_id != project_id:
        raise HTTPException(status_code=403, detail="Unexpected Telerivet project.")
    if event != "incoming_message":
        return {"ok": True, "ignored": True, "reason": "unsupported_event"}

    message_type = (_form_value(values, "message_type") or "sms").lower()
    phone_id = _form_value(values, "phone_id")
    whatsapp_phone_id = os.getenv("TELERIVET_WHATSAPP_PHONE_ID", "").strip()
    is_whatsapp_route = bool(
        whatsapp_phone_id
        and phone_id
        and hmac.compare_digest(phone_id, whatsapp_phone_id)
    )

    valid_secret = bool(
        supplied_secret
        and any(
            hmac.compare_digest(supplied_secret, expected)
            for expected in _valid_webhook_secrets()
        )
    )

    if webhook_token is not None:
        expected_token = os.getenv("TELERIVET_WHATSAPP_WEBHOOK_TOKEN", "").strip()
        token_valid = bool(
            expected_token
            and hmac.compare_digest(webhook_token, expected_token)
        )
        if not token_valid or not is_whatsapp_route:
            raise HTTPException(status_code=403, detail="Invalid WhatsApp webhook authentication.")
    elif not valid_secret:
        raise HTTPException(status_code=403, detail="Invalid Telerivet webhook authentication.")

    if is_whatsapp_route:
        sender = (
            _form_value(values, "from_number_e164")
            or _form_value(values, "from_number")
        )
        if not sender:
            return {
                "ok": True,
                "ignored": True,
                "reason": "missing_whatsapp_sender",
                "stored_as_payment_receipt": False,
            }
        normalized_sender = _normalize_whatsapp_number(sender)
        message_id = _form_value(values, "id")
        incoming_text = _safe_text(_form_value(values, "content"), 800).strip()

        if not _whatsapp_limiter.allow(normalized_sender):
            reply = (
                "Vous avez envoyé plusieurs messages en peu de temps. "
                "Merci de patienter une minute avant de réessayer."
            )
            ai_generated = False
        else:
            try:
                reply = await generate_whatsapp_reply(
                    incoming_text or "Bonjour, pouvez-vous me présenter OMNIA EXCHANGE ?"
                )
                ai_generated = True
            except Exception as exc:
                logger.warning(
                    "OMNIA WhatsApp guide fallback message_id=%s type=%s",
                    message_id[:34],
                    type(exc).__name__,
                )
                reply = _WHATSAPP_FALLBACK_REPLY
                ai_generated = False

        sent = await _send_whatsapp_reply(normalized_sender, reply)
        return {
            "ok": True,
            "whatsapp_reply_sent": sent,
            "ai_generated": ai_generated,
            "stored_as_payment_receipt": False,
            "conversation_storage": "disabled",
        }

    if webhook_token is not None:
        raise HTTPException(
            status_code=403,
            detail="The WhatsApp webhook token cannot authorize non-WhatsApp events.",
        )
    if message_type in {"chat", "whatsapp"}:
        return {
            "ok": True,
            "ignored": True,
            "reason": "non_omnia_whatsapp_route",
            "stored_as_payment_receipt": False,
        }
    if not table_id:
        raise HTTPException(
            status_code=503,
            detail="Telerivet receipt storage is not configured.",
        )

    message_id = _form_value(values, "id")
    if not message_id or len(message_id) > 34:
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid Telerivet message ID.",
        )

    from_number = _form_value(values, "from_number")
    content = _form_value(values, "content")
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
        "phone_id": _safe_text(phone_id, 34),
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
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
        ) as client:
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
                        "verification_status",
                        "PENDING_REVIEW",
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
        logger.warning(
            "Telerivet receipt persistence failed: %s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Receipt storage is temporarily unavailable.",
        ) from None

    row_id = result.get("id") if isinstance(result, dict) else None
    if not row_id:
        logger.warning("Telerivet receipt persistence returned no row ID")
        raise HTTPException(
            status_code=503,
            detail="Receipt storage did not confirm the row.",
        )

    return {
        "ok": True,
        "stored": True,
        "receipt_row_id": row_id,
        "verification_status": "PENDING_REVIEW",
        "automatic_crypto_credit": False,
    }


@router.post("/api/webhooks/telerivet/incoming-message")
async def receive_telerivet_incoming_message(request: Request) -> dict[str, object]:
    """Authenticated legacy webhook for payment receipts."""
    return await _handle_telerivet_incoming_message(request)


@router.post("/api/webhooks/telerivet/incoming-message/{webhook_token}")
async def receive_telerivet_whatsapp_message(
    request: Request,
    webhook_token: str,
) -> dict[str, object]:
    """Token-authenticated WhatsApp webhook with a Gemini guide reply."""
    return await _handle_telerivet_incoming_message(request, webhook_token)


