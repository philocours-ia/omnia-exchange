import express from "express";
import {
  type CmcConfig,
  CmcError,
  fetchAllMap,
  fetchListings,
  fetchQuotes,
  getCmcConfig,
  normalizeCmcAsset,
} from "./cmc.js";
import { type FxReference, getUsdMgaReference } from "./fx.js";
import { asyncHandler, finiteNumber, HttpError, utcNowZ } from "./utils.js";

export const assetsRouter = express.Router();

const MARKET_TTL_MS = 90 * 1000;
const SEARCH_TTL_MS = 300 * 1000;
const FX_TTL_MS = 6 * 60 * 60 * 1000;
const FX_FAILURE_TTL_MS = 300 * 1000;
const MAX_SEARCH_RESULTS = 30;
const MAX_PAGE = 1000;
const MAX_RANKED_CATALOGUE = 5000;

const marketCache = new Map<string, { expiresAt: number; value: Record<string, unknown> }>();
const searchCache = new Map<string, { expiresAt: number; value: Record<string, unknown> }>();
let fxCache: { expiresAt: number; value: FxReference | null } | null = null;

async function getAssetsFxReference(): Promise<FxReference | null> {
  const now = Date.now();
  if (fxCache && now < fxCache.expiresAt) return fxCache.value;
  let result: FxReference | null = null;
  try {
    result = await getUsdMgaReference();
  } catch {
    console.warn("USD/MGA reference unavailable for CMC asset catalogue");
  }
  fxCache = { expiresAt: Date.now() + (result ? FX_TTL_MS : FX_FAILURE_TTL_MS), value: result };
  return result;
}

function cacheGet(
  cache: Map<string, { expiresAt: number; value: Record<string, unknown> }>,
  key: string,
): Record<string, unknown> | null {
  const entry = cache.get(key);
  if (!entry) return null;
  if (Date.now() >= entry.expiresAt) {
    cache.delete(key);
    return null;
  }
  return entry.value;
}

function cachePut(
  cache: Map<string, { expiresAt: number; value: Record<string, unknown> }>,
  key: string,
  value: Record<string, unknown>,
  ttlMs: number,
): void {
  const now = Date.now();
  for (const [k, v] of cache.entries()) {
    if (v.expiresAt <= now) cache.delete(k);
  }
  if (cache.size >= 100) {
    let oldestKey: string | null = null;
    let oldestExp = Infinity;
    for (const [k, v] of cache.entries()) {
      if (v.expiresAt < oldestExp) {
        oldestExp = v.expiresAt;
        oldestKey = k;
      }
    }
    if (oldestKey) cache.delete(oldestKey);
  }
  cache.set(key, { expiresAt: now + ttlMs, value });
}

function searchCmcCatalogue(
  catalogue: Array<Record<string, unknown>>,
  query: string,
): Array<Record<string, unknown>> {
  const needle = query.toLowerCase();
  const scored: Array<{ exact: number; rank: number; name: string; row: Record<string, unknown> }> =
    [];
  for (const row of catalogue) {
    const name = String(row.name ?? "");
    const symbol = String(row.symbol ?? "");
    const slug = String(row.slug ?? "");
    if (!name.trim() || !symbol.trim()) continue;
    const fields = [name.toLowerCase(), symbol.toLowerCase(), slug.toLowerCase()];
    if (!fields.some((f) => f.includes(needle))) continue;
    const exact = fields.includes(needle) ? 0 : 1;
    const parsedRank = Number.parseInt(String(row.cmc_rank ?? ""), 10);
    const rank = Number.isFinite(parsedRank) ? parsedRank : 1e9;
    scored.push({ exact, rank, name: name.toLowerCase(), row });
  }
  scored.sort((a, b) => a.exact - b.exact || a.rank - b.rank || a.name.localeCompare(b.name));
  return scored.slice(0, MAX_SEARCH_RESULTS).map((item) => item.row);
}

async function fetchQuoteBatches(
  config: CmcConfig,
  ids: Array<number | string>,
): Promise<Array<Record<string, unknown>>> {
  const rows: Array<Record<string, unknown>> = [];
  for (let offset = 0; offset < ids.length; offset += 100) {
    const batch = await fetchQuotes(config, { ids: ids.slice(offset, offset + 100) });
    rows.push(...batch);
  }
  return rows;
}

function mergeRows(
  catalogueRows: Array<Record<string, unknown>>,
  quoteRows: Array<Record<string, unknown>>,
): Array<Record<string, unknown>> {
  const quotesById = new Map<string, Record<string, unknown>>();
  for (const row of quoteRows) {
    quotesById.set(String(row.id ?? ""), row);
  }
  return catalogueRows.map((row) => {
    const quote = quotesById.get(String(row.id ?? ""));
    return quote ? { ...row, ...quote } : { ...row };
  });
}

function rankedCatalogue(
  mapRows: Array<Record<string, unknown>>,
  listingRows: Array<Record<string, unknown>>,
): Array<Record<string, unknown>> {
  const seen = new Set<string>();
  const ordered: Array<Record<string, unknown>> = [];
  for (const row of listingRows) {
    const key = String(row.id ?? "");
    if (key && !seen.has(key)) {
      seen.add(key);
      ordered.push(row);
    }
  }
  const unranked = mapRows
    .filter((row) => {
      const key = String(row.id ?? "");
      return (
        key &&
        !seen.has(key) &&
        typeof row.name === "string" &&
        row.name.trim() !== "" &&
        typeof row.symbol === "string" &&
        row.symbol.trim() !== ""
      );
    })
    .sort((a, b) => {
      const na = String(a.name ?? "").toLowerCase();
      const nb = String(b.name ?? "").toLowerCase();
      if (na !== nb) return na.localeCompare(nb);
      const sa = String(a.symbol ?? "").toLowerCase();
      const sb = String(b.symbol ?? "").toLowerCase();
      if (sa !== sb) return sa.localeCompare(sb);
      return String(a.id ?? "").localeCompare(String(b.id ?? ""));
    });
  ordered.push(...unranked);
  return ordered;
}

function makeCmcResult(
  rows: Array<Record<string, unknown>>,
  fx: FxReference | null,
  opts: {
    page: number;
    perPage: number;
    hasMore: boolean;
    mode: string;
    total: number;
    config: CmcConfig;
  },
): Record<string, unknown> {
  const rate = fx ? finiteNumber(fx.rate) : null;
  const items = rows
    .map((row) => normalizeCmcAsset(row, rate))
    .filter((item): item is NonNullable<typeof item> => item !== null);
  return {
    items,
    page: opts.page,
    per_page: opts.perPage,
    count: items.length,
    total: opts.total,
    has_more: opts.hasMore,
    mode: opts.mode,
    quote_currency: rate !== null ? "MGA" : "USD",
    usd_mga_rate: rate,
    fx_date: fx?.date ?? null,
    fx_provider: fx?.provider ?? null,
    source: "CoinMarketCap",
    provider: "CoinMarketCap",
    provider_mode: "cmc",
    provider_plan: opts.config.plan,
    fallback_provider: null,
    fetched_at: utcNowZ(),
    notice:
      "Catalogue actif CoinMarketCap. Les actifs classés par capitalisation " +
      "apparaissent en premier ; les actifs non classés suivent ensuite. " +
      "Les métriques non fournies restent vides. Le taux USD/MGA est un repère " +
      "daté, indépendant des données crypto.",
  };
}

assetsRouter.get(
  "",
  asyncHandler(async (req, res) => {
    const config = getCmcConfig();
    if (!config.active) {
      throw new HttpError(503, {
        code: "CMC_NOT_CONFIGURED",
        message: "La clé CoinMarketCap n'est pas configurée.",
      });
    }

    const rawPage = Number.parseInt(String(req.query.page ?? "1"), 10);
    const page = Number.isFinite(rawPage) ? rawPage : 1;
    if (page < 1 || page > MAX_PAGE) {
      throw new HttpError(422, "Paramètre page invalide.");
    }
    const rawPerPage = Number.parseInt(String(req.query.per_page ?? "100"), 10);
    const perPage = Number.isFinite(rawPerPage) ? rawPerPage : 100;
    if (perPage < 1 || perPage > 250) {
      throw new HttpError(422, "Paramètre per_page invalide (1 à 250).");
    }

    const rawQ = req.query.q !== undefined ? String(req.query.q) : "";
    const query = rawQ.trim();
    if (req.query.q !== undefined && (query.length < 2 || query.length > 80)) {
      throw new HttpError(422, "Le terme de recherche q doit contenir entre 2 et 80 caractères.");
    }

    const cacheKey = query ? `search:${query.toLowerCase()}` : `page:${page}:${perPage}`;
    const cache = query ? searchCache : marketCache;
    const cached = cacheGet(cache, cacheKey);
    if (cached) {
      res.setHeader("Cache-Control", "public, s-maxage=60, stale-while-revalidate=120");
      res.json(cached);
      return;
    }

    let result: Record<string, unknown>;
    try {
      const mapRows = await fetchAllMap(config);
      if (query) {
        const matches = searchCmcCatalogue(mapRows, query);
        const ids = matches
          .map((r) => r.id)
          .filter((id): id is number | string => id !== null && id !== undefined);
        const quoteRows = ids.length > 0 ? await fetchQuoteBatches(config, ids) : [];
        const rows = mergeRows(matches, quoteRows);
        const fx = await getAssetsFxReference();
        result = makeCmcResult(rows, fx, {
          page: 1,
          perPage: rows.length,
          hasMore: false,
          mode: "search",
          total: rows.length,
          config,
        });
      } else {
        const { rows: rankedRows } = await fetchListings(config, 1, MAX_RANKED_CATALOGUE);
        const ordered = rankedCatalogue(mapRows, rankedRows);
        const total = ordered.length;
        const start = (page - 1) * perPage;
        const pageRows = ordered.slice(start, start + perPage);
        const pageIds = pageRows
          .map((r) => r.id)
          .filter((id): id is number | string => id !== null && id !== undefined);
        const quoteRows = pageIds.length > 0 ? await fetchQuoteBatches(config, pageIds) : [];
        const rows = mergeRows(pageRows, quoteRows);
        const fx = await getAssetsFxReference();
        result = makeCmcResult(rows, fx, {
          page,
          perPage,
          hasMore: page * perPage < total,
          mode: "catalogue",
          total,
          config,
        });
      }
    } catch (err) {
      if (err instanceof CmcError) {
        console.warn(`CMC catalogue request failed code=${err.code} status=${err.statusCode}`);
        throw new HttpError(503, { code: err.code, message: err.message });
      }
      console.warn("CMC catalogue unavailable:", (err as Error).name);
      throw new HttpError(503, {
        code: "CMC_CATALOGUE_UNAVAILABLE",
        message: "Le catalogue CoinMarketCap est temporairement indisponible.",
      });
    }

    cachePut(cache, cacheKey, result, query ? SEARCH_TTL_MS : MARKET_TTL_MS);
    res.setHeader("Cache-Control", "public, s-maxage=60, stale-while-revalidate=120");
    res.json(result);
  }),
);
