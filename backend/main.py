"""OMNIA EXCHANGE — FastAPI backend.

This API is intentionally read-only in this stage:
- health diagnostics
- public market quotes from CoinMarketCap + USD/MGA reference rate
- sample editorial cards

Member authentication and role profiles are handled by Supabase Auth. This API does not execute orders, deposits, withdrawals, wallets, or custody.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.guide import router as guide_router
from backend.telerivet import router as telerivet_router
from backend.resend_mail import router as resend_router
from backend.resend_mcp import router as resend_mcp_router
from backend.infobip import router as infobip_router
from backend.history import router as history_router
from backend.platform import router as platform_router
from backend.assets import router as assets_router
from backend.cmc_ai import router as cmc_ai_router
from backend.quotes import router as quotes_router
from backend.binance_spot import router as binance_spot_router
from backend.cmc import (
    CmcConfig,
    CmcError,
    cmc_history_limit_days,
    fetch_listings,
    get_cmc_config,
    normalize_cmc_asset,
)

logger = logging.getLogger("omnia.api")

ROOT_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT_DIR / "frontend"

FRANKFURTER_RATE_API = "https://api.frankfurter.dev/v2/rate/USD/MGA"

def _read_ttl(name: str, default: int, minimum: int) -> int:
    """Read a cache duration safely so a malformed env value cannot break startup."""
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        logger.warning("Invalid %s value; using default=%s", name, default)
        value = default
    return max(minimum, value)


def _finite_float(value: Any) -> float | None:
    """Convert a provider value while rejecting NaN and infinity."""
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


MARKET_CACHE_TTL_SECONDS = _read_ttl("MARKET_CACHE_TTL_SECONDS", 90, 30)
FX_CACHE_TTL_SECONDS = _read_ttl("FX_CACHE_TTL_SECONDS", 21600, 300)
HTTP_TIMEOUT_SECONDS = 12.0

# Presentation-only accents. Asset identities and quotes always come from CMC.
ASSET_STYLES: dict[str, dict[str, str]] = {
    "BTC": {"color": "#f7931a", "icon": "₿"},
    "ETH": {"color": "#a9a9ff", "icon": "◆"},
    "USDT": {"color": "#26a17b", "icon": "₮"},
    "SOL": {"color": "#9b82ff", "icon": "◎"},
    "BNB": {"color": "#f3ba2f", "icon": "◆"},
    "ADA": {"color": "#3b82f6", "icon": "₳"},
}


app = FastAPI(
    title="OMNIA EXCHANGE API",
    description=(
        "API de consultation en lecture seule pour les données publiques de marché. "
        "Aucune opération financière ou conservation d'actifs n'est exposée."
    ),
    version="0.2.0",
    docs_url="/docs",
    redoc_url=None,
    openapi_url="/openapi.json",
)

_market_cache: dict[str, Any] | None = None
_market_cache_expires_at = 0.0
_market_cache_lock = asyncio.Lock()

_fx_cache: dict[str, Any] | None = None
_fx_cache_expires_at = 0.0
_fx_cache_lock = asyncio.Lock()


def utc_now() -> str:
    """Return an ISO-8601 timestamp in UTC."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


async def request_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    """Fetch JSON from a trusted upstream provider with bounded timeouts."""
    response = await client.get(url, params=params, headers=headers)
    response.raise_for_status()
    return response.json()


async def get_usd_mga_reference(client: httpx.AsyncClient) -> dict[str, Any]:
    """Get the official BFM reference when available, otherwise Frankfurter's blend."""
    global _fx_cache, _fx_cache_expires_at

    if _fx_cache and time.monotonic() < _fx_cache_expires_at:
        return _fx_cache

    async with _fx_cache_lock:
        if _fx_cache and time.monotonic() < _fx_cache_expires_at:
            return _fx_cache

        provider_name = "BFM"
        try:
            payload = await request_json(
                client,
                FRANKFURTER_RATE_API,
                params={"providers": "BFM"},
            )
            if not isinstance(payload, dict):
                raise ValueError("Invalid USD/MGA provider response.")
            rate = _finite_float(payload.get("rate"))
            if rate is None or rate <= 0:
                raise ValueError("Invalid USD/MGA reference rate.")
            rate_date = payload.get("date")
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            # Keep the public market view available if the BFM-specific pair
            # is temporarily unavailable. The response records this fallback.
            payload = await request_json(client, FRANKFURTER_RATE_API)
            if not isinstance(payload, dict):
                raise ValueError("Invalid USD/MGA provider response.")
            rate = _finite_float(payload.get("rate"))
            if rate is None or rate <= 0:
                raise ValueError("Invalid USD/MGA reference rate.")
            rate_date = payload.get("date")
            provider_name = "Frankfurter blend"

        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("The USD/MGA reference rate must be positive and finite.")

        _fx_cache = {
            "rate": rate,
            "date": rate_date,
            "provider": provider_name,
            "source": "Frankfurter",
        }
        _fx_cache_expires_at = time.monotonic() + FX_CACHE_TTL_SECONDS
        return _fx_cache


async def _safe_fx_reference(client: httpx.AsyncClient) -> dict[str, Any] | None:
    """Keep USD quotes visible when the MGA reference rate is unavailable."""
    try:
        return await get_usd_mga_reference(client)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        logger.warning("USD/MGA reference unavailable for the CMC market payload")
        return None


async def fetch_cmc_market_payload(
    client: httpx.AsyncClient,
    cmc: CmcConfig,
) -> dict[str, Any]:
    """Build the home-market cards from CMC's latest market-cap-ranked listings."""
    rows, _total = await fetch_listings(client, cmc, start=1, limit=6)
    if not rows:
        raise CmcError(502, "CMC_EMPTY_MARKET", "CoinMarketCap n'a retourné aucun actif coté.")

    fx = await _safe_fx_reference(client)
    fx_rate = _finite_float(fx.get("rate")) if fx else None
    if fx_rate is not None and fx_rate <= 0:
        fx_rate = None

    assets: list[dict[str, Any]] = []
    timestamps: list[str] = []
    for row in rows:
        normalized = normalize_cmc_asset(row, fx_rate)
        if not normalized:
            continue
        style = ASSET_STYLES.get(normalized["symbol"], {})
        assets.append({
            **normalized,
            "color": style.get("color", "#777777"),
            "icon": style.get("icon", normalized.get("icon")),
        })
        stamp = normalized.get("last_updated")
        if isinstance(stamp, str) and stamp:
            timestamps.append(stamp)

    if not assets:
        raise CmcError(502, "CMC_INVALID_MARKET", "CoinMarketCap n'a retourné aucun cours exploitable.")

    return {
        "demo": False,
        "provider": "CoinMarketCap",
        "provider_mode": "cmc",
        "provider_plan": cmc.plan,
        "fallback_provider": None,
        "quote_currency": "MGA" if fx_rate is not None else "USD",
        "quote_label": "Ariary" if fx_rate is not None else "USD",
        "assets": assets,
        "usdMgaRate": fx_rate,
        "fxDate": fx.get("date") if fx else None,
        "fxProvider": fx.get("provider") if fx else None,
        "cryptoUpdatedAt": max(timestamps) if timestamps else None,
        "fetchedAt": utc_now(),
        "sources": {
            "crypto": "CoinMarketCap",
            "fx": fx.get("source", "Frankfurter") if fx else None,
        },
        "notice": (
            "Actifs et cours fournis exclusivement par CoinMarketCap. "
            "L'équivalent en ariary utilise un taux USD/MGA de référence daté."
        ),
    }


async def fetch_market_payload(client: httpx.AsyncClient) -> dict[str, Any]:
    """Fetch public crypto quotes from CoinMarketCap only; fail closed."""
    cmc = get_cmc_config()
    if not cmc.active:
        raise CmcError(503, "CMC_NOT_CONFIGURED", "La clé CoinMarketCap n'est pas configurée.")
    return await fetch_cmc_market_payload(client, cmc)


@app.get("/api/market/status")
async def market_provider_status() -> dict[str, Any]:
    """Expose safe CMC status for the global crypto market, separate from Binance Spot."""
    cmc = get_cmc_config()
    return {
        "available": cmc.active,
        "configured": cmc.active,
        "provider": "CoinMarketCap",
        "active_provider": "cmc" if cmc.active else None,
        "mode": "cmc",
        "plan": cmc.plan,
        "authenticated": cmc.active,
        "credentials_configured": cmc.active,
        "api_host": cmc.api_host,
        "authentication_header": "X-CMC_PRO_API_KEY",
        "fallback_provider": None,
        "history_limit_days": cmc_history_limit_days(cmc),
        "provider_order": ["coinmarketcap"],
        "readiness": "configured_unverified" if cmc.active else "not_configured",
        "notice": (
            "CoinMarketCap fournit le marché crypto mondial, le catalogue et les historiques. "
            "Les paires Spot Binance sont exposées séparément ; aucune source de secours "
            "ne remplace CoinMarketCap pour le périmètre mondial."
            if cmc.active else
            "La clé CoinMarketCap doit être configurée côté serveur pour le marché crypto mondial. "
            "Les données publiques Binance Spot disposent d'un endpoint séparé."
        ),
    }


@app.get("/api/health")
async def health() -> dict[str, Any]:
    """Lightweight health endpoint for deployment checks."""
    return {
        "service": "omnia-exchange-api",
        "status": "ok",
        "version": app.version,
        "timestamp": utc_now(),
    }


@app.get("/api/market")
async def market(response: Response) -> dict[str, Any]:
    """Return read-only crypto market information in Malagasy ariary."""
    global _market_cache, _market_cache_expires_at

    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"

    if _market_cache and time.monotonic() < _market_cache_expires_at:
        return _market_cache

    async with _market_cache_lock:
        if _market_cache and time.monotonic() < _market_cache_expires_at:
            return _market_cache

        try:
            timeout = httpx.Timeout(HTTP_TIMEOUT_SECONDS, connect=5.0)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
                payload = await fetch_market_payload(client)
        except CmcError as exc:
            logger.warning("CoinMarketCap market data unavailable code=%s", exc.code)
            raise HTTPException(
                status_code=503,
                detail={"code": exc.code, "message": exc.message},
            ) from None
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            logger.warning("CoinMarketCap market data unavailable: %s", type(exc).__name__)
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "MARKET_DATA_UNAVAILABLE",
                    "message": "Les cours publics sont temporairement indisponibles.",
                },
            ) from None

        _market_cache = payload
        _market_cache_expires_at = time.monotonic() + MARKET_CACHE_TTL_SECONDS
        return payload


app.include_router(history_router)
app.include_router(platform_router)
app.include_router(assets_router)
app.include_router(cmc_ai_router)
app.include_router(quotes_router)
app.include_router(binance_spot_router)
app.include_router(guide_router)
app.include_router(telerivet_router)
app.include_router(resend_router)
app.include_router(resend_mcp_router)
app.include_router(infobip_router)


@app.get("/account", include_in_schema=False)
@app.get("/client", include_in_schema=False)
@app.get("/admin", include_in_schema=False)
async def member_account_page() -> FileResponse:
    """Serve the shared sign-in page for Client and Administrator account roles."""
    return FileResponse(FRONTEND_DIR / "account.html")


@app.get("/chat", include_in_schema=False)
@app.get("/chat/", include_in_schema=False)
async def visitor_guide_page() -> FileResponse:
    """Serve the dedicated visitor-guide page before the static mount."""
    return FileResponse(FRONTEND_DIR / "chat.html", media_type="text/html")


# The frontend is served by the same FastAPI app. Register the mount last so
# that /api/* and /docs routes remain available.
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
