import express from "express";
import { asyncHandler, fetchWithTimeout, HttpError, timingSafeEqualStr } from "./utils.js";

export const infobipRouter = express.Router();

const PHONE_PATTERN = /^[1-9][0-9]{7,14}$/;
const PIN_ID_PATTERN = /^[A-Za-z0-9_-]{8,64}$/;
const PIN_PATTERN = /^[0-9]{6}$/;
const TX_REF_PATTERN = /^[A-Za-z0-9_-]{3,40}$/;

const ALLOWED_TX_EVENTS = new Set([
  "payment_received",
  "payment_confirmed",
  "buy_completed",
  "sell_paid",
  "payment_rejected",
]);

function normalizePhone(value: string): string {
  let number = value.trim().replace(/[\s().-]/g, "");
  if (number.startsWith("00")) number = number.slice(2);
  if (number.startsWith("+")) number = number.slice(1);
  if (!PHONE_PATTERN.test(number)) {
    throw new HttpError(
      422,
      "Utilisez un numéro au format international, par exemple +26134XXXXXXX.",
    );
  }
  return number;
}

function infobipConfig(require2fa = false): { baseUrl: string; apiKey: string } {
  const baseUrl = (process.env.INFOBIP_BASE_URL ?? "").trim().replace(/\/+$/, "");
  const apiKey = (process.env.INFOBIP_API_KEY ?? "").trim();
  if (!baseUrl.startsWith("https://") || !apiKey) {
    throw new HttpError(503, "Le service SMS n'est pas configuré.");
  }
  if (
    require2fa &&
    (!(process.env.INFOBIP_2FA_APPLICATION_ID ?? "").trim() ||
      !(process.env.INFOBIP_2FA_MESSAGE_ID ?? "").trim())
  ) {
    throw new HttpError(503, "La vérification SMS n'est pas configurée.");
  }
  return { baseUrl, apiKey };
}

async function postInfobip(
  path: string,
  payload: Record<string, unknown>,
  verificationRequest = false,
): Promise<Record<string, unknown>> {
  const { baseUrl, apiKey } = infobipConfig(path.startsWith("/2fa/"));
  let response: globalThis.Response;
  try {
    response = await fetchWithTimeout(`${baseUrl}${path}`, {
      method: "POST",
      timeoutMs: 8000,
      headers: {
        Authorization: `App ${apiKey}`,
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") {
      console.warn(`Infobip request timed out for path=${path}`);
      throw new HttpError(504, "Le service SMS ne répond pas à temps.");
    }
    console.warn(`Infobip transport error path=${path} type=${(err as Error).name}`);
    throw new HttpError(503, "Le service SMS est momentanément indisponible.");
  }

  let data: Record<string, unknown> = {};
  try {
    const parsed = await response.json();
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      data = parsed as Record<string, unknown>;
    }
  } catch {
    data = {};
  }

  if (!response.ok) {
    const providerError = data.requestError as Record<string, unknown> | undefined;
    const serviceError =
      providerError && typeof providerError.serviceException === "object"
        ? (providerError.serviceException as Record<string, unknown>)
        : {};
    const errorCode =
      typeof serviceError.messageId === "string" ? serviceError.messageId : undefined;

    if (
      verificationRequest &&
      (response.status === 400 ||
        response.status === 404 ||
        (errorCode &&
          [
            "PIN_INVALID",
            "PIN_EXPIRED",
            "PIN_NOT_FOUND",
            "TOO_MANY_ATTEMPTS",
            "MAX_ATTEMPTS_EXCEEDED",
          ].includes(errorCode)))
    ) {
      return { verified: false };
    }

    console.warn(
      `Infobip rejected request path=${path} status=${response.status} code=${errorCode ?? "unspecified"}`,
    );
    if ([400, 404, 422].includes(response.status)) {
      throw new HttpError(
        422,
        "Infobip a refusé la demande. Vérifiez le numéro ou la configuration du compte.",
      );
    }
    throw new HttpError(503, "Infobip n'a pas pu traiter la demande.");
  }
  return data;
}

function requireInternalKey(provided: string | undefined): void {
  const expected = process.env.OMNIA_INTERNAL_API_KEY ?? "";
  if (!expected || !provided || !timingSafeEqualStr(provided, expected)) {
    throw new HttpError(401, "Authentification interne requise.");
  }
}

async function sendSms(phoneNumber: string, message: string): Promise<Record<string, unknown>> {
  const phone = normalizePhone(phoneNumber);
  const sender = (process.env.INFOBIP_SMS_SENDER ?? "InfoSMS").trim() || "InfoSMS";
  const result = await postInfobip("/sms/3/messages", {
    messages: [
      {
        sender,
        destinations: [{ to: phone }],
        content: { text: message },
      },
    ],
  });
  const messages = Array.isArray(result.messages) ? result.messages : [];
  const first =
    messages[0] && typeof messages[0] === "object"
      ? (messages[0] as Record<string, unknown>)
      : {};
  const status =
    first.status && typeof first.status === "object"
      ? (first.status as Record<string, unknown>)
      : {};
  return {
    accepted: true,
    message_id: first.messageId ?? null,
    provider_status: typeof status.name === "string" ? status.name : "accepted_for_processing",
    delivery_confirmed: false,
  };
}

infobipRouter.get("/api/notifications/status", (_req, res) => {
  const baseUrl = process.env.INFOBIP_BASE_URL ?? "";
  const apiKey = process.env.INFOBIP_API_KEY ?? "";
  const appId = process.env.INFOBIP_2FA_APPLICATION_ID ?? "";
  const messageId = process.env.INFOBIP_2FA_MESSAGE_ID ?? "";
  res.json({
    provider: "Infobip",
    sms_configured: Boolean(baseUrl.startsWith("https://") && apiKey),
    otp_configured: Boolean(baseUrl.startsWith("https://") && apiKey && appId && messageId),
    sender_id: process.env.INFOBIP_SMS_SENDER || "InfoSMS",
    transaction_notifications: Boolean(process.env.OMNIA_INTERNAL_API_KEY),
  });
});

infobipRouter.post(
  "/api/security/otp/send",
  asyncHandler(async (req, res) => {
    const body = (req.body ?? {}) as Record<string, unknown>;
    const rawPhone = typeof body.phone_number === "string" ? body.phone_number : "";
    if (rawPhone.length < 8 || rawPhone.length > 20) {
      throw new HttpError(422, "Numéro de téléphone invalide.");
    }
    const phone = normalizePhone(rawPhone);
    const applicationId = (process.env.INFOBIP_2FA_APPLICATION_ID ?? "").trim();
    const messageId = (process.env.INFOBIP_2FA_MESSAGE_ID ?? "").trim();
    const result = await postInfobip("/2fa/2/pin", {
      applicationId,
      messageId,
      from: (process.env.INFOBIP_SMS_SENDER ?? "InfoSMS").trim() || "InfoSMS",
      to: phone,
    });
    const pinId = result.pinId;
    if (typeof pinId !== "string" || !pinId) {
      throw new HttpError(502, "Infobip n'a pas confirmé la création du code.");
    }
    const smsStatus = result.smsStatus;
    res.json({
      sent: true,
      pin_id: pinId,
      expires_in_seconds: 300,
      delivery_status: typeof smsStatus === "string" ? smsStatus : "processing",
    });
  }),
);

infobipRouter.post(
  "/api/security/otp/verify",
  asyncHandler(async (req, res) => {
    const body = (req.body ?? {}) as Record<string, unknown>;
    const pinId = typeof body.pin_id === "string" ? body.pin_id : "";
    const pin = typeof body.pin === "string" ? body.pin : "";
    if (!PIN_ID_PATTERN.test(pinId)) {
      throw new HttpError(422, "Identifiant de vérification invalide.");
    }
    if (!PIN_PATTERN.test(pin)) {
      throw new HttpError(422, "Le code doit contenir 6 chiffres.");
    }
    const result = await postInfobip(`/2fa/2/pin/${pinId}/verify`, { pin }, true);
    if (typeof result.verified !== "boolean") {
      throw new HttpError(502, "Réponse de vérification Infobip invalide.");
    }
    res.json({
      verified: result.verified,
      attempts_remaining: result.attemptsRemaining ?? null,
    });
  }),
);

infobipRouter.post(
  "/api/notifications/sms",
  asyncHandler(async (req, res) => {
    requireInternalKey(req.header("X-Omnia-Internal-Key"));
    const body = (req.body ?? {}) as Record<string, unknown>;
    const phoneNumber = typeof body.phone_number === "string" ? body.phone_number : "";
    const message = typeof body.message === "string" ? body.message : "";
    if (phoneNumber.length < 8 || phoneNumber.length > 20 || !message || message.length > 1200) {
      throw new HttpError(422, "Paramètres SMS invalides.");
    }
    const result = await sendSms(phoneNumber, message);
    res.json(result);
  }),
);

infobipRouter.post(
  "/api/notifications/transaction",
  asyncHandler(async (req, res) => {
    requireInternalKey(req.header("X-Omnia-Internal-Key"));
    const body = (req.body ?? {}) as Record<string, unknown>;
    const phoneNumber = typeof body.phone_number === "string" ? body.phone_number : "";
    const event = typeof body.event === "string" ? body.event : "";
    const reference = typeof body.reference === "string" ? body.reference : "";
    if (
      phoneNumber.length < 8 ||
      phoneNumber.length > 20 ||
      !ALLOWED_TX_EVENTS.has(event) ||
      !TX_REF_PATTERN.test(reference)
    ) {
      throw new HttpError(422, "Paramètres de notification transactionnelle invalides.");
    }

    const messages: Record<string, string> = {
      payment_received:
        `OMNIA : le paiement de la commande ${reference} a été détecté. ` +
        "Vérification en cours ; aucun actif n'a encore été crédité.",
      payment_confirmed:
        `OMNIA : le paiement de la commande ${reference} a été confirmé. ` +
        "Le traitement peut commencer.",
      buy_completed:
        `OMNIA : l'achat associé à la commande ${reference} est terminé. ` +
        "Consultez votre espace OMNIA pour le détail.",
      sell_paid:
        `OMNIA : la vente associée à la commande ${reference} est terminée. ` +
        "Consultez votre espace OMNIA pour le détail du règlement.",
      payment_rejected:
        `OMNIA : le paiement de la commande ${reference} n'a pas pu être confirmé. ` +
        "Veuillez contacter l'assistance avant toute nouvelle tentative.",
    };

    const result = await sendSms(phoneNumber, messages[event]);
    res.json(result);
  }),
);
