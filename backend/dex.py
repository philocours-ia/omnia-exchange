"""Read-only GeckoTerminal DEX pool discovery and OHLCV history."""
from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

logger = logging.getLogger("omnia.dex")
router = APIRouter(prefix="/api/dex", tags=["dex-market-data"])

BASE_URL = "https://api.geckoterminal.com/api/v2"
API_ACCEPT = "application/json;version=20230203"
TIMEOUT = httpx.Timeout(15.0, connect=5.0)
CACHE_TTL_SECONDS = 60
MAX_LIMIT = 500
AGGREGATE_OPTIONS = {
    "minute": {1, 5, 15},
    "hour": {1, 4, 12},
    "day": {1},
}
NETWORK_PATTERN = re.compile(r"^[a-z0-9_-]{2,40}$")
POOL_PATTERN = re.compile(r"^[A-Za-z0-9x:_-]{8,120}$")

_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_provider_events: deque[float] = deque()
_client_events: dict[str, deque[float]] = defaultdict(deque)
PROVIDER_CALLS_PER_MINUTE = 4
CLIENT_CALLS_PER_MINUTE = 4


def _cached(key: str) -> dict[str, Any] | None:
    entry = _cache.get(key)
    if not entry:
        return None
    expires, payload = entry
    if time.monotonic() >= expires:
        _cache.pop(key, None)
        return None
    return payload


def _store(key: str, payload: dict[str, Any]) -> None:
    now = time.monotonic()
    for old_key, (expires, _) in list(_cache.items()):
        if expires <= now:
            _cache.pop(old_key, None)
    if len(_cache) >= 100:
        _cache.pop(next(iter(_cache)))
    _cache[key] = (now + CACHE_TTL_SECONDS, payload)


def _rate_limit(request: Request) -> None:
    """Apply per-instance provider and per-visitor limits before every upstream call."""
    global_events = _provider_events
    now = time.monotonic()
    while global_events and now - global_events[0] > 60:
        global_events.popleft()
    if len(global_events) >= PROVIDER_CALLS_PER_MINUTE:
        raise HTTPException(
            status_code=429,
            detail="Limite locale du fournisseur DEX atteinte. Réessayez dans une minute.",
        )

    client_key = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if not client_key:
        client_key = request.client.host if request.client else "unknown"
    client_events = _client_events[client_key]
    while client_events and now - client_events[0] > 60:
        client_events.popleft()
    if len(client_events) >= CLIENT_CALLS_PER_MINUTE:
        raise HTTPException(
            status_code=429,
            detail="Limite de consultation DEX par visiteur atteinte. Réessayez dans une minute.",
        )

    global_events.append(now)
    client_events.append(now)


async def _get_json(url: str, params: dict[str, str]) -> Any:
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        response = await client.get(
            url,
            params=params,
            headers={"Accept": API_ACCEPT},
        )
        if response.status_code == 429:
            raise HTTPException(
                status_code=503,
                detail="La limite de requêtes GeckoTerminal est temporairement atteinte.",
            )
        response.raise_for_status()
        return response.json()


def _provider_error(exc: Exception) -> HTTPException:
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
        return HTTPException(status_code=404, detail="Pool ou réseau introuvable chez GeckoTerminal.")
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {401, 403}:
        return HTTPException(status_code=503, detail="Le fournisseur GeckoTerminal refuse temporairement la requête.")
    return HTTPException(status_code=502, detail="Les données DEX sont momentanément indisponibles.")


@router.get("/search/pools")
async def search_dex_pools(
    request: Request,
    q: str = Query(..., min_length=2, max_length=80),
    limit: int = Query(20, ge=1, le=50),
) -> dict[str, Any]:
    """Search public DEX pools by token name, symbol, or address."""
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(status_code=422, detail="Saisissez au moins deux caractères.")
    key = f"search:{query.casefold()}:{limit}"
    cached = _cached(key)
    if cached is not None:
        return cached

    _rate_limit(request)
    try:
        payload = await _get_json(
            f"{BASE_URL}/search/pools",
            {"query": query},
        )
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.warning("GeckoTerminal pool search failed type=%s", type(exc).__name__)
        raise _provider_error(exc) from None

    rows = payload.get("data", []) if isinstance(payload, dict) else []
    included = payload.get("included", []) if isinstance(payload, dict) else []
    token_names: dict[str, dict[str, Any]] = {}
    for item in included if isinstance(included, list) else []:
        if not isinstance(item, dict):
            continue
        attrs = item.get("attributes", {})
        if isinstance(attrs, dict):
            token_names[str(item.get("id", ""))] = attrs

    items: list[dict[str, Any]] = []
    for row in rows[:limit] if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        attrs = row.get("attributes", {})
        if not isinstance(attrs, dict):
            continue
        relations = row.get("relationships", {})
        relations = relations if isinstance(relations, dict) else {}
        base_relation = relations.get("base_token", {})
        quote_relation = relations.get("quote_token", {})
        base_data = base_relation.get("data", {}) if isinstance(base_relation, dict) else {}
        quote_data = quote_relation.get("data", {}) if isinstance(quote_relation, dict) else {}
        base_token = token_names.get(str(base_data.get("id", "")), {}) if isinstance(base_data, dict) else {}
        quote_token = token_names.get(str(quote_data.get("id", "")), {}) if isinstance(quote_data, dict) else {}
        volume = attrs.get("volume_usd", {})
        change = attrs.get("price_change_percentage", {})
        items.append({
            "id": row.get("id"),
            "network": str(row.get("id", "")).rsplit("_", 1)[0],
            "address": attrs.get("address"),
            "name": attrs.get("name"),
            "dex_id": attrs.get("dex_id"),
            "base_token": {
                "name": base_token.get("name"),
                "symbol": base_token.get("symbol"),
                "address": base_token.get("address"),
            },
            "quote_token": {
                "name": quote_token.get("name"),
                "symbol": quote_token.get("symbol"),
                "address": quote_token.get("address"),
            },
            "price_usd": _finite(attrs.get("base_token_price_usd")),
            "change_24h_percent": _finite(change.get("h24")) if isinstance(change, dict) else None,
            "volume_24h_usd": _finite(volume.get("h24")) if isinstance(volume, dict) else None,
            "reserve_usd": _finite(attrs.get("reserve_in_usd")),
            "market_cap_usd": _finite(attrs.get("market_cap_usd")),
            "pool_created_at": attrs.get("pool_created_at"),
            "url": attrs.get("pool_url"),
        })

    result = {
        "source": "GeckoTerminal Public API · recherche de pools",
        "query": query,
        "count": len(items),
        "items": items,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notice": "Pools DEX publics en lecture seule. Les prix et volumes sont indicatifs et dépendent de la pool sélectionnée.",
    }
    _store(key, result)
    return result


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number == number and abs(number) != float("inf") else None


@router.get("/pools/{network}/{pool_address}/ohlcv")
async def dex_pool_ohlcv(
    network: str,
    pool_address: str,
    request: Request,
    timeframe: str = Query("hour", min_length=3, max_length=6),
    aggregate: int = Query(1, ge=1, le=60),
    limit: int = Query(100, ge=1, le=MAX_LIMIT),
) -> dict[str, Any]:
    """Return read-only OHLCV candles for a GeckoTerminal pool."""
    network = network.strip().lower()
    pool_address = pool_address.strip()
    if not NETWORK_PATTERN.fullmatch(network):
        raise HTTPException(status_code=422, detail="Identifiant de réseau invalide.")
    if not POOL_PATTERN.fullmatch(pool_address):
        raise HTTPException(status_code=422, detail="Adresse de pool invalide.")
    if timeframe not in {"minute", "hour", "day"}:
        raise HTTPException(status_code=422, detail="La période doit être minute, hour ou day.")

    key = f"ohlcv:{network}:{pool_address}:{timeframe}:{aggregate}:{limit}"
    cached = _cached(key)
    if cached is not None:
        return cached

    _rate_limit(request)
    if aggregate not in AGGREGATE_OPTIONS[timeframe]:
        allowed = ", ".join(str(value) for value in sorted(AGGREGATE_OPTIONS[timeframe]))
        raise HTTPException(
            status_code=422,
            detail=f"Pour la période {timeframe}, les agrégations autorisées sont : {allowed}.",
        )

    url = f"{BASE_URL}/networks/{network}/pools/{pool_address}/ohlcv/{timeframe}"
    try:
        payload = await _get_json(
            url,
            {
                "aggregate": str(aggregate),
                "limit": str(limit),
                "currency": "usd",
                "token": "base",
                "include_empty_intervals": "false",
            },
        )
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.warning("GeckoTerminal OHLCV failed type=%s", type(exc).__name__)
        raise _provider_error(exc) from None

    data = payload.get("data", {}) if isinstance(payload, dict) else {}
    attrs = data.get("attributes", {}) if isinstance(data, dict) else {}
    raw_candles = attrs.get("ohlcv_list", []) if isinstance(attrs, dict) else []
    candles = []
    for row in raw_candles if isinstance(raw_candles, list) else []:
        if not isinstance(row, list) or len(row) < 6:
            continue
        values = [_finite(value) for value in row[:6]]
        if any(value is None for value in values):
            continue
        timestamp, opening, high, low, close, volume = values
        candles.append({
            "timestamp": int(timestamp),
            "open": opening,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        })

    result = {
        "source": "GeckoTerminal Public API · OHLCV",
        "network": network,
        "pool_address": pool_address,
        "timeframe": timeframe,
        "aggregate": aggregate,
        "count": len(candles),
        "candles": candles,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notice": "Historique OHLCV de cette pool DEX, exprimé en USD. Données informatives uniquement.",
    }
    _store(key, result)
    return result
