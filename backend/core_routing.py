"""Server-to-server routing check for the isolated OMNIA Core preview."""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

CORE_AGENT_ID = "omnia-exchange"
CORE_CONTEXT_PATH = "/api/v1/context"
CORE_TIMEOUT_SECONDS = 8.0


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
        "mode": "server_side_context_delivery",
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
    """Fetch the Exchange profile context and trigger-matched approved skills from Core."""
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
                base_url + CORE_CONTEXT_PATH,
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
        profile = payload.get("profile") if isinstance(payload, dict) else None
        raw_skills = payload.get("skills") if isinstance(payload, dict) else None
        raw_knowledge = payload.get("knowledge") if isinstance(payload, dict) else None
        execution = payload.get("execution") if isinstance(payload, dict) else None
    except (ValueError, TypeError):
        route = profile = raw_skills = raw_knowledge = execution = None

    if (
        not isinstance(route, dict)
        or route.get("status") != "routed"
        or route.get("agentId") != CORE_AGENT_ID
        or route.get("moduleId") != "finance"
        or not isinstance(profile, dict)
        or profile.get("id") != CORE_AGENT_ID
        or not isinstance(raw_skills, list)
        or not isinstance(raw_knowledge, list)
        or not isinstance(execution, dict)
        or execution.get("mode") != "context_only"
        or execution.get("toolsEnabled") is not False
    ):
        raise HTTPException(
            status_code=503,
            detail={
                "code": "CORE_CONTEXT_MISMATCH",
                "message": "Le Core n'a pas transmis un contexte valide pour OMNIA EXCHANGE.",
            },
        )

    skills: list[dict[str, str]] = []
    for item in raw_skills[:10]:
        if not isinstance(item, dict) or item.get("status") != "ready":
            continue
        skill_id, content = item.get("id"), item.get("content")
        if isinstance(skill_id, str) and isinstance(content, str):
            skills.append({"id": skill_id[:120], "status": "ready", "content": content[:8_000]})

    knowledge = [item[:12_000] for item in raw_knowledge[:6] if isinstance(item, str)]
    confidence = route.get("confidence")
    return {
        "module_id": "finance",
        "agent_id": CORE_AGENT_ID,
        "confidence": confidence if isinstance(confidence, (int, float)) else None,
        "core_context": {
            "context_version": payload.get("contextVersion", "unknown"),
            "profile": {
                "id": profile.get("id"),
                "name": str(profile.get("name", "OMNIA EXCHANGE"))[:120],
                "purpose": str(profile.get("purpose", ""))[:1_000],
                "behavior": profile.get("behavior", {}) if isinstance(profile.get("behavior"), dict) else {},
                "lifecycle": profile.get("lifecycle"),
                "runtime_loading": profile.get("runtimeLoading"),
            },
            "skills": skills,
            "knowledge": knowledge,
            "execution": {"mode": "context_only", "tools_enabled": False},
        },
        "active_skill_ids": [item["id"] for item in skills],
    }
