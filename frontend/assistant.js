/* OMNIA EXCHANGE — private, ephemeral conversation UI for the server-side assistant. */
(function () {
  "use strict";

  const form = document.getElementById("assistantForm");
  if (!form) return;

  const input = document.getElementById("assistantInput");
  const sendButton = document.getElementById("assistantSend");
  const messagesNode = document.getElementById("assistantMessages");
  const statusNode = document.getElementById("assistantStatus");
  const statusDot = document.getElementById("assistantStatusDot");
  const history = [];
  let busy = false;
  const MAX_HISTORY = 8;

  function setAvailability(available, message) {
    input.disabled = !available;
    sendButton.disabled = !available || busy;
    statusNode.textContent = message;
    statusDot.classList.toggle("is-ready", available);
    statusDot.classList.toggle("is-offline", !available);
  }

  function appendMessage(role, text, options = {}) {
    const article = document.createElement("article");
    article.className = "assistant-message " + (role === "user" ? "from-user" : "from-assistant");
    const label = document.createElement("span");
    label.className = "assistant-message-label";
    label.textContent = role === "user" ? "VOUS" : "OMNIA IA";
    const body = document.createElement("p");
    body.textContent = text;
    article.append(label, body);
    if (options.pending) article.classList.add("is-pending");
    messagesNode.appendChild(article);
    messagesNode.scrollTop = messagesNode.scrollHeight;
    return article;
  }

  function setBusy(value) {
    busy = value;
    sendButton.disabled = value || input.disabled;
    sendButton.textContent = value ? "Analyse…" : "Envoyer ↗";
    form.setAttribute("aria-busy", String(value));
  }

  function responseMessage(payload) {
    const detail = payload && payload.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail.message === "string") return detail.message;
    return "Le service conversationnel est momentanément indisponible.";
  }

  async function checkStatus() {
    try {
      const response = await fetch("/api/assistant/status", {
        headers: { Accept: "application/json" },
        cache: "no-store"
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      setAvailability(Boolean(data.available), data.notice || "Assistant OMNIA");
      if (data.available) {
        statusNode.textContent = "OpenAI connecté · CoinGecko Docs MCP + données publiques MCP";
      }
    } catch (_) {
      setAvailability(false, "Statut du moteur conversationnel indisponible.");
    }
  }

  async function sendMessage(message) {
    if (busy || input.disabled) return;
    const clean = message.trim();
    if (!clean) return;

    appendMessage("user", clean);
    const pending = appendMessage("assistant", "Je consulte les ressources disponibles…", { pending: true });
    input.value = "";
    setBusy(true);

    try {
      const response = await fetch("/api/assistant/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json"
        },
        body: JSON.stringify({
          message: clean,
          history: history.slice(-MAX_HISTORY)
        })
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(responseMessage(payload));
      pending.classList.remove("is-pending");
      pending.querySelector("p").textContent = payload.answer || "Aucune réponse textuelle n'a été retournée.";
      history.push({ role: "user", content: clean });
      history.push({ role: "assistant", content: payload.answer || "" });
      while (history.length > MAX_HISTORY) history.shift();
      messagesNode.scrollTop = messagesNode.scrollHeight;
      if (Array.isArray(payload.tools_used) && payload.tools_used.length) {
        statusNode.textContent = "Réponse assistée par les ressources CoinGecko · " + payload.created_at;
      }
    } catch (error) {
      pending.classList.remove("is-pending");
      pending.querySelector("p").textContent = error.message || "Une erreur est survenue.";
      pending.classList.add("is-error");
    } finally {
      setBusy(false);
      input.focus();
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    sendMessage(input.value);
  });

  document.querySelectorAll("[data-assistant-prompt]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (input.disabled) return;
      input.value = button.getAttribute("data-assistant-prompt") || "";
      input.focus();
    });
  });

  checkStatus();
}());
