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
    $("converterSource").textContent = "Binance Spot · Référence USDT/USDC CoinMarketCap · USD/MGA " +
      ((payload.fx_reference && payload.fx_reference.provider) || "BFM") + " (" +
      ((payload.fx_reference && payload.fx_reference.date) || "date non communiquée") + ").";
  } catch (error) {
    $("memberRatesRows").innerHTML = '<tr><td colspan="3">Les cours sont temporairement indisponibles. Veuillez réessayer.</td></tr>';
    $("memberRatesUpdated").textContent = "Indisponible";
    $("converterPriceReference").textContent = error.message;
  } finally {
    state.loadingRates = false;
  }
}
function renderAssetOptions() {
  const select = $("conversionAsset");
  const previous = select.value;
  select.innerHTML = state.rates.map((row) =>
    '<option value="' + escapeHtml(row.symbol) + '">' +
    escapeHtml(row.symbol + " — " + row.name) + "</option>"
  ).join("");
  if (state.rates.some((row) => row.symbol === previous)) select.value = previous;
  else if (state.rates.some((row) => row.symbol === "BTC")) select.value = "BTC";
  calculateConversion();
}
function renderMemberRates() {
  const body = $("memberRatesRows");
  body.innerHTML = state.rates.slice(0, 15).map((row) =>
    '<tr><td><div class="member-asset"><img src="' + escapeHtml(row.icon_url || "") +
    '" alt="" loading="lazy" onerror="this.hidden=true"><span><strong>' + escapeHtml(row.symbol) +
    '</strong><small>' + escapeHtml(row.name) + '</small></span></div></td>' +
    '<td class="rate-buy">' + fmtAr(row.buy_price_mga) + '</td>' +
    '<td class="rate-sell">' + fmtAr(row.sell_price_mga) + '</td></tr>'
  ).join("");
}
function calculateConversion() {
  const direction = $("conversionDirection").value;
  const symbol = $("conversionAsset").value;
  const amountInput = $("conversionAmount");
  const rawAmount = amountInput.value.trim();
  const amount = Number(rawAmount);
  const validAmount = rawAmount !== "" && Number.isFinite(amount) && amount > 0;
  const row = state.rates.find((item) => item.symbol === symbol);
  $("conversionAmountLabel").childNodes[0].nodeValue = direction === "buy"
    ? "Montant en MGA "
    : "Quantité en " + (symbol || "crypto") + " ";
  amountInput.placeholder = direction === "buy" ? "Ex. 100000" : "Ex. 0,01";
  if (!row) {
    $("converterPriceReference").textContent = "Sélectionnez un actif disponible.";
    $("conversionResult").textContent = "—";
    $("conversionResultUnit").textContent = "Aucun actif sélectionné.";
    return;
  }
  $("converterPriceReference").textContent =
    "OMNIA achète : " + fmtAr(row.buy_price_mga) + " · OMNIA vend : " + fmtAr(row.sell_price_mga);
  if (!validAmount || Number(row.buy_price_mga) <= 0 || Number(row.sell_price_mga) <= 0) {
    $("conversionResult").textContent = "—";
    $("conversionResultUnit").textContent = "Saisissez un montant supérieur à zéro.";
    return;
  }
  if (direction === "buy") {
    const quantity = amount / Number(row.sell_price_mga);
    $("conversionResultLabel").textContent = "Quantité crypto estimée";
    $("conversionResult").textContent = fmt(quantity, 10) + " " + row.symbol;
    $("conversionResultUnit").textContent = fmtAr(amount) + " / cours OMNIA vente de " + fmtAr(row.sell_price_mga);
    $("conversionResultMeta").textContent = "OMNIA vend " + row.symbol + " au cours indicatif affiché ci-dessus.";
  } else {
    const total = amount * Number(row.buy_price_mga);
    $("conversionResultLabel").textContent = "Montant indicatif à recevoir";
    $("conversionResult").textContent = fmtAr(total);
    $("conversionResultUnit").textContent = fmt(amount, 10) + " " + row.symbol + " × cours OMNIA achat de " + fmtAr(row.buy_price_mga);
    $("conversionResultMeta").textContent = "OMNIA rachète " + row.symbol + " au cours indicatif affiché ci-dessus.";
  }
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
$("conversionDirection").addEventListener("change", calculateConversion);
$("conversionAsset").addEventListener("change", calculateConversion);
$("conversionAmount").addEventListener("input", calculateConversion);
supabase.auth.getSession().then(({ data, error }) => {
  if (error) setMessage(error.message, "error");
  else handleSession(data.session);
});
supabase.auth.onAuthStateChange((_event, session) => {
  window.setTimeout(() => handleSession(session), 0);
});
