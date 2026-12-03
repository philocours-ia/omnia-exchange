"""Dynamic, read-only asset catalogue for OMNIA EXCHANGE.

CoinMarketCap serves listings and search when configured; CoinGecko remains the
automatic fallback. No coin IDs are hard-coded and pages are cached briefly.
"""
from __future__ import annotations

import logging
import math
import time
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Response

from backend.cmc import (
    CmcConfig,
    CmcError,
    fetch_all_map,
    fetch_listings,
    fetch_quotes,
    get_cmc_config,
    normalize_cmc_asset,
)
from backend.coingecko import get_coingecko_config

logger = logging.getLogger("omnia.assets")
router = APIRouter(prefix="/api/assets", tags=["asset-catalogue"])

HTTP_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
MARKET_TTL_SECONDS = 90
SEARCH_TTL_SECONDS = 300
COIN_LIST_TTL_SECONDS = 6 * 60 * 60
FX_TTL_SECONDS = 6 * 60 * 60
FX_FAILURE_TTL_SECONDS = 300
MAX_SEARCH_RESULTS = 30
MAX_PAGE = 1000

_market_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_search_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_coin_list_cache: tuple[float, list[dict[str, str]]] | None = None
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
    provider_plan: str | None = None,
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
        "provider": "CoinGecko",
        "provider_mode": "coingecko",
        "provider_plan": provider_plan,
        "fallback_provider": None,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notice": (
            "Catalogue dynamique CoinGecko. Les actifs sont ajoutés automatiquement "
            "lorsqu'ils apparaissent dans la liste officielle des pièces actives. "
            "Les cours absents restent non renseignés."
        ),
    }


def _make_cmc_result(
    rows: list[dict[str, Any]],
    fx: dict[str, Any] | None,
    *,
    page: int,
    per_page: int,
    has_more: bool,
    mode: str,
    total: int | None = None,
    config: CmcConfig,
) -> dict[str, Any]:
    rate = _number(fx.get("rate")) if isinstance(fx, dict) else None
    items = [item for row in rows if (item := normalize_cmc_asset(row, rate)) is not None]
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
        "source": "CoinMarketCap",
        "provider": "CoinMarketCap",
        "provider_mode": "cmc",
        "provider_plan": config.plan,
        "fallback_provider": "coingecko",
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notice": (
            "Catalogue CoinMarketCap, trié par capitalisation. Les actifs sans cotation "
            "restent visibles avec des valeurs non renseignées. La conversion MGA utilise "
            "un taux de référence Frankfurter daté."
        ),
    }


def _select_cmc_catalogue_page(
    catalogue: list[dict[str, Any]],
    page: int,
    per_page: int,
) -> list[dict[str, Any]]:
    """Select a market-cap-ranked page from the complete active CMC map."""
    def rank_key(row: dict[str, Any]) -> tuple[int, str, str]:
        try:
            rank = int(row.get("cmc_rank"))
        except (TypeError, ValueError):
            rank = 10**9
        return (
            rank,
            str(row.get("name", "")).casefold(),
            str(row.get("id", "")),
        )

    ranked = sorted(catalogue, key=rank_key)
    start = (page - 1) * per_page
    return ranked[start:start + per_page]


async def _fetch_quote_batches(
    client: httpx.AsyncClient,
    config: CmcConfig,
    ids: list[int | str],
) -> list[dict[str, Any]]:
    """Fetch quotes in API-sized chunks so a 250-row page is fully enriched."""
    rows: list[dict[str, Any]] = []
    for offset in range(0, len(ids), 100):
        rows.extend(
            await fetch_quotes(
                client,
                config,
                ids=ids[offset:offset + 100],
            )
        )
    return rows


def _search_cmc_catalogue(
    catalogue: list[dict[str, Any]],
    query: str,
) -> list[dict[str, Any]]:
    """Filter the cached CMC map locally and rank exact matches first."""
    needle = query.casefold()
    scored: list[tuple[int, int, str, dict[str, Any]]] = []
    for row in catalogue:
        name = str(row.get("name", ""))
        symbol = str(row.get("symbol", ""))
        slug = str(row.get("slug", ""))
        haystack = (name + " " + symbol + " " + slug).casefold()
        if needle not in haystack:
            continue
        if needle in {name.casefold(), symbol.casefold(), slug.casefold()}:
            rank = 0
        elif any(value.casefold().startswith(needle) for value in (name, symbol, slug)):
            rank = 1
        else:
            rank = 2
        try:
            cmc_rank = int(row.get("cmc_rank"))
        except (TypeError, ValueError):
            cmc_rank = 10**9
        scored.append((rank, cmc_rank, name.casefold(), row))
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    return [item[3] for item in scored[:MAX_SEARCH_RESULTS]]


async def _list_assets_cmc(
    response: Response,
    config: CmcConfig,
    *,
    page: int,
    per_page: int,
    query: str,
) -> dict[str, Any]:
    """Serve the full active CMC ID map, enriched with quotes, or search that map."""
    timeout = HTTP_TIMEOUT
    if query:
        cache_key = "cmc:" + query.casefold()
        cached = _cache_get(_search_cache, cache_key)
        if cached is not None:
            response.headers["Cache-Control"] = "public, s-maxage=180, stale-while-revalidate=300"
            return cached

        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            catalogue = await fetch_all_map(client, config)
            matches = _search_cmc_catalogue(catalogue, query)
            ids = [row.get("id") for row in matches if row.get("id") is not None]
            quotes = await _fetch_quote_batches(client, config, ids) if ids else []
            by_id = {row.get("id"): row for row in quotes}
            merged = []
            for row in matches:
                combined = dict(row)
                quote = by_id.get(row.get("id"))
                if isinstance(quote, dict):
                    combined.update(quote)
                merged.append(combined)
            fx = await _get_fx_reference(client)
            result = _make_cmc_result(
                merged,
                fx,
                page=1,
                per_page=len(merged),
                has_more=False,
                mode="search",
                total=len(matches),
                config=config,
            )

        _cache_put(_search_cache, cache_key, result, SEARCH_TTL_SECONDS)
        response.headers["Cache-Control"] = "public, s-maxage=180, stale-while-revalidate=300"
        return result

    cache_key = f"cmc:{page}:{per_page}"
    cached = _cache_get(_market_cache, cache_key)
    if cached is not None:
        response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
        return cached

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        # Use the full active CMC map as the universe, not only the top listings
        # endpoint (which is capped). Enrich the requested page with live quotes.
        catalogue = await fetch_all_map(client, config)
        total = len(catalogue)
        page_rows = _select_cmc_catalogue_page(catalogue, page, per_page)
        ids = [row.get("id") for row in page_rows if row.get("id") is not None]
        quote_rows = await _fetch_quote_batches(client, config, ids) if ids else []
        quotes_by_id = {str(row.get("id")): row for row in quote_rows}
        merged_rows: list[dict[str, Any]] = []
        for row in page_rows:
            merged = dict(row)
            quote = quotes_by_id.get(str(row.get("id")))
            if isinstance(quote, dict):
                merged.update(quote)
            merged_rows.append(merged)
        fx = await _get_fx_reference(client)
        result = _make_cmc_result(
            merged_rows,
            fx,
            page=page,
            per_page=per_page,
            has_more=(page * per_page) < total,
            mode="catalogue",
            total=total,
            config=config,
        )

    _cache_put(_market_cache, cache_key, result, MARKET_TTL_SECONDS)
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
    return result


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



def _normalize_coin_list(rows: Any) -> list[dict[str, str]]:
    """Keep the full active CoinGecko ID map, deduplicated and stably sorted."""
    if not isinstance(rows, list):
        raise ValueError("Invalid CoinGecko coin list")
    by_id: dict[str, dict[str, str]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        coin_id, name, symbol = row.get("id"), row.get("name"), row.get("symbol")
        if not all(isinstance(value, str) and value.strip() for value in (coin_id, name, symbol)):
            continue
        by_id[coin_id] = {
            "id": coin_id,
            "name": name.strip(),
            "symbol": symbol.strip().upper(),
        }
    return sorted(
        by_id.values(),
        key=lambda coin: (coin["name"].casefold(), coin["symbol"], coin["id"]),
    )


async def _get_coin_catalogue(
    client: httpx.AsyncClient,
    config: Any,
) -> list[dict[str, str]]:
    """Fetch all active CoinGecko coin IDs and refresh the cached map every six hours."""
    global _coin_list_cache
    now = time.monotonic()
    if _coin_list_cache and now < _coin_list_cache[0]:
        return _coin_list_cache[1]

    response = await client.get(
        f"{config.base_url}/coins/list",
        params={"include_platform": "false"},
        headers=config.headers,
    )
    response.raise_for_status()
    coins = _normalize_coin_list(response.json())
    _coin_list_cache = (time.monotonic() + COIN_LIST_TTL_SECONDS, coins)
    return coins


def _select_coin_page(
    coins: list[dict[str, str]],
    page: int,
    per_page: int,
) -> list[dict[str, str]]:
    """Select one stable page from the complete cached coin ID map."""
    start = (page - 1) * per_page
    return coins[start:start + per_page]


def _merge_catalogue_with_market_data(
    catalogue_page: list[dict[str, str]],
    market_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep every catalogue listing, even if CoinGecko has no quote for it yet."""
    market_by_id = {
        row.get("id"): row
        for row in market_rows
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    merged: list[dict[str, Any]] = []
    for coin in catalogue_page:
        row = dict(market_by_id.get(coin["id"], {}))
        row.update(coin)
        merged.append(row)
    return merged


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
    cmc = get_cmc_config()

    if cmc.active:
        try:
            return await _list_assets_cmc(
                response,
                cmc,
                page=page,
                per_page=per_page,
                query=query,
            )
        except CmcError as exc:
            logger.warning(
                "CoinMarketCap catalogue unavailable; falling back to CoinGecko code=%s status=%s",
                exc.code,
                exc.status_code,
            )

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
                    provider_plan=config.plan,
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
            # First build a lightweight ID map for every active coin listed by CoinGecko.
            # The list is cached for six hours, as recommended for this endpoint.
            coin_catalogue = await _get_coin_catalogue(client, config)
            catalogue_page = _select_coin_page(coin_catalogue, page, per_page)
            ids = [coin["id"] for coin in catalogue_page]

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
                if not isinstance(market_payload, list):
                    raise ValueError("Invalid CoinGecko market response")
                market_rows = [row for row in market_payload if isinstance(row, dict)]

            # Merge quotes by CoinGecko ID. New or unquoted listings stay visible
            # with null price fields rather than fabricated zeros.
            rows = _merge_catalogue_with_market_data(catalogue_page, market_rows)
            fx = await _get_fx_reference(client)
            result = _make_result(
                rows,
                fx,
                page=page,
                per_page=per_page,
                has_more=(page * per_page) < len(coin_catalogue),
                mode="catalogue",
                total=len(coin_catalogue),
                provider_plan=config.plan,
            )
        except httpx.HTTPStatusError as exc:
            raise _provider_http_error(exc) from None
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(status_code=502, detail="Impossible de charger le catalogue complet CoinGecko.") from None

    _cache_put(_market_cache, cache_key, result, MARKET_TTL_SECONDS)
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
    return result
