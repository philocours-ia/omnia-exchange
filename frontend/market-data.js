/* OMNIA EXCHANGE — browser-side market data adapter.
 * Hosted mode: all upstream calls go through the FastAPI endpoint.
 * Local file:// mode: public, unauthenticated upstream calls are attempted;
 * if the browser blocks them, the interface falls back to sample values.
 */
(function () {
  "use strict";

  const MARKET_CACHE_KEY = "omnia.public-market.v2";
  const MARKET_CACHE_TTL = 90 * 1000;

  const ASSETS = [
    { id: "bitcoin", symbol: "BTC", name: "Bitcoin", color: "#f7931a", icon: "₿" },
    { id: "ethereum", symbol: "ETH", name: "Ethereum", color: "#a9a9ff", icon: "◆" },
    { id: "tether", symbol: "USDT", name: "Tether", color: "#26a17b", icon: "₮" },
    { id: "solana", symbol: "SOL", name: "Solana", color: "#9b82ff", icon: "◎" },
    { id: "binancecoin", symbol: "BNB", name: "BNB", color: "#f3ba2f", icon: "◆" },
    { id: "cardano", symbol: "ADA", name: "Cardano", color: "#3b82f6", icon: "₳" }
  ];

  function readCache() {
    try {
      const raw = localStorage.getItem(MARKET_CACHE_KEY);
      if (!raw) return null;
      const entry = JSON.parse(raw);
      if (!entry || !entry.savedAt || Date.now() - entry.savedAt > MARKET_CACHE_TTL) return null;
      return entry.value || null;
    } catch (_) {
      return null;
    }
  }

  function writeCache(value) {
    try {
      localStorage.setItem(MARKET_CACHE_KEY, JSON.stringify({ savedAt: Date.now(), value: value }));
    } catch (_) {
      // Private browsing or storage quotas should not break the public market page.
    }
  }

  async function fetchJson(url) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(url, {
        method: "GET",
        headers: { Accept: "application/json" },
        signal: controller.signal,
        cache: "no-store"
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      return await response.json();
    } finally {
      window.clearTimeout(timer);
    }
  }

  async function fetchLocalFileMarket() {
    const ids = ASSETS.map(function (asset) { return asset.id; }).join(",");
    const params = new URLSearchParams({
      vs_currency: "usd",
      ids: ids,
      order: "market_cap_desc",
      per_page: "100",
      page: "1",
      sparkline: "false",
      price_change_percentage: "24h"
    });

    const coinRows = await fetchJson("https://api.coingecko.com/api/v3/coins/markets?" + params.toString());
    let fx;
    let fxProvider = "Frankfurter blend";

    try {
      fx = await fetchJson("https://api.frankfurter.dev/v2/rate/USD/MGA?providers=BFM");
      fxProvider = "BFM";
    } catch (_) {
      fx = await fetchJson("https://api.frankfurter.dev/v2/rate/USD/MGA");
    }

    const rate = Number(fx.rate);
    if (!Array.isArray(coinRows) || !Number.isFinite(rate) || rate <= 0) {
      throw new Error("Données de marché incomplètes.");
    }

    const byId = new Map(coinRows.map(function (row) { return [row.id, row]; }));
    const assets = ASSETS.map(function (meta) {
      const row = byId.get(meta.id);
      if (!row || !Number.isFinite(Number(row.current_price))) {
        throw new Error("Cours manquant pour " + meta.symbol);
      }
      const current = Number(row.current_price);
      return {
        symbol: meta.symbol,
        name: meta.name,
        color: meta.color,
        icon: meta.icon,
        price_mga: current * rate,
        price_usd: current,
        change_24h: Number(row.price_change_percentage_24h || 0),
        high_24h: Number(row.high_24h || current) * rate,
        low_24h: Number(row.low_24h || current) * rate,
        volume_24h_mga: Number(row.total_volume || 0) * rate,
        market_cap_mga: Number(row.market_cap || 0) * rate,
        last_updated: row.last_updated || null
      };
    });

    return {
      demo: false,
      assets: assets,
      usdMgaRate: rate,
      fxDate: fx.date || null,
      fxProvider: fxProvider,
      cryptoUpdatedAt: null,
      fetchedAt: new Date().toISOString(),
      sources: { crypto: "CoinGecko", fx: "Frankfurter" }
    };
  }

  async function load() {
    const cached = readCache();
    if (cached && cached.demo === false && Array.isArray(cached.assets) && cached.assets.length) {
      return Object.assign({}, cached, { fromCache: true });
    }

    let payload;
    if (window.location.protocol === "http:" || window.location.protocol === "https:") {
      // Production and preview always use the server-side FastAPI proxy.
      payload = await fetchJson("/api/market");
    } else {
      // Opening the static HTML file on a PC does not start a server.
      payload = await fetchLocalFileMarket();
    }

    if (!payload || payload.demo !== false || !Array.isArray(payload.assets) || !payload.assets.length) {
      throw new Error("Le flux de marché n'a pas retourné de cours réels.");
    }

    writeCache(payload);
    return payload;
  }

  window.OmniaPublicMarket = { load: load };
}());
