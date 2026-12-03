"""Regression tests for the Telerivet incoming-message webhook."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app


class _FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, object]:
        return {"rows": [{"id": "DR-test-receipt"}]}


class _FakeAsyncClient:
    last_call: dict[str, object] | None = None

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def post(self, url: str, **kwargs: object) -> _FakeResponse:
        type(self).last_call = {"url": url, **kwargs}
        return _FakeResponse()


class TelerivetWebhookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.env = patch.dict(
            os.environ,
            {
                "TELERIVET_WEBHOOK_SECRET": "test-webhook-secret",
                "TELERIVET_API_KEY": "test-api-key",
                "TELERIVET_PROJECT_ID": "PJ-test",
                "TELERIVET_RECEIPTS_TABLE_ID": "DT-test",
            },
        )
        self.env.start()
        self.async_client = patch("backend.telerivet.httpx.AsyncClient", _FakeAsyncClient)
        self.async_client.start()
        _FakeAsyncClient.last_call = None

    def tearDown(self) -> None:
        self.async_client.stop()
        self.env.stop()

    def test_rejects_invalid_secret(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={"secret": "wrong", "event": "incoming_message", "id": "MSG-1"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertIsNone(_FakeAsyncClient.last_call)

    def test_stores_verified_message_as_pending_review(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={
                "secret": "test-webhook-secret",
                "event": "incoming_message",
                "id": "MSG-1",
                "message_type": "sms",
                "content": "MVola: paiement reçu 25 000 Ar",
                "from_number": "+261340000000",
                "from_number_e164": "+261340000000",
                "project_id": "PJ-test",
                "time_created": "1796310000",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["stored"])
        self.assertEqual(response.json()["verification_status"], "PENDING_REVIEW")
        self.assertFalse(response.json()["automatic_crypto_credit"])
        self.assertEqual(
            _FakeAsyncClient.last_call["url"],
            "https://api.telerivet.com/v1/projects/PJ-test/tables/DT-test/import_rows",
        )
        payload = _FakeAsyncClient.last_call["json"]
        self.assertEqual(payload["lookup_key"], "vars.telerivet_msg_id")
        self.assertEqual(payload["rows"][0]["vars"]["telerivet_msg_id"], "MSG-1")
        self.assertEqual(payload["rows"][0]["vars"]["verification_status"], "PENDING_REVIEW")

    def test_ignores_non_incoming_events_after_secret_validation(self) -> None:
        response = self.client.post(
            "/api/webhooks/telerivet/incoming-message",
            data={"secret": "test-webhook-secret", "event": "send_status"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ignored"])
        self.assertIsNone(_FakeAsyncClient.last_call)


if __name__ == "__main__":
    unittest.main()
