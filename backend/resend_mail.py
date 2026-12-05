"""OMNIA Exchange transactional invoices sent through Resend.

This endpoint is intentionally server-to-server. It only accepts completed
operations from trusted internal callers; a member request or a pending
payment must never be presented as a completed transaction.
"""
from __future__ import annotations

import base64
import html
import hmac
import logging
import os
import re
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
import reportlab
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

logger = logging.getLogger("omnia.resend")
router = APIRouter()

RESEND_API_URL = "https://api.resend.com/emails"
MADAGASCAR_TZ = ZoneInfo("Indian/Antananarivo")
_REFERENCE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{2,63}$")
_EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


class TransactionInvoiceRequest(BaseModel):
    """The minimum facts required to issue a transaction invoice."""

    customer_name: str = Field(min_length=1, max_length=120)
    customer_email: str = Field(min_length=5, max_length=254)
    reason: str = Field(min_length=2, max_length=180)
    amount: Decimal = Field(gt=Decimal("0"), max_digits=28, decimal_places=12)
    currency: str = Field(min_length=2, max_length=10, pattern=r"^[A-Z0-9]{2,10}$")
    transaction_reference: str = Field(min_length=3, max_length=64)
    operation_date: datetime
    # A literal status makes it impossible to issue this document for a
    # pending, rejected, merely approved, or manually-follow-up request.
    transaction_status: Literal["completed"]

    @field_validator("customer_name", "reason")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Ce champ ne peut pas être vide.")
        return cleaned

    @field_validator("customer_email")
    @classmethod
    def validate_customer_email(cls, value: str) -> str:
        cleaned = value.strip()
        if not _EMAIL_PATTERN.fullmatch(cleaned):
            raise ValueError("Adresse e-mail du client invalide.")
        return cleaned

    @field_validator("transaction_reference")
    @classmethod
    def validate_reference(cls, value: str) -> str:
        cleaned = value.strip()
        if not _REFERENCE_PATTERN.fullmatch(cleaned):
            raise ValueError("Référence de transaction invalide.")
        return cleaned

    @field_validator("operation_date")
    @classmethod
    def require_timezone_aware_date(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("La date d'opération doit inclure son fuseau horaire.")
        return value


def _require_internal_key(provided: str | None) -> None:
    expected = os.getenv("OMNIA_INTERNAL_API_KEY", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="L'authentification interne des notifications n'est pas configurée.",
        )
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Authentification interne requise.")


def _resend_config() -> tuple[str, str]:
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    sender = os.getenv("RESEND_FROM_EMAIL", "").strip()
    if not api_key or not sender:
        raise HTTPException(
            status_code=503,
            detail="Resend n'est pas encore configuré côté serveur.",
        )
    return api_key, sender


def _local_operation_date(value: datetime) -> datetime:
    return value.astimezone(MADAGASCAR_TZ)


def _format_amount(value: Decimal) -> str:
    rendered = format(value, ",f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered.replace(",", "\u00a0").replace(".", ",")


def _register_invoice_fonts() -> tuple[str, str]:
    """Use ReportLab's bundled Vera fonts for French and Malagasy names."""
    normal_name = "OmniaVera"
    bold_name = "OmniaVeraBold"
    registered = set(pdfmetrics.getRegisteredFontNames())
    font_dir = Path(reportlab.__file__).resolve().parent / "fonts"
    normal_path = font_dir / "Vera.ttf"
    bold_path = font_dir / "VeraBd.ttf"
    if normal_name not in registered and normal_path.exists():
        pdfmetrics.registerFont(TTFont(normal_name, str(normal_path)))
    if bold_name not in registered and bold_path.exists():
        pdfmetrics.registerFont(TTFont(bold_name, str(bold_path)))
    if normal_name in pdfmetrics.getRegisteredFontNames() and bold_name in pdfmetrics.getRegisteredFontNames():
        return normal_name, bold_name
    return "Helvetica", "Helvetica-Bold"


def _invoice_number(payload: TransactionInvoiceRequest, local_date: datetime) -> str:
    safe_reference = re.sub(r"[^A-Za-z0-9-]", "-", payload.transaction_reference).strip("-")
    return f"OMX-{local_date:%Y%m%d}-{safe_reference.upper()}"


def _build_invoice_pdf(
    payload: TransactionInvoiceRequest,
    invoice_number: str,
    local_date: datetime,
) -> bytes:
    normal_font, bold_font = _register_invoice_fonts()
    buffer = BytesIO()
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="OmniaTitle",
        parent=styles["Title"],
        fontName=bold_font,
        fontSize=19,
        leading=23,
        textColor=colors.HexColor("#111827"),
        alignment=TA_LEFT,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="OmniaBody",
        parent=styles["BodyText"],
        fontName=normal_font,
        fontSize=9.5,
        leading=14,
        textColor=colors.HexColor("#263244"),
    ))
    styles.add(ParagraphStyle(
        name="OmniaSmall",
        parent=styles["BodyText"],
        fontName=normal_font,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#687386"),
    ))
    styles.add(ParagraphStyle(
        name="OmniaLabel",
        parent=styles["BodyText"],
        fontName=bold_font,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#687386"),
    ))
    styles.add(ParagraphStyle(
        name="OmniaAmount",
        parent=styles["BodyText"],
        fontName=bold_font,
        fontSize=17,
        leading=21,
        textColor=colors.white,
    ))
    styles.add(ParagraphStyle(
        name="OmniaRight",
        parent=styles["BodyText"],
        fontName=normal_font,
        fontSize=8.5,
        leading=12,
        alignment=TA_RIGHT,
        textColor=colors.HexColor("#687386"),
    ))

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=46,
        bottomMargin=48,
        title=f"Facture de transaction {invoice_number}",
        author="OMNIA Exchange",
        subject=f"Transaction {payload.transaction_reference}",
    )
    customer_name = html.escape(payload.customer_name)
    customer_email = html.escape(payload.customer_email)
    reason = html.escape(payload.reason)
    reference = html.escape(payload.transaction_reference)
    amount = html.escape(_format_amount(payload.amount))
    operation_label = local_date.strftime("%d/%m/%Y à %H:%M:%S") + " (heure de Madagascar)"

    story = [
        Paragraph("FACTURE DE TRANSACTION", styles["OmniaTitle"]),
        Paragraph("Justificatif électronique d'une opération finalisée", styles["OmniaSmall"]),
        Spacer(1, 20),
    ]

    meta = Table([
        [
            Paragraph("<b>NUMÉRO DE FACTURE</b><br/>" + html.escape(invoice_number), styles["OmniaBody"]),
            Paragraph("<b>RÉFÉRENCE DE TRANSACTION</b><br/>" + reference, styles["OmniaRight"]),
        ],
        [
            Paragraph("<b>DATE D'ÉMISSION</b><br/>" + local_date.strftime("%d/%m/%Y"), styles["OmniaBody"]),
            Paragraph("<b>DATE DE L'OPÉRATION</b><br/>" + html.escape(operation_label), styles["OmniaRight"]),
        ],
    ], colWidths=[245, 245])
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F6FA")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#E1E6EE")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E1E6EE")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 11),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
    ]))
    story.extend([meta, Spacer(1, 22)])

    story.append(Paragraph("CLIENT", styles["OmniaLabel"]))
    story.append(Spacer(1, 5))
    story.append(Paragraph(f"<b>{customer_name}</b><br/>{customer_email}", styles["OmniaBody"]))
    story.append(Spacer(1, 20))

    details = Table([
        [Paragraph("<b>MOTIF DE L'OPÉRATION</b>", styles["OmniaLabel"]), Paragraph("<b>STATUT</b>", styles["OmniaLabel"])],
        [Paragraph(reason, styles["OmniaBody"]), Paragraph("VALIDÉE · TERMINÉE", styles["OmniaBody"])],
    ], colWidths=[365, 125])
    details.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F4F6FA")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#E1E6EE")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E1E6EE")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 11),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 11),
    ]))
    story.extend([details, Spacer(1, 20)])

    total = Table([[Paragraph(
        f"MONTANT DE LA TRANSACTION<br/><font size='17'><b>{amount} {html.escape(payload.currency)}</b></font>",
        styles["OmniaAmount"],
    )]], colWidths=[490])
    total.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#111827")),
        ("BOX", (0, 0), (-1, -1), 0, colors.HexColor("#111827")),
        ("LEFTPADDING", (0, 0), (-1, -1), 16),
        ("RIGHTPADDING", (0, 0), (-1, -1), 16),
        ("TOPPADDING", (0, 0), (-1, -1), 15),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 15),
    ]))
    story.extend([total, Spacer(1, 28)])

    signature = Table([[
        Paragraph(
            "<b>OMNIA EXCHANGE</b><br/>"
            "Service des transactions<br/>"
            "<font size='8'>Document émis électroniquement par OMNIA Exchange.</font>",
            styles["OmniaBody"],
        ),
        Paragraph("<b>Signature OMNIA Exchange</b><br/><font size='8'>Émission électronique</font>", styles["OmniaRight"]),
    ]], colWidths=[300, 190])
    signature.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 1, colors.HexColor("#D94A42")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
    ]))
    story.extend([
        signature,
        Spacer(1, 24),
        Paragraph(
            "Conservez ce justificatif pour vos dossiers. Pour toute question concernant cette opération, "
            "contactez l'assistance OMNIA Exchange en indiquant la référence de transaction.",
            styles["OmniaSmall"],
        ),
    ])

    def draw_page(canvas, document) -> None:
        canvas.saveState()
        width, height = A4
        canvas.setFillColor(colors.HexColor("#111827"))
        canvas.rect(0, height - 28, width, 28, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor("#D94A42"))
        canvas.rect(0, height - 31, width, 3, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor("#FFFFFF"))
        canvas.setFont(bold_font, 10)
        canvas.drawString(42, height - 19, "OMNIA EXCHANGE")
        canvas.setFillColor(colors.HexColor("#687386"))
        canvas.setFont(normal_font, 8)
        canvas.drawCentredString(width / 2, 25, "OMNIA EXCHANGE · Facture de transaction · " + invoice_number)
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_page, onLaterPages=draw_page)
    return buffer.getvalue()


def _build_email_html(
    payload: TransactionInvoiceRequest,
    invoice_number: str,
    local_date: datetime,
) -> str:
    customer_name = html.escape(payload.customer_name)
    reason = html.escape(payload.reason)
    reference = html.escape(payload.transaction_reference)
    amount = html.escape(_format_amount(payload.amount))
    currency = html.escape(payload.currency)
    date_text = html.escape(local_date.strftime("%d/%m/%Y à %H:%M:%S") + " (heure de Madagascar)")
    return f"""
    <div style="margin:0;background:#f3f4f6;padding:32px 12px;font-family:Arial,sans-serif;color:#172033">
      <div style="max-width:620px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:14px;overflow:hidden">
        <div style="background:#111827;border-bottom:4px solid #d94a42;padding:24px 28px;color:#ffffff">
          <div style="font-size:20px;font-weight:800;letter-spacing:1px">OMNIA EXCHANGE</div>
          <div style="margin-top:8px;font-size:12px;color:#cbd5e1">FACTURE DE TRANSACTION</div>
        </div>
        <div style="padding:28px">
          <p>Bonjour {customer_name},</p>
          <p>Votre opération est terminée. Vous trouverez votre facture PDF en pièce jointe.</p>
          <table style="width:100%;border-collapse:collapse;font-size:14px">
            <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Numéro de facture</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right;font-weight:700">{html.escape(invoice_number)}</td></tr>
            <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Motif</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right">{reason}</td></tr>
            <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Montant</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right;font-weight:800">{amount} {currency}</td></tr>
            <tr><td style="padding:11px;border-bottom:1px solid #e5e7eb;color:#64748b">Référence</td><td style="padding:11px;border-bottom:1px solid #e5e7eb;text-align:right">{reference}</td></tr>
            <tr><td style="padding:11px;color:#64748b">Date d'opération</td><td style="padding:11px;text-align:right">{date_text}</td></tr>
          </table>
          <p style="margin-top:26px">Cordialement,<br><strong>OMNIA Exchange</strong><br><span style="color:#64748b;font-size:12px">Service des transactions</span></p>
        </div>
      </div>
    </div>
    """


@router.get("/api/notifications/email/status")
async def resend_status() -> dict[str, object]:
    """Expose Resend readiness without revealing keys or the sender address."""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    sender = os.getenv("RESEND_FROM_EMAIL", "").strip()
    internal_key = os.getenv("OMNIA_INTERNAL_API_KEY", "").strip()
    return {
        "provider": "Resend",
        "configured": bool(api_key and sender and internal_key),
        "api_key_configured": bool(api_key),
        "sender_configured": bool(sender),
        "internal_auth_configured": bool(internal_key),
        "invoice_format": "PDF",
        "delivery_confirmation": "available through Resend email webhooks when configured",
    }


@router.post("/api/notifications/invoice")
async def send_transaction_invoice(
    payload: TransactionInvoiceRequest,
    x_omnia_internal_key: str | None = Header(
        default=None,
        alias="X-Omnia-Internal-Key",
    ),
) -> dict[str, object]:
    """Send a PDF invoice for a completed transaction to its customer.

    This route does not approve payments, alter balances, or settle transactions.
    It must only be called by a trusted backend after the operation is finalized.
    """
    _require_internal_key(x_omnia_internal_key)
    api_key, sender = _resend_config()

    local_date = _local_operation_date(payload.operation_date)
    invoice_number = _invoice_number(payload, local_date)
    pdf_bytes = _build_invoice_pdf(payload, invoice_number, local_date)
    encoded_pdf = base64.b64encode(pdf_bytes).decode("ascii")
    filename = f"Facture-{invoice_number}.pdf"

    request_body = {
        "from": sender,
        "to": [payload.customer_email],
        "subject": f"Facture OMNIA Exchange — {payload.transaction_reference}",
        "html": _build_email_html(payload, invoice_number, local_date),
        "text": (
            f"Bonjour {payload.customer_name},\n\n"
            f"Votre opération est terminée. Facture : {invoice_number}.\n"
            f"Motif : {payload.reason}\n"
            f"Montant : {_format_amount(payload.amount)} {payload.currency}\n"
            f"Référence : {payload.transaction_reference}\n"
            f"Date : {local_date.strftime('%d/%m/%Y à %H:%M:%S')} (heure de Madagascar).\n\n"
            "Cordialement,\nOMNIA Exchange"
        ),
        "attachments": [
            {
                "filename": filename,
                "content": encoded_pdf,
                "content_type": "application/pdf",
            }
        ],
        "tags": [
            {"name": "category", "value": "transaction-invoice"},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        # Resend retains idempotency keys for 24 hours. The durable transaction
        # ledger must also enforce a permanent one-invoice-per-reference rule.
        "Idempotency-Key": f"omnia-invoice/{payload.transaction_reference}",
    }

    try:
        timeout = httpx.Timeout(12.0, connect=5.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            response = await client.post(
                RESEND_API_URL,
                headers=headers,
                json=request_body,
            )
    except httpx.TimeoutException:
        logger.warning("Resend invoice request timed out")
        raise HTTPException(
            status_code=504,
            detail="Resend n'a pas répondu à temps. Vérifiez le journal des e-mails avant de réessayer.",
        ) from None
    except httpx.RequestError as exc:
        logger.warning("Resend invoice transport error type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Le service d'e-mail est momentanément indisponible.",
        ) from None

    if not response.is_success:
        logger.warning("Resend rejected invoice request status=%s", response.status_code)
        if response.status_code in {400, 401, 403, 404, 409, 422}:
            raise HTTPException(
                status_code=502,
                detail="Resend a refusé l'envoi. Vérifiez la clé API, le domaine expéditeur et la référence de transaction.",
            )
        raise HTTPException(
            status_code=503,
            detail="Resend ne peut pas traiter la facture pour le moment.",
        )

    try:
        provider_result = response.json()
    except ValueError:
        provider_result = {}
    email_id = provider_result.get("id") if isinstance(provider_result, dict) else None
    if not isinstance(email_id, str) or not email_id:
        logger.warning("Resend invoice response did not include an email ID")
        raise HTTPException(
            status_code=502,
            detail="Resend n'a pas confirmé la création de l'e-mail.",
        )

    return {
        "sent": True,
        "provider": "Resend",
        "email_id": email_id,
        "invoice_number": invoice_number,
        "transaction_reference": payload.transaction_reference,
        "attachment": filename,
        "delivery_confirmed": False,
    }
