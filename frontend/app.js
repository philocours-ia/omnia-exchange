const FALLBACK_ASSETS = [
  { symbol: "BTC", name: "Bitcoin", price_mga: 421500000, change_24h: 2.84, high_24h: 426100000, low_24h: 409800000, volume_24h: 18420, color: "#f7931a", icon: "₿" },
  { symbol: "ETH", name: "Ethereum", price_mga: 14280000, change_24h: 1.26, high_24h: 14610000, low_24h: 13970000, volume_24h: 9840, color: "#a9a9ff", icon: "◆" },
  { symbol: "USDT", name: "Tether", price_mga: 4620, change_24h: -0.18, high_24h: 4650, low_24h: 4590, volume_24h: 32500, color: "#26a17b", icon: "₮" },
  { symbol: "SOL", name: "Solana", price_mga: 965000, change_24h: 4.12, high_24h: 988000, low_24h: 921000, volume_24h: 7210, color: "#9b82ff", icon: "◎" },
  { symbol: "BNB", name: "BNB", price_mga: 2840000, change_24h: -0.74, high_24h: 2910000, low_24h: 2805000, volume_24h: 2960, color: "#f3ba2f", icon: "◆" },
  { symbol: "ADA", name: "Cardano", price_mga: 2180, change_24h: 0.92, high_24h: 2240, low_24h: 2120, volume_24h: 1180, color: "#3b82f6", icon: "₳" }
];

let marketAssets = FALLBACK_ASSETS;
let toastTimer;

const formatMGA = (value, compact = false) => {
  if (!Number.isFinite(Number(value))) return "—";
  const n = Number(value);
  if (compact && n >= 1000000000) return (n / 1000000000).toLocaleString("fr-FR", { maximumFractionDigits: 2 }) + " Md Ar";
  if (compact && n >= 1000000) return (n / 1000000).toLocaleString("fr-FR", { maximumFractionDigits: 2 }) + " M Ar";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: n < 100 ? 4 : 0 }).format(n) + " Ar";
};

const signedPercent = (value) => {
  const number = Number(value);
  return (number >= 0 ? "+" : "") + number.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " %";
};
const priceClass = (value) => Number(value) >= 0 ? "positive" : "negative";

function renderTicker(assets) {
  const track = document.getElementById("tickerTrack");
  const doubled = assets.concat(assets);
  track.innerHTML = doubled.map((asset) =>
    '<span class="ticker-item"><strong>' + asset.symbol + '</strong><span>' +
    formatMGA(asset.price_mga, true) + '</span><small class="' + priceClass(asset.change_24h) + '">' +
    signedPercent(asset.change_24h) + '</small></span>'
  ).join("");
}

function renderHighlights(assets) {
  const symbols = ["BTC", "ETH", "USDT"];
  document.getElementById("marketHighlights").innerHTML = symbols.map((symbol) => {
    const asset = assets.find((item) => item.symbol === symbol);
    if (!asset) return "";
    return '<article class="stat-card"><div class="stat-card-top">' +
      '<span class="stat-card-name"><span class="stat-mini-icon" style="color:' + asset.color + ';background:' + asset.color + '20">' +
      asset.icon + '</span>' + asset.name + ' <span style="color:#777">' + asset.symbol + '</span></span>' +
      '<span class="' + priceClass(asset.change_24h) + '">' + signedPercent(asset.change_24h) + '</span></div>' +
      '<div class="stat-price">' + formatMGA(asset.price_mga) + ' <small>/ ' + asset.symbol + '</small></div>' +
      '<div class="stat-bottom"><span>Valeur indicative</span><span>24 h · démo</span></div></article>';
  }).join("");
}

function renderWatchlist(assets) {
  document.getElementById("watchlistItems").innerHTML = assets.slice(0, 4).map((asset) =>
    '<div class="watchlist-row"><div class="watchlist-asset">' +
    '<span class="mini-coin" style="background:' + asset.color + '">' + asset.icon + '</span>' +
    '<span><strong>' + asset.name + '</strong><small>' + asset.symbol + ' / MGA</small></span></div>' +
    '<div class="watchlist-price"><strong>' + formatMGA(asset.price_mga, true) + '</strong>' +
    '<small class="' + priceClass(asset.change_24h) + '">' + signedPercent(asset.change_24h) + '</small></div></div>'
  ).join("");
}

function renderTable(assets) {
  const rows = document.getElementById("assetRows");
  const query = (document.getElementById("assetSearch").value || "").trim().toLowerCase();
  const filtered = assets.filter((asset) => (asset.symbol + " " + asset.name).toLowerCase().includes(query));
  if (!filtered.length) {
    rows.innerHTML = '<tr><td colspan="6" class="empty-state">Aucun actif ne correspond à cette recherche.</td></tr>';
    return;
  }
  rows.innerHTML = filtered.map((asset) =>
    '<tr><td><div class="table-asset"><span class="mini-coin" style="background:' + asset.color + '">' + asset.icon +
    '</span><span class="asset-title"><strong>' + asset.name + '</strong><small>' + asset.symbol + '</small></span></div></td>' +
    '<td><strong>' + formatMGA(asset.price_mga) + '</strong></td>' +
    '<td class="' + priceClass(asset.change_24h) + '">' + signedPercent(asset.change_24h) + '</td>' +
    '<td>' + formatMGA(asset.high_24h) + '</td><td>' + formatMGA(asset.low_24h) + '</td>' +
    '<td>' + Number(asset.volume_24h).toLocaleString("fr-FR") + ' <span class="muted">' + asset.symbol + '</span></td></tr>'
  ).join("");
}

function renderHeroPrice(assets) {
  const btc = assets.find((asset) => asset.symbol === "BTC");
  if (!btc) return;
  document.getElementById("heroBtcPrice").innerHTML =
    new Intl.NumberFormat("fr-FR").format(btc.price_mga) + ' <small>Ar</small>';
  const change = document.getElementById("heroBtcChange");
  change.textContent = (Number(btc.change_24h) >= 0 ? "↗ " : "↘ ") + signedPercent(btc.change_24h);
  change.className = priceClass(btc.change_24h);
  document.getElementById("chartAssetPrice").textContent = formatMGA(btc.price_mga);
  const chartChange = document.getElementById("chartAssetChange");
  chartChange.textContent = signedPercent(btc.change_24h);
  chartChange.className = priceClass(btc.change_24h);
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
  const asset = marketAssets.find((item) => item.symbol === selected);
  const output = document.getElementById("cryptoAmount");
  const rate = document.getElementById("conversionRate");
  if (!asset || !Number.isFinite(amount) || amount < 0) {
    output.textContent = "—";
    rate.textContent = "Saisissez un montant valide.";
    return;
  }
  output.textContent = (amount / Number(asset.price_mga)).toLocaleString("fr-FR", { maximumFractionDigits: 8 });
  rate.textContent = "1 " + asset.symbol + " ≈ " + formatMGA(asset.price_mga) + " · valeur fictive de démonstration";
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
  const ctx = canvas.getContext("2d");
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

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
    '<span>0' + (index + 1) + ' / ' + (article.tag || "EXEMPLE") + '</span><b>' + symbols[index % symbols.length] +
    '</b></div><div class="news-content"><span class="news-category">' + article.category + '</span>' +
    '<h3>' + article.title + '</h3><p>' + article.summary + '</p><span class="news-source">' +
    article.source + ' · ' + article.date + '</span></div></article>'
  ).join("");
}

async function loadDemoData() {
  try {
    const responses = await Promise.all([
      fetch("/api/market", { headers: { Accept: "application/json" } }),
      fetch("/api/news", { headers: { Accept: "application/json" } })
    ]);
    const marketResponse = responses[0];
    const newsResponse = responses[1];

    if (marketResponse.ok) {
      const payload = await marketResponse.json();
      if (payload.demo === true && Array.isArray(payload.assets)) marketAssets = payload.assets;
      const updated = payload.updated_at ? new Date(payload.updated_at) : new Date();
      document.getElementById("marketUpdated").textContent =
        "Exemple mis à jour : " + updated.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
    }
    if (newsResponse.ok) {
      const payload = await newsResponse.json();
      if (payload.demo === true && Array.isArray(payload.articles)) renderNews(payload.articles);
    }
  } catch (error) {
    document.getElementById("marketUpdated").textContent = "Données locales de démonstration";
  }

  renderTicker(marketAssets);
  renderHighlights(marketAssets);
  renderWatchlist(marketAssets);
  renderTable(marketAssets);
  renderHeroPrice(marketAssets);
  updateConverter();
  drawCharts();
}

function init() {
  document.getElementById("currentYear").textContent = new Date().getFullYear();
  document.getElementById("assetSearch").addEventListener("input", () => renderTable(marketAssets));
  document.getElementById("mgaAmount").addEventListener("input", updateConverter);
  document.getElementById("cryptoSelect").addEventListener("change", updateConverter);
  setupDialog();
  setupMobileMenu();
  setupEmbers();
  loadDemoData();
  window.addEventListener("resize", () => window.requestAnimationFrame(drawCharts));
}

document.addEventListener("DOMContentLoaded", init);
