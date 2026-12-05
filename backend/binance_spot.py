"""Read-only Binance Spot public market data for OMNIA EXCHANGE.

Only public market-data endpoints are called. No account, order, wallet,
deposit, withdrawal, or signing endpoints are implemented here.
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Response

router = APIRouter(prefix="/api/binance", tags=["binance-spot-market-data"])
logger = logging.getLogger("omnia.binance")

BINANCE_DATA_BASE = "https://data-api.binance.vision"
REQUEST_TIMEOUT = httpx.Timeout(10.0, connect=4.0)
MARKET_CACHE_TTL = 15
DETAIL_CACHE_TTL = 5
CONVERTER_ASSET_LIMIT = 40
ALLOWED_QUOTE_ASSETS = {"USDT", "USDC", "FDUSD", "BTC", "BNB", "EUR", "TRY"}
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{5,25}$")
INTERVALS = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"}
ICON_BASE_URL = "https://raw.githubusercontent.com/spothq/cryptocurrency-icons/master/128/color"
ASSET_NAMES = {
    "BTC": "Bitcoin", "ETH": "Ethereum", "USDT": "Tether", "USDC": "USD Coin",
    "BNB": "BNB", "XRP": "XRP", "SOL": "Solana", "ADA": "Cardano",
    "DOGE": "Dogecoin", "TRX": "TRON", "TON": "Toncoin", "DOT": "Polkadot",
    "LINK": "Chainlink", "AVAX": "Avalanche", "SHIB": "Shiba Inu",
    "LTC": "Litecoin", "BCH": "Bitcoin Cash", "ETC": "Ethereum Classic",
    "ATOM": "Cosmos", "NEAR": "NEAR Protocol", "UNI": "Uniswap",
    "AAVE": "Aave", "FIL": "Filecoin", "APT": "Aptos", "ARB": "Arbitrum",
    "OP": "Optimism", "SUI": "Sui", "INJ": "Injective", "ICP": "Internet Computer",
    "XLM": "Stellar", "XMR": "Monero", "ALGO": "Algorand", "VET": "VeChain",
    "HBAR": "Hedera", "MKR": "Maker", "EOS": "EOS", "FTM": "Fantom",
    "RUNE": "THORChain", "MANA": "Decentraland", "SAND": "The Sandbox",
    "AXS": "Axie Infinity", "GALA": "Gala", "PEPE": "Pepe", "FLOKI": "Floki",
    "WIF": "dogwifhat", "BONK": "Bonk", "TIA": "Celestia", "SEI": "Sei",
    "JUP": "Jupiter", "PYTH": "Pyth Network", "ONDO": "Ondo", "WLD": "Worldcoin",
    "RENDER": "Render", "FET": "Artificial Superintelligence Alliance",
    "FDUSD": "First Digital USD", "TUSD": "TrueUSD", "DAI": "Dai"
}
_market_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_market_lock = asyncio.Lock()
_detail_cache: dict[tuple[str, str, str], tuple[float, Any]] = {}
_detail_lock = asyncio.Lock()


class BinanceProviderError(RuntimeError):
    """A Binance public market-data provider failure."""


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def normalize_market_ticker(row: dict[str, Any], quote_asset: str) -> dict[str, Any] | None:
    """Normalize one Binance 24-hour Spot ticker without inventing values."""
    symbol = str(row.get("symbol") or "").upper()
    if not symbol.endswith(quote_asset) or len(symbol) <= len(quote_asset):
        return None
    last_price = _number(row.get("lastPrice"))
    if last_price is None or last_price <= 0:
        return None
    base_asset = symbol[:-len(quote_asset)]
    return {
        "symbol": symbol,
        "base_asset": base_asset,
        "name": ASSET_NAMES.get(base_asset, base_asset),
        "icon_url": f"{ICON_BASE_URL}/{base_asset.lower()}.png",
        "icon_fallback": base_asset[:1] or "?",
        "quote_asset": quote_asset,
        "last_price": last_price,
        "price_change": _number(row.get("priceChange")),
        "price_change_percent": _number(row.get("priceChangePercent")),
        "weighted_avg_price": _number(row.get("weightedAvgPrice")),
        "high_price": _number(row.get("highPrice")),
        "low_price": _number(row.get("lowPrice")),
        "base_volume": _number(row.get("volume")),
        "quote_volume": _number(row.get("quoteVolume")),
        "bid_price": _number(row.get("bidPrice")),
        "bid_quantity": _number(row.get("bidQty")),
        "ask_price": _number(row.get("askPrice")),
        "ask_quantity": _number(row.get("askQty")),
        "trade_count": int(row.get("count") or 0),
        "open_time": int(row.get("openTime") or 0),
        "close_time": int(row.get("closeTime") or 0),
    }


def _clean_symbol(symbol: str) -> str:
    clean = (symbol or "").strip().upper()
    if not SYMBOL_PATTERN.fullmatch(clean) or not any(
        clean.endswith(quote) and len(clean) > len(quote)
        for quote in ALLOWED_QUOTE_ASSETS
    ):
        raise HTTPException(status_code=422, detail="Paire Spot invalide.")
    return clean


async def _request_json(path: str, params: dict[str, Any] | None = None) -> Any:
    try:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT, follow_redirects=False) as client:
            response = await client.get(BINANCE_DATA_BASE + path, params=params)
    except httpx.HTTPError as exc:
        logger.warning("Binance public market request failed: %s", type(exc).__name__)
        raise BinanceProviderError("BINANCE_CONNECTION_FAILED") from None

    if response.status_code == 429:
        raise BinanceProviderError("BINANCE_RATE_LIMIT")
    if response.status_code >= 400:
        logger.warning("Binance public market endpoint returned HTTP %s", response.status_code)
        raise BinanceProviderError("BINANCE_UPSTREAM_ERROR")
    try:
        payload = response.json()
    except ValueError:
        raise BinanceProviderError("BINANCE_INVALID_RESPONSE") from None
    if isinstance(payload, dict) and payload.get("code") is not None:
        logger.warning("Binance public market endpoint returned an error payload")
        raise BinanceProviderError("BINANCE_UPSTREAM_ERROR")
    return payload


def _provider_http_error(exc: BinanceProviderError) -> HTTPException:
    messages = {
        "BINANCE_CONNECTION_FAILED": "Le flux public Binance est momentanément inaccessible.",
        "BINANCE_RATE_LIMIT": "La limite de consultation publique Binance a été atteinte. Réessayez dans un instant.",
        "BINANCE_INVALID_RESPONSE": "Binance a retourné une réponse illisible.",
        "BINANCE_UPSTREAM_ERROR": "Binance ne peut pas fournir cette donnée pour le moment.",
    }
    return HTTPException(
        status_code=503,
        detail={"code": str(exc), "message": messages.get(str(exc), "Donnée Binance indisponible.")},
    )


async def _market_rows(quote_asset: str) -> list[dict[str, Any]]:
    now = time.monotonic()
    cached = _market_cache.get(quote_asset)
    if cached and now < cached[0]:
        return cached[1]

    async with _market_lock:
        now = time.monotonic()
        cached = _market_cache.get(quote_asset)
        if cached and now < cached[0]:
            return cached[1]
        payload = await _request_json(
            "/api/v3/ticker/24hr",
            {"symbolStatus": "TRADING", "type": "FULL"},
        )
        if not isinstance(payload, list):
            raise BinanceProviderError("BINANCE_INVALID_RESPONSE")
        rows = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            normalized = normalize_market_ticker(item, quote_asset)
            if normalized:
                rows.append(normalized)
        rows.sort(key=lambda item: item.get("quote_volume") or 0, reverse=True)
        if not rows:
            raise BinanceProviderError("BINANCE_EMPTY_MARKET")
        _market_cache[quote_asset] = (time.monotonic() + MARKET_CACHE_TTL, rows)
        return rows


async def _cached_detail(
    kind: str,
    symbol: str,
    qualifier: str,
    path: str,
    params: dict[str, Any],
) -> Any:
    key = (kind, symbol, qualifier)
    now = time.monotonic()
    cached = _detail_cache.get(key)
    if cached and now < cached[0]:
        return cached[1]
    async with _detail_lock:
        now = time.monotonic()
        cached = _detail_cache.get(key)
        if cached and now < cached[0]:
            return cached[1]
        payload = await _request_json(path, params)
        _detail_cache[key] = (time.monotonic() + DETAIL_CACHE_TTL, payload)
        return payload


def build_converter_assets(
    usdt_rows: list[dict[str, Any]],
    usdc_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build unique assets from live Binance Spot USDT/USDC markets."""
    by_asset: dict[str, dict[str, Any]] = {}
    for row in usdc_rows:
        base = str(row.get("base_asset") or "").upper()
        if base:
            by_asset[base] = row
    for row in usdt_rows:
        base = str(row.get("base_asset") or "").upper()
        if base:
            by_asset[base] = row

    # USDT is a quote asset; keep it selectable as a reference conversion unit.
    if "USDT" not in by_asset:
        by_asset["USDT"] = {
            "base_asset": "USDT", "name": "Tether",
            "icon_url": f"{ICON_BASE_URL}/usdt.png",
            "icon_fallback": "₮", "quote_asset": "USDT",
            "last_price": 1.0, "quote_volume": 0.0, "close_time": 0,
            "symbol": "USDT", "price_change_percent": 0.0,
            "is_quote_reference": True,
        }

    assets: list[dict[str, Any]] = []
    for base, row in by_asset.items():
        assets.append({
            "symbol": base,
            "name": row.get("name") or ASSET_NAMES.get(base, base),
            "icon_url": row.get("icon_url") or f"{ICON_BASE_URL}/{base.lower()}.png",
            "icon_fallback": row.get("icon_fallback") or base[:1] or "?",
            "pair_symbol": row.get("symbol") or base,
            "quote_asset": row.get("quote_asset") or "USDT",
            "price_quote": _number(row.get("last_price")),
            "bid_price": _number(row.get("bid_price")),
            "ask_price": _number(row.get("ask_price")),
            "price_change_percent": _number(row.get("price_change_percent")),
            "quote_volume": _number(row.get("quote_volume")),
            "last_trade_time": int(row.get("close_time") or 0),
            "is_quote_reference": base == "USDT" or bool(row.get("is_quote_reference", False)),
        })
    # Keep the conversion reference first, then rank actual Binance assets by 24 h volume.
    assets.sort(key=lambda item: (
        not item["is_quote_reference"],
        -(item.get("quote_volume") or 0),
        item["symbol"],
    ))
    return assets


@router.get("/converter-assets")
async def get_converter_assets(
    response: Response,
    limit: int = Query(40, ge=1, le=600),
) -> dict[str, Any]:
    """Return up to 600 unique Binance Spot assets, ranked by live 24 h volume."""
    response.headers["Cache-Control"] = "public, s-maxage=15, stale-while-revalidate=30"
    results = await asyncio.gather(
        _market_rows("USDT"),
        _market_rows("USDC"),
        return_exceptions=True,
    )
    usdt_rows = results[0] if isinstance(results[0], list) else []
    usdc_rows = results[1] if isinstance(results[1], list) else []
    if not usdt_rows and not usdc_rows:
        error = next(
            (item for item in results if isinstance(item, BinanceProviderError)),
            BinanceProviderError("BINANCE_UPSTREAM_ERROR"),
        )
        raise _provider_http_error(error) from None

    all_assets = build_converter_assets(usdt_rows, usdc_rows)
    assets = all_assets[:limit]
    return {
        "provider": "Binance Spot",
        "market_type": "SPOT",
        "count": len(assets),
        "available_count": len(all_assets),
        "selection_limit": limit,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "assets": assets,
        "read_only": True,
        "notice": (
            "Les actifs affichés sont issus des paires Spot USDT/USDC réellement retournées par Binance, "
            "classés par volume 24 h ; la limite de réponse est contrôlée par le paramètre limit. "
            "Les équivalents en ariary utilisent séparément les références USDT/USDC "
            "de CoinMarketCap et le taux USD/MGA officiel daté."
        ),
    }


@router.get("/markets")
async def get_spot_markets(
    response: Response,
    quote_asset: str = Query("USDT", min_length=2, max_length=8),
    limit: int = Query(40, ge=1, le=600),
) -> dict[str, Any]:
    """Return active Binance Spot pairs ranked by 24-hour quote volume."""
    quote = quote_asset.strip().upper()
    if quote not in ALLOWED_QUOTE_ASSETS:
        raise HTTPException(status_code=422, detail="Devise de cotation non prise en charge.")
    response.headers["Cache-Control"] = "public, s-maxage=15, stale-while-revalidate=30"
    try:
        rows = await _market_rows(quote)
    except BinanceProviderError as exc:
        raise _provider_http_error(exc) from None
    selected = rows[:limit]
    return {
        "provider": "Binance Spot",
        "market_type": "SPOT",
        "quote_asset": quote,
        "count": len(selected),
        "available_count": len(rows),
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "markets": selected,
        "read_only": True,
    }


@router.get("/klines")
async def get_spot_klines(
    response: Response,
    symbol: str = Query(..., min_length=5, max_length=25),
    interval: str = Query("1h"),
    limit: int = Query(120, ge=20, le=500),
) -> dict[str, Any]:
    """Return OHLCV candles for a Binance Spot symbol."""
    clean = _clean_symbol(symbol)
    if interval not in INTERVALS:
        raise HTTPException(status_code=422, detail="Période graphique non prise en charge.")
    response.headers["Cache-Control"] = "public, s-maxage=5, stale-while-revalidate=10"
    try:
        rows = await _cached_detail(
            "klines", clean, f"{interval}:{limit}", "/api/v3/klines",
            {"symbol": clean, "interval": interval, "limit": limit},
        )
    except BinanceProviderError as exc:
        raise _provider_http_error(exc) from None
    if not isinstance(rows, list):
        raise _provider_http_error(BinanceProviderError("BINANCE_INVALID_RESPONSE"))
    candles = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 11:
            continue
        candles.append({
            "open_time": int(row[0]),
            "open": _number(row[1]),
            "high": _number(row[2]),
            "low": _number(row[3]),
            "close": _number(row[4]),
            "base_volume": _number(row[5]),
            "close_time": int(row[6]),
            "quote_volume": _number(row[7]),
            "trade_count": int(row[8]),
            "taker_buy_base_volume": _number(row[9]),
            "taker_buy_quote_volume": _number(row[10]),
        })
    return {"provider": "Binance Spot", "symbol": clean, "interval": interval, "candles": candles}


@router.get("/depth")
async def get_spot_depth(
    response: Response,
    symbol: str = Query(..., min_length=5, max_length=25),
    limit: int = Query(10, ge=5, le=20),
) -> dict[str, Any]:
    """Return a read-only snapshot of the top Spot order-book levels."""
    clean = _clean_symbol(symbol)
    if limit not in {5, 10, 20}:
        raise HTTPException(status_code=422, detail="Profondeur acceptée : 5, 10 ou 20 niveaux.")
    response.headers["Cache-Control"] = "public, s-maxage=3, stale-while-revalidate=5"
    try:
        payload = await _cached_detail(
            "depth", clean, str(limit), "/api/v3/depth",
            {"symbol": clean, "limit": limit},
        )
    except BinanceProviderError as exc:
        raise _provider_http_error(exc) from None
    if not isinstance(payload, dict):
        raise _provider_http_error(BinanceProviderError("BINANCE_INVALID_RESPONSE"))
    return {
        "provider": "Binance Spot",
        "symbol": clean,
        "last_update_id": payload.get("lastUpdateId"),
        "bids": payload.get("bids") if isinstance(payload.get("bids"), list) else [],
        "asks": payload.get("asks") if isinstance(payload.get("asks"), list) else [],
        "snapshot_only": True,
    }


@router.get("/trades")
async def get_spot_recent_trades(
    response: Response,
    symbol: str = Query(..., min_length=5, max_length=25),
    limit: int = Query(20, ge=5, le=50),
) -> dict[str, Any]:
    """Return a read-only snapshot of recent public Spot trades."""
    clean = _clean_symbol(symbol)
    response.headers["Cache-Control"] = "public, s-maxage=5, stale-while-revalidate=8"
    try:
        payload = await _cached_detail(
            "trades", clean, str(limit), "/api/v3/trades",
            {"symbol": clean, "limit": limit},
        )
    except BinanceProviderError as exc:
        raise _provider_http_error(exc) from None
    if not isinstance(payload, list):
        raise _provider_http_error(BinanceProviderError("BINANCE_INVALID_RESPONSE"))
    trades = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        trades.append({
            "id": row.get("id"),
            "price": _number(row.get("price")),
            "quantity": _number(row.get("qty")),
            "quote_quantity": _number(row.get("quoteQty")),
            "time": row.get("time"),
            "is_buyer_maker": bool(row.get("isBuyerMaker")),
        })
    return {"provider": "Binance Spot", "symbol": clean, "trades": trades, "snapshot_only": True}
