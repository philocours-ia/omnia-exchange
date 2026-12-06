import express, { type Request } from "express";
import { generateWhatsappReply } from "./guide.js";
import {
  asyncHandler,
  fetchWithTimeout,
  HttpError,
  SlidingWindowLimiter,
  timingSafeEqualStr,
} from "./utils.js";

export const telerivetRouter = express.Router();

const TELERIVET_API_BASE = "https://api.telerivet.com/v1";
const WHATSAPP_PUBLIC_NUMBER = "+261 38 55 283 49";
const WHATSAPP_CONTACT_URL = "https://wa.me/261385528349";
const E164_PATTERN = /^\+[1-9][0-9]{7,14}$/;
const whatsappLimiter = new SlidingWindowLimiter(5, 60);
const WHATSAPP_FALLBACK_REPLY =
  "Merci pour votre message. Le guide automatique d’OMNIA rencontre actuellement " +
  "une difficulté. Vous pouvez aussi consulter notre guide en ligne : " +
  "https://omnia-exchange-topaz.vercel.app/chat";

function safeText(value: string, limit = 4000): string {
  const buf = Buffer.from(value, "utf8");
  if (buf.length <= limit) return value;
  return buf.subarray(0, limit).toString("utf8").replace(/\uFFFD+$/, "");
}

function parseTimestamp(value: string): number | string {
  const parsed = Number.parseInt(value, 10);
  return Number.isFinite(parsed) && String(parsed) === value.trim() ? parsed : value.slice(0, 32);
}

function validWebhookSecrets(): string[] {
  return [
    (process.env.TELERIVET_WEBHOOK_SECRET ?? "").trim(),
    (process.env.TELERIVET_WHATSAPP_WEBHOOK_SECRET ?? "").trim(),
  ].filter(Boolean);
}

function requireInternalKey(provided: string | undefined): void {
  const expected = (process.env.OMNIA_INTERNAL_API_KEY ?? "").trim();
  if (!expected || !provided || !timingSafeEqualStr(provided, expected)) {
    throw new HttpError(401, "Authentification interne requise.");
  }
}

function normalizeWhatsappNumber(value: string): string {
  let num = value.trim().replace(/[\s().-]/g, "");
  if (num.startsWith("00")) num = `+${num.slice(2)}`;
  if (!E164_PATTERN.test(num)) {
    throw new HttpError(
      422,
      "Utilisez un numéro au format international, par exemple +26134XXXXXXX.",
    );
  }
  return num;
}

function telerivetAuthHeader(apiKey: string): string {
  return `Basic ${Buffer.from(`${apiKey}:`, "utf8").toString("base64")}`;
}

async function sendWhatsappReply(toNumber: string, message: string): Promise<boolean> {
  const apiKey = (process.env.TELERIVET_API_KEY ?? "").trim();
  const projectId = (process.env.TELERIVET_PROJECT_ID ?? "").trim();
  const phoneId = (process.env.TELERIVET_WHATSAPP_PHONE_ID ?? "").trim();
  if (!apiKey || !projectId || !phoneId) return false;

  const endpoint = `${TELERIVET_API_BASE}/projects/${projectId}/messages/send`;
  try {
    const response = await fetchWithTimeout(endpoint, {
      method: "POST",
      timeoutMs: 3000,
      headers: {
        Authorization: telerivetAuthHeader(apiKey),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        message_type: "chat",
        to_number: toNumber,
        content: safeText(message, 3500),
        route_id: phoneId,
      }),
    });
    if (!response.ok) return false;
    const result = (await response.json()) as Record<string, unknown> | null;
    return Boolean(result && typeof result === "object" && result.id);
  } catch (err) {
    console.warn(`Telerivet WhatsApp auto-reply failed type=${(err as Error).name}`);
    return false;
  }
}

telerivetRouter.get("/api/notifications/whatsapp/status", (_req, res) => {
  const configured = ["TELERIVET_API_KEY", "TELERIVET_PROJECT_ID", "TELERIVET_WHATSAPP_PHONE_ID"].every(
    (name) => Boolean((process.env[name] ?? "").trim()),
  );
  const aiReplyConfigured = ["TELERIVET_WHATSAPP_WEBHOOK_TOKEN", "GEMINI_API_KEY", "GEMINI_MODEL"].every(
    (name) => Boolean((process.env[name] ?? "").trim()),
  );
  res.json({
    provider: "Telerivet WhatsApp Business",
    configured,
    phone_number: WHATSAPP_PUBLIC_NUMBER,
    contact_url: WHATSAPP_CONTACT_URL,
    outbound_messaging: configured,
    inbound_webhook_mode: aiReplyConfigured
      ? "Authenticated WhatsApp webhook with Gemini guide replies"
      : "WhatsApp contact link; automated replies not configured",
    inbound_messages_forwarded_to_ai: aiReplyConfigured,
    conversation_storage: "disabled",
    free_form_window: "24 hours after the customer's last message",
    template_messages_required_outside_window: true,
  });
});

telerivetRouter.post(
  "/api/notifications/whatsapp",
  asyncHandler(async (req, res) => {
    requireInternalKey(req.header("X-Omnia-Internal-Key"));
    const apiKey = (process.env.TELERIVET_API_KEY ?? "").trim();
    const projectId = (process.env.TELERIVET_PROJECT_ID ?? "").trim();
    const phoneId = (process.env.TELERIVET_WHATSAPP_PHONE_ID ?? "").trim();
    if (!apiKey || !projectId || !phoneId) {
      throw new HttpError(503, "Le canal WhatsApp Telerivet n'est pas configuré côté serveur.");
    }

    const body = (req.body ?? {}) as Record<string, unknown>;
    const rawPhone = typeof body.phone_number === "string" ? body.phone_number : "";
    const message = typeof body.message === "string" ? body.message : "";
    if (rawPhone.length < 8 || rawPhone.length > 20 || !message.trim() || message.length > 4096) {
      throw new HttpError(422, "Paramètres WhatsApp invalides.");
    }
    const toNumber = normalizeWhatsappNumber(rawPhone);
    const endpoint = `${TELERIVET_API_BASE}/projects/${projectId}/messages/send`;

    let response: globalThis.Response;
    try {
      response = await fetchWithTimeout(endpoint, {
        method: "POST",
        timeoutMs: 8000,
        headers: {
          Authorization: telerivetAuthHeader(apiKey),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          message_type: "chat",
          to_number: toNumber,
          content: message.trim(),
          route_id: phoneId,
        }),
      });
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        throw new HttpError(504, "Telerivet WhatsApp ne répond pas à temps.");
      }
      throw new HttpError(503, "Impossible de joindre Telerivet WhatsApp.");
    }

    if (!response.ok) {
      if ([400, 404, 422].includes(response.status)) {
        throw new HttpError(
          422,
          "Telerivet n'a pas accepté le message. Vérifiez le numéro, la session WhatsApp de 24 heures ou le modèle autorisé.",
        );
      }
      throw new HttpError(503, "Le service WhatsApp est momentanément indisponible.");
    }

    let result: Record<string, unknown> | null = null;
    try {
      result = (await response.json()) as Record<string, unknown>;
    } catch {
      throw new HttpError(502, "Réponse Telerivet WhatsApp invalide.");
    }
    if (!result || typeof result.id !== "string" || !result.id) {
      throw new HttpError(502, "Telerivet n'a pas confirmé la création du message.");
    }

    const statusName =
      typeof result.status === "string" ? result.status : "accepted_for_processing";
    res.json({
      accepted: true,
      channel: "WhatsApp",
      message_id: result.id,
      provider_status: statusName,
      delivery_confirmed: statusName.toLowerCase() === "delivered",
    });
  }),
);

async function handleTelerivetIncomingMessage(
  req: Request,
  webhookToken?: string,
): Promise<Record<string, unknown>> {
  const apiKey = (process.env.TELERIVET_API_KEY ?? "").trim();
  const projectId = (process.env.TELERIVET_PROJECT_ID ?? "").trim();
  const tableId = (process.env.TELERIVET_RECEIPTS_TABLE_ID ?? "").trim();

  if (!apiKey || !projectId) {
    throw new HttpError(503, "Telerivet webhook is not configured.");
  }

  let rawText = "";
  if (Buffer.isBuffer(req.body)) {
    if (req.body.length > 64 * 1024) {
      throw new HttpError(413, "Webhook payload too large.");
    }
    rawText = req.body.toString("utf8");
  } else if (typeof req.body === "string") {
    if (Buffer.byteLength(req.body, "utf8") > 64 * 1024) {
      throw new HttpError(413, "Webhook payload too large.");
    }
    rawText = req.body;
  } else if (req.body && typeof req.body === "object") {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(req.body as Record<string, unknown>)) {
      if (v !== undefined && v !== null) params.set(k, String(v));
    }
    rawText = params.toString();
  }

  const values = new URLSearchParams(rawText);
  const val = (key: string) => values.get(key) ?? "";

  const suppliedSecret = val("secret");
  const event = val("event");
  const incomingProjectId = val("project_id");
  if (incomingProjectId !== projectId) {
    throw new HttpError(403, "Unexpected Telerivet project.");
  }
  if (event !== "incoming_message") {
    return { ok: true, ignored: true, reason: "unsupported_event" };
  }

  const messageType = (val("message_type") || "sms").toLowerCase();
  const phoneId = val("phone_id");
  const whatsappPhoneId = (process.env.TELERIVET_WHATSAPP_PHONE_ID ?? "").trim();
  const isWhatsappRoute = Boolean(
    whatsappPhoneId && phoneId && timingSafeEqualStr(phoneId, whatsappPhoneId),
  );

  const validSecret = Boolean(
    suppliedSecret &&
      validWebhookSecrets().some((expected) => timingSafeEqualStr(suppliedSecret, expected)),
  );

  if (webhookToken !== undefined) {
    const expectedToken = (process.env.TELERIVET_WHATSAPP_WEBHOOK_TOKEN ?? "").trim();
    const tokenValid = Boolean(expectedToken && timingSafeEqualStr(webhookToken, expectedToken));
    if (!tokenValid || !isWhatsappRoute) {
      throw new HttpError(403, "Invalid WhatsApp webhook authentication.");
    }
  } else if (!validSecret) {
    throw new HttpError(403, "Invalid Telerivet webhook authentication.");
  }

  if (isWhatsappRoute) {
    const sender = val("from_number_e164") || val("from_number");
    if (!sender) {
      return {
        ok: true,
        ignored: true,
        reason: "missing_whatsapp_sender",
        stored_as_payment_receipt: false,
      };
    }
    const normalizedSender = normalizeWhatsappNumber(sender);
    const messageId = val("id");
    const incomingText = safeText(val("content"), 800).trim();

    let reply: string;
    let aiGenerated = false;
    if (!whatsappLimiter.allow(normalizedSender)) {
      reply =
        "Vous avez envoyé plusieurs messages en peu de temps. " +
        "Merci de patienter une minute avant de réessayer.";
    } else {
      try {
        reply = await generateWhatsappReply(
          incomingText || "Bonjour, pouvez-vous me présenter OMNIA EXCHANGE ?",
        );
        aiGenerated = true;
      } catch (err) {
        console.warn(
          `OMNIA WhatsApp guide fallback message_id=${messageId.slice(0, 34)} type=${(err as Error).name}`,
        );
        reply = WHATSAPP_FALLBACK_REPLY;
      }
    }

    const sent = await sendWhatsappReply(normalizedSender, reply);
    return {
      ok: true,
      whatsapp_reply_sent: sent,
      ai_generated: aiGenerated,
      stored_as_payment_receipt: false,
      conversation_storage: "disabled",
    };
  }

  if (webhookToken !== undefined) {
    throw new HttpError(403, "The WhatsApp webhook token cannot authorize non-WhatsApp events.");
  }
  if (messageType === "chat" || messageType === "whatsapp") {
    return {
      ok: true,
      ignored: true,
      reason: "non_omnia_whatsapp_route",
      stored_as_payment_receipt: false,
    };
  }
  if (!tableId) {
    throw new HttpError(503, "Telerivet receipt storage is not configured.");
  }

  const messageId = val("id");
  if (!messageId || messageId.length > 34) {
    throw new HttpError(400, "Missing or invalid Telerivet message ID.");
  }

  const fromNumber = val("from_number");
  const content = val("content");
  const rowVars: Record<string, string | number> = {
    telerivet_msg_id: messageId,
    source: "TELERIVET",
    event,
    message_type: safeText(messageType, 32),
    message_content: safeText(content),
    from_number: safeText(fromNumber, 80),
    from_e164: safeText(val("from_number_e164"), 80),
    to_number: safeText(val("to_number"), 80),
    received_at: parseTimestamp(val("time_created")),
    sent_at: parseTimestamp(val("time_sent")),
    contact_id: safeText(val("contact_id"), 34),
    phone_id: safeText(phoneId, 34),
    service_id: safeText(val("service_id"), 34),
    verification_status: "PENDING_REVIEW",
  };

  const tableUrl = `${TELERIVET_API_BASE}/projects/${projectId}/tables/${tableId}/rows`;
  try {
    const queryUrl = `${tableUrl}?${new URLSearchParams({
      "vars[telerivet_msg_id]": messageId,
      page_size: "1",
    }).toString()}`;
    const existingResponse = await fetchWithTimeout(queryUrl, {
      timeoutMs: 6000,
      headers: { Authorization: telerivetAuthHeader(apiKey) },
    });
    if (!existingResponse.ok) throw new Error(`HTTP ${existingResponse.status}`);
    const existingResult = (await existingResponse.json()) as Record<string, unknown>;
    const existingRows = Array.isArray(existingResult.data) ? existingResult.data : [];
    const existingRow =
      existingRows[0] && typeof existingRows[0] === "object"
        ? (existingRows[0] as Record<string, unknown>)
        : null;
    if (existingRow && existingRow.id) {
      const vars =
        existingRow.vars && typeof existingRow.vars === "object"
          ? (existingRow.vars as Record<string, unknown>)
          : {};
      return {
        ok: true,
        stored: true,
        duplicate: true,
        receipt_row_id: existingRow.id,
        verification_status: vars.verification_status ?? "PENDING_REVIEW",
        automatic_crypto_credit: false,
      };
    }

    const createResponse = await fetchWithTimeout(tableUrl, {
      method: "POST",
      timeoutMs: 6000,
      headers: {
        Authorization: telerivetAuthHeader(apiKey),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        from_number: fromNumber || null,
        vars: rowVars,
      }),
    });
    if (!createResponse.ok) throw new Error(`HTTP ${createResponse.status}`);
    const result = (await createResponse.json()) as Record<string, unknown>;
    if (!result || !result.id) {
      throw new HttpError(503, "Receipt storage did not confirm the row.");
    }
    return {
      ok: true,
      stored: true,
      receipt_row_id: result.id,
      verification_status: "PENDING_REVIEW",
      automatic_crypto_credit: false,
    };
  } catch (err) {
    if (err instanceof HttpError) throw err;
    console.warn(`Telerivet receipt persistence failed: ${(err as Error).name}`);
    throw new HttpError(503, "Receipt storage is temporarily unavailable.");
  }
}

telerivetRouter.post(
  "/api/webhooks/telerivet/incoming-message",
  express.raw({ type: "*/*", limit: "128kb" }),
  asyncHandler(async (req, res) => {
    const result = await handleTelerivetIncomingMessage(req);
    res.json(result);
  }),
);

telerivetRouter.post(
  "/api/webhooks/telerivet/incoming-message/:webhook_token",
  express.raw({ type: "*/*", limit: "128kb" }),
  asyncHandler(async (req, res) => {
    const result = await handleTelerivetIncomingMessage(req, String(req.params.webhook_token ?? ""));
    res.json(result);
  }),
);
