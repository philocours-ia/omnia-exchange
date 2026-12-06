import { fetchWithTimeout, finiteNumber } from "./utils.js";

const DEFAULT_API_HOST = "https://pro-api.coinmarketcap.com";
const DEFAULT_MCP_URL = "https://mcp.coinmarketcap.com/mcp";
const API_KEY_HEADER = "X-CMC_PRO_API_KEY";
const MCP_KEY_HEADER = "X-CMC-MCP-API-KEY";

const QUOTES_BATCH_SIZE = 100;
const MAX_MAP_PAGE_SIZE = 5000;
const MAX_LISTINGS = 5000;
const MAX_MAP_PAGES = 50;
const LISTINGS_TTL_MS = 60 * 1000;
const MAP_TTL_MS = 6 * 60 * 60 * 1000;

const PLAN_HISTORY_DAYS: Record<string, number> = {
  basic: 365,
  builder: 3 * 365,
  startup: 5 * 365,
  growth: 5 * 365,
  professional: 5 * 365,
  enterprise: 5 * 365,
};

export interface CmcConfig {
  baseUrl: string;
  apiKey: string;
  plan: string;
  active: boolean;
  apiHost: string;
  headers: Record<string, string>;
}

export class CmcError extends Error {
  statusCode: number;
  code: string;

  constructor(statusCode: number, code: string, message: string) {
    super(message);
    this.statusCode = statusCode;
    this.code = code;
  }
}

export function getCmcConfig(): CmcConfig {
  const apiKey = (process.env.CMC_API_KEY ?? "").trim();
  const rawHost = (process.env.CMC_API_HOST ?? "").trim() || DEFAULT_API_HOST;
  let baseUrl = DEFAULT_API_HOST;
  let apiHost = "pro-api.coinmarketcap.com";
  try {
    const parsed = new URL(rawHost);
    if (parsed.protocol === "https:" && parsed.host) {
      baseUrl = rawHost.replace(/\/+$/, "");
      apiHost = parsed.host;
    } else {
      console.warn("Invalid CMC_API_HOST; falling back to default host");
    }
  } catch {
    console.warn("Invalid CMC_API_HOST; falling back to default host");
  }
  const plan = (process.env.CMC_API_PLAN ?? "basic").trim().toLowerCase() || "basic";
  const headers: Record<string, string> = { accept: "application/json" };
  if (apiKey) headers[API_KEY_HEADER] = apiKey;

  return {
    baseUrl,
    apiKey,
    plan,
    active: Boolean(apiKey),
    apiHost,
    headers,
  };
}

export function cmcHistoryLimitDays(config: CmcConfig): number {
  return PLAN_HISTORY_DAYS[config.plan] ?? 365;
}

export function cmcHistorySupported(snapshotDate: Date, todayUtc: Date, config: CmcConfig): boolean {
  const limitMs = cmcHistoryLimitDays(config) * 24 * 60 * 60 * 1000;
  return snapshotDate.getTime() >= todayUtc.getTime() - limitMs;
}

export function cmcMcpTool(): Record<string, unknown> | null {
  const apiKey = (process.env.CMC_API_KEY ?? "").trim();
  if (!apiKey) return null;
  const url = (process.env.CMC_MCP_URL ?? "").trim() || DEFAULT_MCP_URL;
  return {
    type: "mcp_server",
    name: "coinmarketcap",
    url,
    headers: { [MCP_KEY_HEADER]: apiKey },
  };
}

function convert(value: unknown, rate: number | null): number | null {
  const amount = finiteNumber(value);
  if (amount === null || rate === null) return null;
  const converted = amount * rate;
  return Number.isFinite(converted) ? converted : null;
}

function authError(statusCode: number): CmcError {
  if (statusCode === 401 || statusCode === 403) {
    return new CmcError(
      statusCode,
      "CMC_AUTH_FAILED",
      "CoinMarketCap a refusé l'authentification ou l'accès au forfait.",
    );
  }
  if (statusCode === 429) {
    return new CmcError(
      statusCode,
      "CMC_RATE_LIMIT",
      "La limite de requêtes CoinMarketCap est temporairement atteinte.",
    );
  }
  if (statusCode >= 500) {
    return new CmcError(502, "CMC_UNAVAILABLE", "CoinMarketCap est momentanément indisponible.");
  }
  return new CmcError(502, "CMC_REQUEST_REJECTED", "CoinMarketCap a refusé la requête.");
}

export async function cmcRequest(
  config: CmcConfig,
  path: string,
  params: Record<string, string | number>,
  timeoutMs = 15000,
): Promise<Record<string, unknown>> {
  const qs = new URLSearchParams(
    Object.entries(params).map(([k, v]) => [k, String(v)]),
  ).toString();
  const url = `${config.baseUrl}${path}${qs ? `?${qs}` : ""}`;

  let response: globalThis.Response;
  try {
    response = await fetchWithTimeout(url, {
      headers: config.headers,
      timeoutMs,
    });
  } catch {
    throw new CmcError(502, "CMC_CONNECTION_FAILED", "Impossible de joindre CoinMarketCap.");
  }

  if (response.status >= 400) {
    throw authError(response.status);
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new CmcError(502, "CMC_INVALID_RESPONSE", "CoinMarketCap a retourné une réponse illisible.");
  }

  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new CmcError(502, "CMC_INVALID_RESPONSE", "CoinMarketCap a retourné une réponse invalide.");
  }

  const record = payload as Record<string, unknown>;
  const status = record.status;
  if (status && typeof status === "object" && !Array.isArray(status)) {
    const errorCode = (status as Record<string, unknown>).error_code;
    if (errorCode !== 0 && errorCode !== "0" && errorCode !== null && errorCode !== undefined) {
      throw new CmcError(502, "CMC_API_ERROR", "CoinMarketCap a signalé une erreur applicative.");
    }
  }
  return record;
}

export interface NormalizedCmcAsset {
  id: string;
  cmc_id: unknown;
  name: string;
  symbol: string;
  icon: string;
  image: null;
  market_cap_rank: number | null;
  price_usd: number | null;
  price_mga: number | null;
  change_24h: number | null;
  high_24h: null;
  low_24h: null;
  volume_24h_mga: number | null;
  market_cap_mga: number | null;
  last_updated: string | null;
  price_available: boolean;
}

export function normalizeCmcAsset(
  row: Record<string, unknown>,
  fxRate: number | null,
): NormalizedCmcAsset | null {
  const slug = row.slug ?? row.id;
  const name = row.name;
  const symbol = row.symbol;
  if (typeof slug !== "string" || !slug.trim()) return null;
  if (typeof name !== "string" || !name.trim()) return null;
  if (typeof symbol !== "string" || !symbol.trim()) return null;

  const quote = row.quote;
  let usd: Record<string, unknown> = {};
  if (Array.isArray(quote)) {
    for (const item of quote) {
      if (item && typeof item === "object") {
        const q = item as Record<string, unknown>;
        if (String(q.symbol ?? "").toUpperCase() === "USD") {
          usd = q;
          break;
        }
      }
    }
  } else if (quote && typeof quote === "object") {
    const candidate = (quote as Record<string, unknown>).USD;
    if (candidate && typeof candidate === "object") {
      usd = candidate as Record<string, unknown>;
    }
  }

  const price = finiteNumber(usd.price);
  const lastUpdatedRaw = usd.last_updated ?? row.last_updated;
  const lastUpdated = typeof lastUpdatedRaw === "string" ? lastUpdatedRaw : null;

  return {
    id: slug.trim(),
    cmc_id: row.id ?? null,
    name: name.trim(),
    symbol: symbol.trim().toUpperCase(),
    icon: name.trim().slice(0, 1).toUpperCase(),
    image: null,
    market_cap_rank: finiteNumber(row.cmc_rank),
    price_usd: price,
    price_mga: convert(price, fxRate),
    change_24h: finiteNumber(usd.percent_change_24h),
    high_24h: null,
    low_24h: null,
    volume_24h_mga: convert(usd.volume_24h, fxRate),
    market_cap_mga: convert(usd.market_cap, fxRate),
    last_updated: lastUpdated,
    price_available: price !== null,
  };
}

export async function fetchQuotes(
  config: CmcConfig,
  opts: {
    ids?: Array<number | string>;
    slugs?: string[];
    symbols?: string[];
  },
): Promise<Array<Record<string, unknown>>> {
  const params: Record<string, string | number> = {
    convert: "USD",
    skip_invalid: "true",
  };
  if (opts.ids?.length) {
    params.id = opts.ids.slice(0, QUOTES_BATCH_SIZE).join(",");
  } else if (opts.slugs?.length) {
    params.slug = opts.slugs.slice(0, QUOTES_BATCH_SIZE).join(",");
  } else if (opts.symbols?.length) {
    params.symbol = opts.symbols.slice(0, QUOTES_BATCH_SIZE).join(",");
  } else {
    return [];
  }

  const payload = await cmcRequest(config, "/v3/cryptocurrency/quotes/latest", params);
  const data = payload.data;
  let rows: unknown[] = [];
  if (Array.isArray(data)) {
    rows = data;
  } else if (data && typeof data === "object") {
    rows = Object.values(data as Record<string, unknown>);
  }
  return rows.filter(
    (r): r is Record<string, unknown> => Boolean(r && typeof r === "object" && !Array.isArray(r)),
  );
}

const listingsCache = new Map<
  string,
  { expiresAt: number; rows: Array<Record<string, unknown>>; total: number }
>();

export async function fetchListings(
  config: CmcConfig,
  start = 1,
  limit = 100,
): Promise<{ rows: Array<Record<string, unknown>>; total: number }> {
  const safeStart = Math.max(1, Math.trunc(start));
  const safeLimit = Math.max(1, Math.min(Math.trunc(limit), MAX_LISTINGS));
  const key = `${config.baseUrl}:${safeStart}:${safeLimit}`;
  const now = Date.now();
  const cached = listingsCache.get(key);
  if (cached && now < cached.expiresAt) {
    return { rows: cached.rows, total: cached.total };
  }

  const payload = await cmcRequest(config, "/v3/cryptocurrency/listings/latest", {
    start: safeStart,
    limit: safeLimit,
    convert: "USD",
    sort: "market_cap",
    sort_dir: "desc",
    cryptocurrency_type: "all",
  });

  const data = payload.data;
  const rows = Array.isArray(data)
    ? data.filter((r): r is Record<string, unknown> => Boolean(r && typeof r === "object"))
    : [];

  let total = rows.length + safeStart - 1;
  const status = payload.status;
  if (status && typeof status === "object" && !Array.isArray(status)) {
    const tc = Number.parseInt(String((status as Record<string, unknown>).total_count ?? ""), 10);
    if (Number.isFinite(tc)) total = tc;
  }

  listingsCache.set(key, { expiresAt: Date.now() + LISTINGS_TTL_MS, rows, total });
  return { rows, total };
}

let mapCache: { expiresAt: number; baseUrl: string; catalogue: Array<Record<string, unknown>> } | null =
  null;

async function fetchMapPage(
  config: CmcConfig,
  start: number,
  limit: number,
): Promise<{ rows: Array<Record<string, unknown>>; total: number | null }> {
  const payload = await cmcRequest(config, "/v1/cryptocurrency/map", {
    listing_status: "active",
    start,
    limit,
    sort: "cmc_rank",
    aux: "platform,first_historical_data,last_historical_data,is_active,status",
  });
  const data = payload.data;
  const rows = Array.isArray(data)
    ? data.filter((r): r is Record<string, unknown> => Boolean(r && typeof r === "object"))
    : [];
  let total: number | null = null;
  const status = payload.status;
  if (status && typeof status === "object" && !Array.isArray(status)) {
    const tc = Number.parseInt(String((status as Record<string, unknown>).total_count ?? ""), 10);
    if (Number.isFinite(tc)) total = tc;
  }
  return { rows, total };
}

export async function fetchAllMap(config: CmcConfig): Promise<Array<Record<string, unknown>>> {
  const now = Date.now();
  if (mapCache && now < mapCache.expiresAt && mapCache.baseUrl === config.baseUrl) {
    return mapCache.catalogue;
  }

  const byId = new Map<string, Record<string, unknown>>();
  let start = 1;
  let reportedTotal: number | null = null;
  for (let i = 0; i < MAX_MAP_PAGES; i += 1) {
    const { rows, total } = await fetchMapPage(config, start, MAX_MAP_PAGE_SIZE);
    if (total !== null) reportedTotal = total;
    for (const row of rows) {
      if (row.id !== null && row.id !== undefined) {
        byId.set(String(row.id), row);
      }
    }
    if (rows.length === 0 || rows.length < MAX_MAP_PAGE_SIZE) break;
    start += MAX_MAP_PAGE_SIZE;
    if (reportedTotal !== null && start > reportedTotal) break;
  }

  const catalogue = Array.from(byId.values()).sort((a, b) => {
    const na = String(a.name ?? "").toLowerCase();
    const nb = String(b.name ?? "").toLowerCase();
    if (na !== nb) return na.localeCompare(nb);
    const sa = String(a.symbol ?? "").toLowerCase();
    const sb = String(b.symbol ?? "").toLowerCase();
    if (sa !== sb) return sa.localeCompare(sb);
    return String(a.id ?? "").localeCompare(String(b.id ?? ""));
  });

  mapCache = { expiresAt: Date.now() + MAP_TTL_MS, baseUrl: config.baseUrl, catalogue };
  return catalogue;
}

export async function fetchHistorical(
  config: CmcConfig,
  cmcId: number | string,
  dateIso: string,
): Promise<{ coin: Record<string, unknown> | null; quote: Record<string, unknown> | null }> {
  const payload = await cmcRequest(config, "/v3/cryptocurrency/quotes/historical", {
    id: String(cmcId),
    time_start: `${dateIso}T00:00:00.000Z`,
    time_end: `${dateIso}T23:59:59.999Z`,
    interval: "daily",
    convert: "USD",
  });
  const data = payload.data;
  let coin: Record<string, unknown> | null = null;
  if (Array.isArray(data) && data.length > 0 && typeof data[0] === "object") {
    coin = data[0] as Record<string, unknown>;
  } else if (data && typeof data === "object") {
    const rec = data as Record<string, unknown>;
    const candidate = rec[String(cmcId)] ?? Object.values(rec)[0];
    if (candidate && typeof candidate === "object") coin = candidate as Record<string, unknown>;
  }
  if (!coin) return { coin: null, quote: null };

  const quotes = coin.quotes;
  if (!Array.isArray(quotes) || quotes.length === 0) return { coin, quote: null };
  const exact = quotes.find(
    (item) =>
      item &&
      typeof item === "object" &&
      String((item as Record<string, unknown>).time_open ?? "").startsWith(dateIso),
  );
  const first = quotes.find((item) => item && typeof item === "object");
  return {
    coin,
    quote: (exact ?? first ?? null) as Record<string, unknown> | null,
  };
}

export async function fetchHistoricalSeries(
  config: CmcConfig,
  cmcId: number | string,
  count = 7,
  interval: "daily" | "hourly" = "daily",
): Promise<{ coin: Record<string, unknown> | null; quotes: Array<Record<string, unknown>> }> {
  const safeCount = Math.max(2, Math.min(Math.trunc(count), 30));
  const payload = await cmcRequest(config, "/v3/cryptocurrency/quotes/historical", {
    id: String(cmcId),
    count: safeCount,
    interval,
    convert: "USD",
  });
  const data = payload.data;
  let coin: Record<string, unknown> | null = null;
  if (Array.isArray(data) && data.length > 0 && typeof data[0] === "object") {
    coin = data[0] as Record<string, unknown>;
  } else if (data && typeof data === "object") {
    const rec = data as Record<string, unknown>;
    const candidate = rec[String(cmcId)] ?? Object.values(rec)[0];
    if (candidate && typeof candidate === "object") coin = candidate as Record<string, unknown>;
  }
  if (!coin) return { coin: null, quotes: [] };
  const rawQuotes = coin.quotes;
  const quotes = Array.isArray(rawQuotes)
    ? rawQuotes.filter((item): item is Record<string, unknown> => Boolean(item && typeof item === "object"))
    : [];
  return { coin, quotes };
}

export async function resolveCmcId(config: CmcConfig, coinId: string): Promise<number | null> {
  const target = coinId.trim().toLowerCase();
  if (!target) return null;
  const catalogue = await fetchAllMap(config);
  for (const row of catalogue) {
    if (String(row.slug ?? "").toLowerCase() === target) {
      const id = Number.parseInt(String(row.id ?? ""), 10);
      return Number.isFinite(id) ? id : null;
    }
  }
  for (const row of catalogue) {
    if (String(row.symbol ?? "").toLowerCase() === target) {
      const id = Number.parseInt(String(row.id ?? ""), 10);
      return Number.isFinite(id) ? id : null;
    }
  }
  return null;
}
