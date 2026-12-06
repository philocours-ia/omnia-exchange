"""Server-side connectivity probe for Resend's hosted remote MCP server.

Uses MCP's 2026-07-28 stateless protocol to authenticate and list tools only.
It never invokes a Resend tool, sends an email, reads account data, or changes settings.
"""
from __future__ import annotations

import hmac
import json
import os
from typing import Any

import httpx
from fastapi import APIRouter, Header, HTTPException

router = APIRouter(prefix="/api/notifications/resend-mcp", tags=["resend-mcp"])

RESEND_MCP_ENDPOINT = "https://mcp.resend.com/mcp"
MCP_PROTOCOL_VERSION = "2026-07-28"
MCP_TIMEOUT = httpx.Timeout(10.0, connect=4.0)


class ResendMcpProbeError(RuntimeError):
    """Safe, non-secret diagnostic error for the remote MCP handshake."""


def _require_internal_key(provided: str | None) -> None:
    expected = os.getenv("OMNIA_INTERNAL_API_KEY", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="L'authentification interne OMNIA n'est pas configurée.",
        )
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Authentification interne requise.")


def _parse_rpc_payload(response: httpx.Response) -> dict[str, Any]:
    """Parse either a JSON MCP response or an SSE data frame."""
    content_type = response.headers.get("content-type", "").lower()
    if "text/event-stream" in content_type:
        for line in response.text.splitlines():
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if not raw or raw == "[DONE]":
                continue
            try:
                payload = json.loads(raw)
            except (ValueError, TypeError):
                continue
            if isinstance(payload, dict):
                return payload
        raise ResendMcpProbeError("Resend MCP a retourné un flux sans réponse JSON-RPC.")
    try:
        payload = response.json()
    except (ValueError, TypeError):
        raise ResendMcpProbeError("Resend MCP a retourné une réponse illisible.") from None
    if not isinstance(payload, dict):
        raise ResendMcpProbeError("La réponse de Resend MCP n'est pas un objet JSON-RPC.")
    return payload


@router.get("/status")
async def resend_mcp_status() -> dict[str, Any]:
    """Expose safe readiness metadata; it does not claim an authenticated connection."""
    configured = bool(os.getenv("RESEND_MCP_API_KEY", "").strip())
    return {
        "provider": "Resend",
        "endpoint": RESEND_MCP_ENDPOINT,
        "transport": "MCP Streamable HTTP",
        "protocol_version": MCP_PROTOCOL_VERSION,
        "authentication": "OAuth for interactive clients; Bearer API key for headless server calls",
        "credential_configured": configured,
        "connection_tested": False,
        "readiness": "ready_to_probe" if configured else "awaiting_preview_secret",
        "probe_endpoint": "POST /api/notifications/resend-mcp/probe",
        "notice": (
            "La sonde serveur nécessite une clé API Resend dédiée. Les clients MCP interactifs "
            "peuvent se connecter séparément par OAuth."
        ),
    }


@router.post("/probe")
async def probe_resend_mcp(
    x_omnia_internal_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Authenticate to Resend MCP and list available tools without invoking any tool."""
    _require_internal_key(x_omnia_internal_key)
    api_key = os.getenv("RESEND_MCP_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Définissez RESEND_MCP_API_KEY comme variable Sensitive dans Vercel Preview.",
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
    }
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/list",
        "params": {},
    }

    try:
        async with httpx.AsyncClient(timeout=MCP_TIMEOUT, follow_redirects=False) as client:
            response = await client.post(
                RESEND_MCP_ENDPOINT,
                headers=headers,
                json=payload,
            )
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail={"code": "RESEND_MCP_TIMEOUT", "message": "Délai dépassé lors de la connexion à Resend MCP."},
        ) from None
    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail={"code": "RESEND_MCP_NETWORK_ERROR", "message": "Connexion réseau à Resend MCP impossible."},
        ) from None

    if response.status_code in {401, 403}:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "RESEND_MCP_AUTH_FAILED",
                "message": "Resend MCP a refusé l'authentification. Vérifiez la clé API dédiée.",
            },
        )
    if response.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "RESEND_MCP_HTTP_ERROR",
                "message": f"Resend MCP a refusé la requête (HTTP {response.status_code}).",
            },
        )

    try:
        rpc = _parse_rpc_payload(response)
    except ResendMcpProbeError as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "RESEND_MCP_INVALID_RESPONSE", "message": str(exc)},
        ) from None

    if rpc.get("error"):
        error = rpc.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        raise HTTPException(
            status_code=502,
            detail={
                "code": "RESEND_MCP_RPC_ERROR",
                "message": f"Resend MCP a retourné une erreur JSON-RPC ({code or 'inconnue'}).",
            },
        )

    result = rpc.get("result")
    raw_tools = result.get("tools", []) if isinstance(result, dict) else None
    if not isinstance(raw_tools, list):
        raise HTTPException(
            status_code=502,
            detail={
                "code": "RESEND_MCP_INVALID_TOOLS",
                "message": "Resend MCP a retourné une liste d'outils invalide.",
            },
        )

    tool_names = sorted({
        str(item.get("name")).strip()
        for item in raw_tools
        if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"].strip()
    })

    return {
        "connected": True,
        "authenticated": True,
        "provider": "Resend",
        "endpoint": RESEND_MCP_ENDPOINT,
        "transport": "MCP Streamable HTTP",
        "protocol_version": MCP_PROTOCOL_VERSION,
        "tools_listed": True,
        "tool_count": len(tool_names),
        "tool_names": tool_names[:200],
        "tool_names_truncated": len(tool_names) > 200,
        "actions_executed": False,
        "notice": (
            "Connexion authentifiée et inventaire des outils réussis. Aucun e-mail n'a été envoyé "
            "et aucun outil Resend n'a été exécuté."
        ),
    }
