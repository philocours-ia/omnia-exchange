"""Server-to-server routing check for the isolated OMNIA Core preview."""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

CORE_AGENT_ID = "omnia-exchange"
CORE_ROUTE_PATH = "/api/v1/route"
CORE_TIMEOUT_SECONDS = 5.0


def _enabled() -> bool:
    return os.getenv("OMNIA_CORE_ROUTING_ENABLED", "").strip().lower() in {
        "1", "true", "yes", "on"
    }


def core_routing_status() -> dict[str, Any]:
    """Return safe readiness metadata; never return a URL or credential."""
    enabled = _enabled()
    required = {
        "OMNIA_CORE_RUNTIME_URL": os.getenv("OMNIA_CORE_RUNTIME_URL", "").strip(),
        "OMNIA_CORE_RUNTIME_API_KEY": os.getenv("OMNIA_CORE_RUNTIME_API_KEY", "").strip(),
        "OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET": os.getenv(
            "OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET", ""
        ).strip(),
    }
    missing = [name for name, value in required.items() if not value]
    configured = not missing
    return {
        "enabled": enabled,
        "configured": configured if enabled else False,
        "readiness": (
            "disabled" if not enabled else "configured" if configured else "not_configured"
        ),
        "mode": "server_side_route_only",
        "agent_id": CORE_AGENT_ID,
        "missing_configuration": missing if enabled else [],
    }


def _core_base_url() -> str:
    value = os.getenv("OMNIA_CORE_RUNTIME_URL", "").strip()
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CORE_ROUTE_MISCONFIGURED",
                "message": "L'URL du routeur Core n'est pas configurée correctement.",
            },
        )
    return value.rstrip("/")


async def route_via_core(
    message: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any] | None:
    """Ask Core to resolve the Exchange profile; disabled means legacy behavior."""
    if not _enabled():
        return None

    status = core_routing_status()
    if not status["configured"]:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CORE_ROUTE_NOT_CONFIGURED",
                "message": "Le routage OMNIA Guide Core n'est pas entièrement configuré.",
            },
        )

    base_url = _core_base_url()
    api_key = os.getenv("OMNIA_CORE_RUNTIME_API_KEY", "").strip()
    bypass_secret = os.getenv("OMNIA_CORE_DEPLOYMENT_BYPASS_SECRET", "").strip()
    headers = {
        "Authorization": "Bearer " + api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "x-vercel-protection-bypass": bypass_secret,
    }

    try:
        async with httpx.AsyncClient(
            timeout=CORE_TIMEOUT_SECONDS,
            follow_redirects=False,
            transport=transport,
        ) as client:
            response = await client.post(
                base_url + CORE_ROUTE_PATH,
                headers=headers,
                json={"message": message, "agentId": CORE_AGENT_ID},
            )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CORE_ROUTE_UNAVAILABLE",
                "message": "Le routeur OMNIA Guide Core est momentanément indisponible.",
            },
        ) from None

    if response.status_code != 200:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CORE_ROUTE_REJECTED",
                "message": "Le routeur OMNIA Guide Core n'a pas accepté la demande.",
            },
        )

    try:
        payload = response.json()
        route = payload.get("route") if isinstance(payload, dict) else None
    except (ValueError, TypeError):
        route = None

    if (
        not isinstance(route, dict)
        or route.get("status") != "routed"
        or route.get("agentId") != CORE_AGENT_ID
        or route.get("moduleId") != "finance"
    ):
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CORE_ROUTE_MISMATCH",
                "message": "Le routeur Core n'a pas confirmé le profil OMNIA EXCHANGE.",
            },
        )

    confidence = route.get("confidence")
    return {
        "module_id": "finance",
        "agent_id": CORE_AGENT_ID,
        "confidence": confidence if isinstance(confidence, (int, float)) else None,
    }
