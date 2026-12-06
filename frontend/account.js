import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const SUPABASE_URL = "https://keevfhaznngvvqvxflim.supabase.co";
const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_gDh_BBbUGtwXMRqqMyRX8w_mDcpr6fC";
const WALLET_PROOF_BUCKET = "member-wallet-proofs";
const MAX_WALLET_PROOF_BYTES = 5 * 1024 * 1024;
const PLATFORM_ICON_DOMAINS = Object.freeze({
  "AdBTC": "adbtc.top",
  "Atomic Wallet": "atomicwallet.io",
  "Bchpick.io": "bchpick.io",
  "BingX": "bingx.com",
  "Binance": "binance.com",
  "Binance Web3 Wallet": "binance.com",
  "Bitcoinker": "bitcoinker.com",
  "Bitget": "bitget.com",
  "BitMart": "bitmart.com",
  "Bitpanda": "bitpanda.com",
  "Bnbpick.io": "bnbpick.io",
  "Bybit": "bybit.com",
  "Coinbase": "coinbase.com",
  "CoinEx": "coinex.com",
  "CoinPayments": "coinpayments.net",
  "CoinPayU": "coinpayu.com",
  "Cointiply": "cointiply.com",
  "Crypto.com": "crypto.com",
  "Dogepick.io": "dogepick.io",
  "Exodus": "exodus.com",
  "Faucet Crypto": "faucetcrypto.com",
  "FaucetPay": "faucetpay.io",
  "Fire Faucet": "firefaucet.win",
  "FreeARB.in": "freearb.in",
  "FreeBCH.in": "freebch.in",
  "FreeBNB.in": "freebnb.in",
  "FreeBtcco.in": "freebtcco.in",
  "FreeETH.in": "freeeth.in",
  "FreeShib.in": "freeshib.in",
  "FreeSUI.in": "freesui.in",
  "FreeTonCoin.in": "freetoncoin.in",
  "FreeTRON.in": "freetron.in",
  "FreeTrump.in": "freetrump.in",
  "FreeXRP.in": "freexrp.in",
  "Gate.io": "gate.io",
  "Gemini": "gemini.com",
  "Guarda": "guarda.com",
  "HTX": "htx.com",
  "Kraken": "kraken.com",
  "KuCoin": "kucoin.com",
  "LBank": "lbank.com",
  "Ledger Live": "ledger.com",
  "Litepick.io": "litepick.io",
  "MetaMask": "metamask.io",
  "MEXC": "mexc.com",
  "MoonPay": "moonpay.com",
  "NOWPayments": "nowpayments.io",
  "OKX": "okx.com",
  "Payeer": "payeer.com",
  "Phantom": "phantom.com",
  "Phemex": "phemex.com",
  "Polpick.io": "polpick.io",
  "Rabby": "rabby.io",
  "RollerCoin": "rollercoin.com",
  "SafePal": "safepal.com",
  "Solpick.io": "solpick.io",
  "Suipick.io": "suipick.io",
  "Tonpick.game": "tonpick.game",
  "Transak": "transak.com",
  "Tronpick.io": "tronpick.io",
  "Trust Wallet": "trustwallet.com",
  "Trezor Suite": "trezor.io",
  "UsdPick.io": "usdpick.io",
  "WhiteBIT": "whitebit.com"
});
const supabase = createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY);

const $ = (id) => document.getElementById(id);
const state = {
  mode: "login",
  roleView: location.pathname === "/admin" ? "admin" : location.pathname === "/client" ? "client" : "any",
  rates: [],
  ratePayload: null,
  loadingRates: false,
  refreshTimer: null,
  profile: null,
  user: null,
  walletAddresses: [],
  externalPlatforms: [],
  myTradeRequests: [],
  adminMembers: [],
  adminTradeRequests: []
};
const fmt = (value, digits) => {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits ?? (n >= 1000 ? 0 : 6) }).format(n);
};
const fmtAr = (value) => fmt(value, Number(value) >= 1000 ? 0 : 2) + " Ar";
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
}

function platformDomainFor(name, fallback = "") {
  const mapped = PLATFORM_ICON_DOMAINS[String(name || "").trim()];
  if (mapped) return mapped;
  const candidate = String(fallback || "").trim();
  if (!candidate) return "";
  try {
    const url = new URL(candidate.includes("://") ? candidate : "https://" + candidate);
    return url.hostname.replace(/^www\\./i, "");
  } catch (_) {
    return "";
  }
}
function platformIconMarkup(name, fallback = "") {
  const label = String(name || "").trim();
  const domain = platformDomainFor(label, fallback);
  const initials = label.split(/[\\s.-]+/).filter(Boolean).slice(0, 2).map(part => part[0]).join("").toUpperCase() || "OM";
  const image = domain
    ? '<img src="https://www.google.com/s2/favicons?domain=' + encodeURIComponent(domain) + '&amp;sz=64" alt="" loading="lazy" referrerpolicy="no-referrer">'
    : "";
  return '<span class="platform-icon" aria-hidden="true">' + image + '<span>' + escapeHtml(initials) + '</span></span>';
}
function bindPlatformIconFallbacks(root = document) {
  root.querySelectorAll(".platform-icon img").forEach(img => {
    if (img.dataset.fallbackBound) return;
    img.dataset.fallbackBound = "true";
    img.addEventListener("error", () => { img.hidden = true; });
  });
}
function initializeWalletPlatformPicker() {
  const select = $("walletPlatform");
  const picker = $("walletPlatformPicker");
  const trigger = $("walletPlatformPickerButton");
  const popover = $("walletPlatformPickerPopover");
  const search = $("walletPlatformSearch");
  const options = $("walletPlatformOptions");
  const selectedIcon = $("walletPlatformSelectedIcon");
  const selectedLabel = $("walletPlatformSelectedLabel");
  if (!select || !picker || !trigger || !popover || !search || !options) return;

  const entries = Array.from(select.options).filter(option => option.value);
  const close = () => {
    popover.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
  };
  const syncSelected = () => {
    const selected = select.selectedOptions[0];
    const value = select.value;
    const label = selected && value !== "__other__" ? selected.textContent.trim()
      : value === "__other__" ? "Autre plateforme…" : "Choisissez une plateforme";
    selectedLabel.textContent = label;
    selectedIcon.innerHTML = platformIconMarkup(value === "__other__" ? "Autre plateforme" : (value || "OMNIA"));
    bindPlatformIconFallbacks(selectedIcon);
    options.querySelectorAll("[role=option]").forEach(button => {
      button.setAttribute("aria-selected", String(button.dataset.platformValue === value));
    });
  };
  const renderOptions = (query = "") => {
    const needle = query.trim().toLocaleLowerCase("fr");
    const filtered = entries.filter(option => option.textContent.toLocaleLowerCase("fr").includes(needle));
    options.innerHTML = filtered.length ? filtered.map(option =>
      '<button type="button" class="platform-picker-option" role="option" aria-selected="' + String(option.value === select.value) +
      '" data-platform-value="' + escapeHtml(option.value) + '">' +
      platformIconMarkup(option.value === "__other__" ? "Autre plateforme" : option.value) +
      '<span>' + escapeHtml(option.textContent.trim()) + '</span></button>'
    ).join("") : '<p class="platform-picker-empty">Aucune plateforme trouvée.</p>';
    bindPlatformIconFallbacks(options);
  };
  const open = () => {
    popover.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    search.value = "";
    renderOptions();
    search.focus();
  };

  renderOptions();
  syncSelected();
  trigger.addEventListener("click", () => popover.hidden ? open() : close());
  options.addEventListener("click", event => {
    const optionButton = event.target.closest("[data-platform-value]");
    if (!optionButton) return;
    select.value = optionButton.dataset.platformValue;
    select.dispatchEvent(new Event("change", { bubbles: true }));
    syncSelected();
    close();
    trigger.focus();
  });
  search.addEventListener("input", () => renderOptions(search.value));
  search.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      close();
      trigger.focus();
    }
  });
  select.addEventListener("change", syncSelected);
  document.addEventListener("click", event => {
    if (!picker.contains(event.target)) close();
  });
}
function setMessage(message, kind = "") {
  const node = $("authMessage");
  node.textContent = message || "";
  node.className = "account-message" + (kind ? " " + kind : "");
}
function setMode(mode) {
  state.mode = mode;
  const signup = mode === "signup";
  $("authTitle").textContent = signup ? "Créer un compte Client" : state.roleView === "admin" ? "Connexion Administrateur" : "Connexion à votre compte";
  $("authDescription").textContent = signup
    ? "Votre inscription ouvre un espace Client. Les droits Administrateur sont attribués séparément."
    : state.roleView === "admin"
      ? "Connexion réservée aux comptes auxquels le rôle Administrateur a été attribué."
      : "Connectez-vous pour accéder au convertisseur indicatif et suivre les cours OMNIA.";
  $("nameField").hidden = !signup;
  $("displayName").required = signup;
  $("authSubmit").textContent = signup ? "Créer mon compte" : "Se connecter";
  $("signupSwitch").hidden = state.roleView === "admin";
  $("authTabs").hidden = state.roleView === "admin";
  $("signupToggle").textContent = signup ? "J'ai déjà un compte" : "Créer un compte";
  setMessage("");
}
function setRoleView(role) {
  state.roleView = role;
  $("accountTitle").innerHTML = role === "admin"
    ? 'Espace <span class="text-red">Administrateur.</span>'
    : role === "client" ? 'Espace <span class="text-red">Client.</span>'
      : 'Votre espace <span class="text-red">OMNIA.</span>';
  $("accountSubtitle").textContent = role === "admin"
    ? "Administration de la plateforme et accès au convertisseur OMNIA."
    : "Connectez-vous pour accéder au convertisseur indicatif et suivre les cours OMNIA.";
  $("clientLoginTab").classList.toggle("active", role !== "admin");
  $("adminLoginTab").classList.toggle("active", role === "admin");
  $("authTabs").hidden = role === "admin";
  $("signupSwitch").hidden = role === "admin";
  if (role === "admin" && state.mode === "signup") setMode("login");
  else if (role === "admin") {
    $("authTitle").textContent = "Connexion Administrateur";
    $("authDescription").textContent = "Connexion réservée aux comptes auxquels le rôle Administrateur a été attribué.";
  }
}
async function fetchRates() {
  if (state.loadingRates) return;
  state.loadingRates = true;
  try {
    const response = await fetch("/api/quotes/omnia-rates", { cache: "no-store", headers: { Accept: "application/json" } });
    const payload = await response.json();
    if (!response.ok) throw new Error((payload.detail && payload.detail.message) || "Cours OMNIA indisponibles.");
    state.ratePayload = payload;
    state.rates = Array.isArray(payload.assets) ? payload.assets : [];
    renderAssetOptions();
    renderMemberRates();
    calculateConversion();
    renderWalletAssetOptions();
    renderTradeAssetOptions();
    updateTradeEstimate();
    const updated = payload.updated_at ? new Date(payload.updated_at).toLocaleTimeString("fr-FR") : "maintenant";
    $("memberRatesUpdated").textContent = "Mise à jour : " + updated + " · " + state.rates.length + " actifs";
    $("converterSource").textContent = "Binance Spot · références des marchés USDT/USDC CoinMarketCap. Conversion crypto/crypto sans devise fiat intermédiaire.";
  } catch (error) {
    $("memberRatesRows").innerHTML = '<tr><td colspan="3">Les cours sont temporairement indisponibles. Veuillez réessayer.</td></tr>';
    $("memberRatesUpdated").textContent = "Indisponible";
    $("converterPriceReference").textContent = error.message;
    $("conversionResult").textContent = "—";
    $("conversionResultUnit").textContent = "Conversion indisponible pour le moment.";
  } finally {
    state.loadingRates = false;
  }
}
function renderAssetOptions() {
  const sourceSelect = $("conversionFromAsset");
  const targetSelect = $("conversionToAsset");
  if (!sourceSelect || !targetSelect) return;
  const options = state.rates.map((row) =>
    '<option value="' + escapeHtml(row.symbol) + '">' +
    escapeHtml(row.symbol + " — " + row.name) + "</option>"
  ).join("");
  const previousSource = sourceSelect.value;
  const previousTarget = targetSelect.value;
  sourceSelect.innerHTML = options;
  targetSelect.innerHTML = options;
  if (state.rates.some((row) => row.symbol === previousSource)) sourceSelect.value = previousSource;
  else if (state.rates.some((row) => row.symbol === "BTC")) sourceSelect.value = "BTC";
  else if (state.rates.length) sourceSelect.value = state.rates[0].symbol;
  if (state.rates.some((row) => row.symbol === previousTarget)) targetSelect.value = previousTarget;
  else if (state.rates.some((row) => row.symbol === "USDT")) targetSelect.value = "USDT";
  else if (state.rates.some((row) => row.symbol === "USDC")) targetSelect.value = "USDC";
  else if (state.rates.length > 1) targetSelect.value = state.rates[1].symbol;
  calculateConversion();
}
function renderMemberRates() {
  const body = $("memberRatesRows");
  const query = ($("memberRatesSearch").value || "").trim().toLowerCase();
  const rows = query ? state.rates.filter(row => (row.symbol + " " + row.name).toLowerCase().includes(query)) : state.rates;
  if (!rows.length) {
    body.innerHTML = '<tr><td colspan="3">Aucune cryptomonnaie ne correspond à cette recherche.</td></tr>';
  } else {
    body.innerHTML = rows.map((row) =>
      '<tr><td><div class="member-asset"><img src="' + escapeHtml(row.icon_url || "") +
      '" alt="" loading="lazy" onerror="this.hidden=true"><span><strong>' + escapeHtml(row.symbol) +
      '</strong><small>' + escapeHtml(row.name) + '</small></span></div></td>' +
      '<td class="rate-buy">' + fmtAr(row.buy_price_mga) + '</td>' +
      '<td class="rate-sell">' + fmtAr(row.sell_price_mga) + '</td></tr>'
    ).join("");
  }
  $("memberRatesCount").textContent = query
    ? rows.length + " / " + state.rates.length + " cryptos affichées"
    : state.rates.length + " cryptos affichées";
}
function calculateConversion() {
  const fromSymbol = $("conversionFromAsset").value;
  const toSymbol = $("conversionToAsset").value;
  const amountInput = $("conversionAmount");
  const rawAmount = amountInput.value.trim();
  const amount = Number(rawAmount);
  const validAmount = rawAmount !== "" && Number.isFinite(amount) && amount > 0;
  const from = state.rates.find(item => item.symbol === fromSymbol);
  const to = state.rates.find(item => item.symbol === toSymbol);
  if (!from || !to) {
    $("converterPriceReference").textContent = "Sélectionnez deux cryptomonnaies disponibles.";
    $("conversionResultLabel").textContent = "Résultat indicatif";
    $("conversionResult").textContent = "—";
    $("conversionResultUnit").textContent = "Les cours des actifs sont nécessaires au calcul.";
    return;
  }
  const fromPrice = Number(from.market_price_mga);
  const toPrice = Number(to.market_price_mga);
  if (!Number.isFinite(fromPrice) || fromPrice <= 0 || !Number.isFinite(toPrice) || toPrice <= 0) {
    $("converterPriceReference").textContent = "Le cours de référence d'un des actifs est indisponible.";
    $("conversionResult").textContent = "—";
    $("conversionResultUnit").textContent = "Choisissez une autre paire de cryptomonnaies.";
    return;
  }
  const exchangeRate = fromPrice / toPrice;
  $("converterPriceReference").textContent = "1 " + from.symbol + " ≈ " + fmt(exchangeRate,12) + " " + to.symbol +
    " · calculé à partir des références de marché.";
  $("conversionResultLabel").textContent = "Quantité estimée en " + to.symbol;
  if (!validAmount) {
    $("conversionResult").textContent = "—";
    $("conversionResultUnit").textContent = "Saisissez une quantité supérieure à zéro.";
    $("conversionResultMeta").textContent = "Aucune transaction n'est créée.";
    return;
  }
  const result = amount * exchangeRate;
  if (!Number.isFinite(result)) {
    $("conversionResult").textContent = "—";
    $("conversionResultUnit").textContent = "Montant trop élevé pour être calculé.";
    return;
  }
  $("conversionResult").textContent = fmt(result,12) + " " + to.symbol;
  $("conversionResultUnit").textContent = fmt(amount,12) + " " + from.symbol + " ≈ " + fmt(result,12) + " " + to.symbol;
  $("conversionResultMeta").textContent = "Conversion théorique fondée sur les prix de marché de " + from.symbol +
    " et " + to.symbol + ". Les cours OMNIA d'achat et de vente ne sont pas utilisés ici.";
}


function safeHttpsUrl(value) {
  let parsed;
  try { parsed = new URL(String(value || "").trim()); } catch (_) {
    throw new Error("Saisissez une adresse web complète, par exemple https://litepick.io.");
  }
  if (parsed.protocol !== "https:" || parsed.username || parsed.password) {
    throw new Error("Seules les adresses HTTPS sans identifiants intégrés sont acceptées.");
  }
  return parsed.toString();
}
function renderExternalPlatforms() {
  const list = $("externalPlatformsList");
  if (!list) return;
  $("externalPlatformsCount").textContent = state.externalPlatforms.length +
    (state.externalPlatforms.length > 1 ? " plateformes" : " plateforme");
  if (!state.externalPlatforms.length) {
    list.innerHTML = "<div class='table-empty'>Aucune plateforme enregistrée. Ajoutez le lien HTTPS d'un service que vous utilisez.</div>";
    return;
  }
  list.innerHTML = state.externalPlatforms.map(row => {
    let host = "";
    try { host = new URL(row.platform_url).hostname; } catch (_) {}
    return '<article class="external-platform-card">' +
      '<div class="external-platform-main"><div class="external-platform-identity">' +
      platformIconMarkup(row.platform_name, host) +
      '<div><strong>' + escapeHtml(row.platform_name) + '</strong>' +
      '<small>' + escapeHtml(row.label || host) + '</small></div></div>' +
      '<a class="button button-outline button-small" href="' + escapeHtml(row.platform_url) +
      '" target="_blank" rel="noopener noreferrer">Ouvrir ↗</a></div>' +
      '<code>' + escapeHtml(row.platform_url) + '</code>' +
      '<button type="button" class="text-action danger" data-delete-external-platform="' + escapeHtml(row.id) + '">Supprimer</button>' +
    '</article>';
  }).join("");
}
async function loadExternalPlatforms() {
  const { data, error } = await supabase.from("member_external_platforms")
    .select("id,platform_name,platform_url,label,created_at")
    .order("created_at", { ascending: false }).limit(100);
  if (error) {
    $("externalPlatformsList").innerHTML = '<div class="table-empty error">Impossible de charger vos plateformes. Réessayez.</div>';
    console.error("External platform load failed:", error);
    return;
  }
  state.externalPlatforms = data || [];
  renderExternalPlatforms();
}
async function handleExternalPlatformSubmit(event) {
  event.preventDefault();
  const button = $("saveExternalPlatformButton");
  button.disabled = true;
  setFeedback("externalPlatformFormMessage", "Enregistrement du lien…");
  try {
    const platformName = $("externalPlatformName").value.trim();
    const platformUrl = safeHttpsUrl($("externalPlatformUrl").value);
    const label = $("externalPlatformLabel").value.trim() || null;
    if (!platformName) throw new Error("Indiquez le nom de la plateforme.");
    const { error } = await supabase.from("member_external_platforms").insert({
      user_id: state.user.id,
      platform_name: platformName,
      platform_url: platformUrl,
      label
    });
    if (error) throw error;
    $("externalPlatformForm").reset();
    setFeedback("externalPlatformFormMessage", "Plateforme ajoutée à votre carnet.", "success");
    await loadExternalPlatforms();
  } catch (error) {
    setFeedback("externalPlatformFormMessage", error.message || "Le lien n'a pas pu être enregistré.", "error");
  } finally {
    button.disabled = false;
  }
}
async function handleExternalPlatformDelete(id) {
  const row = state.externalPlatforms.find(item => item.id === id);
  if (!row) return;
  const { error } = await supabase.from("member_external_platforms").delete().eq("id", id);
  if (error) {
    setFeedback("externalPlatformFormMessage", "Suppression impossible. Réessayez.", "error");
    console.error("External platform delete failed:", error);
    return;
  }
  await loadExternalPlatforms();
}
function setFeedback(id, message, kind = "") {
  const node = $(id);
  if (!node) return;
  node.textContent = message || "";
  node.className = "form-feedback" + (kind ? " " + kind : "");
}
function updateMembershipGate(status) {
  const isActive = status === "active";
  const pill = $("membershipStatusPill");
  pill.textContent = status === "active" ? "ADHÉSION ACTIVE" : status === "suspended" ? "ADHÉSION SUSPENDUE" : "ADHÉSION INACTIVE";
  pill.classList.toggle("active", isActive);
  pill.classList.toggle("suspended", status === "suspended");
  $("membershipGate").hidden = isActive;
  $("memberTradeForm").hidden = !isActive;
}
function renderWalletAssetOptions() {
  const select = $("walletAsset");
  if (!select) return;
  const old = select.value;
  select.innerHTML = state.rates.map(row =>
    '<option value="' + escapeHtml(row.symbol) + '">' + escapeHtml(row.symbol + " — " + row.name) + "</option>"
  ).join("");
  if (state.rates.some(row => row.symbol === old)) select.value = old;
  else if (state.rates.some(row => row.symbol === "USDT")) select.value = "USDT";
  else if (state.rates.length) select.value = state.rates[0].symbol;
}
function renderTradeAssetOptions() {
  const select = $("tradeAsset");
  if (!select) return;
  const old = select.value;
  select.innerHTML = state.rates.map(row =>
    '<option value="' + escapeHtml(row.symbol) + '">' + escapeHtml(row.symbol + " — " + row.name) + "</option>"
  ).join("");
  if (state.rates.some(row => row.symbol === old)) select.value = old;
  else if (state.rates.some(row => row.symbol === "BTC")) select.value = "BTC";
  else if (state.rates.length) select.value = state.rates[0].symbol;
  renderTradeWalletOptions();
}
function renderWalletAddresses() {
  const list = $("walletAddressList");
  if (!list) return;
  $("walletAddressCount").textContent = state.walletAddresses.length + (state.walletAddresses.length > 1 ? " adresses" : " adresse");
  if (!state.walletAddresses.length) {
    list.innerHTML = '<div class="table-empty">Aucune adresse enregistrée. Ajoutez votre première adresse publique de réception.</div>';
  } else {
    list.innerHTML = state.walletAddresses.map(row =>
      '<article class="wallet-address-card">' +
        '<div class="wallet-address-heading"><div class="wallet-address-identity">' + platformIconMarkup(row.platform) +
        '<div><strong>' + escapeHtml(row.platform) + '</strong>' +
        '<span>' + escapeHtml(row.asset_symbol) + ' · ' + escapeHtml(row.network) + ' · ' +
        escapeHtml(row.purpose === "source" ? "Provenance / dépôt" : row.purpose === "receive" ? "Réception / retrait" : "Dépôt et retrait") + '</span></div></div>' +
        '<button type="button" class="text-action danger" data-delete-wallet="' + escapeHtml(row.id) + '">Supprimer</button></div>' +
        (row.label ? '<small class="wallet-label">' + escapeHtml(row.label) + '</small>' : '') +
        '<code>' + escapeHtml(row.address) + '</code>' +
        (row.memo_tag ? '<small class="wallet-memo">Mémo / Tag : ' + escapeHtml(row.memo_tag) + '</small>' : '') +
        (row.screenshot_url ? '<a class="wallet-proof-link" href="' + escapeHtml(row.screenshot_url) + '" target="_blank" rel="noopener noreferrer"><img class="wallet-proof-thumb" src="' + escapeHtml(row.screenshot_url) + '" alt="Capture de provenance ' + escapeHtml(row.platform) + '" loading="lazy"><span>Voir la capture de provenance ↗</span></a>' : '<small class="wallet-proof-missing">Capture de provenance non disponible</small>') +
      '</article>'
    ).join("");
  }
  renderTradeWalletOptions();
}
function renderTradeWalletOptions() {
  const select = $("tradeReceiveWallet");
  if (!select) return;
  const symbol = $("tradeAsset").value;
  const side = $("tradeSide").value;
  const options = state.walletAddresses.filter(row => row.asset_symbol === symbol &&
    (row.purpose === "both" || row.purpose === (side === "buy" ? "receive" : "source")));
  select.innerHTML = '<option value="">Choisissez une adresse externe enregistrée</option>' + options.map(row =>
    '<option value="' + escapeHtml(row.id) + '">' +
    escapeHtml(row.platform + " · " + row.network + (row.label ? " · " + row.label : "")) + "</option>"
  ).join("");
  const field = $("tradeReceiveWalletField");
  const isBuy = $("tradeSide").value === "buy";
  $("tradeWalletFieldLabel").firstChild.textContent = isBuy
    ? "Adresse de réception (retrait OMNIA vers ma plateforme)"
    : "Adresse de provenance (dépôt depuis ma plateforme)";
  field.hidden = false;
  select.required = true;
  updateTradeEstimate();
}
async function signWalletProofs(rows) {
  return Promise.all((rows || []).map(async (row) => {
    if (!row.screenshot_path) return { ...row, screenshot_url: null };
    const { data, error } = await supabase.storage.from(WALLET_PROOF_BUCKET)
      .createSignedUrl(row.screenshot_path, 3600);
    if (error) {
      console.warn("Wallet proof preview unavailable:", error.message);
      return { ...row, screenshot_url: null };
    }
    return { ...row, screenshot_url: data?.signedUrl || null };
  }));
}
async function loadWalletAddresses() {
  const { data, error } = await supabase.from("member_wallet_addresses")
    .select("id,platform,asset_symbol,network,address,memo_tag,label,purpose,screenshot_path,created_at")
    .order("created_at", { ascending: false });
  if (error) {
    $("walletAddressList").innerHTML = '<div class="table-empty error">Impossible de charger vos adresses. Réessayez.</div>';
    console.error("Wallet address load failed:", error);
    return;
  }
  state.walletAddresses = await signWalletProofs(data || []);
  renderWalletAddresses();
}
async function loadMyTradeRequests() {
  const { data, error } = await supabase.from("member_trade_requests")
    .select("id,side,asset_symbol,quantity,indicative_unit_price_mga,indicative_total_mga,status,admin_note,created_at")
    .order("created_at", { ascending: false }).limit(50);
  if (error) {
    $("myTradeRequests").innerHTML = '<div class="table-empty">Impossible de charger les demandes.</div>';
    console.error("Member trade request load failed:", error);
    return;
  }
  state.myTradeRequests = data || [];
  const labels = {
    pending:"En attente de l'administrateur",
    under_review:"En cours d'examen",
    approved_for_manual_followup:"À finaliser manuellement avec OMNIA",
    rejected:"Refusée",
    cancelled:"Annulée"
  };
  $("myTradeRequests").innerHTML = state.myTradeRequests.length ? state.myTradeRequests.map(row =>
    '<article class="request-card"><div class="request-card-heading"><strong>' +
    (row.side === "buy" ? "Achat " : "Vente ") + escapeHtml(row.asset_symbol) + '</strong><span class="request-status">' +
    escapeHtml(labels[row.status] || row.status) + '</span></div><p>' + fmt(row.quantity, 10) + " " + escapeHtml(row.asset_symbol) +
    ' · Valeur indicative : ' + fmtAr(row.indicative_total_mga) + '</p><small>' +
    new Date(row.created_at).toLocaleString("fr-FR") + '</small>' +
    (row.admin_note ? '<div class="request-admin-note">' + escapeHtml(row.admin_note) + '</div>' : '') +
    '</article>'
  ).join("") : '<div class="table-empty">Aucune demande transmise pour le moment.</div>';
}
function updateTradeEstimate() {
  const asset = state.rates.find(row => row.symbol === $("tradeAsset")?.value);
  if (!asset) {
    $("tradeUnitQuote").textContent = "—";
    $("tradeTotalQuote").textContent = "—";
    return;
  }
  const side = $("tradeSide").value;
  const unit = Number(side === "buy" ? asset.sell_price_mga : asset.buy_price_mga);
  const quantity = Number($("tradeQuantity").value);
  $("tradeUnitQuote").textContent = fmtAr(unit) + " / " + asset.symbol;
  $("tradeTotalQuote").textContent = Number.isFinite(quantity) && quantity > 0 && unit > 0
    ? fmtAr(quantity * unit) : "—";
  renderTradeWalletOptionsIfAvailable();
}
function renderTradeWalletOptionsIfAvailable() {
  const select = $("tradeReceiveWallet");
  if (!select) return;
  const current = select.value;
  const symbol = $("tradeAsset").value;
  const side = $("tradeSide").value;
  const options = state.walletAddresses.filter(row => row.asset_symbol === symbol &&
    (row.purpose === "both" || row.purpose === (side === "buy" ? "receive" : "source")));
  select.innerHTML = '<option value="">Choisissez une adresse externe enregistrée</option>' + options.map(row =>
    '<option value="' + escapeHtml(row.id) + '">' +
    escapeHtml(row.platform + " · " + row.network + (row.label ? " · " + row.label : "")) + "</option>"
  ).join("");
  if (options.some(row => row.id === current)) select.value = current;
  else select.value = "";
  const isBuy = side === "buy";
  $("tradeWalletFieldLabel").firstChild.textContent = isBuy
    ? "Adresse de réception (retrait OMNIA vers ma plateforme)"
    : "Adresse de provenance (dépôt depuis ma plateforme)";
  $("tradeReceiveWalletField").hidden = false;
  select.required = true;
}
async function handleWalletSubmit(event) {
  event.preventDefault();
  const button = $("saveWalletButton");
  button.disabled = true;
  setFeedback("walletFormMessage", "Vérification et envoi de la capture…");
  let uploadedPath = null;
  try {
    const proof = $("walletProofScreenshot").files?.[0];
    if (!proof) throw new Error("Joignez une capture d'écran de la plateforme d'origine.");
    if (!["image/png","image/jpeg","image/webp"].includes(proof.type)) throw new Error("Format accepté : PNG, JPG ou WebP.");
    if (proof.size > MAX_WALLET_PROOF_BYTES) throw new Error("La capture ne doit pas dépasser 5 Mo.");
    const ext = proof.type === "image/png" ? "png" : proof.type === "image/webp" ? "webp" : "jpg";
    uploadedPath = state.user.id + "/" + crypto.randomUUID() + "." + ext;
    const { error: uploadError } = await supabase.storage.from(WALLET_PROOF_BUCKET)
      .upload(uploadedPath, proof, { contentType: proof.type, upsert: false });
    if (uploadError) throw uploadError;
    const selectedPlatform = $("walletPlatform").value;
    const platformName = selectedPlatform === "__other__"
      ? $("walletPlatformCustom").value.trim()
      : selectedPlatform;
    if (!platformName) throw new Error("Choisissez une plateforme ou saisissez son nom.");
    const row = {
      user_id: state.user.id,
      platform: platformName,
      asset_symbol: $("walletAsset").value,
      network: $("walletNetwork").value.trim(),
      purpose: $("walletPurpose").value,
      label: $("walletLabel").value.trim() || null,
      address: $("walletAddress").value.trim(),
      memo_tag: $("walletMemoTag").value.trim() || null,
      screenshot_path: uploadedPath
    };
    const { error } = await supabase.from("member_wallet_addresses").insert(row);
    if (error) throw error;
    uploadedPath = null;
    $("memberWalletForm").reset();
    toggleCustomWalletPlatform();
    renderWalletAssetOptions();
    setFeedback("walletFormMessage", "Adresse et capture de provenance enregistrées dans votre espace privé.", "success");
    await loadWalletAddresses();
  } catch (error) {
    if (uploadedPath) {
      await supabase.storage.from(WALLET_PROOF_BUCKET).remove([uploadedPath]);
    }
    setFeedback("walletFormMessage", error.message || "L'adresse et sa capture n'ont pas pu être enregistrées.", "error");
  } finally {
    button.disabled = false;
  }
}
async function handleWalletDelete(id) {
  const row = state.walletAddresses.find(item => item.id === id);
  if (!row) return;
  const { error } = await supabase.from("member_wallet_addresses").delete().eq("id", id);
  if (error) {
    setFeedback("walletFormMessage", "Suppression impossible. Cette adresse est peut-être liée à une demande d'opération.", "error");
    return;
  }
  if (row.screenshot_path) {
    const { error: storageError } = await supabase.storage.from(WALLET_PROOF_BUCKET).remove([row.screenshot_path]);
    if (storageError) console.warn("Wallet proof cleanup failed:", storageError.message);
  }
  await loadWalletAddresses();
}
async function handleTradeSubmit(event) {
  event.preventDefault();
  if (!state.profile || state.profile.membership_status !== "active") {
    setFeedback("tradeFormMessage", "Adhésion OMNIA active requise.", "error");
    return;
  }
  const button = $("submitTradeButton");
  button.disabled = true;
  setFeedback("tradeFormMessage", "Transmission de la demande…");
  try {
    const side = $("tradeSide").value;
    const symbol = $("tradeAsset").value;
    const quantity = Number($("tradeQuantity").value);
    const asset = state.rates.find(row => row.symbol === symbol);
    const unit = asset ? Number(side === "buy" ? asset.sell_price_mga : asset.buy_price_mga) : 0;
    if (!asset || !Number.isFinite(quantity) || quantity <= 0 || !Number.isFinite(unit) || unit <= 0) {
      throw new Error("Vérifiez l'actif, la quantité et le cours indicatif.");
    }
    const selectedWalletId = $("tradeReceiveWallet").value;
    if (!selectedWalletId) throw new Error("Choisissez une adresse externe enregistrée pour cette opération.");
    const selectedWallet = state.walletAddresses.find(row => row.id === selectedWalletId && row.asset_symbol === symbol);
    const expectedPurpose = side === "buy" ? "receive" : "source";
    if (!selectedWallet || (selectedWallet.purpose !== "both" && selectedWallet.purpose !== expectedPurpose)) {
      throw new Error("L'adresse choisie ne correspond pas à l'actif ou à l'utilisation demandée.");
    }
    const destinationId = side === "buy" ? selectedWalletId : null;
    const sourceId = side === "sell" ? selectedWalletId : null;
    const total = quantity * unit;
    if (!Number.isFinite(total) || total <= 0) throw new Error("Le montant demandé est trop élevé.");
    const { error } = await supabase.from("member_trade_requests").insert({
      user_id: state.user.id,
      side,
      asset_symbol: symbol,
      quantity,
      destination_wallet_address_id: destinationId,
      source_wallet_address_id: sourceId,
      indicative_unit_price_mga: unit,
      indicative_total_mga: total
    });
    if (error) throw error;
    $("tradeQuantity").value = "";
    updateTradeEstimate();
    setFeedback("tradeFormMessage", "Demande transmise. L'administrateur OMNIA doit encore l'examiner et vous confirmer les modalités.", "success");
    await loadMyTradeRequests();
  } catch (error) {
    setFeedback("tradeFormMessage", error.message || "La demande n'a pas pu être transmise.", "error");
  } finally {
    button.disabled = false;
  }
}
async function loadAdminConsole() {
  const [membersResult, requestsResult, addressesResult] = await Promise.all([
    supabase.from("profiles").select("id,email,display_name,role,membership_status,created_at").order("created_at", { ascending: false }).limit(200),
    supabase.from("member_trade_requests").select("*").order("created_at", { ascending: false }).limit(200),
    supabase.from("member_wallet_addresses").select("id,user_id,platform,asset_symbol,network,address,memo_tag,label,screenshot_path")
  ]);
  if (membersResult.error || requestsResult.error || addressesResult.error) {
    $("adminMembersRows").innerHTML = '<tr><td colspan="4">Chargement impossible. Vérifiez les droits Administrateur.</td></tr>';
    $("adminTradeRequests").innerHTML = '<div class="table-empty">Les données administrateur n\'ont pas pu être chargées.</div>';
    console.error("Admin console load failed:", membersResult.error || requestsResult.error || addressesResult.error);
    return;
  }
  state.adminMembers = membersResult.data || [];
  state.adminTradeRequests = requestsResult.data || [];
  const addresses = await signWalletProofs(addressesResult.data || []);
  renderAdminMembers();
  renderAdminTradeRequests(addresses);
}
function renderAdminMembers() {
  $("adminMemberCount").textContent = state.adminMembers.length + " comptes";
  $("adminMembersRows").innerHTML = state.adminMembers.length ? state.adminMembers.map(row => {
    const status = row.membership_status || "inactive";
    const role = row.role === "admin" ? "Administrateur" : "Client";
    const action = row.role === "admin" ? "—" : status === "active" ? "Suspendre" : "Activer";
    return '<tr><td><strong>' + escapeHtml(row.display_name || row.email) + '</strong><small class="admin-email">' +
      escapeHtml(row.email) + '</small></td><td>' + role + '</td><td><span class="membership-status-pill compact ' +
      escapeHtml(status) + '">' + (status === "active" ? "Active" : status === "suspended" ? "Suspendue" : "Inactive") +
      '</span></td><td>' + (row.role === "admin" ? "—" :
      '<button class="button button-outline button-small" type="button" data-toggle-membership="' + escapeHtml(row.id) + '">' + action + '</button>') +
      '</td></tr>';
  }).join("") : '<tr><td colspan="4">Aucun compte trouvé.</td></tr>';
}
function renderAdminTradeRequests(addresses) {
  $("adminTradeCount").textContent = state.adminTradeRequests.length + " demandes";
  if (!state.adminTradeRequests.length) {
    $("adminTradeRequests").innerHTML = '<div class="table-empty">Aucune demande d\'achat ou de vente pour le moment.</div>';
    return;
  }
  const memberById = new Map(state.adminMembers.map(row => [row.id, row]));
  const addressById = new Map(addresses.map(row => [row.id, row]));
  const labels = {
    pending:"En attente", under_review:"En cours d'examen",
    approved_for_manual_followup:"À finaliser manuellement", rejected:"Refusée", cancelled:"Annulée"
  };
  const statuses = ["pending","under_review","approved_for_manual_followup","rejected","cancelled"];
  $("adminTradeRequests").innerHTML = state.adminTradeRequests.map(row => {
    const member = memberById.get(row.user_id) || {};
    const address = row.destination_wallet_address_id ? addressById.get(row.destination_wallet_address_id) :
      row.source_wallet_address_id ? addressById.get(row.source_wallet_address_id) : null;
    return '<article class="admin-request-card" data-request-id="' + escapeHtml(row.id) + '">' +
      '<div class="request-card-heading"><div><strong>' + (row.side === "buy" ? "ACHAT " : "VENTE ") +
      escapeHtml(row.asset_symbol) + '</strong><small>' + escapeHtml(member.display_name || member.email || row.user_id) +
      ' · ' + escapeHtml(member.email || "") + '</small></div><span class="request-status">' +
      escapeHtml(labels[row.status] || row.status) + '</span></div>' +
      '<p>Quantité : <strong>' + fmt(row.quantity,10) + ' ' + escapeHtml(row.asset_symbol) +
      '</strong> · Total indicatif : <strong>' + fmtAr(row.indicative_total_mga) + '</strong></p>' +
      (address ? '<div class="admin-wallet-destination"><div class="admin-wallet-platform">' +
        platformIconMarkup(address.platform) + '<small>' +
        (row.side === "buy" ? "Adresse de réception client" : "Plateforme de provenance du client") + ' · ' +
        escapeHtml(address.platform) + ' · ' + escapeHtml(address.network) + '</small></div><code>' +
        escapeHtml(address.address) + (address.memo_tag ? ' · Tag : ' + escapeHtml(address.memo_tag) : '') + '</code>' +
        (address.screenshot_url ? '<a class="admin-proof-link" href="' + escapeHtml(address.screenshot_url) + '" target="_blank" rel="noopener noreferrer">Consulter la capture de provenance ↗</a>' : '') +
        '</div>' :
        (row.side === "sell" ? '<small class="admin-pending-instruction">Vente : adresse de dépôt OMNIA non configurée; communiquer les consignes uniquement après contrôle.</small>' : '')) +
      '<div class="admin-request-controls"><label>État de traitement<select data-request-status="' + escapeHtml(row.id) + '">' +
      statuses.map(status => '<option value="' + status + '"' + (row.status === status ? " selected" : "") + '>' +
        labels[status] + '</option>').join("") + '</select></label>' +
      '<label>Note de l\'administrateur<textarea data-request-note="' + escapeHtml(row.id) + '" maxlength="1000" rows="2" placeholder="Note visible dans le suivi du client…">' +
      escapeHtml(row.admin_note || "") + '</textarea></label>' +
      '<button class="button button-primary button-small" type="button" data-save-request="' + escapeHtml(row.id) + '">Enregistrer l\'état</button></div>' +
      '<small class="request-date">Reçue le ' + new Date(row.created_at).toLocaleString("fr-FR") + '</small>' +
      '</article>';
  }).join("");
}
async function toggleMemberStatus(id) {
  const member = state.adminMembers.find(row => row.id === id);
  if (!member || member.role === "admin") return;
  const next = member.membership_status === "active" ? "suspended" : "active";
  const { error } = await supabase.from("profiles")
    .update({membership_status:next,updated_at:new Date().toISOString()})
    .eq("id",id);
  if (error) {
    console.error("Membership update failed:", error);
    alert("Impossible de modifier l'adhésion. Vérifiez les droits Administrateur.");
    return;
  }
  await loadAdminConsole();
}
async function saveAdminRequest(id) {
  const status = document.querySelector('[data-request-status="' + id + '"]')?.value;
  const note = document.querySelector('[data-request-note="' + id + '"]')?.value || "";
  if (!status) return;
  const { error } = await supabase.from("member_trade_requests").update({
    status, admin_note:note.trim() || null, updated_at:new Date().toISOString()
  }).eq("id",id);
  if (error) {
    console.error("Trade request update failed:", error);
    alert("Impossible de modifier cette demande.");
    return;
  }
  await loadAdminConsole();
}
async function getProfile(user) {
  const { data, error } = await supabase.from("profiles").select("id,email,display_name,role,membership_status").eq("id", user.id).single();
  if (error) throw error;
  return data;
}
function showDashboard(profile, user) {
  const role = profile.role === "admin" ? "admin" : "client";
  if (state.roleView !== "any" && state.roleView !== role) {
    setMessage("Ce compte ne possède pas le rôle requis pour accéder à cette page.", "error");
    return;
  }
  if (state.roleView === "any") {
    location.replace(role === "admin" ? "/admin" : "/client");
    return;
  }
  $("authPanel").hidden = true;
  $("accountDashboard").hidden = false;
  $("signOutButton").hidden = false;
  $("accountTitle").innerHTML = role === "admin" ? 'Espace <span class="text-red">Administrateur.</span>' : 'Espace <span class="text-red">Client.</span>';
  state.profile = profile;
  state.user = user;
  $("accountSubtitle").textContent = role === "admin"
    ? "Console de gestion : adhésions, demandes et cours indicatifs. Les transactions et la garde d'actifs ne sont pas encore activées."
    : "Gérez vos adresses de plateformes, convertissez vos cryptos et suivez les demandes réservées aux adhérents.";
  $("clientWorkspace").hidden = role !== "client";
  $("adminConsole").hidden = role !== "admin";
  $("roleLabel").textContent = role === "admin" ? "ESPACE ADMINISTRATEUR" : "ESPACE CLIENT";
  $("roleBadge").textContent = role.toUpperCase();
  $("memberName").textContent = profile.display_name || user.email || "membre OMNIA";
  $("memberEmail").textContent = user.email || profile.email || "";
  updateMembershipGate(profile.membership_status || "inactive");
  if (role === "client") {
    loadExternalPlatforms();
    loadWalletAddresses();
    loadMyTradeRequests();
  } else {
    loadAdminConsole();
  }
  fetchRates();
  if (state.refreshTimer) window.clearInterval(state.refreshTimer);
  state.refreshTimer = window.setInterval(fetchRates, 15000);
}
async function handleSession(session) {
  if (!session) {
    $("authPanel").hidden = false;
    $("accountDashboard").hidden = true;
    $("signOutButton").hidden = true;
    return;
  }
  try {
    const profile = await getProfile(session.user);
    showDashboard(profile, session.user);
  } catch (error) {
    setMessage("Votre profil n'a pas pu être chargé. Réessayez ou contactez l'assistance.", "error");
    console.error("OMNIA profile load failed:", error);
  }
}

$("clientLoginTab").addEventListener("click", () => { setRoleView("client"); setMode("login"); });
$("adminLoginTab").addEventListener("click", () => { setRoleView("admin"); setMode("login"); });
$("signupToggle").addEventListener("click", () => setMode(state.mode === "signup" ? "login" : "signup"));
$("authForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("authSubmit");
  button.disabled = true;
  setMessage(state.mode === "signup" ? "Création du compte…" : "Connexion…");
  try {
    const email = $("email").value.trim();
    const password = $("password").value;
    if (state.mode === "signup") {
      const displayName = $("displayName").value.trim();
      const { data, error } = await supabase.auth.signUp({
        email, password,
        options: { data: { display_name: displayName }, emailRedirectTo: location.origin + "/account" }
      });
      if (error) throw error;
      if (data.session) {
        setMessage("Compte Client créé. Ouverture de votre espace…", "success");
        await handleSession(data.session);
      } else {
        setMode("login");
        setMessage("Inscription enregistrée. Consultez votre e-mail pour confirmer le compte, puis connectez-vous.", "success");
      }
    } else {
      const { data, error } = await supabase.auth.signInWithPassword({ email, password });
      if (error) throw error;
      await handleSession(data.session);
    }
  } catch (error) {
    setMessage(error.message || "L'opération n'a pas abouti.", "error");
  } finally {
    button.disabled = false;
  }
});
$("signOutButton").addEventListener("click", async () => {
  const { error } = await supabase.auth.signOut();
  if (error) setMessage("La déconnexion n'a pas abouti.", "error");
  else location.replace("/account");
});
setRoleView(state.roleView);
setMode("login");
$("conversionFromAsset").addEventListener("change", calculateConversion);
$("conversionToAsset").addEventListener("change", calculateConversion);
$("conversionAmount").addEventListener("input", calculateConversion);
$("memberRatesSearch").addEventListener("input", renderMemberRates);
$("swapConversionAssets").addEventListener("click", () => {
  const source = $("conversionFromAsset");
  const target = $("conversionToAsset");
  const previousSource = source.value;
  source.value = target.value;
  target.value = previousSource;
  calculateConversion();
});

$("externalPlatformForm").addEventListener("submit", handleExternalPlatformSubmit);
$("externalPlatformsList").addEventListener("click", (event) => {
  const button = event.target.closest("[data-delete-external-platform]");
  if (button) handleExternalPlatformDelete(button.dataset.deleteExternalPlatform);
});
function toggleCustomWalletPlatform() {
  const isOther = $("walletPlatform").value === "__other__";
  $("walletPlatformCustom").hidden = !isOther;
  $("walletPlatformCustom").required = isOther;
  if (!isOther) $("walletPlatformCustom").value = "";
}
initializeWalletPlatformPicker();
$("walletPlatform").addEventListener("change", toggleCustomWalletPlatform);
$("memberWalletForm").addEventListener("submit", handleWalletSubmit);
$("walletAddressList").addEventListener("click", (event) => {
  const button = event.target.closest("[data-delete-wallet]");
  if (button) handleWalletDelete(button.dataset.deleteWallet);
});
$("memberTradeForm").addEventListener("submit", handleTradeSubmit);
$("tradeSide").addEventListener("change", () => { renderTradeWalletOptions(); updateTradeEstimate(); });
$("tradeAsset").addEventListener("change", () => { renderTradeWalletOptions(); updateTradeEstimate(); });
$("tradeQuantity").addEventListener("input", updateTradeEstimate);
$("adminMembersRows").addEventListener("click", (event) => {
  const button = event.target.closest("[data-toggle-membership]");
  if (button) toggleMemberStatus(button.dataset.toggleMembership);
});
$("adminTradeRequests").addEventListener("click", (event) => {
  const button = event.target.closest("[data-save-request]");
  if (button) saveAdminRequest(button.dataset.saveRequest);
});
$("refreshAdminConsole").addEventListener("click", loadAdminConsole);
supabase.auth.getSession().then(({ data, error }) => {
  if (error) setMessage(error.message, "error");
  else handleSession(data.session);
});
supabase.auth.onAuthStateChange((_event, session) => {
  window.setTimeout(() => handleSession(session), 0);
});
