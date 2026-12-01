// OMNIA EXCHANGE — secure, read-only market-data proxy for Vercel.
// The CoinGecko credential is read only from a server-side environment variable.
// This endpoint never handles authentication, orders, deposits, withdrawals or wallets.

const ASSETS = [
  { id: "bitcoin", symbol: "BTC", name: "Bitcoin", color: "#f7931a", icon: "₿" },
  { id: "ethereum", symbol: "ETH", name: "Ethereum", color: "#a9a9ff", icon: "◆" },
  { id: "tether", symbol: "tether", name: "Tether", color: "#26a17b", icon: "₮" },
  { id: "solana", symbol: "SOL", name: "Solana", color: "#9b82ff", icon: "◎" },
  { id: "binancecoin", symbol: "BNB", name: "BNB", color: "#f3ba2f", icon: "◆" },
  { id: "cardano", symbol: "ADA", name: "Cardano", color: "#3b82f6", icon: "₳" }
];

async function fetchJson(url, headers = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const response = await fetch(url, {
      method: "GET",
      headers: Object.assign({ Accept: "application/json" }, headers),
      signal: controller.signal,
      cache: "no-store"
    });
    if (!response.ok) throw new Error("Source HTTP " + response.status);
    return await response.json();
  } finally {
    clearTimeout(timeout);
  }
}

module.exports = async function handler(req, res) {
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "public, s-maxage=60, stale-while-revalidate=30");

  if (req.method !== "GET") {
    res.setHeader("Allow", "GET");
    return res.status(405).json({ demo: true, error: "Method not allowed" });
  }

  const apiKey = process.env.COINGECKO_DEMO_API_KEY;
  if (!apiKey) {
    return res.status(503).json({
      demo: true,
      code: "MARKET_PROVIDER_NOT_CONFIGURED",
      message: "Le flux public doit être configuré côté serveur."
    });
  }

  try {
    const params = new URLSearchParams({
      vs_currency: "usd",
      ids: ASSETS.map((asset) => asset.id).join(","),
      order: "market_cap_desc",
      per_page: "100",
      page: "1",
      sparkline: "false",
      price_change_percentage: "24h"
    });

    const [rows, fx] = await Promise.all([
      fetchJson(
        "https://api.coingecko.com/api/v3/coins/markets?" + params.toString(),
        { "x-cg-demo-api-key": apiKey }
      ),
      fetchJson("https://api.frankfurter.dev/v2/rate/USD/MGA")
    ]);

    if (!Array.isArray(rows) || !rows.length || !fx || !(Number(fx.rate) > 0)) {
      throw new Error("Les sources ont retourné des données incomplètes.");
    }

    const byId = new Map(rows.map((row) => [row.id, row]));
    const fxRate = Number(fx.rate);
    const assets = ASSETS.map((meta) => {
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
        price_mga: current * fxRate,
        change_24h: Number(row.price_change_percentage_24h || 0),
        high_24h: Number(row.high_24h || current) * fxRate,
        low_24h: Number(row.low_24h || current) * fxRate,
        volume_24h_mga: Number(row.total_volume || 0) * fxRate,
        market_cap_mga: Number(row.market_cap || 0) * fxRate,
        price_usd: current,
        last_updated: row.last_updated || null
      };
    });

    const dates = rows.map((row) => row.last_updated ? Date.parse(row.last_updated) : 0)
      .filter((value) => Number.isFinite(value) && value > 0);

    return res.status(200).json({
      demo: false,
      assets,
      usdMgaRate: fxRate,
      fxDate: fx.date || null,
      cryptoUpdatedAt: dates.length ? new Date(Math.max(...dates)).toISOString() : null,
      fetchedAt: new Date().toISOString(),
      sources: { crypto: "CoinGecko", fx: "Frankfurter" }
    });
  } catch (error) {
    // Do not leak provider details, API credentials or stack traces to public visitors.
    return res.status(502).json({
      demo: true,
      code: "MARKET_SOURCE_UNAVAILABLE",
      message: "Les cours publics sont temporairement indisponibles."
    });
  }
};
