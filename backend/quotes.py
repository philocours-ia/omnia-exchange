"""Read-only OMNIA indicative sell-price and purchase calculator."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import math
import re
import time
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Response

from backend.binance_spot import BinanceProviderError, _market_rows, build_converter_assets
from backend.cmc import CmcError, fetch_quotes, get_cmc_config, normalize_cmc_asset

router = APIRouter(prefix="/api/quotes", tags=["omnia-indicative-quotes"])
logger = logging.getLogger("omnia.quotes")
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
PLATFORM_SELL_MARGIN = 0.06
OMNIA_RATES_CACHE_TTL = 15
OMNIA_FX_CACHE_TTL = 6 * 60 * 60
OMNIA_STABLECOIN_CACHE_TTL = 90
_omnia_rates_cache: tuple[float, dict[str, Any]] | None = None
_omnia_rates_lock = asyncio.Lock()
_omnia_fx_cache: tuple[float, dict[str, Any]] | None = None
_omnia_stablecoin_cache: tuple[float, dict[str, float]] | None = None
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{2,12}$")


async def _usd_mga_reference(client: httpx.AsyncClient) -> dict[str, Any]:
    """Prefer the BFM reference through Frankfurter; otherwise use its blend."""
    try:
        response = await client.get(FX_URL, params={"providers": "BFM"})
        response.raise_for_status()
        payload = response.json()
        rate = float(payload.get("rate"))
        if math.isfinite(rate) and rate > 0:
            return {"rate": rate, "date": payload.get("date"), "provider": "BFM"}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    try:
        response = await client.get(FX_URL)
        response.raise_for_status()
        payload = response.json()
        rate = float(payload.get("rate"))
        if math.isfinite(rate) and rate > 0:
            return {"rate": rate, "date": payload.get("date"), "provider": "Frankfurter blend"}
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    raise HTTPException(
        status_code=503,
        detail={"code": "FX_REFERENCE_UNAVAILABLE", "message": "Le taux de référence USD/MGA est momentanément indisponible."},
    )


async def _cached_omnia_fx_reference(client: httpx.AsyncClient) -> dict[str, Any]:
    """Cache the dated BFM/Frankfurter fiat reference independently of live crypto prices."""
    global _omnia_fx_cache
    now = time.monotonic()
    if _omnia_fx_cache and now < _omnia_fx_cache[0]:
        return _omnia_fx_cache[1]
    reference = await _usd_mga_reference(client)
    _omnia_fx_cache = (now + OMNIA_FX_CACHE_TTL, reference)
    return reference


async def _cached_omnia_stablecoin_prices(
    client: httpx.AsyncClient,
    config: Any,
    fx_rate: float,
) -> dict[str, float]:
    """Cache the CMC stablecoin-to-MGA references separately from live Binance prices."""
    global _omnia_stablecoin_cache
    now = time.monotonic()
    if _omnia_stablecoin_cache and now < _omnia_stablecoin_cache[0]:
        return _omnia_stablecoin_cache[1]

    rows = await fetch_quotes(client, config, symbols=["USDT", "USDC"])
    stablecoin_mga: dict[str, float] = {}
    for row in rows:
        normalized = normalize_cmc_asset(row, fx_rate)
        if not normalized:
            continue
        symbol = str(normalized.get("symbol") or "").upper()
        value = normalized.get("price_mga")
        if symbol in {"USDT", "USDC"} and value is not None and float(value) > 0:
            stablecoin_mga[symbol] = float(value)

    if "USDT" not in stablecoin_mga:
        raise HTTPException(
            status_code=503,
            detail={"code": "USDT_REFERENCE_UNAVAILABLE", "message": "Le cours de référence USDT/MGA n'a pas été retourné."},
        )
    _omnia_stablecoin_cache = (time.monotonic() + OMNIA_STABLECOIN_CACHE_TTL, stablecoin_mga)
    return stablecoin_mga


def build_omnia_rate_rows(
    assets: list[dict[str, Any]],
    stablecoin_mga: dict[str, float],
) -> list[dict[str, Any]]:
    """Build indicative OMNIA buy/sell prices from Binance Spot bid/ask data."""
    result: list[dict[str, Any]] = []
    for asset in assets:
        symbol = str(asset.get("symbol") or "").upper()
        quote_asset = str(asset.get("quote_asset") or "USDT").upper()
        quote_mga = stablecoin_mga.get(quote_asset)
        if not symbol or quote_mga is None or quote_mga <= 0:
            continue

        if symbol in {"USDT", "USDC"} and symbol in stablecoin_mga:
            market_price_mga = stablecoin_mga[symbol]
            best_bid_mga = market_price_mga
            best_ask_mga = market_price_mga
        else:
            market_price = float(asset.get("price_quote") or 0)
            bid = float(asset.get("bid_price") or market_price)
            ask = float(asset.get("ask_price") or market_price)
            if market_price <= 0 or bid <= 0 or ask <= 0:
                continue
            market_price_mga = market_price * quote_mga
            best_bid_mga = bid * quote_mga
            best_ask_mga = ask * quote_mga

        result.append({
            "symbol": symbol,
            "name": str(asset.get("name") or symbol),
            "icon_url": asset.get("icon_url"),
            "icon_fallback": str(asset.get("icon_fallback") or symbol[:1]),
            "pair_symbol": str(asset.get("pair_symbol") or symbol),
            "quote_asset": quote_asset,
            "market_price_mga": market_price_mga,
            "buy_price_mga": best_bid_mga * (1 - PLATFORM_SELL_MARGIN),
            "sell_price_mga": best_ask_mga * (1 + PLATFORM_SELL_MARGIN),
            "change_24h": asset.get("price_change_percent"),
            "quote_volume": asset.get("quote_volume"),
            "last_trade_time": asset.get("last_trade_time"),
        })

    result.sort(key=lambda item: (
        item["symbol"] not in {"USDT", "USDC"},
        -(float(item.get("quote_volume") or 0)),
        item["symbol"],
    ))
    return result


async def build_omnia_rates_payload() -> dict[str, Any]:
    """Return cached public OMNIA indicative rates for the entire Binance Spot universe."""
    global _omnia_rates_cache
    now = time.monotonic()
    if _omnia_rates_cache and now < _omnia_rates_cache[0]:
        return _omnia_rates_cache[1]

    async with _omnia_rates_lock:
        now = time.monotonic()
        if _omnia_rates_cache and now < _omnia_rates_cache[0]:
            return _omnia_rates_cache[1]

        market_results = await asyncio.gather(
            _market_rows("USDT"),
            _market_rows("USDC"),
            return_exceptions=True,
        )
        usdt_rows = market_results[0] if isinstance(market_results[0], list) else []
        usdc_rows = market_results[1] if isinstance(market_results[1], list) else []
        if not usdt_rows and not usdc_rows:
            raise HTTPException(
                status_code=503,
                detail={"code": "BINANCE_MARKETS_UNAVAILABLE", "message": "Les marchés Binance Spot sont momentanément indisponibles."},
            )

        config = get_cmc_config()
        if not config.active:
            raise HTTPException(
                status_code=503,
                detail={"code": "CMC_NOT_CONFIGURED", "message": "La référence USDT/USDC n'est pas configurée."},
            )

        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(10.0, connect=4.0),
                follow_redirects=False,
            ) as client:
                fx = await _cached_omnia_fx_reference(client)
                stablecoin_mga = await _cached_omnia_stablecoin_prices(client, config, float(fx["rate"]))
        except HTTPException:
            raise
        except CmcError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": exc.message},
            ) from None
        except (httpx.HTTPError, TypeError, ValueError) as exc:
            logger.warning("OMNIA rate references unavailable: %s", type(exc).__name__)
            raise HTTPException(
                status_code=503,
                detail={"code": "OMNIA_RATE_REFERENCE_UNAVAILABLE", "message": "Les références de change OMNIA sont momentanément indisponibles."},
            ) from None

        assets = build_converter_assets(usdt_rows, usdc_rows)
        rate_rows = build_omnia_rate_rows(assets, stablecoin_mga)
        if not rate_rows:
            raise HTTPException(
                status_code=503,
                detail={"code": "OMNIA_RATE_LIST_EMPTY", "message": "Aucun cours OMNIA exploitable n'a été reçu."},
            )

        payload = {
            "provider": "OMNIA",
            "market_provider": "Binance Spot",
            "reference_provider": "CoinMarketCap + BFM",
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fx_reference": {
                "usd_mga": float(fx["rate"]),
                "date": fx.get("date"),
                "provider": fx.get("provider"),
            },
            "count": len(rate_rows),
            "assets": rate_rows,
            "read_only": True,
            "refresh_interval_seconds": OMNIA_RATES_CACHE_TTL,
            "notice": (
                "Taux indicatifs OMNIA calculés à partir des meilleures offres Binance Spot "
                "et de références USDT/USDC en ariary. Le taux USD/MGA est une référence datée."
            ),
        }
        _omnia_rates_cache = (time.monotonic() + OMNIA_RATES_CACHE_TTL, payload)
        return payload


@router.get("/omnia-rates")
async def omnia_rates(response: Response) -> dict[str, Any]:
    """Public OMNIA buy/sell rate board for all unique Binance Spot base assets."""
    response.headers["Cache-Control"] = "public, s-maxage=10, stale-while-revalidate=15"
    return await build_omnia_rates_payload()


@router.get("/purchase-simulation")
async def purchase_simulation(
    response: Response,
    amount_usd: float = Query(..., gt=0, le=1_000_000),
    symbol: str = Query("USD", min_length=2, max_length=12),
) -> dict[str, Any]:
    """Calculate a customer-facing indicative total without exposing price components.

    This is strictly a quote simulation: it does not reserve stock, create an
    order, collect payment, transfer crypto, or save customer information.
    """
    clean_symbol = symbol.strip().upper()
    if not SYMBOL_PATTERN.fullmatch(clean_symbol):
        raise HTTPException(status_code=422, detail="Symbole d'actif invalide.")

    config = get_cmc_config()
    if clean_symbol != "USD" and not config.active:
        raise HTTPException(
            status_code=503,
            detail={"code": "CMC_NOT_CONFIGURED", "message": "CoinMarketCap n'est pas configuré."},
        )

    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=4.0), follow_redirects=False) as client:
        fx = await _usd_mga_reference(client)
        unit_price_usd = 1.0
        asset_name = "Dollar américain"
        asset_updated_at = None

        if clean_symbol != "USD":
            try:
                rows = await fetch_quotes(client, config, symbols=[clean_symbol])
            except CmcError as exc:
                logger.warning("OMNIA quote simulation CMC failed code=%s", exc.code)
                raise HTTPException(
                    status_code=exc.status_code,
                    detail={"code": exc.code, "message": exc.message},
                ) from None
            normalized = [
                item for row in rows
                if (item := normalize_cmc_asset(row, float(fx["rate"]))) is not None
                and item["symbol"] == clean_symbol
                and item.get("price_usd") is not None
                and float(item["price_usd"]) > 0
            ]
            normalized.sort(key=lambda item: (item.get("market_cap_rank") or 10**12, item["name"]))
            if not normalized:
                raise HTTPException(
                    status_code=404,
                    detail={"code": "ASSET_QUOTE_UNAVAILABLE", "message": f"Aucun cours exploitable reçu pour {clean_symbol}."},
                )
            asset = normalized[0]
            unit_price_usd = float(asset["price_usd"])
            asset_name = asset["name"]
            asset_updated_at = asset.get("last_updated")

    reference_rate = float(fx["rate"])
    market_value_mga = amount_usd * reference_rate
    margin_mga = market_value_mga * PLATFORM_SELL_MARGIN
    total_mga = market_value_mga + margin_mga
    estimated_quantity = amount_usd / unit_price_usd
    response.headers["Cache-Control"] = "no-store"
    return {
        "mode": "simulation_only",
        "asset": {"name": asset_name, "symbol": clean_symbol},
        "budget_usd": amount_usd,
        "estimated_asset_quantity": estimated_quantity,
        "estimated_total_mga": total_mga,
        "asset_quote_updated_at": asset_updated_at,
        "calculated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "valid_until": (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(timespec="seconds"),
        "notice": "Montant total indicatif en ariary. Aucun ordre, paiement, transfert ou réservation de crypto n'est créé. Le montant final d'une opération réelle pourrait différer.",
    }
