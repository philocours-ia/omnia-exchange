"""Infobip SMS, 2FA and OMNIA transaction notifications.

This module verifies phone ownership and sends controlled SMS notifications.
It does not create users, payment orders or a financial ledger.
"""
from __future__ import annotations

import hmac
import logging
import os
import re
from typing import Literal

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger("omnia.infobip")
router = APIRouter()

_PHONE_PATTERN = re.compile(r"^[1-9][0-9]{7,14}$")
_PIN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_PIN_PATTERN = re.compile(r"^[0-9]{6}$")


class OtpSendRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=20)


class OtpVerifyRequest(BaseModel):
    pin_id: str = Field(min_length=8, max_length=64)
    pin: str = Field(min_length=6, max_length=6)


class SmsRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=20)
    message: str = Field(min_length=1, max_length=1200)


class TransactionSmsRequest(BaseModel):
    phone_number: str = Field(min_length=8, max_length=20)
    event: Literal[
        "payment_received",
        "payment_confirmed",
        "buy_completed",
        "sell_paid",
        "payment_rejected",
    ]
    reference: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")


def _normalize_phone(value: str) -> str:
    """Return an international number in Infobip's digits-only format."""
    number = re.sub(r"[\s().-]", "", value.strip())
    if number.startswith("00"):
        number = number[2:]
    number = number.removeprefix("+")
    if not _PHONE_PATTERN.fullmatch(number):
        raise HTTPException(
            status_code=422,
            detail="Utilisez un numéro au format international, par exemple +26134XXXXXXX.",
        )
    return number


def _infobip_config(*, require_2fa: bool = False) -> tuple[str, str]:
    base_url = os.getenv("INFOBIP_BASE_URL", "").strip().rstrip("/")
    api_key = os.getenv("INFOBIP_API_KEY", "").strip()
    if not base_url.startswith("https://") or not api_key:
        raise HTTPException(status_code=503, detail="Le service SMS n'est pas configuré.")
    if require_2fa and not (
        os.getenv("INFOBIP_2FA_APPLICATION_ID", "").strip()
        and os.getenv("INFOBIP_2FA_MESSAGE_ID", "").strip()
    ):
        raise HTTPException(status_code=503, detail="La vérification SMS n'est pas configurée.")
    return base_url, api_key


async def _post_infobip(
    path: str,
    payload: dict[str, object],
    *,
    verification_request: bool = False,
) -> dict[str, object]:
    base_url, api_key = _infobip_config(require_2fa=path.startswith("/2fa/"))
    headers = {
        "Authorization": f"App {api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    try:
        timeout = httpx.Timeout(8.0, connect=4.0)
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
        ) as client:
            response = await client.post(f"{base_url}{path}", headers=headers, json=payload)
    except httpx.TimeoutException:
        logger.warning("Infobip request timed out for path=%s", path)
        raise HTTPException(status_code=504, detail="Le service SMS ne répond pas à temps.") from None
    except httpx.RequestError as exc:
        logger.warning("Infobip transport error path=%s type=%s", path, type(exc).__name__)
        raise HTTPException(status_code=503, detail="Le service SMS est momentanément indisponible.") from None

    try:
        data = response.json()
    except ValueError:
        data = {}

    if not isinstance(data, dict):
        data = {}

    if not response.is_success:
        provider_error = data.get("requestError")
        service_error = provider_error.get("serviceException") if isinstance(provider_error, dict) else {}
        error_code = service_error.get("messageId") if isinstance(service_error, dict) else None
        if verification_request and (
            response.status_code in {400, 404}
            or error_code in {"PIN_INVALID", "PIN_EXPIRED", "PIN_NOT_FOUND", "TOO_MANY_ATTEMPTS", "MAX_ATTEMPTS_EXCEEDED"}
        ):
            return {"verified": False}
        logger.warning(
            "Infobip rejected request path=%s status=%s code=%s",
            path,
            response.status_code,
            error_code or "unspecified",
        )
        if response.status_code in {400, 404, 422}:
            raise HTTPException(status_code=422, detail="Infobip a refusé la demande. Vérifiez le numéro ou la configuration du compte.")
        raise HTTPException(status_code=503, detail="Infobip n'a pas pu traiter la demande.")
    return data


@router.get("/api/notifications/status")
async def infobip_status() -> dict[str, object]:
    """Expose readiness without disclosing credentials or provider identifiers."""
    base_url, api_key = os.getenv("INFOBIP_BASE_URL", ""), os.getenv("INFOBIP_API_KEY", "")
    app_id = os.getenv("INFOBIP_2FA_APPLICATION_ID", "")
    message_id = os.getenv("INFOBIP_2FA_MESSAGE_ID", "")
    return {
        "provider": "Infobip",
        "sms_configured": bool(base_url.startswith("https://") and api_key),
        "otp_configured": bool(base_url.startswith("https://") and api_key and app_id and message_id),
        "sender_id": os.getenv("INFOBIP_SMS_SENDER", "InfoSMS"),
        "transaction_notifications": bool(os.getenv("OMNIA_INTERNAL_API_KEY", "")),
    }


@router.post("/api/security/otp/send")
async def send_phone_otp(payload: OtpSendRequest) -> dict[str, object]:
    """Send a provider-managed PIN. No PIN is generated or stored by OMNIA."""
    phone = _normalize_phone(payload.phone_number)
    application_id = os.getenv("INFOBIP_2FA_APPLICATION_ID", "").strip()
    message_id = os.getenv("INFOBIP_2FA_MESSAGE_ID", "").strip()
    result = await _post_infobip(
        "/2fa/2/pin",
        {
            "applicationId": application_id,
            "messageId": message_id,
            "from": os.getenv("INFOBIP_SMS_SENDER", "InfoSMS").strip() or "InfoSMS",
            "to": phone,
        },
    )
    pin_id = result.get("pinId")
    if not isinstance(pin_id, str) or not pin_id:
        logger.warning("Infobip OTP response did not contain a pinId")
        raise HTTPException(status_code=502, detail="Infobip n'a pas confirmé la création du code.")
    sms_status = result.get("smsStatus")
    return {
        "sent": True,
        "pin_id": pin_id,
        "expires_in_seconds": 300,
        "delivery_status": sms_status if isinstance(sms_status, str) else "processing",
    }


@router.post("/api/security/otp/verify")
async def verify_phone_otp(payload: OtpVerifyRequest) -> dict[str, object]:
    """Verify a PIN through Infobip; the PIN itself never reaches persistent OMNIA storage."""
    if not _PIN_ID_PATTERN.fullmatch(payload.pin_id):
        raise HTTPException(status_code=422, detail="Identifiant de vérification invalide.")
    if not _PIN_PATTERN.fullmatch(payload.pin):
        raise HTTPException(status_code=422, detail="Le code doit contenir 6 chiffres.")
    result = await _post_infobip(
        f"/2fa/2/pin/{payload.pin_id}/verify",
        {"pin": payload.pin},
        verification_request=True,
    )
    verified = result.get("verified")
    if not isinstance(verified, bool):
        logger.warning("Infobip verification response was missing the verified flag")
        raise HTTPException(status_code=502, detail="Réponse de vérification Infobip invalide.")
    return {
        "verified": verified,
        "attempts_remaining": result.get("attemptsRemaining"),
    }


def _require_internal_key(provided: str | None) -> None:
    expected = os.getenv("OMNIA_INTERNAL_API_KEY", "")
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Authentification interne requise.")


async def _send_sms(phone_number: str, message: str) -> dict[str, object]:
    phone = _normalize_phone(phone_number)
    sender = os.getenv("INFOBIP_SMS_SENDER", "InfoSMS").strip() or "InfoSMS"
    result = await _post_infobip(
        "/sms/3/messages",
        {
            "messages": [
                {
                    "sender": sender,
                    "destinations": [{"to": phone}],
                    "content": {"text": message},
                }
            ]
        },
    )
    messages = result.get("messages")
    first = messages[0] if isinstance(messages, list) and messages and isinstance(messages[0], dict) else {}
    message_id = first.get("messageId") if isinstance(first, dict) else None
    status = first.get("status") if isinstance(first, dict) else None
    status_name = status.get("name") if isinstance(status, dict) else None
    return {
        "accepted": True,
        "message_id": message_id,
        "provider_status": status_name or "accepted_for_processing",
        "delivery_confirmed": False,
    }


@router.post("/api/notifications/sms")
async def send_internal_sms(
    payload: SmsRequest,
    x_omnia_internal_key: str | None = Header(default=None, alias="X-Omnia-Internal-Key"),
) -> dict[str, object]:
    """Server-to-server SMS endpoint protected by a separate internal secret."""
    _require_internal_key(x_omnia_internal_key)
    return await _send_sms(payload.phone_number, payload.message)


@router.post("/api/notifications/transaction")
async def send_transaction_sms(
    payload: TransactionSmsRequest,
    x_omnia_internal_key: str | None = Header(default=None, alias="X-Omnia-Internal-Key"),
) -> dict[str, object]:
    """Send a fixed transaction update after an upstream system has verified the event.

    This endpoint sends a notification only; it does not update a transaction ledger.
    """
    _require_internal_key(x_omnia_internal_key)
    messages = {
        "payment_received": (
            f"OMNIA : le paiement de la commande {payload.reference} a été détecté. "
            "Vérification en cours ; aucun actif n'a encore été crédité."
        ),
        "payment_confirmed": (
            f"OMNIA : le paiement de la commande {payload.reference} a été confirmé. "
            "Le traitement peut commencer."
        ),
        "buy_completed": (
            f"OMNIA : l'achat associé à la commande {payload.reference} est terminé. "
            "Consultez votre espace OMNIA pour le détail."
        ),
        "sell_paid": (
            f"OMNIA : la vente associée à la commande {payload.reference} est terminée. "
            "Consultez votre espace OMNIA pour le détail du règlement."
        ),
        "payment_rejected": (
            f"OMNIA : le paiement de la commande {payload.reference} n'a pas pu être confirmé. "
            "Veuillez contacter l'assistance avant toute nouvelle tentative."
        ),
    }
    return await _send_sms(payload.phone_number, messages[payload.event])
