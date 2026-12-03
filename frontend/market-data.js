/* OMNIA EXCHANGE — CoinMarketCap-only public market adapter. */
(function () {
  "use strict";
  const MARKET_CACHE_KEY = "omnia.cmc-market.v3";
  const MARKET_CACHE_TTL = 30 * 1000;

  function readCache() {
    try {
      const raw = localStorage.getItem(MARKET_CACHE_KEY);
      if (!raw) return null;
      const entry = JSON.parse(raw);
      if (!entry || !entry.savedAt || Date.now() - entry.savedAt > MARKET_CACHE_TTL) return null;
      const value = entry.value;
      return value && value.demo === false && value.provider === "CoinMarketCap" &&
        value.sources && value.sources.crypto === "CoinMarketCap" ? value : null;
    } catch (_) { return null; }
  }

  function writeCache(value) {
    try {
      localStorage.setItem(MARKET_CACHE_KEY, JSON.stringify({ savedAt: Date.now(), value }));
    } catch (_) { /* Private browsing must not break the market view. */ }
  }

  async function load() {
    if (window.location.protocol !== "http:" && window.location.protocol !== "https:") {
      throw new Error("Ouvrez OMNIA EXCHANGE depuis son site hébergé pour charger les données CoinMarketCap.");
    }
    const cached = readCache();
    if (cached) return Object.assign({}, cached, { fromCache: true });

    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch("/api/market", {
        method: "GET",
        headers: { Accept: "application/json" },
        signal: controller.signal,
        cache: "no-store"
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = payload && payload.detail;
        throw new Error(typeof detail === "string" ? detail : (detail && detail.message) || "CoinMarketCap est temporairement indisponible.");
      }
      if (!payload || payload.demo !== false || payload.provider !== "CoinMarketCap" ||
          !payload.sources || payload.sources.crypto !== "CoinMarketCap" ||
          !Array.isArray(payload.assets) || !payload.assets.length) {
        throw new Error("La réponse du marché ne provient pas exclusivement de CoinMarketCap.");
      }
      writeCache(payload);
      return payload;
    } finally {
      window.clearTimeout(timer);
    }
  }

  window.OmniaPublicMarket = { load };
}());
