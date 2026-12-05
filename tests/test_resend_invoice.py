"""Offline tests for Resend transaction invoice delivery."""
from __future__ import annotations

import base64
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.resend_mail import _format_amount


class _FakeResponse:
    def __init__(self, payload: dict[str, object], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.is_success = 200 <= status_code < 300

    def json(self) -> dict[str, object]:
        return self._payload


class _FakeAsyncClient:
    calls: list[dict[str, object]] = []
    response_payload: dict[str, object] = {"id": "re_test_email_123"}
    response_status = 200

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def post(self, url: str, **kwargs: object) -> _FakeResponse:
        type(self).calls.append({"url": url, **kwargs})
        return _FakeResponse(type(self).response_payload, type(self).response_status)


class ResendInvoiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.env = patch.dict(
            os.environ,
            {
                "RESEND_API_KEY": "re_test_key",
                "RESEND_FROM_EMAIL": "OMNIA Exchange <factures@example.test>",
                "OMNIA_INTERNAL_API_KEY": "internal-test-key",
            },
        )
        self.env.start()
        self.http_client = patch("backend.resend_mail.httpx.AsyncClient", _FakeAsyncClient)
        self.http_client.start()
        _FakeAsyncClient.calls = []
        _FakeAsyncClient.response_payload = {"id": "re_test_email_123"}
        _FakeAsyncClient.response_status = 200

    def tearDown(self) -> None:
        self.http_client.stop()
        self.env.stop()

    def _payload(self) -> dict[str, object]:
        return {
            "customer_name": "Rakoto Andry",
            "customer_email": "client@example.test",
            "reason": "Achat de 100 USDT",
            "amount": "450000",
            "currency": "MGA",
            "transaction_reference": "OMNIA-2026-0001",
            "operation_date": "2026-12-05T14:35:00+03:00",
            "transaction_status": "completed",
        }

    def test_invoice_endpoint_requires_internal_authentication(self) -> None:
        response = self.client.post("/api/notifications/invoice", json=self._payload())
        self.assertEqual(response.status_code, 401)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_pending_operation_cannot_receive_a_completed_invoice(self) -> None:
        payload = self._payload()
        payload["transaction_status"] = "pending"
        response = self.client.post(
            "/api/notifications/invoice",
            headers={"X-Omnia-Internal-Key": "internal-test-key"},
            json=payload,
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_invoice_email_contains_pdf_and_idempotency_key(self) -> None:
        response = self.client.post(
            "/api/notifications/invoice",
            headers={"X-Omnia-Internal-Key": "internal-test-key"},
            json=self._payload(),
        )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(result["sent"])
        self.assertTrue(result["invoice_number"].startswith("OMX-20261205-"))
        self.assertEqual(result["email_id"], "re_test_email_123")
        self.assertFalse(result["delivery_confirmed"])

        call = _FakeAsyncClient.calls[-1]
        self.assertEqual(call["url"], "https://api.resend.com/emails")
        self.assertEqual(call["headers"]["Authorization"], "Bearer re_test_key")
        self.assertEqual(call["headers"]["Idempotency-Key"], "omnia-invoice/OMNIA-2026-0001")
        attachment = call["json"]["attachments"][0]
        self.assertEqual(attachment["content_type"], "application/pdf")
        pdf_bytes = base64.b64decode(attachment["content"])
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertIn("OMNIA EXCHANGE", call["json"]["html"])

    def test_operation_date_must_include_timezone(self) -> None:
        payload = self._payload()
        payload["operation_date"] = "2026-12-05T14:35:00"
        response = self.client.post(
            "/api/notifications/invoice",
            headers={"X-Omnia-Internal-Key": "internal-test-key"},
            json=payload,
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_amount_formatter_keeps_integer_zeroes(self) -> None:
        self.assertEqual(_format_amount(__import__("decimal").Decimal("1500")), "1\u00a0500")
        self.assertEqual(_format_amount(__import__("decimal").Decimal("1500.50")), "1\u00a0500,5")

    def test_email_status_does_not_reveal_secret(self) -> None:
        response = self.client.get("/api/notifications/email/status")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["configured"])
        self.assertNotIn("re_test_key", response.text)


if __name__ == "__main__":
    unittest.main()
