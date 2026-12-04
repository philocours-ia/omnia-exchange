"""Read-only OMNIA indicative sell-price and purchase calculator."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import math
import re
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Response

from backend.cmc import CmcError, fetch_quotes, get_cmc_config, normalize_cmc_asset

router = APIRouter(prefix="/api/quotes", tags=["omnia-indicative-quotes"])
logger = logging.getLogger("omnia.quotes")
FX_URL = "https://api.frankfurter.dev/v2/rate/USD/MGA"
PLATFORM_SELL_MARGIN = 0.06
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


@router.get("/purchase-simulation")
async def purchase_simulation(
    response: Response,
    amount_usd: float = Query(..., gt=0, le=1_000_000),
    symbol: str = Query("USD", min_length=2, max_length=12),
) -> dict[str, Any]:
    """Calculate an indicative customer total using the configured 6% platform margin.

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
        "asset_unit_price_usd": unit_price_usd,
        "reference_usd_mga": reference_rate,
        "reference_date": fx.get("date"),
        "reference_provider": fx.get("provider"),
        "market_value_mga": market_value_mga,
        "platform_sell_margin_percent": PLATFORM_SELL_MARGIN * 100,
        "platform_margin_mga": margin_mga,
        "estimated_total_mga": total_mga,
        "asset_quote_updated_at": asset_updated_at,
        "calculated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "valid_until": (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(timespec="seconds"),
        "notice": "Simulation indicative uniquement. Aucun ordre, achat, paiement, transfert ou réservation de crypto n'est créé. Le montant final d'une opération réelle pourrait différer.",
    }
