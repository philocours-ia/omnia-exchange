import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const SUPABASE_URL = "https://keevfhaznngvvqvxflim.supabase.co";
const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_gDh_BBbUGtwXMRqqMyRX8w_mDcpr6fC";
const supabase = createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY);

const $ = (id) => document.getElementById(id);
const state = {
  mode: "login",
  roleView: location.pathname === "/admin" ? "admin" : location.pathname === "/client" ? "client" : "any",
  rates: [],
  ratePayload: null,
  loadingRates: false,
  refreshTimer: null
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

async function getProfile(user) {
  const { data, error } = await supabase.from("profiles").select("id,email,display_name,role").eq("id", user.id).single();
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
  $("accountSubtitle").textContent = "Cours et simulations indicatifs — aucune transaction exécutée.";
  $("roleLabel").textContent = role === "admin" ? "ESPACE ADMINISTRATEUR" : "ESPACE CLIENT";
  $("roleBadge").textContent = role.toUpperCase();
  $("memberName").textContent = profile.display_name || user.email || "membre OMNIA";
  $("memberEmail").textContent = user.email || profile.email || "";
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
supabase.auth.getSession().then(({ data, error }) => {
  if (error) setMessage(error.message, "error");
  else handleSession(data.session);
});
supabase.auth.onAuthStateChange((_event, session) => {
  window.setTimeout(() => handleSession(session), 0);
});
