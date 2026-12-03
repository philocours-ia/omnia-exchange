const FALLBACK_ASSETS = [
  { symbol: "BTC", name: "Bitcoin", price_mga: 421500000, change_24h: 2.84, high_24h: 426100000, low_24h: 409800000, volume_24h: 18420, color: "#f7931a", icon: "₿" },
  { symbol: "ETH", name: "Ethereum", price_mga: 14280000, change_24h: 1.26, high_24h: 14610000, low_24h: 13970000, volume_24h: 9840, color: "#a9a9ff", icon: "◆" },
  { symbol: "USDT", name: "Tether", price_mga: 4620, change_24h: -0.18, high_24h: 4650, low_24h: 4590, volume_24h: 32500, color: "#26a17b", icon: "₮" },
  { symbol: "SOL", name: "Solana", price_mga: 965000, change_24h: 4.12, high_24h: 988000, low_24h: 921000, volume_24h: 7210, color: "#9b82ff", icon: "◎" },
  { symbol: "BNB", name: "BNB", price_mga: 2840000, change_24h: -0.74, high_24h: 2910000, low_24h: 2805000, volume_24h: 2960, color: "#f3ba2f", icon: "◆" },
  { symbol: "ADA", name: "Cardano", price_mga: 2180, change_24h: 0.92, high_24h: 2240, low_24h: 2120, volume_24h: 1180, color: "#3b82f6", icon: "₳" }
];

let marketAssets = FALLBACK_ASSETS;
let marketIsLive = false;
let assetCatalogueLive = false;
let assetPage = 1;
let assetQuery = "";
let assetLoadRequest = 0;
let assetSearchTimer = null;
let converterSearchTimer = null;
let historySearchTimer = null;
let assetSort = "ranked";
const converterAssetCache = new Map();
const historyAssetCache = new Map();
let toastTimer;
const ASSET_PAGE_SIZE = 100;

function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}

function safeColor(value) {
  return /^#[0-9a-f]{6}$/i.test(String(value || "")) ? value : "#777777";
}

const formatMGA = (value, compact = false) => {
  if (value == null || value === "" || !Number.isFinite(Number(value))) return "—";
  const n = Number(value);
  if (compact && n >= 1000000000) return (n / 1000000000).toLocaleString("fr-FR", { maximumFractionDigits: 2 }) + " Md Ar";
  if (compact && n >= 1000000) return (n / 1000000).toLocaleString("fr-FR", { maximumFractionDigits: 2 }) + " M Ar";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: n < 100 ? 4 : 0 }).format(n) + " Ar";
};

const signedPercent = (value) => {
  if (value == null || value === "" || !Number.isFinite(Number(value))) return "—";
  const number = Number(value);
  return (number >= 0 ? "+" : "") + number.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " %";
};
const priceClass = (value) => Number(value) >= 0 ? "positive" : "negative";

function renderTicker(assets) {
  const track = document.getElementById("tickerTrack");
  const doubled = assets.concat(assets);
  track.innerHTML = doubled.map((asset) =>
    '<span class="ticker-item"><strong>' + escapeHtml(asset.symbol) + '</strong><span>' +
    formatMGA(asset.price_mga, true) + '</span><small class="' + priceClass(asset.change_24h) + '">' +
    signedPercent(asset.change_24h) + '</small></span>'
  ).join("");
}

function renderHighlights(assets) {
  const symbols = ["BTC", "ETH", "USDT"];
  document.getElementById("marketHighlights").innerHTML = symbols.map((symbol) => {
    const asset = assets.find((item) => item.symbol === symbol);
    if (!asset) return "";
    const color = safeColor(asset.color);
    return '<article class="stat-card"><div class="stat-card-top">' +
      '<span class="stat-card-name"><span class="stat-mini-icon" style="color:' + color + ';background:' + color + '20">' +
      escapeHtml(asset.icon) + '</span>' + escapeHtml(asset.name) + ' <span style="color:#777">' + escapeHtml(asset.symbol) + '</span></span>' +
      '<span class="' + priceClass(asset.change_24h) + '">' + signedPercent(asset.change_24h) + '</span></div>' +
      '<div class="stat-price">' + formatMGA(asset.price_mga) + ' <small>/ ' + escapeHtml(asset.symbol) + '</small></div>' +
      '<div class="stat-bottom"><span>Valeur indicative</span><span>' + (marketIsLive ? '24 h · CoinGecko' : '24 h · démo') + '</span></div></article>';
  }).join("");
}

function renderWatchlist(assets) {
  document.getElementById("watchlistItems").innerHTML = assets.slice(0, 4).map((asset) =>
    '<div class="watchlist-row"><div class="watchlist-asset">' +
    '<span class="mini-coin" style="background:' + safeColor(asset.color) + '">' + escapeHtml(asset.icon) + '</span>' +
    '<span><strong>' + escapeHtml(asset.name) + '</strong><small>' + escapeHtml(asset.symbol) + ' / MGA</small></span></div>' +
    '<div class="watchlist-price"><strong>' + formatMGA(asset.price_mga, true) + '</strong>' +
    '<small class="' + priceClass(asset.change_24h) + '">' + signedPercent(asset.change_24h) + '</small></div></div>'
  ).join("");
}

function renderTable(assets) {
  const rows = document.getElementById("assetRows");
  if (!assets.length) {
    rows.innerHTML = '<tr><td colspan="7" class="empty-state">Aucun actif ne correspond à cette recherche.</td></tr>';
    return;
  }
  rows.innerHTML = assets.map((asset) => {
    const volume = assetCatalogueLive && asset.volume_24h_mga != null
      ? formatMGA(asset.volume_24h_mga, true)
      : "—";
    const cap = assetCatalogueLive && asset.market_cap_mga != null
      ? formatMGA(asset.market_cap_mga, true)
      : "—";
    const rank = asset.market_cap_rank ? '<span class="asset-rank">Rang #' + escapeHtml(asset.market_cap_rank) + '</span>' : "";
    const quoteStatus = asset.quote_status === "stale" ? '<em class="asset-quote-status">Cours périmé</em>'
      : asset.quote_status === "unverified" ? '<em class="asset-quote-status">Cours non vérifié</em>' : "";
    return '<tr><td><div class="table-asset"><span class="mini-coin" style="background:' + safeColor(asset.color) + '">' + escapeHtml(asset.icon || (asset.name || "?").slice(0, 1)) +
      '</span><span class="asset-title"><strong>' + escapeHtml(asset.name) + '</strong><small>' + escapeHtml(asset.symbol) + ' ' + rank + ' ' + quoteStatus + '</small></span></div></td>'
      '<td><strong>' + formatMGA(asset.price_mga) + '</strong></td>' +
      '<td class="' + priceClass(asset.change_24h) + '">' + signedPercent(asset.change_24h) + '</td>' +
      '<td>' + formatMGA(asset.high_24h) + '</td><td>' + formatMGA(asset.low_24h) + '</td>' +
      '<td>' + volume + '</td><td>' + cap + '</td></tr>';
  }).join("");
}

function updateConverterOptions(assets) {
  const select = document.getElementById("cryptoSelect");
  if (!select || !assets.length) return;
  const current = select.value;
  assets.forEach((asset) => { if (asset.id) converterAssetCache.set(asset.id, asset); });
  const combined = new Map(assets.map((asset) => [asset.id || asset.symbol, asset]));
  converterAssetCache.forEach((asset, id) => combined.set(id, asset));
  const options = Array.from(combined.values());
  select.innerHTML = options.map((asset) =>
    '<option value="' + escapeHtml(asset.id || asset.symbol) + '">' +
    escapeHtml(asset.symbol) + ' — ' + escapeHtml(asset.name) + '</option>'
  ).join("");
  const preserved = options.find((asset) => (asset.id || asset.symbol) === current);
  const preferred = options.find((asset) => asset.symbol === "USDT") || options[0];
  select.value = preserved ? current : (preferred.id || preferred.symbol);
  updateConverter();
}

function updateHistoryOptions(assets) {
  const select = document.getElementById("historyCoin");
  if (!select || !assets.length) return;
  const current = select.value;
  assets.forEach((asset) => { if (asset.id) historyAssetCache.set(asset.id, asset); });
  const combined = new Map(assets.map((asset) => [asset.id, asset]));
  historyAssetCache.forEach((asset, id) => combined.set(id, asset));
  const options = Array.from(combined.values());
  select.innerHTML = options.map((asset) =>
    '<option value="' + escapeHtml(asset.id) + '">' +
    escapeHtml(asset.name) + ' (' + escapeHtml(asset.symbol) + ')</option>'
  ).join("");
  const preserved = options.find((asset) => asset.id === current);
  select.value = preserved ? current : options[0].id;
}

function updateAssetPagination(payload, query, sort) {
  const summary = document.getElementById("assetResultSummary");
  const pageLabel = document.getElementById("assetPageLabel");
  const previous = document.getElementById("assetPrev");
  const next = document.getElementById("assetNext");
  const refresh = document.getElementById("assetRefresh");
  if (summary) {
    summary.textContent = query
      ? (payload.count || 0) + " résultat(s) · recherche CoinGecko"
      : sort === "ranked"
        ? (payload.count || 0) + " actifs classés par capitalisation · CoinGecko"
        : (payload.count || 0) + " actifs affichés sur " + (payload.total || "—") + " · catalogue complet CoinGecko";
  }
  if (pageLabel) pageLabel.textContent = query ? "Recherche" : (sort === "ranked" ? "Classement · " : "Catalogue · ") + "Page " + payload.page;
  if (previous) previous.disabled = Boolean(query) || payload.page <= 1;
  if (next) next.disabled = Boolean(query) || !payload.has_more;
  if (refresh) refresh.disabled = false;
}

async function loadAssetCatalogue(page = 1, query = "", sort = assetSort) {
  const requestId = ++assetLoadRequest;
  const rows = document.getElementById("assetRows");
  const summary = document.getElementById("assetResultSummary");
  const previous = document.getElementById("assetPrev");
  const next = document.getElementById("assetNext");
  const refresh = document.getElementById("assetRefresh");
  rows.innerHTML = '<tr><td colspan="7" class="empty-state">Chargement du catalogue CoinGecko…</td></tr>';
  if (summary) summary.textContent = "Actualisation du catalogue…";
  if (previous) previous.disabled = true;
  if (next) next.disabled = true;
  if (refresh) refresh.disabled = true;

  try {
    const params = new URLSearchParams({ page: String(page), per_page: String(ASSET_PAGE_SIZE), sort: sort });
    if (query) params.set("q", query);
    const response = await fetch("/api/assets?" + params.toString(), {
      headers: { Accept: "application/json" },
      cache: "no-store"
    });
    const payload = await response.json();
    if (!response.ok) {
      const detail = payload && payload.detail;
      throw new Error(typeof detail === "string" ? detail : "Le catalogue est momentanément indisponible.");
    }
    if (requestId !== assetLoadRequest) return;
    const items = Array.isArray(payload.items) ? payload.items : [];
    assetPage = payload.page || page;
    assetQuery = query;
    assetSort = sort;
    assetCatalogueLive = true;
    marketAssets = items;
    renderTable(items);
    updateConverterOptions(items);
    updateHistoryOptions(items);
    updateAssetPagination(payload, query, sort);
    const footnote = document.getElementById("marketFootnote");
    if (footnote) {
      footnote.textContent = "Source : CoinGecko · " + (query ? "recherche dans le catalogue" : sort === "ranked" ? "classement par capitalisation; cours de plus d'une heure masqués" : "répertoire complet A–Z des cryptomonnaies actives; cours absents indiqués par —") +
        (payload.fx_date ? " · Taux USD/MGA de référence : " + payload.fx_date + " (" + (payload.fx_provider || "source non précisée") + ")" : " · Conversion MGA temporairement indisponible") +
        ". Les données sont informatives et ne constituent pas des prix d'exécution.";
    }
  } catch (error) {
    if (requestId !== assetLoadRequest) return;
    assetCatalogueLive = false;
    rows.innerHTML = '<tr><td colspan="7" class="empty-state">' + escapeHtml(error.message || "Le catalogue est indisponible.") + '</td></tr>';
    if (summary) summary.textContent = "Catalogue indisponible · réessayez dans quelques instants";
    if (previous) previous.disabled = true;
    if (next) next.disabled = true;
    if (refresh) refresh.disabled = false;
  }
}

function renderHeroPrice(assets) {
  const btc = assets.find((asset) => asset.symbol === "BTC");
  if (!btc) return;
  const heroPrice = document.getElementById("heroBtcPrice");
  if (heroPrice) heroPrice.innerHTML = new Intl.NumberFormat("fr-FR").format(btc.price_mga) + ' <small>Ar</small>';
  const heroChange = document.getElementById("heroBtcChange");
  if (heroChange) {
    heroChange.textContent = (Number(btc.change_24h) >= 0 ? "↗ " : "↘ ") + signedPercent(btc.change_24h);
    heroChange.className = priceClass(btc.change_24h);
  }
  const chartPrice = document.getElementById("chartAssetPrice");
  if (chartPrice) chartPrice.textContent = formatMGA(btc.price_mga);
  const chartChange = document.getElementById("chartAssetChange");
  if (chartChange) {
    chartChange.textContent = signedPercent(btc.change_24h);
    chartChange.className = priceClass(btc.change_24h);
  }
}

function drawLineChart(canvas, points, options = {}) {
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(1, Math.floor(rect.width));
  const height = Math.max(1, Math.floor(rect.height));
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(ratio, ratio);
  ctx.clearRect(0, 0, width, height);

  const pad = options.spark ? 3 : 12;
  const min = Math.min.apply(null, points);
  const max = Math.max.apply(null, points);
  const range = max - min || 1;
  const coords = points.map((point, index) => ({
    x: pad + (index / (points.length - 1)) * (width - pad * 2),
    y: height - pad - ((point - min) / range) * (height - pad * 2)
  }));

  if (!options.spark) {
    ctx.strokeStyle = "rgba(255,255,255,.055)";
    ctx.lineWidth = 1;
    for (let i = 1; i <= 4; i += 1) {
      const y = (height / 5) * i;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke();
    }
  }

  const gradient = ctx.createLinearGradient(0, 0, 0, height);
  gradient.addColorStop(0, "rgba(239,48,55,.25)");
  gradient.addColorStop(1, "rgba(239,48,55,0)");
  ctx.beginPath();
  coords.forEach((point, index) => index === 0 ? ctx.moveTo(point.x, point.y) : ctx.lineTo(point.x, point.y));
  if (!options.spark) {
    ctx.lineTo(coords[coords.length - 1].x, height);
    ctx.lineTo(coords[0].x, height);
    ctx.closePath(); ctx.fillStyle = gradient; ctx.fill();
  }
  ctx.beginPath();
  coords.forEach((point, index) => index === 0 ? ctx.moveTo(point.x, point.y) : ctx.lineTo(point.x, point.y));
  ctx.strokeStyle = "#f04a45";
  ctx.lineWidth = options.spark ? 2 : 2.2;
  ctx.shadowColor = "rgba(239,48,55,.35)";
  ctx.shadowBlur = options.spark ? 7 : 10;
  ctx.stroke();
  ctx.shadowBlur = 0;
}

function drawCharts() {
  const mainPoints = [42,39,43,40,47,44,52,48,54,51,59,56,62,60,66,63,70,68,74,72,78,75,84,81,88,86,91,89,95];
  const sparkPoints = [22,20,25,23,31,29,33,30,37,34,42,39,44,41,48,46,54,51,57,55,63,60,68,65,73];
  drawLineChart(document.getElementById("marketChart"), mainPoints);
  drawLineChart(document.getElementById("heroSparkline"), sparkPoints, { spark: true });
}

function updateConverter() {
  const amount = Number(document.getElementById("mgaAmount").value);
  const selected = document.getElementById("cryptoSelect").value;
  const asset = marketAssets.find((item) => (item.id || item.symbol) === selected || item.symbol === selected)
    || converterAssetCache.get(selected);
  const priceMga = asset ? Number(asset.price_mga) : NaN;
  const output = document.getElementById("cryptoAmount");
  const rate = document.getElementById("conversionRate");
  if (!asset || !Number.isFinite(amount) || amount < 0 || !Number.isFinite(priceMga) || priceMga <= 0) {
    output.textContent = "—";
    rate.textContent = "Données de conversion indisponibles.";
    return;
  }
  output.textContent = (amount / priceMga).toLocaleString("fr-FR", { maximumFractionDigits: 8 });
  rate.textContent = "1 " + asset.symbol + " ≈ " + formatMGA(priceMga) + (marketIsLive ? " · équivalence indicative" : " · valeur fictive de démonstration");
}

function showToast(message) {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.classList.add("visible");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.remove("visible"), 3200);
}

function setupDialog() {
  const dialog = document.getElementById("authDialog");
  document.querySelectorAll("[data-open-auth]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.preventDefault();
      const kind = button.dataset.openAuth;
      document.getElementById("authTitle").innerHTML = kind === "signup"
        ? "L'inscription OMNIA<br><span class='text-red'>se prépare.</span>"
        : "Votre espace OMNIA<br><span class='text-red'>se prépare.</span>";
      if (typeof dialog.showModal === "function") dialog.showModal();
      else showToast("Cette fenêtre de démonstration n'est pas prise en charge par votre navigateur.");
    });
  });
  document.getElementById("dialogOk").addEventListener("click", () => {
    dialog.close();
    showToast("Merci d'avoir découvert l'aperçu OMNIA.");
  });
}

function setupMobileMenu() {
  const toggle = document.getElementById("mobileMenuToggle");
  const nav = document.getElementById("mainNav");
  toggle.addEventListener("click", () => {
    const isOpen = nav.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(isOpen));
  });
  nav.querySelectorAll("a").forEach((link) => link.addEventListener("click", () => {
    nav.classList.remove("open");
    toggle.setAttribute("aria-expanded", "false");
  }));
}

function setupEmbers() {
  const canvas = document.getElementById("emberCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  let width = 0;
  let height = 0;
  let particles = [];
  const resize = () => {
    width = canvas.width = window.innerWidth;
    height = canvas.height = window.innerHeight;
    particles = Array.from({ length: Math.min(45, Math.floor(width / 28)) }, () => createParticle(true));
  };
  const createParticle = (randomY = false) => ({
    x: Math.random() * width,
    y: randomY ? Math.random() * height : height + 8,
    radius: Math.random() * 1.7 + .4,
    speed: Math.random() * .34 + .12,
    drift: (Math.random() - .5) * .38,
    alpha: Math.random() * .45 + .12
  });
  const frame = () => {
    ctx.clearRect(0, 0, width, height);
    particles.forEach((particle, index) => {
      particle.y -= particle.speed;
      particle.x += particle.drift + Math.sin((particle.y + index) / 48) * .16;
      if (particle.y < -8) particles[index] = createParticle();
      ctx.beginPath();
      ctx.fillStyle = "rgba(255, " + (90 + Math.floor(particle.alpha * 80)) + ", 54, " + particle.alpha + ")";
      ctx.shadowColor = "rgba(255,65,40,.6)";
      ctx.shadowBlur = 8;
      ctx.arc(particle.x, particle.y, particle.radius, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.shadowBlur = 0;
    window.requestAnimationFrame(frame);
  };
  resize();
  window.addEventListener("resize", resize);
  frame();
}

function renderNews(articles) {
  const grid = document.getElementById("newsGrid");
  const classes = ["art-one", "art-two", "art-three"];
  const symbols = ["◈", "✦", "⌁"];
  grid.innerHTML = articles.map((article, index) =>
    '<article class="news-card"><div class="news-art ' + classes[index % classes.length] + '">' +
    '<span>0' + (index + 1) + ' / ' + escapeHtml(article.tag || "EXEMPLE") + '</span><b>' + symbols[index % symbols.length] +
    '</b></div><div class="news-content"><span class="news-category">' + escapeHtml(article.category) + '</span>' +
    '<h3>' + escapeHtml(article.title) + '</h3><p>' + escapeHtml(article.summary) + '</p><span class="news-source">' +
    escapeHtml(article.source) + ' · ' + escapeHtml(article.date) + '</span></div></article>'
  ).join("");
}

function setMarketStatus(isLive, payload) {
  const status = document.getElementById("marketStatus");
  const updated = document.getElementById("marketUpdated");
  const indicator = document.getElementById("marketIndicator");
  const ribbon = document.querySelector(".demo-ribbon");
  const tickerMode = document.getElementById("tickerMode");
  const footnote = document.getElementById("marketFootnote");

  indicator.classList.toggle("demo", !isLive);
  if (isLive && payload) {
    status.textContent = "Cours indicatifs · sources publiques";
    const cryptoTime = payload.cryptoUpdatedAt
      ? new Date(payload.cryptoUpdatedAt).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })
      : "heure indisponible";
    updated.textContent = "Crypto " + cryptoTime + " · USD/MGA " + (payload.fxDate || "date source inconnue");
    ribbon.textContent = "COURS PUBLICS INDICATIFS · ACTUALITÉS D’EXEMPLE · AUCUNE TRANSACTION";
    tickerMode.textContent = "SOURCES PUBLIQUES";
    footnote.innerHTML = 'Cours crypto fournis par <a href="https://www.coingecko.com/en/api" target="_blank" rel="noopener noreferrer">CoinGecko</a> et convertis avec le taux de référence USD/MGA de <a href="https://frankfurter.dev/" target="_blank" rel="noopener noreferrer">Frankfurter</a> (' + escapeHtml(payload.fxDate || "date non fournie") + '). Valeurs indicatives : ce ne sont pas des prix d’achat ou de vente proposés par OMNIA.';
  } else {
    status.textContent = "Données fictives de démonstration";
    updated.textContent = "Flux public indisponible · mode aperçu";
    ribbon.textContent = "MODE APERÇU · VALEURS FICTIVES · AUCUNE TRANSACTION RÉELLE";
    tickerMode.textContent = "EXEMPLE";
    footnote.textContent = "Les valeurs affichées sont fictives. Les sources publiques ne sont pas disponibles pour le moment. Aucun cours d’achat ou de vente n’est proposé.";
  }
}

async function loadDemoData() {
  try {
    if (!window.OmniaPublicMarket || typeof window.OmniaPublicMarket.load !== "function") {
      throw new Error("Module de données de marché indisponible.");
    }
    const payload = await window.OmniaPublicMarket.load();
    if (!payload || payload.demo !== false || !Array.isArray(payload.assets) || !payload.assets.length) {
      throw new Error("Réponse de marché invalide.");
    }
    marketAssets = payload.assets;
    marketIsLive = true;
    setMarketStatus(true, payload);
  } catch (error) {
    marketAssets = FALLBACK_ASSETS;
    marketIsLive = false;
    setMarketStatus(false, null);
  }

  renderTicker(marketAssets);
  renderHighlights(marketAssets);
  renderWatchlist(marketAssets);
  renderTable(marketAssets);
  renderHeroPrice(marketAssets);
  updateConverter();
  drawCharts();
  loadAssetCatalogue(1, "", assetSort);
}

function init() {
  document.getElementById("currentYear").textContent = new Date().getFullYear();
  document.getElementById("assetSearch").addEventListener("input", (event) => {
    const query = event.target.value.trim();
    window.clearTimeout(assetSearchTimer);
    if (query.length === 1) {
      const summary = document.getElementById("assetResultSummary");
      if (summary) summary.textContent = "Saisissez au moins deux caractères pour rechercher dans CoinGecko.";
      return;
    }
    assetSearchTimer = window.setTimeout(() => loadAssetCatalogue(1, query, assetSort), query ? 400 : 0);
  });
  document.querySelectorAll("[data-asset-sort]").forEach((button) => {
    button.addEventListener("click", () => {
      assetSort = button.dataset.assetSort === "name" ? "name" : "ranked";
      const search = document.getElementById("assetSearch");
      if (search) search.value = "";
      assetQuery = "";
      document.querySelectorAll("[data-asset-sort]").forEach((item) => {
        const active = item === button;
        item.classList.toggle("is-active", active);
        item.setAttribute("aria-pressed", String(active));
      });
      loadAssetCatalogue(1, "", assetSort);
    });
  });
  document.getElementById("assetPrev").addEventListener("click", () => {
    if (assetPage > 1 && !assetQuery) loadAssetCatalogue(assetPage - 1, "");
  });
  document.getElementById("assetNext").addEventListener("click", () => {
    if (!assetQuery) loadAssetCatalogue(assetPage + 1, "");
  });
  document.getElementById("assetRefresh").addEventListener("click", () => {
    loadAssetCatalogue(assetQuery ? 1 : assetPage, assetQuery, assetSort);
  });
  document.getElementById("mgaAmount").addEventListener("input", updateConverter);
  document.getElementById("cryptoSelect").addEventListener("change", updateConverter);
  async function searchAssetsForControl(query, selectId) {
    const clean = query.trim();
    if (clean.length < 2) return;
    const inputId = selectId === "cryptoSelect" ? "cryptoSearch" : "historyAssetSearch";
    const input = document.getElementById(inputId);
    if (!input) return;
    const statusBefore = input.dataset.lastQuery || "";
    if (statusBefore === clean) return;
    input.dataset.lastQuery = clean;
    try {
      const response = await fetch("/api/assets?q=" + encodeURIComponent(clean), {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      const payload = await response.json();
      if (!response.ok) throw new Error("Recherche CoinGecko indisponible.");
      const items = Array.isArray(payload.items) ? payload.items : [];
      const select = document.getElementById(selectId);
      if (!select) return;
      const previous = select.value;
      select.replaceChildren();
      items.forEach((asset) => {
        const option = document.createElement("option");
        option.value = selectId === "cryptoSelect" ? asset.id : asset.id;
        option.textContent = asset.symbol + " — " + asset.name;
        select.appendChild(option);
      });
      if (!items.length) {
        if (selectId === "cryptoSelect") {
          document.getElementById("conversionRate").textContent = "Aucun actif correspondant.";
          document.getElementById("cryptoAmount").textContent = "—";
        }
        return;
      }
      if (selectId === "cryptoSelect") {
        items.forEach((asset) => converterAssetCache.set(asset.id, asset));
      } else {
        items.forEach((asset) => historyAssetCache.set(asset.id, asset));
      }
      const combined = new Map(items.map((asset) => [asset.id, asset]));
      const stored = selectId === "cryptoSelect" ? converterAssetCache : historyAssetCache;
      stored.forEach((asset, id) => combined.set(id, asset));
      const options = Array.from(combined.values());
      select.replaceChildren();
      options.forEach((asset) => {
        const option = document.createElement("option");
        option.value = asset.id;
        option.textContent = asset.symbol + " — " + asset.name;
        select.appendChild(option);
      });
      select.value = options.some((asset) => asset.id === previous) ? previous : items[0].id;
      if (selectId === "cryptoSelect") updateConverter();
    } catch (error) {
      input.dataset.lastQuery = "";
      showToast(error.message || "La recherche n'a pas abouti.");
    }
  }

  function bindCatalogueSelectorSearch(inputId, selectId, timerName) {
    const input = document.getElementById(inputId);
    if (!input) return;
    input.addEventListener("input", () => {
      window.clearTimeout(window[timerName]);
      const query = input.value.trim();
      if (query.length < 2) {
        input.dataset.lastQuery = "";
        return;
      }
      window[timerName] = window.setTimeout(() => searchAssetsForControl(query, selectId), 350);
    });
  }

  bindCatalogueSelectorSearch("cryptoSearch", "cryptoSelect", "converterSearchTimer");
  bindCatalogueSelectorSearch("historyAssetSearch", "historyCoin", "historySearchTimer");
  setupDialog();
  setupMobileMenu();
  setupEmbers();
  loadDemoData();
  // Refresh the visible market page periodically so newly listed/ranked assets are discovered automatically.
  window.setInterval(() => {
    if (!assetQuery) loadAssetCatalogue(assetPage, "", assetSort);
  }, 5 * 60 * 1000);
  window.addEventListener("resize", () => window.requestAnimationFrame(drawCharts));
}

document.addEventListener("DOMContentLoaded", init);
