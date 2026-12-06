import express from "express";
import PDFDocument from "pdfkit";
import { asyncHandler, fetchWithTimeout, HttpError, timingSafeEqualStr } from "./utils.js";

export const resendRouter = express.Router();

const RESEND_API_URL = "https://api.resend.com/emails";
const REFERENCE_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._/-]{2,63}$/;
const EMAIL_PATTERN =
  /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/;
const CURRENCY_PATTERN = /^[A-Z0-9]{2,10}$/;

function requireInternalKey(provided: string | undefined): void {
  const expected = (process.env.OMNIA_INTERNAL_API_KEY ?? "").trim();
  if (!expected) {
    throw new HttpError(503, "L'authentification interne des notifications n'est pas configurée.");
  }
  if (!provided || !timingSafeEqualStr(provided, expected)) {
    throw new HttpError(401, "Authentification interne requise.");
  }
}

function resendConfig(): { apiKey: string; sender: string } {
  const apiKey = (process.env.RESEND_API_KEY ?? "").trim();
  const sender = (process.env.RESEND_FROM_EMAIL ?? "").trim();
  if (!apiKey || !sender) {
    throw new HttpError(503, "Resend n'est pas encore configuré côté serveur.");
  }
  return { apiKey, sender };
}

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (ch) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch] ?? ch),
  );
}

function formatMadagascarDate(date: Date): { yyyymmdd: string; ddmmyyyy: string; label: string } {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Indian/Antananarivo",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).formatToParts(date);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "00";
  const year = get("year");
  const month = get("month");
  const day = get("day");
  const hour = get("hour");
  const minute = get("minute");
  const second = get("second");
  return {
    yyyymmdd: `${year}${month}${day}`,
    ddmmyyyy: `${day}/${month}/${year}`,
    label: `${day}/${month}/${year} à ${hour}:${minute}:${second} (heure de Madagascar)`,
  };
}

function formatAmount(rawAmount: string): string {
  const num = Number(rawAmount);
  if (!Number.isFinite(num)) return rawAmount;
  const formatted = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 12 }).format(num);
  return formatted;
}

function buildInvoicePdf(params: {
  customerName: string;
  customerEmail: string;
  reason: string;
  amountFormatted: string;
  currency: string;
  reference: string;
  invoiceNumber: string;
  issuedDate: string;
  operationLabel: string;
}): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const doc = new PDFDocument({
      size: "A4",
      margins: { top: 60, bottom: 50, left: 42, right: 42 },
      info: {
        Title: `Facture de transaction ${params.invoiceNumber}`,
        Author: "OMNIA Exchange",
        Subject: `Transaction ${params.reference}`,
      },
    });
    const chunks: Buffer[] = [];
    doc.on("data", (chunk: Buffer) => chunks.push(chunk));
    doc.on("end", () => resolve(Buffer.concat(chunks)));
    doc.on("error", reject);

    const width = doc.page.width;
    doc.rect(0, 0, width, 28).fill("#111827");
    doc.rect(0, 28, width, 3).fill("#D94A42");
    doc.fillColor("#FFFFFF").font("Helvetica-Bold").fontSize(10).text("OMNIA EXCHANGE", 42, 9);

    doc.fillColor("#111827").font("Helvetica-Bold").fontSize(19).text("FACTURE DE TRANSACTION", 42, 54);
    doc
      .fillColor("#687386")
      .font("Helvetica")
      .fontSize(8.5)
      .text("Justificatif électronique d'une opération finalisée", 42, 78);

    doc.rect(42, 106, 511, 74).fillAndStroke("#F4F6FA", "#E1E6EE");
    doc.fillColor("#263244").font("Helvetica-Bold").fontSize(8).text("NUMÉRO DE FACTURE", 54, 116);
    doc.font("Helvetica").fontSize(9.5).text(params.invoiceNumber, 54, 128);
    doc.font("Helvetica-Bold").fontSize(8).text("DATE D'ÉMISSION", 54, 148);
    doc.font("Helvetica").fontSize(9.5).text(params.issuedDate, 54, 160);

    doc.font("Helvetica-Bold").fontSize(8).text("RÉFÉRENCE DE TRANSACTION", 300, 116);
    doc.font("Helvetica").fontSize(9.5).text(params.reference, 300, 128);
    doc.font("Helvetica-Bold").fontSize(8).text("DATE DE L'OPÉRATION", 300, 148);
    doc.font("Helvetica").fontSize(9).text(params.operationLabel, 300, 160);

    doc.fillColor("#687386").font("Helvetica-Bold").fontSize(8).text("CLIENT", 42, 200);
    doc.fillColor("#263244").font("Helvetica-Bold").fontSize(10).text(params.customerName, 42, 214);
    doc.font("Helvetica").fontSize(9.5).text(params.customerEmail, 42, 229);

    doc.rect(42, 260, 511, 58).fillAndStroke("#F4F6FA", "#E1E6EE");
    doc.fillColor("#687386").font("Helvetica-Bold").fontSize(8).text("MOTIF DE L'OPÉRATION", 54, 270);
    doc.text("STATUT", 410, 270);
    doc.fillColor("#263244").font("Helvetica").fontSize(9.5).text(params.reason, 54, 286, { width: 340 });
    doc.font("Helvetica-Bold").text("VALIDÉE · TERMINÉE", 410, 286);

    doc.rect(42, 340, 511, 56).fill("#111827");
    doc.fillColor("#FFFFFF").font("Helvetica-Bold").fontSize(9).text("MONTANT DE LA TRANSACTION", 58, 352);
    doc.fontSize(17).text(`${params.amountFormatted} ${params.currency}`, 58, 367);

    doc.moveTo(42, 430).lineTo(553, 430).strokeColor("#D94A42").lineWidth(1).stroke();
    doc.fillColor("#263244").font("Helvetica-Bold").fontSize(9.5).text("OMNIA EXCHANGE", 42, 444);
    doc.font("Helvetica").fontSize(9).text("Service des transactions", 42, 458);
    doc.fillColor("#687386").fontSize(8).text("Document émis électroniquement par OMNIA Exchange.", 42, 472);
    doc.fillColor("#263244").font("Helvetica-Bold").fontSize(8.5).text("Signature OMNIA Exchange", 410, 444);
    doc.fillColor("#687386").font("Helvetica").fontSize(8).text("Émission électronique", 410, 458);

    doc
      .fontSize(8)
      .text(
        "Conservez ce justificatif pour vos dossiers. Pour toute question concernant cette opération, contactez l'assistance OMNIA Exchange en indiquant la référence de transaction.",
        42,
        510,
        { width: 511 },
      );

    doc.text(
      `OMNIA EXCHANGE · Facture de transaction · ${params.invoiceNumber}`,
      42,
      doc.page.height - 35,
      { align: "center", width: 511 },
    );
    doc.end();
  });
}

resendRouter.get("/api/notifications/email/status", (_req, res) => {
  const apiKey = (process.env.RESEND_API_KEY ?? "").trim();
  const sender = (process.env.RESEND_FROM_EMAIL ?? "").trim();
  const internalKey = (process.env.OMNIA_INTERNAL_API_KEY ?? "").trim();
  res.json({
    provider: "Resend",
    configured: Boolean(apiKey && sender && internalKey),
    api_key_configured: Boolean(apiKey),
    sender_configured: Boolean(sender),
    internal_auth_configured: Boolean(internalKey),
    invoice_format: "PDF",
    delivery_confirmation: "available through Resend email webhooks when configured",
  });
});

resendRouter.post(
  "/api/notifications/invoice",
  asyncHandler(async (req, res) => {
    requireInternalKey(req.header("X-Omnia-Internal-Key"));
    const { apiKey, sender } = resendConfig();

    const body = (req.body ?? {}) as Record<string, unknown>;
    const customerName = String(body.customer_name ?? "").trim();
    const customerEmail = String(body.customer_email ?? "").trim();
    const reason = String(body.reason ?? "").trim();
    const amountRaw = String(body.amount ?? "").trim();
    const amountNum = Number(amountRaw);
    const currency = String(body.currency ?? "").trim();
    const reference = String(body.transaction_reference ?? "").trim();
    const opDateRaw = String(body.operation_date ?? "").trim();
    const txStatus = body.transaction_status;

    if (!customerName || customerName.length > 120) {
      throw new HttpError(422, "Nom du client invalide.");
    }
    if (!EMAIL_PATTERN.test(customerEmail) || customerEmail.length > 254) {
      throw new HttpError(422, "Adresse e-mail du client invalide.");
    }
    if (reason.length < 2 || reason.length > 180) {
      throw new HttpError(422, "Motif invalide.");
    }
    if (!Number.isFinite(amountNum) || amountNum <= 0) {
      throw new HttpError(422, "Montant invalide.");
    }
    if (!CURRENCY_PATTERN.test(currency)) {
      throw new HttpError(422, "Devise invalide.");
    }
    if (!REFERENCE_PATTERN.test(reference)) {
      throw new HttpError(422, "Référence de transaction invalide.");
    }
    if (!/(Z|[+-]\d{2}:\d{2})$/.test(opDateRaw)) {
      throw new HttpError(422, "La date d'opération doit inclure son fuseau horaire.");
    }
    const opDate = new Date(opDateRaw);
    if (Number.isNaN(opDate.getTime())) {
      throw new HttpError(422, "Date d'opération invalide.");
    }
    if (txStatus !== "completed") {
      throw new HttpError(422, "Le statut de transaction doit être 'completed'.");
    }

    const localDate = formatMadagascarDate(opDate);
    const safeRef = reference.replace(/[^A-Za-z0-9-]/g, "-").replace(/^-+|-+$/g, "");
    const invoiceNumber = `OMX-${localDate.yyyymmdd}-${safeRef.toUpperCase()}`;
    const amountFormatted = formatAmount(amountRaw);

    const pdfBytes = await buildInvoicePdf({
      customerName,
      customerEmail,
      reason,
      amountFormatted,
      currency,
      reference,
      invoiceNumber,
      issuedDate: localDate.ddmmyyyy,
      operationLabel: localDate.label,
    });
    const encodedPdf = pdfBytes.toString("base64");
    const filename = `Facture-${invoiceNumber}.pdf`;

    const htmlBody = `
      <div style="margin:0;background:#f3f4f6;padding:32px 12px;font-family:Arial,sans-serif;color:#172033">
        <div style="max-width:620px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:14px;overflow:hidden">
          <div style="background:#111827;border-bottom:4px solid #d94a42;padding:24px 28px;color:#ffffff">
            <div style="font-size:20px;font-weight:800;letter-spacing:1px">OMNIA EXCHANGE</div>
            <div style="margin-top:8px;font-size:12px;color:#cbd5e1">FACTURE DE TRANSACTION</div>
          </div>
          <div style="padding:28px">
            <p>Bonjour ${escapeHtml(customerName)},</p>
            <p>Votre opération est terminée. Vous trouverez votre facture PDF en pièce jointe.</p>
            <table style="width:100%;border-collapse:collapse;font-size:14px">
              <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Numéro de facture</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right;font-weight:700">${escapeHtml(invoiceNumber)}</td></tr>
              <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Motif</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right">${escapeHtml(reason)}</td></tr>
              <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Montant</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right;font-weight:800">${escapeHtml(amountFormatted)} ${escapeHtml(currency)}</td></tr>
              <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Référence</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right">${escapeHtml(reference)}</td></tr>
              <tr><td style="padding:11px;color:#64748b">Date d'opération</td><td style="padding:11px;text-align:right">${escapeHtml(localDate.label)}</td></tr>
            </table>
            <p style="margin-top:26px">Cordialement,<br><strong>OMNIA Exchange</strong><br><span style="color:#64748b;font-size:12px">Service des transactions</span></p>
          </div>
        </div>
      </div>
    `;

    let response: globalThis.Response;
    try {
      response = await fetchWithTimeout(RESEND_API_URL, {
        method: "POST",
        timeoutMs: 12000,
        headers: {
          Authorization: `Bearer ${apiKey}`,
          "Content-Type": "application/json",
          "Idempotency-Key": `omnia-invoice/${reference}`,
        },
        body: JSON.stringify({
          from: sender,
          to: [customerEmail],
          subject: `Facture OMNIA Exchange — ${reference}`,
          html: htmlBody,
          text:
            `Bonjour ${customerName},\n\n` +
            `Votre opération est terminée. Facture : ${invoiceNumber}.\n` +
            `Motif : ${reason}\n` +
            `Montant : ${amountFormatted} ${currency}\n` +
            `Référence : ${reference}\n` +
            `Date : ${localDate.label}.\n\n` +
            "Cordialement,\nOMNIA Exchange",
          attachments: [
            {
              filename,
              content: encodedPdf,
              content_type: "application/pdf",
            },
          ],
          tags: [{ name: "category", value: "transaction-invoice" }],
        }),
      });
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        throw new HttpError(
          504,
          "Resend n'a pas répondu à temps. Vérifiez le journal des e-mails avant de réessayer.",
        );
      }
      throw new HttpError(503, "Le service d'e-mail est momentanément indisponible.");
    }

    if (!response.ok) {
      if ([400, 401, 403, 404, 409, 422].includes(response.status)) {
        throw new HttpError(
          502,
          "Resend a refusé l'envoi. Vérifiez la clé API, le domaine expéditeur et la référence de transaction.",
        );
      }
      throw new HttpError(503, "Resend ne peut pas traiter la facture pour le moment.");
    }

    let providerResult: Record<string, unknown> = {};
    try {
      const parsed = await response.json();
      if (parsed && typeof parsed === "object") providerResult = parsed as Record<string, unknown>;
    } catch {
      providerResult = {};
    }

    const emailId = providerResult.id;
    if (typeof emailId !== "string" || !emailId) {
      throw new HttpError(502, "Resend n'a pas confirmé la création de l'e-mail.");
    }

    res.json({
      sent: true,
      provider: "Resend",
      email_id: emailId,
      invoice_number: invoiceNumber,
      transaction_reference: reference,
      attachment: filename,
      delivery_confirmed: false,
    });
  }),
);
