/* OMNIA EXCHANGE — public, read-only market data.
 * No wallet, order, deposit, withdrawal or account operation is exposed here.
 * CoinGecko provides crypto market data; Frankfurter provides a reference USD/MGA rate.
 */
(function () {
  "use strict";

  const MARKET_CACHE_KEY = "omnia.public-market.v1";
  const FX_CACHE_KEY = "omnia.usd-mga-reference.v1";
  const MARKET_CACHE_TTL = 90 * 1000;
  const FX_CACHE_TTL = 6 * 60 * 60 * 1000;

  const ASSETS = [
    { id: "bitcoin", symbol: "BTC", name: "Bitcoin", color: "#f7931a", icon: "₿" },
    { id: "ethereum", symbol: "ETH", name: "Ethereum", color: "#a9a9ff", icon: "◆" },
    { id: "tether", symbol: "USDT", name: "Tether", color: "#26a17b", icon: "₮" },
    { id: "solana", symbol: "SOL", name: "Solana", color: "#9b82ff", icon: "◎" },
    { id: "binancecoin", symbol: "BNB", name: "BNB", color: "#f3ba2f", icon: "◆" },
    { id: "cardano", symbol: "ADA", name: "Cardano", color: "#3b82f6", icon: "₳" }
  ];

  function readCache(key, ttl) {
    try {
      const raw = localStorage.getItem(key);
      if (!raw) return null;
      const entry = JSON.parse(raw);
      if (!entry || !entry.savedAt || Date.now() - entry.savedAt > ttl) return null;
      return entry.value || null;
    } catch (_) {
      return null;
    }
  }

  function writeCache(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify({ savedAt: Date.now(), value: value }));
    } catch (_) {
      // Private browsing or a full storage quota should not break the market page.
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

  async function getUsdMgaReference() {
    const cached = readCache(FX_CACHE_KEY, FX_CACHE_TTL);
    if (cached && Number(cached.rate) > 0) {
      return Object.assign({}, cached, { fromCache: true });
    }

    const result = await fetchJson("https://api.frankfurter.dev/v2/rate/USD/MGA");
    if (!result || !Number.isFinite(Number(result.rate)) || Number(result.rate) <= 0) {
      throw new Error("Taux de référence USD/MGA indisponible.");
    }

    const value = {
      rate: Number(result.rate),
      date: result.date || null,
      provider: "Frankfurter"
    };
    writeCache(FX_CACHE_KEY, value);
    return value;
  }

  async function getCoinMarkets() {
    const cached = readCache(MARKET_CACHE_KEY, MARKET_CACHE_TTL);
    if (cached && Array.isArray(cached.assets) && cached.assets.length) {
      return Object.assign({}, cached, { fromCache: true });
    }

    const params = new URLSearchParams({
      vs_currency: "usd",
      ids: ASSETS.map(function (asset) { return asset.id; }).join(","),
      order: "market_cap_desc",
      per_page: "100",
      page: "1",
      sparkline: "false",
      price_change_percentage: "24h"
    });
    const result = await fetchJson("https://api.coingecko.com/api/v3/coins/markets?" + params.toString());
    if (!Array.isArray(result) || !result.length) {
      throw new Error("Les cours crypto ne sont pas disponibles.");
    }
    return result;
  }

  async function load() {
    const cached = readCache(MARKET_CACHE_KEY, MARKET_CACHE_TTL);
    if (cached && Array.isArray(cached.assets) && cached.assets.length) {
      return Object.assign({}, cached, { fromCache: true });
    }

    // Sur le site hébergé, le proxy serveur garde la clé CoinGecko hors du navigateur.
    // En ouverture locale (file://), aucun proxy n'existe : on essaie l'accès public,
    // puis l'interface revient aux valeurs fictives si le fournisseur refuse la requête.
    if (window.location.protocol === "http:" || window.location.protocol === "https:") {
      try {
        const serverPayload = await fetchJson("/api/market");
        if (serverPayload && serverPayload.demo === false &&
            Array.isArray(serverPayload.assets) && serverPayload.assets.length) {
          writeCache(MARKET_CACHE_KEY, serverPayload);
          return serverPayload;
        }
      } catch (_) {
        // Le mode public direct peut encore fonctionner selon les conditions du fournisseur.
      }
    }

    const results = await Promise.all([getCoinMarkets(), getUsdMgaReference()]);
    const rows = results[0];
    const fx = results[1];
    const byId = new Map(rows.map(function (row) { return [row.id, row]; }));
    const rate = Number(fx.rate);

    const assets = ASSETS.map(function (meta) {
      const row = byId.get(meta.id);
      if (!row || !Number.isFinite(Number(row.current_price))) {
        throw new Error("Données manquantes pour " + meta.symbol);
      }

      return {
        symbol: meta.symbol,
        name: meta.name,
        color: meta.color,
        icon: meta.icon,
        price_mga: Number(row.current_price) * rate,
        change_24h: Number(row.price_change_percentage_24h || 0),
        high_24h: Number(row.high_24h || row.current_price) * rate,
        low_24h: Number(row.low_24h || row.current_price) * rate,
        volume_24h_mga: Number(row.total_volume || 0) * rate,
        market_cap_mga: Number(row.market_cap || 0) * rate,
        price_usd: Number(row.current_price),
        last_updated: row.last_updated || null
      };
    });

    const timestamps = rows.map(function (row) {
      return row.last_updated ? new Date(row.last_updated).getTime() : 0;
    }).filter(function (value) { return Number.isFinite(value) && value > 0; });

    const payload = {
      demo: false,
      assets: assets,
      usdMgaRate: rate,
      fxDate: fx.date || null,
      cryptoUpdatedAt: timestamps.length ? new Date(Math.max.apply(null, timestamps)).toISOString() : null,
      fetchedAt: new Date().toISOString(),
      sources: { crypto: "CoinGecko", fx: "Frankfurter" }
    };

    writeCache(MARKET_CACHE_KEY, payload);
    return payload;
  }

  window.OmniaPublicMarket = { load: load };
}());
