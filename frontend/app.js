let marketAssets = [];
let marketChartPoints = [];
let marketIsLive = false;
let marketProvider = "CoinMarketCap";
let catalogueProvider = "CoinMarketCap";
let assetCatalogueLive = false;
let assetPage = 1;
let assetQuery = "";
let assetLoadRequest = 0;
let assetSearchTimer = null;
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
  if (!assets.length) {
    track.innerHTML = '<span class="ticker-item">CoinMarketCap temporairement indisponible</span>';
    return;
  }
  const doubled = assets.concat(assets);
  track.innerHTML = doubled.map((asset) =>
    '<span class="ticker-item"><strong>' + escapeHtml(asset.symbol) + '</strong><span>' +
    formatMGA(asset.price_mga, true) + '</span><small class="' + priceClass(asset.change_24h) + '">' +
    signedPercent(asset.change_24h) + '</small></span>'
  ).join("");
}

function renderHighlights(assets) {
  const symbols = ["BTC", "ETH", "USDT"];
  if (!assets.length) {
    document.getElementById("marketHighlights").innerHTML = '<div class="empty-state">Les cotations CoinMarketCap sont momentanément indisponibles.</div>';
    return;
  }
  document.getElementById("marketHighlights").innerHTML = symbols.map((symbol) => {
    const asset = assets.find((item) => item.symbol === symbol);
    if (!asset) return "";
    const color = safeColor(asset.color);
    return '<article class="stat-card"><div class="stat-card-top">' +
      '<span class="stat-card-name"><span class="stat-mini-icon" style="color:' + color + ';background:' + color + '20">' +
      escapeHtml(asset.icon) + '</span>' + escapeHtml(asset.name) + ' <span style="color:#777">' + escapeHtml(asset.symbol) + '</span></span>' +
      '<span class="' + priceClass(asset.change_24h) + '">' + signedPercent(asset.change_24h) + '</span></div>' +
      '<div class="stat-price">' + formatMGA(asset.price_mga) + ' <small>/ ' + escapeHtml(asset.symbol) + '</small></div>' +
      '<div class="stat-bottom"><span>Valeur indicative</span><span>' + (marketIsLive ? '24 h · ' + escapeHtml(marketProvider) : 'Cours indisponibles') + '</span></div></article>';
  }).join("");
}

function renderWatchlist(assets) {
  if (!assets.length) {
    document.getElementById("watchlistItems").innerHTML = '<div class="empty-state">Aucun cours CoinMarketCap disponible.</div>';
    return;
  }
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
    return '<tr><td><div class="table-asset"><span class="mini-coin" style="background:' + safeColor(asset.color) + '">' + escapeHtml(asset.icon || (asset.name || "?").slice(0, 1)) +
      '</span><span class="asset-title"><strong>' + escapeHtml(asset.name) + '</strong><small>' + escapeHtml(asset.symbol) + ' ' + rank + '</small></span></div></td>' +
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
  select.innerHTML = assets.map((asset) =>
    '<option value="' + escapeHtml(asset.id || asset.symbol) + '">' +
    escapeHtml(asset.symbol) + ' — ' + escapeHtml(asset.name) + '</option>'
  ).join("");
  const preserved = assets.find((asset) => (asset.id || asset.symbol) === current);
  const preferred = assets.find((asset) => asset.symbol === "USDT") || assets[0];
  select.value = preserved ? current : (preferred.id || preferred.symbol);
  updateConverter();
}

function updateHistoryOptions(assets) {
  const select = document.getElementById("historyCoin");
  if (!select || !assets.length) return;
  const current = select.value;
  select.innerHTML = assets.map((asset) =>
    '<option value="' + escapeHtml(asset.id) + '">' +
    escapeHtml(asset.name) + ' (' + escapeHtml(asset.symbol) + ')</option>'
  ).join("");
  const preserved = assets.find((asset) => asset.id === current);
  select.value = preserved ? current : assets[0].id;
}

function updateAssetPagination(payload, query) {
  const summary = document.getElementById("assetResultSummary");
  const pageLabel = document.getElementById("assetPageLabel");
  const previous = document.getElementById("assetPrev");
  const next = document.getElementById("assetNext");
  const refresh = document.getElementById("assetRefresh");
  if (summary) {
    summary.textContent = query
      ? (payload.count || 0) + " résultat(s) · recherche " + catalogueProvider
      : (payload.count || 0) + " actifs affichés sur " + (payload.total || "—") + " · catalogue complet " + catalogueProvider;
  }
  if (pageLabel) pageLabel.textContent = query ? "Recherche" : "Page " + payload.page;
  if (previous) previous.disabled = Boolean(query) || payload.page <= 1;
  if (next) next.disabled = Boolean(query) || !payload.has_more;
  if (refresh) refresh.disabled = false;
}

async function loadAssetCatalogue(page = 1, query = "") {
  const requestId = ++assetLoadRequest;
  const rows = document.getElementById("assetRows");
  const summary = document.getElementById("assetResultSummary");
  const previous = document.getElementById("assetPrev");
  const next = document.getElementById("assetNext");
  const refresh = document.getElementById("assetRefresh");
  rows.innerHTML = '<tr><td colspan="7" class="empty-state">Chargement du catalogue…</td></tr>';
  if (summary) summary.textContent = "Actualisation du catalogue…";
  if (previous) previous.disabled = true;
  if (next) next.disabled = true;
  if (refresh) refresh.disabled = true;

  try {
    const params = new URLSearchParams({ page: String(page), per_page: String(ASSET_PAGE_SIZE) });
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
    if (payload.provider !== "CoinMarketCap" || payload.fallback_provider) {
      throw new Error("Le catalogue n'est pas servi exclusivement par CoinMarketCap.");
    }
    const items = Array.isArray(payload.items) ? payload.items : [];
    assetPage = payload.page || page;
    assetQuery = query;
    assetCatalogueLive = true;
    catalogueProvider = "CoinMarketCap";
    marketAssets = items;
    renderTable(items);
    if (!query) {
      renderTicker(items.slice(0, 6));
      renderHighlights(items.slice(0, 6));
      renderWatchlist(items.slice(0, 6));
      renderHeroPrice(items.slice(0, 6));
      const btc = items.find((asset) => asset.symbol === "BTC");
      if (btc && marketIsLive) drawCharts(btc);
    }
    updateConverterOptions(items);
    updateHistoryOptions(items);
    updateAssetPagination(payload, query);
    const footnote = document.getElementById("marketFootnote");
    if (footnote) {
      const directory = query
        ? "recherche dans le catalogue"
        : "répertoire des cryptomonnaies actives; cours absents indiqués par —";
      footnote.textContent = "Source : " + catalogueProvider + " · " + directory +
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
  if (heroPrice) heroPrice.innerHTML = btc.price_mga == null ? '—' : new Intl.NumberFormat("fr-FR").format(btc.price_mga) + ' <small>Ar</small>';
  const heroChange = document.getElementById("heroBtcChange");
  if (heroChange) {
    heroChange.textContent = (Number(btc.change_24h) >= 0 ? "↗ " : "↘ ") + signedPercent(btc.change_24h);
    heroChange.className = priceClass(btc.change_24h);
  }
  const chartPrice = document.getElementById("chartAssetPrice");
  if (chartPrice) chartPrice.textContent = btc.price_usd == null ? "—" : new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(btc.price_usd) + " USD";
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
  if (!Array.isArray(points) || points.length < 2) return;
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

async function drawCharts(asset) {
  const canvas = document.getElementById("marketChart");
  const spark = document.getElementById("heroSparkline");
  const label = document.querySelector(".chart-demo-label");
  const kicker = document.querySelector(".chart-panel .panel-kicker");
  const axis = document.querySelector(".chart-axis");
  const clearCanvas = (target) => {
    if (!target) return;
    const context = target.getContext("2d");
    if (context) context.clearRect(0, 0, target.width, target.height);
  };
  if (!asset || !asset.id) {
    marketChartPoints = [];
    clearCanvas(canvas);
    clearCanvas(spark);
    if (label) label.textContent = "HISTORIQUE CMC INDISPONIBLE";
    return;
  }
  try {
    const response = await fetch("/api/history/series/" + encodeURIComponent(asset.id) + "?days=7", {
      headers: { Accept: "application/json" }, cache: "no-store"
    });
    const payload = await response.json();
    if (!response.ok || payload.provider !== "CoinMarketCap" || !Array.isArray(payload.points)) {
      const detail = payload && payload.detail;
      throw new Error(typeof detail === "string" ? detail : "Série historique CMC indisponible.");
    }
    const points = payload.points.filter(point => Number.isFinite(Number(point.price_usd))).map(point => Number(point.price_usd));
    if (points.length < 2) throw new Error("CoinMarketCap n'a pas retourné assez de points historiques.");
    marketChartPoints = points;
    drawLineChart(canvas, marketChartPoints);
    drawLineChart(spark, marketChartPoints, { spark: true });
    if (label) label.textContent = "COINMARKETCAP · " + points.length + " POINTS RÉELS";
    if (kicker) kicker.textContent = "ÉVOLUTION SUR 7 JOURS · USD";
    if (axis) {
      const first = payload.points[0].timestamp.slice(0, 10);
      const last = payload.points[payload.points.length - 1].timestamp.slice(0, 10);
      axis.innerHTML = "<span>" + escapeHtml(first) + "</span><span>Données quotidiennes</span><span>" + escapeHtml(last) + "</span>";
    }
  } catch (_) {
    marketChartPoints = [];
    clearCanvas(canvas);
    clearCanvas(spark);
    if (label) label.textContent = "HISTORIQUE COINMARKETCAP INDISPONIBLE";
    if (kicker) kicker.textContent = "ÉVOLUTION SUR 7 JOURS · USD";
    if (axis) axis.innerHTML = "<span>Les points historiques ne sont pas disponibles.</span>";
  }
}

function updateConverter() {
  const amount = Number(document.getElementById("mgaAmount").value);
  const selected = document.getElementById("cryptoSelect").value;
  const asset = marketAssets.find((item) => (item.id || item.symbol) === selected || item.symbol === selected);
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
  const title = document.getElementById("authTitle");
  const sendForm = document.getElementById("otpSendForm");
  const verifyForm = document.getElementById("otpVerifyForm");
  const phoneInput = document.getElementById("otpPhone");
  const pinInput = document.getElementById("otpCode");
  const status = document.getElementById("otpStatus");
  const sendButton = document.getElementById("otpSendButton");
  const verifyButton = document.getElementById("otpVerifyButton");
  let activePinId = "";

  document.querySelectorAll("[data-open-auth]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.preventDefault();
      const kind = button.dataset.openAuth;
      title.innerHTML = kind === "signup"
        ? "Sécurisez votre inscription<br><span class='text-red'>par SMS.</span>"
        : "Sécurisez votre accès<br><span class='text-red'>par SMS.</span>";
      activePinId = "";
      sendForm.reset();
      verifyForm.reset();
      verifyForm.hidden = true;
      phoneInput.disabled = false;
      sendButton.disabled = false;
      sendButton.textContent = "Envoyer le code SMS";
      verifyButton.disabled = false;
      verifyButton.textContent = "Vérifier le numéro";
      status.className = "otp-status";
      status.textContent = "Le code expire après 5 minutes. Ne le communiquez à personne.";
      if (typeof dialog.showModal === "function") dialog.showModal();
      else showToast("Cette fenêtre de vérification n'est pas prise en charge par votre navigateur.");
    });
  });

  sendForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const phone = phoneInput.value.trim();
    sendButton.disabled = true;
    sendButton.textContent = "Envoi en cours…";
    status.className = "otp-status";
    status.textContent = "Demande d'envoi du code auprès d'Infobip…";
    try {
      const response = await fetch("/api/security/otp/send", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "application/json" },
        body: JSON.stringify({ phone_number: phone })
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = typeof payload.detail === "string" ? payload.detail : "Impossible d'envoyer le code SMS.";
        throw new Error(detail);
      }
      activePinId = payload.pin_id;
      if (!activePinId) throw new Error("Infobip n'a pas retourné l'identifiant du code.");
      phoneInput.disabled = true;
      verifyForm.hidden = false;
      pinInput.focus();
      sendButton.textContent = "Code envoyé";
      status.textContent = "Demande acceptée par Infobip pour " + phone + ". Saisissez les 6 chiffres reçus par SMS.";
    } catch (error) {
      status.textContent = error.message || "Le service SMS est momentanément indisponible.";
      sendButton.disabled = false;
      sendButton.textContent = "Réessayer l'envoi";
    }
  });

  verifyForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!activePinId) {
      status.textContent = "Demandez d'abord un code de vérification.";
      return;
    }
    verifyButton.disabled = true;
    verifyButton.textContent = "Vérification…";
    status.className = "otp-status";
    try {
      const response = await fetch("/api/security/otp/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "application/json" },
        body: JSON.stringify({ pin_id: activePinId, pin: pinInput.value.trim() })
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = typeof payload.detail === "string" ? payload.detail : "La vérification n'a pas abouti.";
        throw new Error(detail);
      }
      if (!payload.verified) {
        status.textContent = "Code incorrect ou expiré. Vérifiez le code et réessayez.";
        verifyButton.disabled = false;
        verifyButton.textContent = "Vérifier le numéro";
        pinInput.select();
        return;
      }
      activePinId = "";
      verifyForm.hidden = true;
      status.className = "otp-status is-success";
      status.textContent = "Numéro vérifié avec succès. La création de compte et l'ouverture d'une session ne sont pas encore activées sur OMNIA.";
      sendButton.textContent = "Numéro vérifié";
      sendButton.disabled = true;
    } catch (error) {
      status.textContent = error.message || "La vérification est momentanément indisponible.";
      verifyButton.disabled = false;
      verifyButton.textContent = "Réessayer la vérification";
    }
  });

  document.getElementById("dialogOk").addEventListener("click", () => {
    dialog.close();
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
    marketProvider = payload.provider || "CoinMarketCap";
    const attribution = document.getElementById("cmcAttribution");
    if (attribution) attribution.hidden = marketProvider !== "CoinMarketCap";
    status.textContent = "Cours indicatifs · sources publiques";
    const cryptoTime = payload.cryptoUpdatedAt
      ? new Date(payload.cryptoUpdatedAt).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })
      : "heure indisponible";
    updated.textContent = "Crypto " + cryptoTime + " · USD/MGA " + (payload.fxDate || "date source inconnue");
    ribbon.textContent = "COURS PUBLICS INDICATIFS · ACTUALITÉS D’EXEMPLE · AUCUNE TRANSACTION";
    tickerMode.textContent = "SOURCES PUBLIQUES";
    footnote.innerHTML = 'Cours crypto fournis exclusivement par <a href="https://coinmarketcap.com/" target="_blank" rel="noopener noreferrer">CoinMarketCap</a>. Conversion indicative avec le taux USD/MGA de référence (' + escapeHtml(payload.fxProvider || "source non précisée") + ', ' + escapeHtml(payload.fxDate || "date non fournie") + '). Valeurs non exécutables.';
  } else {
    status.textContent = "Cotations CoinMarketCap indisponibles";
    updated.textContent = "Aucun cours n'est affiché sans source vérifiée";
    ribbon.textContent = "COURS NON DISPONIBLES · AUCUNE DONNÉE SIMULÉE · AUCUNE TRANSACTION";
    tickerMode.textContent = "INDISPONIBLE";
    footnote.textContent = "CoinMarketCap ne répond pas actuellement. OMNIA n'affiche aucune valeur de remplacement ni cotation simulée.";
  }
}

async function loadMarketData() {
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
    marketAssets = [];
    marketIsLive = false;
    setMarketStatus(false, null);
  }

  renderTicker(marketAssets);
  renderHighlights(marketAssets);
  renderWatchlist(marketAssets);
  renderTable(marketAssets);
  renderHeroPrice(marketAssets);
  updateConverter();
  const btc = marketAssets.find((asset) => asset.symbol === "BTC");
  if (marketIsLive && btc) drawCharts(btc);
  else drawCharts(null);
  loadAssetCatalogue(1, "");
}

function init() {
  document.getElementById("currentYear").textContent = new Date().getFullYear();
  document.getElementById("assetSearch").addEventListener("input", (event) => {
    const query = event.target.value.trim();
    window.clearTimeout(assetSearchTimer);
    if (query.length === 1) {
      const summary = document.getElementById("assetResultSummary");
      if (summary) summary.textContent = "Saisissez au moins deux caractères pour rechercher dans le catalogue.";
      return;
    }
    assetSearchTimer = window.setTimeout(() => loadAssetCatalogue(1, query), query ? 400 : 0);
  });
  document.getElementById("assetPrev").addEventListener("click", () => {
    if (assetPage > 1 && !assetQuery) loadAssetCatalogue(assetPage - 1, "");
  });
  document.getElementById("assetNext").addEventListener("click", () => {
    if (!assetQuery) loadAssetCatalogue(assetPage + 1, "");
  });
  document.getElementById("assetRefresh").addEventListener("click", () => {
    loadAssetCatalogue(assetQuery ? 1 : assetPage, assetQuery);
  });
  document.getElementById("mgaAmount").addEventListener("input", updateConverter);
  document.getElementById("cryptoSelect").addEventListener("change", updateConverter);
  setupDialog();
  setupMobileMenu();
  setupEmbers();
  loadMarketData();
  // Refresh the visible market page periodically so newly listed/ranked assets are discovered automatically.
  window.setInterval(() => {
    if (!assetQuery) loadAssetCatalogue(assetPage, "");
  }, 5 * 60 * 1000);
  window.addEventListener("resize", () => window.requestAnimationFrame(() => {
    if (marketChartPoints.length >= 2) {
      drawLineChart(document.getElementById("marketChart"), marketChartPoints);
      drawLineChart(document.getElementById("heroSparkline"), marketChartPoints, { spark: true });
    }
  }));
}

document.addEventListener("DOMContentLoaded", init);
