import express from "express";
import {
  CmcError,
  cmcHistoryLimitDays,
  cmcHistorySupported,
  fetchHistorical,
  fetchHistoricalSeries,
  getCmcConfig,
  resolveCmcId,
} from "./cmc.js";
import { getUsdMgaReference } from "./fx.js";
import { asyncHandler, finiteNumber, HttpError, utcNow } from "./utils.js";

export const historyRouter = express.Router();

const COIN_ID_PATTERN = /^[a-z0-9][a-z0-9._-]{0,119}$/;

function parseDateIso(raw: string): Date | null {
  const trimmed = (raw || "").trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) {
    const dt = new Date(`${trimmed}T00:00:00.000Z`);
    if (!Number.isNaN(dt.getTime()) && dt.toISOString().slice(0, 10) === trimmed) return dt;
    return null;
  }
  const frMatch = /^(\d{2})-(\d{2})-(\d{4})$/.exec(trimmed);
  if (frMatch) {
    const iso = `${frMatch[3]}-${frMatch[2]}-${frMatch[1]}`;
    const dt = new Date(`${iso}T00:00:00.000Z`);
    if (!Number.isNaN(dt.getTime()) && dt.toISOString().slice(0, 10) === iso) return dt;
  }
  return null;
}

historyRouter.get(
  "/series/:coin_id",
  asyncHandler(async (req, res) => {
    const coinId = String(req.params.coin_id ?? "");
    if (!COIN_ID_PATTERN.test(coinId)) {
      throw new HttpError(404, "Identifiant d'actif invalide.");
    }
    const rawDays = Number.parseInt(String(req.query.days ?? "7"), 10);
    const days = Number.isFinite(rawDays) ? rawDays : 7;
    if (days < 2 || days > 30) {
      throw new HttpError(422, "Le paramètre days doit être compris entre 2 et 30.");
    }

    const cmc = getCmcConfig();
    if (!cmc.active) {
      throw new HttpError(503, {
        code: "CMC_NOT_CONFIGURED",
        message: "CoinMarketCap n'est pas configuré.",
      });
    }

    let coin: Record<string, unknown> | null = null;
    let quotes: Array<Record<string, unknown>> = [];
    let cmcId: number | null = null;
    try {
      cmcId = await resolveCmcId(cmc, coinId);
      if (cmcId === null) {
        throw new HttpError(404, "Actif introuvable dans le catalogue CoinMarketCap.");
      }
      const result = await fetchHistoricalSeries(cmc, cmcId, days, "daily");
      coin = result.coin;
      quotes = result.quotes;
    } catch (err) {
      if (err instanceof HttpError) throw err;
      if (err instanceof CmcError) {
        console.warn(`CMC series failed code=${err.code} asset=${coinId}`);
        throw new HttpError(503, { code: err.code, message: err.message });
      }
      throw new HttpError(503, "L'historique CoinMarketCap est temporairement indisponible.");
    }

    if (!coin || quotes.length === 0) {
      throw new HttpError(404, "Aucun historique CoinMarketCap disponible pour cet actif.");
    }

    const points: Array<{ timestamp: string; price_usd: number }> = [];
    for (const item of quotes) {
      const quoteBlock = item.quote;
      const usd =
        quoteBlock && typeof quoteBlock === "object" && !Array.isArray(quoteBlock)
          ? ((quoteBlock as Record<string, unknown>).USD as Record<string, unknown> | undefined) ?? {}
          : {};
      const price = finiteNumber(usd.price);
      const timestamp = item.timestamp ?? item.time_open ?? item.time_close;
      if (price === null || price <= 0 || typeof timestamp !== "string") continue;
      points.push({ timestamp, price_usd: price });
    }
    if (points.length === 0) {
      throw new HttpError(404, "Les prix historiques ne sont pas disponibles.");
    }
    points.sort((a, b) => a.timestamp.localeCompare(b.timestamp));

    res.json({
      coin: {
        id: coin.slug ?? coinId,
        cmc_id: coin.id ?? cmcId,
        name: coin.name ?? null,
        symbol: coin.symbol ?? null,
      },
      provider: "CoinMarketCap",
      provider_mode: "cmc",
      interval: "daily",
      count: points.length,
      points,
      fetched_at: utcNow(),
      notice: "Série quotidienne réelle fournie par CoinMarketCap, en USD. Aucun point n'est simulé.",
    });
  }),
);

historyRouter.get(
  "/:coin_id",
  asyncHandler(async (req, res) => {
    const coinId = String(req.params.coin_id ?? "");
    if (!COIN_ID_PATTERN.test(coinId)) {
      throw new HttpError(404, "Identifiant d'actif invalide.");
    }
    const dateValue = String(req.query.date ?? "");
    if (!dateValue) {
      throw new HttpError(422, "La date est requise (YYYY-MM-DD ou DD-MM-YYYY).");
    }
    const snapshotDate = parseDateIso(dateValue);
    if (!snapshotDate) {
      throw new HttpError(422, "La date doit respecter le format YYYY-MM-DD ou DD-MM-YYYY.");
    }
    const snapshotIso = snapshotDate.toISOString().slice(0, 10);
    const now = new Date();
    const todayIso = now.toISOString().slice(0, 10);
    const todayUtc = new Date(`${todayIso}T00:00:00.000Z`);
    if (snapshotDate >= todayUtc) {
      throw new HttpError(
        422,
        "Choisissez une date passée : l'instantané du jour UTC en cours n'est pas encore complet.",
      );
    }

    const cmc = getCmcConfig();
    if (!cmc.active) {
      throw new HttpError(503, {
        code: "CMC_NOT_CONFIGURED",
        message: "CoinMarketCap n'est pas configuré.",
      });
    }
    if (!cmcHistorySupported(snapshotDate, todayUtc, cmc)) {
      const oldest = new Date(todayUtc.getTime() - cmcHistoryLimitDays(cmc) * 24 * 60 * 60 * 1000)
        .toISOString()
        .slice(0, 10);
      throw new HttpError(
        422,
        `La date dépasse la profondeur historique du forfait CMC. Date la plus ancienne : ${oldest}.`,
      );
    }

    try {
      const cmcId = await resolveCmcId(cmc, coinId);
      if (cmcId === null) {
        throw new HttpError(
          404,
          "Aucun historique CoinMarketCap disponible pour cet actif et cette date.",
        );
      }
      const { coin, quote } = await fetchHistorical(cmc, cmcId, snapshotIso);
      if (!quote) {
        throw new HttpError(
          404,
          "Aucun historique CoinMarketCap disponible pour cet actif et cette date.",
        );
      }

      const quoteBlock = quote.quote;
      const usd =
        quoteBlock && typeof quoteBlock === "object" && !Array.isArray(quoteBlock)
          ? ((quoteBlock as Record<string, unknown>).USD as Record<string, unknown> | undefined) ?? {}
          : {};

      let priceUsd = finiteNumber(usd.open);
      let basis: "open" | "close" = "open";
      if (priceUsd === null || priceUsd <= 0) {
        priceUsd = finiteNumber(usd.close);
        basis = "close";
      }
      if (priceUsd === null || priceUsd <= 0) {
        priceUsd = finiteNumber(usd.price);
        basis = "close";
      }
      if (priceUsd === null || priceUsd <= 0) {
        throw new HttpError(
          404,
          "Aucun historique CoinMarketCap disponible pour cet actif et cette date.",
        );
      }

      const marketCapUsd = finiteNumber(usd.market_cap);
      const volume24hUsd = finiteNumber(usd.volume_24h);

      let fx: { rate: number; date: string | null; provider: string } | null = null;
      try {
        fx = await getUsdMgaReference(snapshotIso);
      } catch {
        fx = null;
      }
      const rate = fx && fx.rate > 0 ? fx.rate : null;
      const converted = (val: number | null): number | null =>
        val !== null && rate !== null ? val * rate : null;

      res.json({
        coin: {
          id: coin?.slug ?? coinId,
          symbol: coin?.symbol ?? null,
          name: coin?.name ?? null,
          image: null,
        },
        date: snapshotIso,
        snapshot_time_utc: basis === "open" ? "00:00:00" : "23:59:59",
        price_basis: basis,
        market_data: {
          price_usd: priceUsd,
          market_cap_usd: marketCapUsd,
          volume_24h_usd: volume24hUsd,
          price_mga: converted(priceUsd),
          market_cap_mga: converted(marketCapUsd),
          volume_24h_mga: converted(volume24hUsd),
        },
        exchange_rate: {
          usd_mga: rate,
          date: fx?.date ?? null,
          provider: fx?.provider ?? null,
        },
        source: "CoinMarketCap API v3 · /v3/cryptocurrency/quotes/historical",
        provider: "CoinMarketCap",
        provider_plan: cmc.plan,
        provider_mode: "cmc",
        fallback_provider: null,
        fetched_at: utcNow(),
        notice:
          "Instantané quotidien informatif issu de CoinMarketCap." +
          (basis === "open"
            ? " Valeur d'ouverture à 00:00 UTC."
            : " Valeur de clôture de la journée UTC."),
      });
    } catch (err) {
      if (err instanceof HttpError) throw err;
      if (err instanceof CmcError) {
        console.warn(`CMC history failed code=${err.code} asset=${coinId} date=${snapshotIso}`);
        throw new HttpError(503, { code: err.code, message: err.message });
      }
      throw new HttpError(503, "L'historique CoinMarketCap est temporairement indisponible.");
    }
  }),
);
