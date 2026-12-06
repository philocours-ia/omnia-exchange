import express from "express";
import { asyncHandler, fetchWithTimeout, finiteNumber, HttpError, utcNow } from "./utils.js";

export const binanceRouter = express.Router();

const BINANCE_DATA_BASE = "https://data-api.binance.vision";
const REQUEST_TIMEOUT_MS = 10000;
const MARKET_CACHE_TTL_MS = 15 * 1000;
const DETAIL_CACHE_TTL_MS = 5 * 1000;
const ALLOWED_QUOTE_ASSETS = new Set(["USDT", "USDC", "FDUSD", "BTC", "BNB", "EUR", "TRY"]);
const SYMBOL_PATTERN = /^[A-Z0-9]{5,25}$/;
const INTERVALS = new Set(["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"]);
const ICON_BASE_URL = "https://raw.githubusercontent.com/spothq/cryptocurrency-icons/master/128/color";

const ASSET_NAMES: Record<string, string> = {
  BTC: "Bitcoin", ETH: "Ethereum", USDT: "Tether", USDC: "USD Coin",
  BNB: "BNB", XRP: "XRP", SOL: "Solana", ADA: "Cardano",
  DOGE: "Dogecoin", TRX: "TRON", TON: "Toncoin", DOT: "Polkadot",
  LINK: "Chainlink", AVAX: "Avalanche", SHIB: "Shiba Inu",
  LTC: "Litecoin", BCH: "Bitcoin Cash", ETC: "Ethereum Classic",
  ATOM: "Cosmos", NEAR: "NEAR Protocol", UNI: "Uniswap",
  AAVE: "Aave", FIL: "Filecoin", APT: "Aptos", ARB: "Arbitrum",
  OP: "Optimism", SUI: "Sui", INJ: "Injective", ICP: "Internet Computer",
  XLM: "Stellar", XMR: "Monero", ALGO: "Algorand", VET: "VeChain",
  HBAR: "Hedera", MKR: "Maker", EOS: "EOS", FTM: "Fantom",
  RUNE: "THORChain", MANA: "Decentraland", SAND: "The Sandbox",
  AXS: "Axie Infinity", GALA: "Gala", PEPE: "Pepe", FLOKI: "Floki",
  WIF: "dogwifhat", BONK: "Bonk", TIA: "Celestia", SEI: "Sei",
  JUP: "Jupiter", PYTH: "Pyth Network", ONDO: "Ondo", WLD: "Worldcoin",
  RENDER: "Render", FET: "Artificial Superintelligence Alliance",
  FDUSD: "First Digital USD", TUSD: "TrueUSD", DAI: "Dai",
};

export interface BinanceMarketRow {
  symbol: string;
  base_asset: string;
  name: string;
  icon_url: string;
  icon_fallback: string;
  quote_asset: string;
  last_price: number;
  price_change: number | null;
  price_change_percent: number | null;
  weighted_avg_price: number | null;
  high_price: number | null;
  low_price: number | null;
  base_volume: number | null;
  quote_volume: number | null;
  bid_price: number | null;
  bid_quantity: number | null;
  ask_price: number | null;
  ask_quantity: number | null;
  trade_count: number;
  open_time: number;
  close_time: number;
  is_quote_reference?: boolean;
}

export class BinanceProviderError extends Error {
  constructor(code: string) {
    super(code);
  }
}

const marketCache = new Map<string, { expiresAt: number; rows: BinanceMarketRow[] }>();
const marketInFlight = new Map<string, Promise<BinanceMarketRow[]>>();
const detailCache = new Map<string, { expiresAt: number; payload: unknown }>();
const detailInFlight = new Map<string, Promise<unknown>>();

export function normalizeMarketTicker(
  row: Record<string, unknown>,
  quoteAsset: string,
): BinanceMarketRow | null {
  const symbol = String(row.symbol ?? "").toUpperCase();
  if (!symbol.endsWith(quoteAsset) || symbol.length <= quoteAsset.length) return null;
  const lastPrice = finiteNumber(row.lastPrice);
  if (lastPrice === null || lastPrice <= 0) return null;
  const baseAsset = symbol.slice(0, symbol.length - quoteAsset.length);
  return {
    symbol,
    base_asset: baseAsset,
    name: ASSET_NAMES[baseAsset] ?? baseAsset,
    icon_url: `${ICON_BASE_URL}/${baseAsset.toLowerCase()}.png`,
    icon_fallback: baseAsset.slice(0, 1) || "?",
    quote_asset: quoteAsset,
    last_price: lastPrice,
    price_change: finiteNumber(row.priceChange),
    price_change_percent: finiteNumber(row.priceChangePercent),
    weighted_avg_price: finiteNumber(row.weightedAvgPrice),
    high_price: finiteNumber(row.highPrice),
    low_price: finiteNumber(row.lowPrice),
    base_volume: finiteNumber(row.volume),
    quote_volume: finiteNumber(row.quoteVolume),
    bid_price: finiteNumber(row.bidPrice),
    bid_quantity: finiteNumber(row.bidQty),
    ask_price: finiteNumber(row.askPrice),
    ask_quantity: finiteNumber(row.askQty),
    trade_count: Number(row.count ?? 0) || 0,
    open_time: Number(row.openTime ?? 0) || 0,
    close_time: Number(row.closeTime ?? 0) || 0,
  };
}

function cleanSymbol(symbol: string): string {
  const clean = (symbol || "").trim().toUpperCase();
  const validQuote = Array.from(ALLOWED_QUOTE_ASSETS).some(
    (quote) => clean.endsWith(quote) && clean.length > quote.length,
  );
  if (!SYMBOL_PATTERN.test(clean) || !validQuote) {
    throw new HttpError(422, "Paire Spot invalide.");
  }
  return clean;
}

async function requestJson(path: string, params?: Record<string, string | number>): Promise<unknown> {
  const qs = params
    ? new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString()
    : "";
  const url = `${BINANCE_DATA_BASE}${path}${qs ? `?${qs}` : ""}`;

  let response: globalThis.Response;
  try {
    response = await fetchWithTimeout(url, { timeoutMs: REQUEST_TIMEOUT_MS });
  } catch (err) {
    console.warn("Binance public market request failed:", (err as Error).name);
    throw new BinanceProviderError("BINANCE_CONNECTION_FAILED");
  }

  if (response.status === 429) {
    throw new BinanceProviderError("BINANCE_RATE_LIMIT");
  }
  if (response.status >= 400) {
    console.warn(`Binance public market endpoint returned HTTP ${response.status}`);
    throw new BinanceProviderError("BINANCE_UPSTREAM_ERROR");
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new BinanceProviderError("BINANCE_INVALID_RESPONSE");
  }
  if (
    payload &&
    typeof payload === "object" &&
    !Array.isArray(payload) &&
    (payload as Record<string, unknown>).code !== undefined &&
    (payload as Record<string, unknown>).code !== null
  ) {
    throw new BinanceProviderError("BINANCE_UPSTREAM_ERROR");
  }
  return payload;
}

function providerHttpError(exc: BinanceProviderError): HttpError {
  const messages: Record<string, string> = {
    BINANCE_CONNECTION_FAILED: "Le flux public Binance est momentanément inaccessible.",
    BINANCE_RATE_LIMIT: "La limite de consultation publique Binance a été atteinte. Réessayez dans un instant.",
    BINANCE_INVALID_RESPONSE: "Binance a retourné une réponse illisible.",
    BINANCE_UPSTREAM_ERROR: "Binance ne peut pas fournir cette donnée pour le moment.",
  };
  return new HttpError(503, {
    code: exc.message,
    message: messages[exc.message] ?? "Donnée Binance indisponible.",
  });
}

export async function getMarketRows(quoteAsset: string): Promise<BinanceMarketRow[]> {
  const now = Date.now();
  const cached = marketCache.get(quoteAsset);
  if (cached && now < cached.expiresAt) return cached.rows;

  const existing = marketInFlight.get(quoteAsset);
  if (existing) return existing;

  const promise = (async () => {
    const payload = await requestJson("/api/v3/ticker/24hr", {
      symbolStatus: "TRADING",
      type: "FULL",
    });
    if (!Array.isArray(payload)) {
      throw new BinanceProviderError("BINANCE_INVALID_RESPONSE");
    }
    const rows: BinanceMarketRow[] = [];
    for (const item of payload) {
      if (!item || typeof item !== "object") continue;
      const normalized = normalizeMarketTicker(item as Record<string, unknown>, quoteAsset);
      if (normalized) rows.push(normalized);
    }
    rows.sort((a, b) => (b.quote_volume ?? 0) - (a.quote_volume ?? 0));
    if (rows.length === 0) {
      throw new BinanceProviderError("BINANCE_EMPTY_MARKET");
    }
    marketCache.set(quoteAsset, { expiresAt: Date.now() + MARKET_CACHE_TTL_MS, rows });
    return rows;
  })().finally(() => {
    marketInFlight.delete(quoteAsset);
  });

  marketInFlight.set(quoteAsset, promise);
  return promise;
}

async function cachedDetail(
  kind: string,
  symbol: string,
  qualifier: string,
  path: string,
  params: Record<string, string | number>,
): Promise<unknown> {
  const key = `${kind}:${symbol}:${qualifier}`;
  const now = Date.now();
  const cached = detailCache.get(key);
  if (cached && now < cached.expiresAt) return cached.payload;

  const existing = detailInFlight.get(key);
  if (existing) return existing;

  const promise = (async () => {
    const payload = await requestJson(path, params);
    detailCache.set(key, { expiresAt: Date.now() + DETAIL_CACHE_TTL_MS, payload });
    return payload;
  })().finally(() => {
    detailInFlight.delete(key);
  });

  detailInFlight.set(key, promise);
  return promise;
}

export interface ConverterAsset {
  symbol: string;
  name: string;
  icon_url: string;
  icon_fallback: string;
  pair_symbol: string;
  quote_asset: string;
  price_quote: number | null;
  bid_price: number | null;
  ask_price: number | null;
  price_change_percent: number | null;
  quote_volume: number | null;
  last_trade_time: number;
  is_quote_reference: boolean;
}

export function buildConverterAssets(
  usdtRows: BinanceMarketRow[],
  usdcRows: BinanceMarketRow[],
): ConverterAsset[] {
  const byAsset = new Map<string, Partial<BinanceMarketRow>>();
  for (const row of usdcRows) {
    const base = String(row.base_asset || "").toUpperCase();
    if (base) byAsset.set(base, row);
  }
  for (const row of usdtRows) {
    const base = String(row.base_asset || "").toUpperCase();
    if (base) byAsset.set(base, row);
  }

  if (!byAsset.has("USDT")) {
    byAsset.set("USDT", {
      base_asset: "USDT",
      name: "Tether",
      icon_url: `${ICON_BASE_URL}/usdt.png`,
      icon_fallback: "₮",
      quote_asset: "USDT",
      last_price: 1.0,
      quote_volume: 0.0,
      close_time: 0,
      symbol: "USDT",
      price_change_percent: 0.0,
      is_quote_reference: true,
    });
  }

  const assets: ConverterAsset[] = [];
  for (const [base, row] of byAsset.entries()) {
    assets.push({
      symbol: base,
      name: row.name || ASSET_NAMES[base] || base,
      icon_url: row.icon_url || `${ICON_BASE_URL}/${base.toLowerCase()}.png`,
      icon_fallback: row.icon_fallback || base.slice(0, 1) || "?",
      pair_symbol: row.symbol || base,
      quote_asset: row.quote_asset || "USDT",
      price_quote: finiteNumber(row.last_price),
      bid_price: finiteNumber(row.bid_price),
      ask_price: finiteNumber(row.ask_price),
      price_change_percent: finiteNumber(row.price_change_percent),
      quote_volume: finiteNumber(row.quote_volume),
      last_trade_time: Number(row.close_time ?? 0) || 0,
      is_quote_reference: base === "USDT" || Boolean(row.is_quote_reference),
    });
  }

  assets.sort((a, b) => {
    if (a.is_quote_reference !== b.is_quote_reference) {
      return a.is_quote_reference ? -1 : 1;
    }
    const volDiff = (b.quote_volume ?? 0) - (a.quote_volume ?? 0);
    if (volDiff !== 0) return volDiff;
    return a.symbol.localeCompare(b.symbol);
  });

  return assets;
}

binanceRouter.get(
  "/converter-assets",
  asyncHandler(async (req, res) => {
    const rawLimit = Number.parseInt(String(req.query.limit ?? "40"), 10);
    const limit = Number.isFinite(rawLimit) ? rawLimit : 40;
    if (limit < 1 || limit > 600) {
      throw new HttpError(422, "Le paramètre limit doit être compris entre 1 et 600.");
    }

    res.setHeader("Cache-Control", "public, s-maxage=15, stale-while-revalidate=30");
    const [usdtResult, usdcResult] = await Promise.allSettled([
      getMarketRows("USDT"),
      getMarketRows("USDC"),
    ]);
    const usdtRows = usdtResult.status === "fulfilled" ? usdtResult.value : [];
    const usdcRows = usdcResult.status === "fulfilled" ? usdcResult.value : [];

    if (usdtRows.length === 0 && usdcRows.length === 0) {
      const err =
        usdtResult.status === "rejected" && usdtResult.reason instanceof BinanceProviderError
          ? usdtResult.reason
          : usdcResult.status === "rejected" && usdcResult.reason instanceof BinanceProviderError
            ? usdcResult.reason
            : new BinanceProviderError("BINANCE_UPSTREAM_ERROR");
      throw providerHttpError(err);
    }

    const allAssets = buildConverterAssets(usdtRows, usdcRows);
    const assets = allAssets.slice(0, limit);
    res.json({
      provider: "Binance Spot",
      market_type: "SPOT",
      count: assets.length,
      available_count: allAssets.length,
      selection_limit: limit,
      updated_at: utcNow(),
      assets,
      read_only: true,
      notice:
        "Les actifs affichés sont issus des paires Spot USDT/USDC réellement retournées par Binance, " +
        "classés par volume 24 h ; la limite de réponse est contrôlée par le paramètre limit. " +
        "Les équivalents en ariary utilisent séparément les références USDT/USDC " +
        "de CoinMarketCap et le taux USD/MGA officiel daté.",
    });
  }),
);

binanceRouter.get(
  "/markets",
  asyncHandler(async (req, res) => {
    const quoteAsset = String(req.query.quote_asset ?? "USDT").trim().toUpperCase();
    if (quoteAsset.length < 2 || quoteAsset.length > 8 || !ALLOWED_QUOTE_ASSETS.has(quoteAsset)) {
      throw new HttpError(422, "Devise de cotation non prise en charge.");
    }
    const rawLimit = Number.parseInt(String(req.query.limit ?? "40"), 10);
    const limit = Number.isFinite(rawLimit) ? rawLimit : 40;
    if (limit < 1 || limit > 600) {
      throw new HttpError(422, "Le paramètre limit doit être compris entre 1 et 600.");
    }

    res.setHeader("Cache-Control", "public, s-maxage=15, stale-while-revalidate=30");
    let rows: BinanceMarketRow[];
    try {
      rows = await getMarketRows(quoteAsset);
    } catch (err) {
      if (err instanceof BinanceProviderError) throw providerHttpError(err);
      throw err;
    }

    const selected = rows.slice(0, limit);
    res.json({
      provider: "Binance Spot",
      market_type: "SPOT",
      quote_asset: quoteAsset,
      count: selected.length,
      available_count: rows.length,
      updated_at: utcNow(),
      markets: selected,
      read_only: true,
    });
  }),
);

binanceRouter.get(
  "/klines",
  asyncHandler(async (req, res) => {
    const symbol = cleanSymbol(String(req.query.symbol ?? ""));
    const interval = String(req.query.interval ?? "1h");
    if (!INTERVALS.has(interval)) {
      throw new HttpError(422, "Période graphique non prise en charge.");
    }
    const rawLimit = Number.parseInt(String(req.query.limit ?? "120"), 10);
    const limit = Number.isFinite(rawLimit) ? rawLimit : 120;
    if (limit < 20 || limit > 500) {
      throw new HttpError(422, "Limite klines invalide (20 à 500).");
    }

    res.setHeader("Cache-Control", "public, s-maxage=5, stale-while-revalidate=10");
    let rows: unknown;
    try {
      rows = await cachedDetail("klines", symbol, `${interval}:${limit}`, "/api/v3/klines", {
        symbol,
        interval,
        limit,
      });
    } catch (err) {
      if (err instanceof BinanceProviderError) throw providerHttpError(err);
      throw err;
    }
    if (!Array.isArray(rows)) {
      throw providerHttpError(new BinanceProviderError("BINANCE_INVALID_RESPONSE"));
    }

    const candles = [];
    for (const row of rows) {
      if (!Array.isArray(row) || row.length < 11) continue;
      candles.push({
        open_time: Number(row[0]),
        open: finiteNumber(row[1]),
        high: finiteNumber(row[2]),
        low: finiteNumber(row[3]),
        close: finiteNumber(row[4]),
        base_volume: finiteNumber(row[5]),
        close_time: Number(row[6]),
        quote_volume: finiteNumber(row[7]),
        trade_count: Number(row[8]),
        taker_buy_base_volume: finiteNumber(row[9]),
        taker_buy_quote_volume: finiteNumber(row[10]),
      });
    }

    res.json({ provider: "Binance Spot", symbol, interval, candles });
  }),
);

binanceRouter.get(
  "/depth",
  asyncHandler(async (req, res) => {
    const symbol = cleanSymbol(String(req.query.symbol ?? ""));
    const rawLimit = Number.parseInt(String(req.query.limit ?? "10"), 10);
    const limit = Number.isFinite(rawLimit) ? rawLimit : 10;
    if (![5, 10, 20].includes(limit)) {
      throw new HttpError(422, "Profondeur acceptée : 5, 10 ou 20 niveaux.");
    }

    res.setHeader("Cache-Control", "public, s-maxage=3, stale-while-revalidate=5");
    let payload: unknown;
    try {
      payload = await cachedDetail("depth", symbol, String(limit), "/api/v3/depth", {
        symbol,
        limit,
      });
    } catch (err) {
      if (err instanceof BinanceProviderError) throw providerHttpError(err);
      throw err;
    }
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      throw providerHttpError(new BinanceProviderError("BINANCE_INVALID_RESPONSE"));
    }

    const record = payload as Record<string, unknown>;
    res.json({
      provider: "Binance Spot",
      symbol,
      last_update_id: record.lastUpdateId ?? null,
      bids: Array.isArray(record.bids) ? record.bids : [],
      asks: Array.isArray(record.asks) ? record.asks : [],
      snapshot_only: true,
    });
  }),
);

binanceRouter.get(
  "/trades",
  asyncHandler(async (req, res) => {
    const symbol = cleanSymbol(String(req.query.symbol ?? ""));
    const rawLimit = Number.parseInt(String(req.query.limit ?? "20"), 10);
    const limit = Number.isFinite(rawLimit) ? rawLimit : 20;
    if (limit < 5 || limit > 50) {
      throw new HttpError(422, "Limite trades invalide (5 à 50).");
    }

    res.setHeader("Cache-Control", "public, s-maxage=5, stale-while-revalidate=8");
    let payload: unknown;
    try {
      payload = await cachedDetail("trades", symbol, String(limit), "/api/v3/trades", {
        symbol,
        limit,
      });
    } catch (err) {
      if (err instanceof BinanceProviderError) throw providerHttpError(err);
      throw err;
    }
    if (!Array.isArray(payload)) {
      throw providerHttpError(new BinanceProviderError("BINANCE_INVALID_RESPONSE"));
    }

    const trades = payload
      .filter((row): row is Record<string, unknown> => Boolean(row && typeof row === "object"))
      .map((row) => ({
        id: row.id ?? null,
        price: finiteNumber(row.price),
        quantity: finiteNumber(row.qty),
        quote_quantity: finiteNumber(row.quoteQty),
        time: row.time ?? null,
        is_buyer_maker: Boolean(row.isBuyerMaker),
      }));

    res.json({ provider: "Binance Spot", symbol, trades, snapshot_only: true });
  }),
);
