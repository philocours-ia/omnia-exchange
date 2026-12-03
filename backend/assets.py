"""CoinMarketCap-only, read-only active cryptocurrency catalogue."""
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

logger = logging.getLogger("omnia.assets")
router = APIRouter(prefix="/api/assets", tags=["asset-catalogue"])
HTTP_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
MARKET_TTL_SECONDS = 90
SEARCH_TTL_SECONDS = 300
FX_TTL_SECONDS = 6 * 60 * 60
FX_FAILURE_TTL_SECONDS = 300
MAX_SEARCH_RESULTS = 30
MAX_PAGE = 1000
MAX_RANKED_CATALOGUE = 5000

_market_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_search_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_fx_cache: tuple[float, dict[str, Any] | None] | None = None


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


async def _get_fx_reference(client: httpx.AsyncClient) -> dict[str, Any] | None:
    """Get BFM's dated USD/MGA reference; Frankfurter is FX-only fallback."""
    global _fx_cache
    now = time.monotonic()
    if _fx_cache and now < _fx_cache[0]:
        return _fx_cache[1]

    url = "https://api.frankfurter.dev/v2/rate/USD/MGA"
    result: dict[str, Any] | None = None
    try:
        response = await client.get(url, params={"providers": "BFM"})
        response.raise_for_status()
        payload = response.json()
        rate = _number(payload.get("rate")) if isinstance(payload, dict) else None
        if rate is None or rate <= 0:
            raise ValueError("Invalid BFM rate")
        result = {"rate": rate, "date": payload.get("date"), "provider": "BFM"}
    except (httpx.HTTPError, ValueError, TypeError):
        try:
            response = await client.get(url)
            response.raise_for_status()
            payload = response.json()
            rate = _number(payload.get("rate")) if isinstance(payload, dict) else None
            if rate is None or rate <= 0:
                raise ValueError("Invalid FX rate")
            result = {"rate": rate, "date": payload.get("date"), "provider": "Frankfurter"}
        except (httpx.HTTPError, ValueError, TypeError):
            logger.warning("USD/MGA reference unavailable for CMC asset catalogue")

    ttl = FX_TTL_SECONDS if result else FX_FAILURE_TTL_SECONDS
    _fx_cache = (time.monotonic() + ttl, result)
    return result


def _make_cmc_result(
    rows: list[dict[str, Any]],
    fx: dict[str, Any] | None,
    *,
    page: int,
    per_page: int,
    has_more: bool,
    mode: str,
    total: int,
    config: CmcConfig,
) -> dict[str, Any]:
    rate = _number(fx.get("rate")) if isinstance(fx, dict) else None
    items = [
        item
        for row in rows
        if (item := normalize_cmc_asset(row, rate)) is not None
    ]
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
        "fallback_provider": None,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "notice": (
            "Catalogue actif CoinMarketCap. Les actifs classés par capitalisation "
            "apparaissent en premier ; les actifs non classés suivent ensuite. "
            "Les métriques non fournies restent vides. Le taux USD/MGA est un repère "
            "daté, indépendant des données crypto."
        ),
    }


def _search_cmc_catalogue(
    catalogue: list[dict[str, Any]],
    query: str,
) -> list[dict[str, Any]]:
    """Search the full CMC map and put exact name/symbol/slug matches first."""
    needle = query.casefold()
    scored: list[tuple[int, int, str, dict[str, Any]]] = []
    for row in catalogue:
        name = str(row.get("name") or "")
        symbol = str(row.get("symbol") or "")
        slug = str(row.get("slug") or "")
        if not (name.strip() and symbol.strip()):
            continue
        fields = (name.casefold(), symbol.casefold(), slug.casefold())
        if not any(needle in field for field in fields):
            continue
        exact = 0 if needle in fields else 1
        try:
            rank = int(row.get("cmc_rank"))
        except (TypeError, ValueError):
            rank = 10**9
        scored.append((exact, rank, name.casefold(), row))
    scored.sort(key=lambda item: (item[0], item[1], item[2]))
    return [item[3] for item in scored[:MAX_SEARCH_RESULTS]]


async def _fetch_quote_batches(
    client: httpx.AsyncClient,
    config: CmcConfig,
    ids: list[int | str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for offset in range(0, len(ids), 100):
        rows.extend(
            await fetch_quotes(client, config, ids=ids[offset:offset + 100])
        )
    return rows


def _merge_rows(
    catalogue_rows: list[dict[str, Any]],
    quote_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    quotes_by_id = {str(row.get("id")): row for row in quote_rows}
    merged: list[dict[str, Any]] = []
    for row in catalogue_rows:
        combined = dict(row)
        quote = quotes_by_id.get(str(row.get("id")))
        if quote:
            combined.update(quote)
        merged.append(combined)
    return merged


def _ranked_catalogue(
    map_rows: list[dict[str, Any]],
    listing_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Use CMC's market-cap-ranked listings first, then append remaining active map rows."""
    seen: set[str] = set()
    ordered: list[dict[str, Any]] = []
    for row in listing_rows:
        key = str(row.get("id") or "")
        if key and key not in seen:
            seen.add(key)
            ordered.append(row)

    unranked = [
        row for row in map_rows
        if str(row.get("id") or "") and str(row.get("id")) not in seen
        and isinstance(row.get("name"), str) and row["name"].strip()
        and isinstance(row.get("symbol"), str) and row["symbol"].strip()
    ]
    unranked.sort(
        key=lambda row: (
            str(row.get("name", "")).casefold(),
            str(row.get("symbol", "")).casefold(),
            str(row.get("id", "")),
        )
    )
    ordered.extend(unranked)
    return ordered


def _cache_get(cache: dict[str, tuple[float, dict[str, Any]]], key: str) -> dict[str, Any] | None:
    entry = cache.get(key)
    if not entry:
        return None
    if time.monotonic() >= entry[0]:
        cache.pop(key, None)
        return None
    return entry[1]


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
        cache.pop(min(cache, key=lambda item: cache[item][0]), None)
    cache[key] = (now + ttl, value)


@router.get("")
async def list_assets(
    response: Response,
    page: int = Query(1, ge=1, le=MAX_PAGE),
    per_page: int = Query(100, ge=1, le=250),
    q: str | None = Query(None, min_length=2, max_length=80),
) -> dict[str, Any]:
    """Return CMC's complete active catalogue; never fall back to another crypto provider."""
    config = get_cmc_config()
    if not config.active:
        raise HTTPException(
            status_code=503,
            detail={"code": "CMC_NOT_CONFIGURED", "message": "La clé CoinMarketCap n'est pas configurée."},
        )

    query = (q or "").strip()
    cache_key = ("search:" + query.casefold()) if query else f"page:{page}:{per_page}"
    cache = _search_cache if query else _market_cache
    cached = _cache_get(cache, cache_key)
    if cached is not None:
        response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
        return cached

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=False) as client:
            map_rows = await fetch_all_map(client, config)
            if query:
                matches = _search_cmc_catalogue(map_rows, query)
                ids = [row.get("id") for row in matches if row.get("id") is not None]
                quote_rows = await _fetch_quote_batches(client, config, ids) if ids else []
                rows = _merge_rows(matches, quote_rows)
                fx = await _get_fx_reference(client)
                result = _make_cmc_result(
                    rows, fx, page=1, per_page=len(rows), has_more=False,
                    mode="search", total=len(rows), config=config,
                )
            else:
                # CMC's active map is the complete search universe. Its latest
                # listings endpoint supplies reliable market-cap order for the
                # first 5,000 ranked entries; unranked active assets follow.
                ranked_rows, _reported = await fetch_listings(
                    client, config, start=1, limit=MAX_RANKED_CATALOGUE
                )
                ordered = _ranked_catalogue(map_rows, ranked_rows)
                total = len(ordered)
                start = (page - 1) * per_page
                page_rows = ordered[start:start + per_page]
                page_ids = [row.get("id") for row in page_rows if row.get("id") is not None]
                quote_rows = await _fetch_quote_batches(client, config, page_ids) if page_ids else []
                rows = _merge_rows(page_rows, quote_rows)
                fx = await _get_fx_reference(client)
                result = _make_cmc_result(
                    rows, fx, page=page, per_page=per_page,
                    has_more=(page * per_page) < total, mode="catalogue",
                    total=total, config=config,
                )
    except CmcError as exc:
        logger.warning("CMC catalogue request failed code=%s status=%s", exc.code, exc.status_code)
        raise HTTPException(
            status_code=503,
            detail={"code": exc.code, "message": exc.message},
        ) from None
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.warning("CMC catalogue unavailable: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail={"code": "CMC_CATALOGUE_UNAVAILABLE", "message": "Le catalogue CoinMarketCap est temporairement indisponible."},
        ) from None

    _cache_put(cache, cache_key, result, SEARCH_TTL_SECONDS if query else MARKET_TTL_SECONDS)
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=120"
    return result
