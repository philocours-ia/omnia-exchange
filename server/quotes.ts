import express from "express";
import {
  buildConverterAssets,
  type ConverterAsset,
  getMarketRows,
} from "./binanceSpot.js";
import { CmcError, fetchQuotes, getCmcConfig, normalizeCmcAsset } from "./cmc.js";
import { getUsdMgaReference } from "./fx.js";
import { asyncHandler, finiteNumber, HttpError, utcNow } from "./utils.js";

export const quotesRouter = express.Router();

const PLATFORM_SELL_MARGIN = 0.06;
const OMNIA_RATES_CACHE_TTL_MS = 15 * 1000;
const OMNIA_STABLECOIN_CACHE_TTL_MS = 90 * 1000;
const SYMBOL_PATTERN = /^[A-Z0-9]{2,12}$/;

let omniaRatesCache: { expiresAt: number; payload: Record<string, unknown> } | null = null;
let omniaRatesInFlight: Promise<Record<string, unknown>> | null = null;
let stablecoinCache: { expiresAt: number; values: Record<string, number> } | null = null;

async function cachedStablecoinPrices(fxRate: number): Promise<Record<string, number>> {
  const now = Date.now();
  if (stablecoinCache && now < stablecoinCache.expiresAt) {
    return stablecoinCache.values;
  }

  const config = getCmcConfig();
  const rows = await fetchQuotes(config, { symbols: ["USDT", "USDC"] });
  const stablecoinMga: Record<string, number> = {};
  for (const row of rows) {
    const normalized = normalizeCmcAsset(row, fxRate);
    if (!normalized) continue;
    const symbol = normalized.symbol.toUpperCase();
    const val = normalized.price_mga;
    if ((symbol === "USDT" || symbol === "USDC") && val !== null && val > 0) {
      stablecoinMga[symbol] = val;
    }
  }

  if (!("USDT" in stablecoinMga)) {
    throw new HttpError(503, {
      code: "USDT_REFERENCE_UNAVAILABLE",
      message: "Le cours de référence USDT/MGA n'a pas été retourné.",
    });
  }
  stablecoinCache = { expiresAt: Date.now() + OMNIA_STABLECOIN_CACHE_TTL_MS, values: stablecoinMga };
  return stablecoinMga;
}

export interface OmniaRateRow {
  symbol: string;
  name: string;
  icon_url: string;
  icon_fallback: string;
  pair_symbol: string;
  quote_asset: string;
  market_price_mga: number;
  buy_price_mga: number;
  sell_price_mga: number;
  change_24h: number | null;
  quote_volume: number | null;
  last_trade_time: number;
}

export function buildOmniaRateRows(
  assets: ConverterAsset[],
  stablecoinMga: Record<string, number>,
): OmniaRateRow[] {
  const result: OmniaRateRow[] = [];
  for (const asset of assets) {
    const symbol = String(asset.symbol || "").toUpperCase();
    const quoteAsset = String(asset.quote_asset || "USDT").toUpperCase();
    const quoteMga = stablecoinMga[quoteAsset];
    if (!symbol || quoteMga === undefined || quoteMga <= 0) continue;

    let marketPriceMga: number;
    let bestBidMga: number;
    let bestAskMga: number;

    if ((symbol === "USDT" || symbol === "USDC") && stablecoinMga[symbol] !== undefined) {
      marketPriceMga = stablecoinMga[symbol];
      bestBidMga = marketPriceMga;
      bestAskMga = marketPriceMga;
    } else {
      const marketPrice = Number(asset.price_quote ?? 0);
      const bid = Number(asset.bid_price ?? marketPrice);
      const ask = Number(asset.ask_price ?? marketPrice);
      if (marketPrice <= 0 || bid <= 0 || ask <= 0) continue;
      marketPriceMga = marketPrice * quoteMga;
      bestBidMga = bid * quoteMga;
      bestAskMga = ask * quoteMga;
    }

    result.push({
      symbol,
      name: String(asset.name || symbol),
      icon_url: asset.icon_url,
      icon_fallback: String(asset.icon_fallback || symbol.slice(0, 1)),
      pair_symbol: String(asset.pair_symbol || symbol),
      quote_asset: quoteAsset,
      market_price_mga: marketPriceMga,
      buy_price_mga: bestBidMga * (1 - PLATFORM_SELL_MARGIN),
      sell_price_mga: bestAskMga * (1 + PLATFORM_SELL_MARGIN),
      change_24h: asset.price_change_percent,
      quote_volume: asset.quote_volume,
      last_trade_time: asset.last_trade_time,
    });
  }

  result.sort((a, b) => {
    const aStable = a.symbol === "USDT" || a.symbol === "USDC";
    const bStable = b.symbol === "USDT" || b.symbol === "USDC";
    if (aStable !== bStable) return aStable ? -1 : 1;
    const volDiff = (b.quote_volume ?? 0) - (a.quote_volume ?? 0);
    if (volDiff !== 0) return volDiff;
    return a.symbol.localeCompare(b.symbol);
  });
  return result;
}

export async function buildOmniaRatesPayload(): Promise<Record<string, unknown>> {
  const now = Date.now();
  if (omniaRatesCache && now < omniaRatesCache.expiresAt) {
    return omniaRatesCache.payload;
  }
  if (omniaRatesInFlight) return omniaRatesInFlight;

  omniaRatesInFlight = (async () => {
    const [usdtResult, usdcResult] = await Promise.allSettled([
      getMarketRows("USDT"),
      getMarketRows("USDC"),
    ]);
    const usdtRows = usdtResult.status === "fulfilled" ? usdtResult.value : [];
    const usdcRows = usdcResult.status === "fulfilled" ? usdcResult.value : [];
    if (usdtRows.length === 0 && usdcRows.length === 0) {
      throw new HttpError(503, {
        code: "BINANCE_MARKETS_UNAVAILABLE",
        message: "Les marchés Binance Spot sont momentanément indisponibles.",
      });
    }

    const config = getCmcConfig();
    if (!config.active) {
      throw new HttpError(503, {
        code: "CMC_NOT_CONFIGURED",
        message: "La référence USDT/USDC n'est pas configurée.",
      });
    }

    let fx: { rate: number; date: string | null; provider: string };
    let stablecoinMga: Record<string, number>;
    try {
      fx = await getUsdMgaReference();
      stablecoinMga = await cachedStablecoinPrices(fx.rate);
    } catch (err) {
      if (err instanceof HttpError) throw err;
      if (err instanceof CmcError) {
        throw new HttpError(err.statusCode, { code: err.code, message: err.message });
      }
      console.warn("OMNIA rate references unavailable:", (err as Error).name);
      throw new HttpError(503, {
        code: "OMNIA_RATE_REFERENCE_UNAVAILABLE",
        message: "Les références de change OMNIA sont momentanément indisponibles.",
      });
    }

    const assets = buildConverterAssets(usdtRows, usdcRows);
    const rateRows = buildOmniaRateRows(assets, stablecoinMga);
    if (rateRows.length === 0) {
      throw new HttpError(503, {
        code: "OMNIA_RATE_LIST_EMPTY",
        message: "Aucun cours OMNIA exploitable n'a été reçu.",
      });
    }

    const payload: Record<string, unknown> = {
      provider: "OMNIA",
      market_provider: "Binance Spot",
      reference_provider: "CoinMarketCap + BFM",
      updated_at: utcNow(),
      fx_reference: {
        usd_mga: fx.rate,
        date: fx.date,
        provider: fx.provider,
      },
      count: rateRows.length,
      assets: rateRows,
      read_only: true,
      refresh_interval_seconds: OMNIA_RATES_CACHE_TTL_MS / 1000,
      notice:
        "Taux indicatifs OMNIA calculés à partir des meilleures offres Binance Spot " +
        "et de références USDT/USDC en ariary. Le taux USD/MGA est une référence datée.",
    };
    omniaRatesCache = { expiresAt: Date.now() + OMNIA_RATES_CACHE_TTL_MS, payload };
    return payload;
  })().finally(() => {
    omniaRatesInFlight = null;
  });

  return omniaRatesInFlight;
}

quotesRouter.get(
  "/omnia-rates",
  asyncHandler(async (_req, res) => {
    res.setHeader("Cache-Control", "public, s-maxage=10, stale-while-revalidate=15");
    const payload = await buildOmniaRatesPayload();
    res.json(payload);
  }),
);

quotesRouter.get(
  "/purchase-simulation",
  asyncHandler(async (req, res) => {
    const amountUsd = finiteNumber(req.query.amount_usd);
    if (amountUsd === null || amountUsd <= 0 || amountUsd > 1_000_000) {
      throw new HttpError(422, "Le montant amount_usd doit être strictement positif et <= 1 000 000.");
    }
    const cleanSymbol = String(req.query.symbol ?? "USD").trim().toUpperCase();
    if (!SYMBOL_PATTERN.test(cleanSymbol)) {
      throw new HttpError(422, "Symbole d'actif invalide.");
    }

    const config = getCmcConfig();
    if (cleanSymbol !== "USD" && !config.active) {
      throw new HttpError(503, {
        code: "CMC_NOT_CONFIGURED",
        message: "CoinMarketCap n'est pas configuré.",
      });
    }

    let fx: { rate: number; date: string | null; provider: string };
    try {
      fx = await getUsdMgaReference();
    } catch {
      throw new HttpError(503, {
        code: "FX_REFERENCE_UNAVAILABLE",
        message: "Le taux de référence USD/MGA est momentanément indisponible.",
      });
    }

    let unitPriceUsd = 1.0;
    let assetName = "Dollar américain";
    let assetUpdatedAt: string | null = null;

    if (cleanSymbol !== "USD") {
      let rows: Array<Record<string, unknown>>;
      try {
        rows = await fetchQuotes(config, { symbols: [cleanSymbol] });
      } catch (err) {
        if (err instanceof CmcError) {
          console.warn(`OMNIA quote simulation CMC failed code=${err.code}`);
          throw new HttpError(err.statusCode, { code: err.code, message: err.message });
        }
        throw err;
      }

      const normalized = rows
        .map((row) => normalizeCmcAsset(row, fx.rate))
        .filter(
          (item): item is NonNullable<typeof item> =>
            item !== null &&
            item.symbol === cleanSymbol &&
            item.price_usd !== null &&
            item.price_usd > 0,
        )
        .sort((a, b) => {
          const ra = a.market_cap_rank ?? 1e12;
          const rb = b.market_cap_rank ?? 1e12;
          if (ra !== rb) return ra - rb;
          return a.name.localeCompare(b.name);
        });

      if (normalized.length === 0) {
        throw new HttpError(404, {
          code: "ASSET_QUOTE_UNAVAILABLE",
          message: `Aucun cours exploitable reçu pour ${cleanSymbol}.`,
        });
      }
      const asset = normalized[0];
      unitPriceUsd = asset.price_usd!;
      assetName = asset.name;
      assetUpdatedAt = asset.last_updated;
    }

    const referenceRate = fx.rate;
    const marketValueMga = amountUsd * referenceRate;
    const marginMga = marketValueMga * PLATFORM_SELL_MARGIN;
    const totalMga = marketValueMga + marginMga;
    const estimatedQuantity = amountUsd / unitPriceUsd;

    res.setHeader("Cache-Control", "no-store");
    res.json({
      mode: "simulation_only",
      asset: { name: assetName, symbol: cleanSymbol },
      budget_usd: amountUsd,
      estimated_asset_quantity: estimatedQuantity,
      estimated_total_mga: totalMga,
      asset_quote_updated_at: assetUpdatedAt,
      calculated_at: utcNow(),
      valid_until: new Date(Date.now() + 30_000).toISOString().replace(/\.\d{3}Z$/, "+00:00"),
      notice:
        "Montant total indicatif en ariary. Aucun ordre, paiement, transfert ou réservation de crypto n'est créé. Le montant final d'une opération réelle pourrait différer.",
    });
  }),
);
