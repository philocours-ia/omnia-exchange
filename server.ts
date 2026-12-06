import path from "node:path";
import { fileURLToPath } from "node:url";
import express, { type NextFunction, type Request, type Response } from "express";

import { assetsRouter } from "./server/assets.js";
import { binanceRouter } from "./server/binanceSpot.js";
import {
  type CmcConfig,
  CmcError,
  cmcHistoryLimitDays,
  fetchListings,
  getCmcConfig,
  normalizeCmcAsset,
} from "./server/cmc.js";
import { cmcAiRouter } from "./server/cmcAi.js";
import { safeUsdMgaReference } from "./server/fx.js";
import { guideRouter } from "./server/guide.js";
import { historyRouter } from "./server/history.js";
import { infobipRouter } from "./server/infobip.js";
import { platformRouter } from "./server/platform.js";
import { quotesRouter } from "./server/quotes.js";
import { resendRouter } from "./server/resendMail.js";
import { telerivetRouter } from "./server/telerivet.js";
import { asyncHandler, finiteNumber, HttpError, readTtl, utcNow } from "./server/utils.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = path.join(__dirname, "frontend");
const PORT = Number.parseInt(process.env.PORT ?? "3000", 10) || 3000;
const HOST = "0.0.0.0";
const APP_VERSION = "0.2.0";

const MARKET_CACHE_TTL_MS = readTtl("MARKET_CACHE_TTL_SECONDS", 90, 30) * 1000;

const ASSET_STYLES: Record<string, { color: string; icon: string }> = {
  BTC: { color: "#f7931a", icon: "₿" },
  ETH: { color: "#a9a9ff", icon: "◆" },
  USDT: { color: "#26a17b", icon: "₮" },
  SOL: { color: "#9b82ff", icon: "◎" },
  BNB: { color: "#f3ba2f", icon: "◆" },
  ADA: { color: "#3b82f6", icon: "₳" },
};

let marketCache: { expiresAt: number; payload: Record<string, unknown> } | null = null;
let marketInFlight: Promise<Record<string, unknown>> | null = null;

async function fetchCmcMarketPayload(cmc: CmcConfig): Promise<Record<string, unknown>> {
  const { rows } = await fetchListings(cmc, 1, 6);
  if (rows.length === 0) {
    throw new CmcError(502, "CMC_EMPTY_MARKET", "CoinMarketCap n'a retourné aucun actif coté.");
  }

  const fx = await safeUsdMgaReference();
  let fxRate = fx ? finiteNumber(fx.rate) : null;
  if (fxRate !== null && fxRate <= 0) fxRate = null;

  const assets: Array<Record<string, unknown>> = [];
  const timestamps: string[] = [];
  for (const row of rows) {
    const normalized = normalizeCmcAsset(row, fxRate);
    if (!normalized) continue;
    const style = ASSET_STYLES[normalized.symbol] ?? {};
    assets.push({
      ...normalized,
      color: style.color ?? "#777777",
      icon: style.icon ?? normalized.icon,
    });
    if (normalized.last_updated) timestamps.push(normalized.last_updated);
  }

  if (assets.length === 0) {
    throw new CmcError(
      502,
      "CMC_INVALID_MARKET",
      "CoinMarketCap n'a retourné aucun cours exploitable.",
    );
  }

  return {
    demo: false,
    provider: "CoinMarketCap",
    provider_mode: "cmc",
    provider_plan: cmc.plan,
    fallback_provider: null,
    quote_currency: fxRate !== null ? "MGA" : "USD",
    quote_label: fxRate !== null ? "Ariary" : "USD",
    assets,
    usdMgaRate: fxRate,
    fxDate: fx?.date ?? null,
    fxProvider: fx?.provider ?? null,
    cryptoUpdatedAt: timestamps.length > 0 ? timestamps.sort().at(-1) : null,
    fetchedAt: utcNow(),
    sources: {
      crypto: "CoinMarketCap",
      fx: fx ? fx.source : null,
    },
    notice:
      "Actifs et cours fournis exclusivement par CoinMarketCap. " +
      "L'équivalent en ariary utilise un taux USD/MGA de référence daté.",
  };
}

async function fetchMarketPayload(): Promise<Record<string, unknown>> {
  const cmc = getCmcConfig();
  if (!cmc.active) {
    throw new CmcError(503, "CMC_NOT_CONFIGURED", "La clé CoinMarketCap n'est pas configurée.");
  }
  return fetchCmcMarketPayload(cmc);
}

const app = express();
app.disable("x-powered-by");

// Webhook endpoints receive raw urlencoded bodies directly; JSON parser runs for all other routes.
app.use((req, res, next) => {
  if (req.path.startsWith("/api/webhooks/telerivet/")) {
    next();
    return;
  }
  express.json({ limit: "256kb" })(req, res, next);
});

app.get("/api/health", (_req, res) => {
  res.json({
    service: "omnia-exchange-api",
    status: "ok",
    version: APP_VERSION,
    timestamp: utcNow(),
  });
});

app.get("/api/market/status", (_req, res) => {
  const cmc = getCmcConfig();
  res.json({
    available: cmc.active,
    configured: cmc.active,
    provider: "CoinMarketCap",
    active_provider: cmc.active ? "cmc" : null,
    mode: "cmc",
    plan: cmc.plan,
    authenticated: cmc.active,
    credentials_configured: cmc.active,
    api_host: cmc.apiHost,
    authentication_header: "X-CMC_PRO_API_KEY",
    fallback_provider: null,
    history_limit_days: cmcHistoryLimitDays(cmc),
    provider_order: ["coinmarketcap"],
    readiness: cmc.active ? "configured_unverified" : "not_configured",
    notice: cmc.active
      ? "CoinMarketCap fournit le marché crypto mondial, le catalogue et les historiques. " +
        "Les paires Spot Binance sont exposées séparément ; aucune source de secours " +
        "ne remplace CoinMarketCap pour le périmètre mondial."
      : "La clé CoinMarketCap doit être configurée côté serveur pour le marché crypto mondial. " +
        "Les données publiques Binance Spot disposent d'un endpoint séparé.",
  });
});

app.get(
  "/api/market",
  asyncHandler(async (_req, res) => {
    res.setHeader("Cache-Control", "public, s-maxage=60, stale-while-revalidate=120");
    const now = Date.now();
    if (marketCache && now < marketCache.expiresAt) {
      res.json(marketCache.payload);
      return;
    }

    if (!marketInFlight) {
      marketInFlight = fetchMarketPayload()
        .then((payload) => {
          marketCache = { expiresAt: Date.now() + MARKET_CACHE_TTL_MS, payload };
          return payload;
        })
        .finally(() => {
          marketInFlight = null;
        });
    }

    try {
      const payload = await marketInFlight;
      res.json(payload);
    } catch (err) {
      if (err instanceof CmcError) {
        console.warn(`CoinMarketCap market data unavailable code=${err.code}`);
        throw new HttpError(503, { code: err.code, message: err.message });
      }
      console.warn(`CoinMarketCap market data unavailable: ${(err as Error).name}`);
      throw new HttpError(503, {
        code: "MARKET_DATA_UNAVAILABLE",
        message: "Les cours publics sont temporairement indisponibles.",
      });
    }
  }),
);

app.use("/api/history", historyRouter);
app.use("/api/platform", platformRouter);
app.use("/api/assets", assetsRouter);
app.use("/api/cmc-ai", cmcAiRouter);
app.use("/api/quotes", quotesRouter);
app.use("/api/binance", binanceRouter);
app.use("/api/guide", guideRouter);
app.use(telerivetRouter);
app.use(resendRouter);
app.use(infobipRouter);

app.get(["/account", "/client", "/admin"], (_req, res) => {
  res.sendFile(path.join(FRONTEND_DIR, "account.html"));
});

app.get(["/chat", "/chat/"], (_req, res) => {
  res.sendFile(path.join(FRONTEND_DIR, "chat.html"));
});

app.use(express.static(FRONTEND_DIR, { extensions: ["html"] }));

app.use((err: unknown, _req: Request, res: Response, _next: NextFunction) => {
  if (err instanceof HttpError) {
    res.status(err.status).json({ detail: err.detail });
    return;
  }
  console.error("Unhandled server error:", err);
  res.status(500).json({ detail: "Erreur interne du serveur." });
});

app.listen(PORT, HOST, () => {
  console.log(`OMNIA EXCHANGE server listening on http://${HOST}:${PORT}`);
});
