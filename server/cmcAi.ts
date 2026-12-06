import express from "express";
import { CmcError, cmcRequest, getCmcConfig } from "./cmc.js";
import { asyncHandler, HttpError, utcNow } from "./utils.js";

export const cmcAiRouter = express.Router();
const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]{0,99}$/;

export function citationLine(insight: Record<string, unknown>): string {
  const sources = insight.sources;
  const shown = Array.isArray(sources) ? sources.length : 0;
  const rawCount = Number.parseInt(String(insight.sources_count ?? ""), 10);
  const total = Number.isFinite(rawCount) ? Math.max(0, rawCount) : shown;

  if (!insight.sources_truncated) {
    return `${total} source${total !== 1 ? "s" : ""}`;
  }
  return `Affichage de ${shown} source(s) sur ${total}`;
}

export async function fetchCoinInsights(
  slug: string,
  sourcesLimit = 0,
): Promise<Array<Record<string, unknown>>> {
  const config = getCmcConfig();
  if (!config.active) {
    throw new CmcError(503, "CMC_NOT_CONFIGURED", "CoinMarketCap n'est pas configuré.");
  }
  if (config.plan !== "enterprise") {
    throw new CmcError(
      403,
      "CMC_AI_PLAN_RESTRICTED",
      "Les informations CMC AI par cryptomonnaie nécessitent actuellement un forfait CoinMarketCap Enterprise.",
    );
  }

  const payload = await cmcRequest(
    config,
    "/v5/cmc-ai/coins/latest",
    { slug, sources_limit: sourcesLimit },
    18000,
  );
  const data = payload.data;
  const coins = data && typeof data === "object" && !Array.isArray(data)
    ? (data as Record<string, unknown>).coins
    : [];
  if (!Array.isArray(coins)) return [];

  const results: Array<Record<string, unknown>> = [];
  for (const coin of coins) {
    if (!coin || typeof coin !== "object" || Array.isArray(coin)) continue;
    const copied: Record<string, unknown> = { ...(coin as Record<string, unknown>) };
    const insights = copied.insights;
    const normalizedInsights: Array<Record<string, unknown>> = [];
    if (Array.isArray(insights)) {
      for (const insight of insights) {
        if (!insight || typeof insight !== "object" || Array.isArray(insight)) continue;
        const item = { ...(insight as Record<string, unknown>) };
        item.citation_line = citationLine(item);
        normalizedInsights.push(item);
      }
    }
    copied.insights = normalizedInsights;
    results.push(copied);
  }
  return results;
}

cmcAiRouter.get(
  "/coins/latest",
  asyncHandler(async (req, res) => {
    const cleanSlug = String(req.query.slug ?? "").trim().toLowerCase();
    if (!cleanSlug || cleanSlug.length > 100 || !SLUG_PATTERN.test(cleanSlug)) {
      throw new HttpError(422, "Slug CMC invalide.");
    }
    const rawLimit = Number.parseInt(String(req.query.sources_limit ?? "0"), 10);
    const sourcesLimit = Number.isFinite(rawLimit) ? rawLimit : 0;
    if (sourcesLimit < 0 || sourcesLimit > 100) {
      throw new HttpError(422, "Le paramètre sources_limit doit être compris entre 0 et 100.");
    }

    const config = getCmcConfig();
    if (!config.active) {
      throw new HttpError(503, {
        code: "CMC_NOT_CONFIGURED",
        message: "CoinMarketCap n'est pas configuré.",
      });
    }
    if (config.plan !== "enterprise") {
      throw new HttpError(403, {
        code: "CMC_AI_PLAN_RESTRICTED",
        message:
          "Les informations CMC AI nécessitent actuellement un forfait CoinMarketCap Enterprise.",
      });
    }

    try {
      const coins = await fetchCoinInsights(cleanSlug, sourcesLimit);
      res.json({
        provider: "CoinMarketCap AI",
        slug: cleanSlug,
        sources_limit: sourcesLimit,
        coins,
        fetched_at: utcNow(),
        notice:
          "Les réponses CMC AI sont des contenus générés et datés par CoinMarketCap, pas des prévisions garanties.",
      });
    } catch (err) {
      if (err instanceof CmcError) {
        console.warn(`CMC AI request failed code=${err.code} status=${err.statusCode}`);
        throw new HttpError(err.statusCode, { code: err.code, message: err.message });
      }
      throw err;
    }
  }),
);
