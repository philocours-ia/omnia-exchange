"""Server-side connectivity probe for Resend's hosted remote MCP server.

This module only performs the MCP initialize + tools/list handshake. It never
executes a Resend tool, sends an email, reads account data, or changes settings.
"""
from __future__ import annotations

import hmac
import os
from typing import Any

import httpx
from fastapi import APIRouter, Header, HTTPException

router = APIRouter(prefix="/api/notifications/resend-mcp", tags=["resend-mcp"])

RESEND_MCP_ENDPOINT = "https://mcp.resend.com/mcp"
MCP_PROTOCOL_VERSION = "2025-03-26"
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
                payload = __import__("json").loads(raw)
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


async def _post_rpc(
    client: httpx.AsyncClient,
    *,
    api_key: str,
    payload: dict[str, Any],
    session_id: str | None = None,
    protocol_version: str | None = None,
    expect_response: bool = True,
) -> tuple[dict[str, Any] | None, str | None]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    if protocol_version:
        headers["MCP-Protocol-Version"] = protocol_version

    try:
        response = await client.post(RESEND_MCP_ENDPOINT, headers=headers, json=payload)
    except httpx.TimeoutException:
        raise ResendMcpProbeError("Délai dépassé lors de la connexion à Resend MCP.") from None
    except httpx.HTTPError:
        raise ResendMcpProbeError("Connexion réseau à Resend MCP impossible.") from None

    if response.status_code in {401, 403}:
        raise ResendMcpProbeError(
            "Resend MCP a refusé l'authentification. Vérifiez la clé API dédiée."
        )
    if response.status_code >= 400:
        raise ResendMcpProbeError(
            f"Resend MCP a refusé la requête (HTTP {response.status_code})."
        )

    new_session_id = response.headers.get("Mcp-Session-Id") or session_id
    if not expect_response:
        return None, new_session_id

    rpc = _parse_rpc_payload(response)
    if rpc.get("error"):
        error = rpc.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        raise ResendMcpProbeError(
            f"Resend MCP a retourné une erreur JSON-RPC ({code or 'inconnue'})."
        )
    result = rpc.get("result")
    if not isinstance(result, dict):
        raise ResendMcpProbeError("Resend MCP n'a pas retourné de résultat JSON-RPC.")
    return result, new_session_id


@router.get("/status")
async def resend_mcp_status() -> dict[str, Any]:
    """Expose safe readiness metadata; it does not claim an authenticated connection."""
    configured = bool(os.getenv("RESEND_MCP_API_KEY", "").strip())
    return {
        "provider": "Resend",
        "endpoint": RESEND_MCP_ENDPOINT,
        "transport": "MCP Streamable HTTP",
        "authentication": "Bearer API key (server-to-server)",
        "credential_configured": configured,
        "connection_tested": False,
        "readiness": "ready_to_probe" if configured else "awaiting_preview_secret",
        "probe_endpoint": "POST /api/notifications/resend-mcp/probe",
        "notice": (
            "Le statut de configuration ne prouve pas la connexion. Utilisez la sonde protégée "
            "pour effectuer l'initialisation MCP et lister les outils sans les exécuter."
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

    try:
        async with httpx.AsyncClient(timeout=MCP_TIMEOUT, follow_redirects=False) as client:
            initialized, session_id = await _post_rpc(
                client,
                api_key=api_key,
                payload={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {},
                        "clientInfo": {
                            "name": "omnia-exchange-resend-mcp-probe",
                            "version": "1.0.0",
                        },
                    },
                },
            )
            assert initialized is not None
            negotiated_version = str(
                initialized.get("protocolVersion") or MCP_PROTOCOL_VERSION
            )

            await _post_rpc(
                client,
                api_key=api_key,
                session_id=session_id,
                protocol_version=negotiated_version,
                payload={"jsonrpc": "2.0", "method": "notifications/initialized"},
                expect_response=False,
            )

            listing, _session_id = await _post_rpc(
                client,
                api_key=api_key,
                session_id=session_id,
                protocol_version=negotiated_version,
                payload={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
    except ResendMcpProbeError as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "RESEND_MCP_PROBE_FAILED", "message": str(exc)},
        ) from None

    assert listing is not None
    raw_tools = listing.get("tools", [])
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
    server_info = initialized.get("serverInfo", {})
    if not isinstance(server_info, dict):
        server_info = {}

    return {
        "connected": True,
        "authenticated": True,
        "provider": "Resend",
        "endpoint": RESEND_MCP_ENDPOINT,
        "transport": "MCP Streamable HTTP",
        "protocol_version": negotiated_version,
        "server": {
            "name": server_info.get("name"),
            "version": server_info.get("version"),
        },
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
