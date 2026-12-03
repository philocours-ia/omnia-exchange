"""Regression tests for Telerivet WhatsApp and incoming-message webhooks."""
from __future__ import annotations

import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.main import app


class _FakeResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, object]:
        return self.payload


class _FakeAsyncClient:
    calls: list[dict[str, object]] = []
    existing_rows: list[dict[str, object]] = []

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def get(self, url: str, **kwargs: object) -> _FakeResponse:
        type(self).calls.append({"method": "GET", "url": url, **kwargs})
        return _FakeResponse({"data": type(self).existing_rows})

    async def post(self, url: str, **kwargs: object) -> _FakeResponse:
        type(self).calls.append({"method": "POST", "url": url, **kwargs})
        if url.endswith("/messages/send"):
            return _FakeResponse({"id": "MSG-whatsapp-out", "status": "queued"})
        return _FakeResponse({"id": "DR-test-receipt"})


class TelerivetWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.env = patch.dict(
            os.environ,
            {
                "TELERIVET_WEBHOOK_SECRET": "test-webhook-secret",
                "TELERIVET_WHATSAPP_WEBHOOK_SECRET": "test-whatsapp-secret",
                "TELERIVET_API_KEY": "test-api-key",
                "TELERIVET_PROJECT_ID": "PJ-test",
                "TELERIVET_RECEIPTS_TABLE_ID": "DT-test",
                "TELERIVET_WHATSAPP_PHONE_ID": "PN-whatsapp",
                "TELERIVET_WHATSAPP_WEBHOOK_TOKEN": "test-wa-token",
                "GEMINI_API_KEY": "test-gemini-key",
                "GEMINI_MODEL": "gemini-test",
                "OMNIA_INTERNAL_API_KEY": "test-internal-key",
            },
        )
        self.env.start()
        self.async_client = patch("backend.telerivet.httpx.AsyncClient", _FakeAsyncClient)
        self.async_client.start()
        self.guide_reply = patch(
            "backend.telerivet.generate_whatsapp_reply",
            new=AsyncMock(return_value="Bonjour ! Je suis le guide OMNIA."),
        )
        self.guide_reply.start()
        _FakeAsyncClient.calls = []
        _FakeAsyncClient.existing_rows = []

    def tearDown(self) -> None:
        self.guide_reply.stop()
        self.async_client.stop()
        self.env.stop()

    def _incoming(self, message_id: str = "MSG-1"):
        return self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={
                "secret": "test-webhook-secret",
                "event": "incoming_message",
                "id": message_id,
                "message_type": "sms",
                "content": "MVola: paiement reçu 25 000 Ar",
                "from_number": "+261340000000",
                "from_number_e164": "+261340000000",
                "project_id": "PJ-test",
                "time_created": "1796310000",
            },
        )

    def test_rejects_invalid_secret(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={"secret": "wrong", "event": "incoming_message", "id": "MSG-1"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_stores_mobile_money_message_as_pending_review(self) -> None:
        response = self._incoming()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["stored"])
        self.assertEqual(response.json()["verification_status"], "PENDING_REVIEW")
        self.assertFalse(response.json()["automatic_crypto_credit"])
        self.assertEqual(len(_FakeAsyncClient.calls), 2)
        self.assertEqual(_FakeAsyncClient.calls[0]["method"], "GET")
        self.assertEqual(
            _FakeAsyncClient.calls[0]["url"],
            "https://api.telerivet.com/v1/projects/PJ-test/tables/DT-test/rows",
        )
        self.assertEqual(
            _FakeAsyncClient.calls[0]["params"]["vars[telerivet_msg_id]"],
            "MSG-1",
        )
        insert = _FakeAsyncClient.calls[1]
        self.assertEqual(insert["method"], "POST")
        payload = insert["json"]
        self.assertEqual(payload["vars"]["telerivet_msg_id"], "MSG-1")
        self.assertEqual(payload["vars"]["verification_status"], "PENDING_REVIEW")
        self.assertEqual(payload["from_number"], "+261340000000")

    def test_duplicate_telerivet_message_reuses_existing_row(self) -> None:
        _FakeAsyncClient.existing_rows = [{
            "id": "DR-already-stored",
            "vars": {"verification_status": "PENDING_REVIEW"},
        }]
        response = self._incoming()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["duplicate"])
        self.assertEqual(response.json()["receipt_row_id"], "DR-already-stored")
        self.assertEqual(len(_FakeAsyncClient.calls), 1)
        self.assertEqual(_FakeAsyncClient.calls[0]["method"], "GET")

    def test_whatsapp_message_without_authentication_is_rejected(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={
                "secret": "",
                "event": "incoming_message",
                "id": "MSG-WA-0",
                "message_type": "text",
                "phone_id": "PN-whatsapp",
                "project_id": "PJ-test",
                "content": "Bonjour OMNIA",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_token_authenticated_whatsapp_message_gets_gemini_reply(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message/test-wa-token",
            data={
                "secret": "",
                "event": "incoming_message",
                "id": "MSG-WA-1",
                "message_type": "text",
                "phone_id": "PN-whatsapp",
                "project_id": "PJ-test",
                "from_number": "+261340000000",
                "from_number_e164": "+261340000000",
                "content": "Bonjour OMNIA",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["whatsapp_reply_sent"])
        self.assertTrue(response.json()["ai_generated"])
        self.assertFalse(response.json()["stored_as_payment_receipt"])
        self.assertEqual(len(_FakeAsyncClient.calls), 1)
        call = _FakeAsyncClient.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(call["url"].endswith("/projects/PJ-test/messages/send"))
        self.assertEqual(call["json"]["message_type"], "chat")
        self.assertEqual(call["json"]["route_id"], "PN-whatsapp")
        self.assertEqual(call["json"]["to_number"], "+261340000000")

    def test_whatsapp_token_cannot_authorize_another_route(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message/test-wa-token",
            data={
                "event": "incoming_message",
                "id": "MSG-WA-2",
                "message_type": "text",
                "phone_id": "PN-unknown",
                "project_id": "PJ-test",
                "from_number_e164": "+261340000000",
                "content": "Bonjour",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_whatsapp_message_with_valid_form_secret_gets_reply(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={
                "secret": "test-whatsapp-secret",
                "event": "incoming_message",
                "id": "MSG-WA-3",
                "message_type": "text",
                "phone_id": "PN-whatsapp",
                "project_id": "PJ-test",
                "from_number_e164": "+261340000000",
                "content": "Bonjour OMNIA",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["whatsapp_reply_sent"])
        self.assertFalse(response.json()["stored_as_payment_receipt"])
        self.assertEqual(len(_FakeAsyncClient.calls), 1)

    def test_chat_message_without_whatsapp_route_id_is_rejected_without_secret(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={
                "secret": "",
                "event": "incoming_message",
                "id": "MSG-WA-2",
                "message_type": "chat",
                "phone_id": "PN-unknown",
                "project_id": "PJ-test",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(_FakeAsyncClient.calls, [])

    def test_whatsapp_status_exposes_public_contact_and_configuration_only(self) -> None:
        response = self.client.get("/api/notifications/whatsapp/status")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["configured"])
        self.assertEqual(response.json()["phone_number"], "+261 38 55 283 49")
        self.assertEqual(response.json()["contact_url"], "https://wa.me/261385528349")
        self.assertNotIn("api_key", response.json())

    def test_whatsapp_send_requires_internal_key_and_uses_chat_route(self) -> None:
        payload = {
            "phone_number": "+261 34 00 000 00",
            "message": "Bonjour, votre demande est bien reçue.",
        }
        rejected = self.client.post("/api/notifications/whatsapp", json=payload)
        self.assertEqual(rejected.status_code, 401)

        response = self.client.post(
            "/api/notifications/whatsapp",
            json=payload,
            headers={"X-Omnia-Internal-Key": "test-internal-key"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["accepted"])
        self.assertEqual(response.json()["channel"], "WhatsApp")
        self.assertFalse(response.json()["delivery_confirmed"])
        call = _FakeAsyncClient.calls[-1]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(call["url"].endswith("/projects/PJ-test/messages/send"))
        self.assertEqual(call["json"]["message_type"], "chat")
        self.assertEqual(call["json"]["route_id"], "PN-whatsapp")
        self.assertEqual(call["json"]["to_number"], "+261340000000")

    def test_ignores_non_incoming_events_after_secret_validation(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={"secret": "test-webhook-secret", "event": "send_status", "project_id": "PJ-test"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ignored"])
        self.assertEqual(_FakeAsyncClient.calls, [])


if __name__ == "__main__":
    unittest.main()
