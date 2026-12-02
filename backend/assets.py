"""Dynamic, read-only CoinGecko asset catalogue for OMNIA EXCHANGE.

The catalogue is provider-driven: no coin IDs are hard-coded. Market pages are
fetched on demand and cached briefly; searches resolve by CoinGecko ID, name or
symbol. New listings become visible when CoinGecko indexes them.
"""
from __future__ import annotations

import logging
import math
import time
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Response

from backend.coingecko import get_coingecko_config

logger = logging.getLogger("omnia.assets")
router = APIRouter(prefix="/api/assets", tags=["asset-catalogue"])

HTTP_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
MARKET_TTL_SECONDS = 90
SEARCH_TTL_SECONDS = 300
FX_TTL_SECONDS = 6 * 60 * 60
FX_FAILURE_TTL_SECONDS = 300
MAX_SEARCH_RESULTS = 30
MAX_PAGE = 1000

_market_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_search_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_fx_cache: tuple[float, dict[str, Any] | None] | None = None


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def _convert_usd(value: Any, rate: float | None) -> float | None:
    amount = _number(value)
    if amount is None or rate is None:
        return None
    converted = amount * rate
    return converted if math.isfinite(converted) else None


def normalize_market_asset(row: dict[str, Any], fx_rate: float | None) -> dict[str, Any] | None:
    """Normalize one provider row without inventing missing prices or metrics."""
    coin_id = row.get("id")
    name = row.get("name")
    symbol = row.get("symbol")
    if not all(isinstance(value, str) and value.strip() for value in (coin_id, name, symbol)):
        return None

    image = row.get("image")
    return {
        "id": coin_id,
        "name": name,
        "symbol": symbol.upper(),
        "icon": name.strip()[:1].upper(),
        "image": image if isinstance(image, str) and image.startswith("https://") else None,
        "market_cap_rank": row.get("market_cap_rank"),
        "price_usd": _number(row.get("current_price")),
        "price_mga": _convert_usd(row.get("current_price"), fx_rate),
        "change_24h": _number(row.get("price_change_percentage_24h")),
        "high_24h": _convert_usd(row.get("high_24h"), fx_rate),
        "low_24h": _convert_usd(row.get("low_24h"), fx_rate),
        "volume_24h_mga": _convert_usd(row.get("total_volume"), fx_rate),
        "market_cap_mga": _convert_usd(row.get("market_cap"), fx_rate),
        "last_updated": row.get("last_updated"),
        "price_available": _number(row.get("current_price")) is not None,
    }


async def _get_fx_reference(client: httpx.AsyncClient) -> dict[str, Any] | None:
    """Cache USD/MGA reference conversion; market USD data remains available if FX fails."""
    global _fx_cache
    now = time.monotonic()
    if _fx_cache and now < _fx_cache[0]:
        return _fx_cache[1]

    rate_url = "https://api.frankfurter.dev/v2/rate/USD/MGA"
    try:
        response = await client.get(rate_url, params={"providers": "BFM"})
        response.raise_for_status()
        payload = response.json()
        rate = _number(payload.get("rate")) if isinstance(payload, dict) else None
        if rate is None or rate <= 0:
            raise ValueError("Invalid BFM USD/MGA reference")
        result = {"rate": rate, "date": payload.get("date"), "provider": "BFM"}
    except (httpx.HTTPError, ValueError, TypeError):
        try:
            response = await client.get(rate_url)
            response.raise_for_status()
            payload = response.json()
            rate = _number(payload.get("rate")) if isinstance(payload, dict) else None
            if rate is None or rate <= 0:
                raise ValueError("Invalid Frankfurter USD/MGA reference")
            result = {"rate": rate, "date": payload.get("date"), "provider": "Frankfurter blend"}
        except (httpx.HTTPError, ValueError, TypeError):
            logger.warning("USD/MGA reference unavailable for asset catalogue")
            result = None

    _fx_cache = (time.monotonic() + (FX_TTL_SECONDS if result is not None else FX_FAILURE_TTL_SECONDS), result)
    return result


def _make_result(
    rows: list[dict[str, Any]],
    fx: dict[str, Any] | None,
    *,
    page: int,
    per_page: int,
    has_more: bool,
    mode: str,
    total: int | None = None,
) -> dict[str, Any]:
    rate = _number(fx.get("rate")) if isinstance(fx, dict) else None
    items = [item for row in rows if (item := normalize_market_asset(row, rate)) is not None]
    return {
        "items": items,
        "page": page,
        "per_page": per_page,
        "count": len(items),
        "total": total,
        "has_more": has_more,
        "mode": mode,
        "quote_currency": "MGA" if rate is not None else "USD",
        "usd_mga_rate": rate,
        "fx_date": fx.get("date") if fx else None,
        "fx_provider": fx.get("provider") if fx else None,
        "source": "CoinGecko",
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notice": (
            "Catalogue dynamique CoinGecko. Les actifs sont ajoutés automatiquement "
            "lorsqu'ils apparaissent dans son catalogue ou ses données de marché."
        ),
    }


def _cache_get(cache: dict[str, tuple[float, dict[str, Any]]], key: str) -> dict[str, Any] | None:
    entry = cache.get(key)
    if not entry:
        return None
    expires_at, value = entry
    if time.monotonic() >= expires_at:
        cache.pop(key, None)
        return None
    return value


def _cache_put(
    cache: dict[str, tuple[float, dict[str, Any]]],
    key: str,
    value: dict[str, Any],
    ttl: int,
) -> None:
    now = time.monotonic()
    for stale_key, (expires_at, _) in list(cache.items()):
        if expires_at <= now:
            cache.pop(stale_key, None)
    if len(cache) >= 100:
        oldest_key = min(cache, key=lambda item: cache[item][0])
        cache.pop(oldest_key, None)
    cache[key] = (now + ttl, value)


def _provider_http_error(exc: httpx.HTTPStatusError) -> HTTPException:
    status = exc.response.status_code
    if status == 429:
        return HTTPException(
            status_code=503,
            detail="Limite temporaire de requêtes CoinGecko atteinte. Réessayez dans quelques instants.",
        )
    if status in {401, 403}:
        return HTTPException(
            status_code=503,
            detail="CoinGecko refuse l'accès : vérifiez la clé API et les autorisations du forfait.",
        )
    return HTTPException(
        status_code=502,
        detail="Le catalogue CoinGecko est momentanément indisponible.",
    )


@router.get("")
async def list_assets(
    response: Response,
    page: int = Query(1, ge=1, le=MAX_PAGE),
    per_page: int = Query(100, ge=1, le=250),
    q: str | None = Query(None, min_length=2, max_length=80),
) -> dict[str, Any]:
    """Return a ranked market page or search CoinGecko's broader coin catalogue."""
    config = get_coingecko_config()
    timeout = HTTP_TIMEOUT
    query = (q or "").strip()

    if query:
        cache_key = query.casefold()
        cached = _cache_get(_search_cache, cache_key)
        if cached is not None:
            response.headers["Cache-Control"] = "public, s-maxage=180, stale-while-revalidate=300"
            return cached

        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            try:
                search_response = await client.get(
                    f"{config.base_url}/search",
                    params={"query": query},
                    headers=config.headers,
                )
                search_response.raise_for_status()
                search_payload = search_response.json()
                candidates = search_payload.get("coins", []) if isinstance(search_payload, dict) else []
                candidates = [coin for coin in candidates if isinstance(coin, dict) and isinstance(coin.get("id"), str)]
                candidates = candidates[:MAX_SEARCH_RESULTS]
                ids = list(dict.fromkeys(coin["id"] for coin in candidates))
                market_rows: list[dict[str, Any]] = []
                if ids:
                    market_response = await client.get(
                        f"{config.base_url}/coins/markets",
                        params={
                            "vs_currency": "usd",
                            "ids": ",".join(ids),
                            "order": "market_cap_desc",
                            "per_page": str(len(ids)),
                            "page": "1",
                            "sparkline": "false",
                            "price_change_percentage": "24h",
                        },
                        headers=config.headers,
                    )
                    market_response.raise_for_status()
                    market_payload = market_response.json()
                    if isinstance(market_payload, list):
                        market_rows = [row for row in market_payload if isinstance(row, dict)]

                by_id = {row.get("id"): row for row in market_rows}
                # Keep search-discovered listings visible even before a market quote is published.
                for coin in candidates:
                    if coin["id"] in by_id:
                        continue
                    by_id[coin["id"]] = {
                        "id": coin["id"],
                        "name": coin.get("name"),
                        "symbol": coin.get("symbol"),
                        "image": coin.get("thumb"),
                        "market_cap_rank": coin.get("market_cap_rank"),
                    }
                fx = await _get_fx_reference(client)
                ordered_rows = [by_id[coin_id] for coin_id in ids if coin_id in by_id]
                result = _make_result(
                    ordered_rows,
                    fx,
                    page=1,
                    per_page=len(ordered_rows),
                    has_more=False,
                    mode="search",
                    total=len(ordered_rows),
                )
            except httpx.HTTPStatusError as exc:
                raise _provider_http_error(exc) from None
            except (httpx.HTTPError, ValueError, TypeError):
                raise HTTPException(status_code=502, detail="Impossible de rechercher dans le catalogue CoinGecko.") from None

        _cache_put(_search_cache, cache_key, result, SEARCH_TTL_SECONDS)
        response.headers["Cache-Control"] = "public, s-maxage=180, stale-while-revalidate=300"
        return result

    cache_key = f"{page}:{per_page}"
    cached = _cache_get(_market_cache, cache_key)
    if cached is not None:
        response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
        return cached

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            market_response = await client.get(
                f"{config.base_url}/coins/markets",
                params={
                    "vs_currency": "usd",
                    "order": "market_cap_desc",
                    "per_page": str(per_page),
                    "page": str(page),
                    "sparkline": "false",
                    "price_change_percentage": "24h",
                },
                headers=config.headers,
            )
            market_response.raise_for_status()
            market_payload = market_response.json()
            if not isinstance(market_payload, list):
                raise ValueError("Invalid CoinGecko market response")
            rows = [row for row in market_payload if isinstance(row, dict)]
            fx = await _get_fx_reference(client)
            result = _make_result(
                rows,
                fx,
                page=page,
                per_page=per_page,
                has_more=len(rows) == per_page,
                mode="market",
            )
        except httpx.HTTPStatusError as exc:
            raise _provider_http_error(exc) from None
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(status_code=502, detail="Impossible de charger cette page du catalogue CoinGecko.") from None

    _cache_put(_market_cache, cache_key, result, MARKET_TTL_SECONDS)
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
    return result
