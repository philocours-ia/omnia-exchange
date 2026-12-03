"""CoinMarketCap-only REST provider for public, read-only market information.

The API key stays server-side. Callers must fail closed when CMC is unavailable;
no secondary crypto data provider is configured.
"""
from __future__ import annotations

import logging
import math
import os
import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("omnia.cmc")

DEFAULT_API_HOST = "https://pro-api.coinmarketcap.com"
DEFAULT_MCP_URL = "https://mcp.coinmarketcap.com/mcp"
API_KEY_HEADER = "X-CMC_PRO_API_KEY"
MCP_KEY_HEADER = "X-CMC-MCP-API-KEY"

QUOTES_BATCH_SIZE = 100
MAX_MAP_PAGE_SIZE = 5000
MAX_LISTINGS = 5000
MAX_MAP_PAGES = 50
LISTINGS_TTL_SECONDS = 60
MAP_TTL_SECONDS = 6 * 60 * 60
HTTP_TIMEOUT = httpx.Timeout(15.0, connect=5.0)

PLAN_HISTORY_DAYS = {
    "basic": 365,
    "builder": 3 * 365,
    "startup": 5 * 365,
    "growth": 5 * 365,
    "professional": 5 * 365,
    "enterprise": 5 * 365,
}

_listings_cache: dict[tuple[str, int, int], tuple[float, list[dict[str, Any]], int]] = {}
_map_cache: tuple[float, str, list[dict[str, Any]]] | None = None


@dataclass(frozen=True)
class CmcConfig:
    base_url: str
    api_key: str
    plan: str

    @property
    def active(self) -> bool:
        return bool(self.api_key)

    @property
    def api_host(self) -> str:
        return urlparse(self.base_url).netloc

    @property
    def headers(self) -> dict[str, str]:
        headers = {"accept": "application/json"}
        if self.api_key:
            headers[API_KEY_HEADER] = self.api_key
        return headers


class CmcError(RuntimeError):
    """A CoinMarketCap provider failure; callers must not substitute another crypto source."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def get_cmc_config() -> CmcConfig:
    """Read the CMC key and host without exposing either value elsewhere."""
    api_key = os.getenv("CMC_API_KEY", "").strip()
    raw_host = os.getenv("CMC_API_HOST", "").strip() or DEFAULT_API_HOST
    parsed = urlparse(raw_host)
    if parsed.scheme != "https" or not parsed.netloc:
        logger.warning("Invalid CMC_API_HOST; falling back to the default host")
        base_url = DEFAULT_API_HOST
    else:
        base_url = raw_host.rstrip("/")

    plan = os.getenv("CMC_API_PLAN", "basic").strip().lower() or "basic"
    return CmcConfig(base_url=base_url, api_key=api_key, plan=plan)


def cmc_history_limit_days(config: CmcConfig) -> int:
    return PLAN_HISTORY_DAYS.get(config.plan, 365)


def cmc_history_supported(snapshot_date: date, today_utc: date, config: CmcConfig) -> bool:
    return snapshot_date >= today_utc - timedelta(days=cmc_history_limit_days(config))


def cmc_mcp_tool() -> dict[str, Any] | None:
    """Declare the CMC remote MCP server only when a key is configured."""
    api_key = os.getenv("CMC_API_KEY", "").strip()
    if not api_key:
        return None
    url = os.getenv("CMC_MCP_URL", "").strip() or DEFAULT_MCP_URL
    return {
        "type": "mcp_server",
        "name": "coinmarketcap",
        "url": url,
        "headers": {MCP_KEY_HEADER: api_key},
    }


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def _convert(value: Any, rate: float | None) -> float | None:
    amount = _number(value)
    if amount is None or rate is None:
        return None
    converted = amount * rate
    return converted if math.isfinite(converted) else None


def _auth_error(status_code: int) -> CmcError:
    if status_code in {401, 403}:
        return CmcError(
            status_code,
            "CMC_AUTH_FAILED",
            "CoinMarketCap a refusé l'authentification ou l'accès au forfait.",
        )
    if status_code == 429:
        return CmcError(
            status_code,
            "CMC_RATE_LIMIT",
            "La limite de requêtes CoinMarketCap est temporairement atteinte.",
        )
    if status_code >= 500:
        return CmcError(502, "CMC_UNAVAILABLE", "CoinMarketCap est momentanément indisponible.")
    return CmcError(502, "CMC_REQUEST_REJECTED", "CoinMarketCap a refusé la requête.")


async def _request(
    client: httpx.AsyncClient,
    config: CmcConfig,
    path: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    try:
        response = await client.get(
            config.base_url + path,
            params=params,
            headers=config.headers,
        )
    except httpx.HTTPError:
        raise CmcError(502, "CMC_CONNECTION_FAILED", "Impossible de joindre CoinMarketCap.") from None

    if response.status_code >= 400:
        raise _auth_error(response.status_code)

    try:
        payload = response.json()
    except ValueError:
        raise CmcError(502, "CMC_INVALID_RESPONSE", "CoinMarketCap a retourné une réponse illisible.") from None

    if not isinstance(payload, dict):
        raise CmcError(502, "CMC_INVALID_RESPONSE", "CoinMarketCap a retourné une réponse invalide.")

    status = payload.get("status")
    if isinstance(status, dict):
        error_code = status.get("error_code")
        if error_code not in (0, "0", None):
            raise CmcError(502, "CMC_API_ERROR", "CoinMarketCap a signalé une erreur applicative.")
    return payload


def normalize_cmc_asset(row: dict[str, Any], fx_rate: float | None) -> dict[str, Any] | None:
    """Normalize a quote or listing row without inventing missing metrics."""
    slug = row.get("slug") or row.get("id")
    name = row.get("name")
    symbol = row.get("symbol")
    if not isinstance(slug, str) or not slug.strip():
        return None
    if not isinstance(name, str) or not name.strip():
        return None
    if not isinstance(symbol, str) or not symbol.strip():
        return None

    # CMC v3 latest quote/listing endpoints return quote as a list of
    # currency objects; older endpoint payloads used a dict keyed by symbol.
    quote = row.get("quote")
    usd: dict[str, Any] = {}
    if isinstance(quote, list):
        for quote_item in quote:
            if not isinstance(quote_item, dict):
                continue
            currency = str(quote_item.get("symbol") or "").upper()
            if currency == "USD":
                usd = quote_item
                break
    elif isinstance(quote, dict):
        candidate = quote.get("USD")
        if isinstance(candidate, dict):
            usd = candidate

    price = _number(usd.get("price"))
    last_updated = usd.get("last_updated") or row.get("last_updated")
    return {
        "id": slug.strip(),
        "cmc_id": row.get("id"),
        "name": name.strip(),
        "symbol": symbol.strip().upper(),
        "icon": name.strip()[:1].upper(),
        "image": None,
        "market_cap_rank": row.get("cmc_rank"),
        "price_usd": price,
        "price_mga": _convert(price, fx_rate),
        "change_24h": _number(usd.get("percent_change_24h")),
        "high_24h": None,
        "low_24h": None,
        "volume_24h_mga": _convert(usd.get("volume_24h"), fx_rate),
        "market_cap_mga": _convert(usd.get("market_cap"), fx_rate),
        "last_updated": last_updated,
        "price_available": price is not None,
    }


async def fetch_quotes(
    client: httpx.AsyncClient,
    config: CmcConfig,
    *,
    ids: list[int | str] | None = None,
    slugs: list[str] | None = None,
    symbols: list[str] | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"convert": "USD", "skip_invalid": "true"}
    if ids:
        params["id"] = ",".join(str(value) for value in ids[:QUOTES_BATCH_SIZE])
    elif slugs:
        params["slug"] = ",".join(slugs[:QUOTES_BATCH_SIZE])
    elif symbols:
        params["symbol"] = ",".join(symbols[:QUOTES_BATCH_SIZE])
    else:
        return []

    payload = await _request(client, config, "/v3/cryptocurrency/quotes/latest", params)
    data = payload.get("data")
    if isinstance(data, dict):
        rows = list(data.values())
    elif isinstance(data, list):
        rows = data
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


async def fetch_listings(
    client: httpx.AsyncClient,
    config: CmcConfig,
    *,
    start: int = 1,
    limit: int = 100,
) -> tuple[list[dict[str, Any]], int]:
    start = max(1, int(start))
    limit = max(1, min(int(limit), MAX_LISTINGS))
    cache_key = (config.base_url, start, limit)
    cached = _listings_cache.get(cache_key)
    now = time.monotonic()
    if cached and now < cached[0]:
        return cached[1], cached[2]

    payload = await _request(
        client,
        config,
        "/v3/cryptocurrency/listings/latest",
        {
            "start": start,
            "limit": limit,
            "convert": "USD",
            "sort": "market_cap",
            "sort_dir": "desc",
            "cryptocurrency_type": "all",
        },
    )
    data = payload.get("data")
    rows = [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []

    status = payload.get("status")
    total = len(rows) + start - 1
    if isinstance(status, dict):
        try:
            total = int(status.get("total_count"))
        except (TypeError, ValueError):
            pass

    _listings_cache[cache_key] = (now + LISTINGS_TTL_SECONDS, rows, total)
    return rows, total


async def _fetch_map_page(
    client: httpx.AsyncClient,
    config: CmcConfig,
    *,
    start: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int | None]:
    payload = await _request(
        client,
        config,
        "/v1/cryptocurrency/map",
        {
            "listing_status": "active",
            "start": start,
            "limit": limit,
            "sort": "cmc_rank",
            "aux": "platform,first_historical_data,last_historical_data,is_active,status",
        },
    )
    data = payload.get("data")
    rows = [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
    status = payload.get("status")
    total: int | None = None
    if isinstance(status, dict):
        try:
            total = int(status.get("total_count"))
        except (TypeError, ValueError):
            pass
    return rows, total


async def fetch_all_map(
    client: httpx.AsyncClient,
    config: CmcConfig,
) -> list[dict[str, Any]]:
    """Fetch and cache the complete active CMC catalogue used for search/history."""
    global _map_cache
    now = time.monotonic()
    if _map_cache and now < _map_cache[0] and _map_cache[1] == config.base_url:
        return _map_cache[2]

    by_id: dict[Any, dict[str, Any]] = {}
    start = 1
    reported_total: int | None = None
    for _ in range(MAX_MAP_PAGES):
        rows, page_total = await _fetch_map_page(
            client,
            config,
            start=start,
            limit=MAX_MAP_PAGE_SIZE,
        )
        if page_total is not None:
            reported_total = page_total
        for row in rows:
            row_id = row.get("id")
            if row_id is not None:
                by_id[row_id] = row
        if not rows or len(rows) < MAX_MAP_PAGE_SIZE:
            break
        start += MAX_MAP_PAGE_SIZE
        if reported_total is not None and start > reported_total:
            break
    else:
        if reported_total is not None and len(by_id) < reported_total:
            logger.warning(
                "CMC active catalogue page guard reached loaded=%s reported_total=%s",
                len(by_id),
                reported_total,
            )

    catalogue = sorted(
        by_id.values(),
        key=lambda row: (
            str(row.get("name", "")).casefold(),
            str(row.get("symbol", "")).casefold(),
            str(row.get("id", "")),
        ),
    )
    _map_cache = (now + MAP_TTL_SECONDS, config.base_url, catalogue)
    return catalogue


async def fetch_historical(
    client: httpx.AsyncClient,
    config: CmcConfig,
    cmc_id: int | str,
    snapshot_date: date,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Return the CMC coin metadata and daily quote for one UTC date."""
    payload = await _request(
        client,
        config,
        "/v3/cryptocurrency/quotes/historical",
        {
            "id": str(cmc_id),
            "time_start": f"{snapshot_date.isoformat()}T00:00:00.000Z",
            "time_end": f"{snapshot_date.isoformat()}T23:59:59.999Z",
            "interval": "daily",
            "convert": "USD",
        },
    )
    data = payload.get("data")
    coin: Any = None
    if isinstance(data, dict):
        coin = data.get(str(cmc_id)) or next(iter(data.values()), None)
    elif isinstance(data, list) and data:
        coin = data[0]
    if not isinstance(coin, dict):
        return None, None

    quotes = coin.get("quotes")
    if not isinstance(quotes, list) or not quotes:
        return coin, None
    quote = next(
        (
            item
            for item in quotes
            if isinstance(item, dict)
            and str(item.get("time_open", "")).startswith(snapshot_date.isoformat())
        ),
        None,
    )
    if quote is None:
        quote = next((item for item in quotes if isinstance(item, dict)), None)
    return coin, quote


async def fetch_historical_series(
    client: httpx.AsyncClient,
    config: CmcConfig,
    cmc_id: int | str,
    *,
    count: int = 7,
    interval: str = "daily",
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Return a bounded series of historical CMC quotes for a single asset."""
    safe_count = max(2, min(int(count), 30))
    if interval not in {"daily", "hourly"}:
        raise ValueError("Unsupported historical interval")
    payload = await _request(
        client,
        config,
        "/v3/cryptocurrency/quotes/historical",
        {
            "id": str(cmc_id),
            "count": safe_count,
            "interval": interval,
            "convert": "USD",
        },
    )
    data = payload.get("data")
    coin: Any = None
    if isinstance(data, dict):
        coin = data.get(str(cmc_id)) or next(iter(data.values()), None)
    elif isinstance(data, list) and data:
        coin = data[0]
    if not isinstance(coin, dict):
        return None, []
    raw_quotes = coin.get("quotes")
    quotes = [item for item in raw_quotes if isinstance(item, dict)] if isinstance(raw_quotes, list) else []
    return coin, quotes


async def resolve_cmc_id(
    client: httpx.AsyncClient,
    config: CmcConfig,
    coin_id: str,
) -> int | None:
    target = coin_id.strip().casefold()
    if not target:
        return None
    catalogue = await fetch_all_map(client, config)
    for row in catalogue:
        if str(row.get("slug", "")).casefold() == target:
            try:
                return int(row.get("id"))
            except (TypeError, ValueError):
                return None
    for row in catalogue:
        if str(row.get("symbol", "")).casefold() == target:
            try:
                return int(row.get("id"))
            except (TypeError, ValueError):
                return None
    return None
