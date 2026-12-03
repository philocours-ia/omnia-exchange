"""Regression tests for Infobip OTP and protected SMS notifications."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app


class _FakeResponse:
    def __init__(self, payload: dict[str, object], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.is_success = 200 <= status_code < 300

    def json(self) -> dict[str, object]:
        return self._payload


class _FakeAsyncClient:
    calls: list[dict[str, object]] = []
    response_payload: dict[str, object] = {"pinId": "A1B2C3D4E5F6"}

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def post(self, url: str, **kwargs: object) -> _FakeResponse:
        type(self).calls.append({"url": url, **kwargs})
        return _FakeResponse(type(self).response_payload)


class InfobipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        self.env = patch.dict(
            os.environ,
            {
                "INFOBIP_BASE_URL": "https://example.api.infobip.com",
                "INFOBIP_API_KEY": "test-infobip-key",
                "INFOBIP_2FA_APPLICATION_ID": "app-id",
                "INFOBIP_2FA_MESSAGE_ID": "message-id",
                "INFOBIP_SMS_SENDER": "InfoSMS",
                "OMNIA_INTERNAL_API_KEY": "internal-test-key",
            },
        )
        self.env.start()
        self.async_client = patch("backend.infobip.httpx.AsyncClient", _FakeAsyncClient)
        self.async_client.start()
        _FakeAsyncClient.calls = []
        _FakeAsyncClient.response_payload = {"pinId": "A1B2C3D4E5F6"}

    def tearDown(self) -> None:
        self.async_client.stop()
        self.env.stop()

    def test_sends_otp_using_provider_managed_pin(self) -> None:
        response = self.client.post(
            "/api/security/otp/send",
            json={"phone_number": "+261 34 000 0000"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["sent"])
        self.assertEqual(response.json()["pin_id"], "A1B2C3D4E5F6")
        call = _FakeAsyncClient.calls[-1]
        self.assertEqual(call["url"], "https://example.api.infobip.com/2fa/2/pin")
        self.assertEqual(call["headers"]["Authorization"], "App test-infobip-key")
        self.assertEqual(call["json"]["to"], "261340000000")
        self.assertEqual(call["json"]["from"], "InfoSMS")

    def test_rejects_local_number_without_country_code(self) -> None:
        response = self.client.post(
            "/api/security/otp/send",
            json={"phone_number": "0340000000"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(len(_FakeAsyncClient.calls), 0)

    def test_verifies_otp_with_infobip(self) -> None:
        _FakeAsyncClient.response_payload = {"verified": True, "attemptsRemaining": 4}
        response = self.client.post(
            "/api/security/otp/verify",
            json={"pin_id": "A1B2C3D4E5F6", "pin": "123456"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["verified"])
        self.assertEqual(
            _FakeAsyncClient.calls[-1]["url"],
            "https://example.api.infobip.com/2fa/2/pin/A1B2C3D4E5F6/verify",
        )

    def test_sms_notifications_require_internal_secret(self) -> None:
        response = self.client.post(
            "/api/notifications/sms",
            json={"phone_number": "+261340000000", "message": "Test"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(len(_FakeAsyncClient.calls), 0)

    def test_transaction_sms_uses_fixed_message_template(self) -> None:
        _FakeAsyncClient.response_payload = {
            "messages": [{"messageId": "msg-1", "status": {"name": "PENDING_ACCEPTED"}}]
        }
        response = self.client.post(
            "/api/notifications/transaction",
            headers={"X-Omnia-Internal-Key": "internal-test-key"},
            json={
                "phone_number": "+261340000000",
                "event": "payment_received",
                "reference": "OMNIA-2026-001",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["accepted"])
        self.assertFalse(response.json()["delivery_confirmed"])
        call = _FakeAsyncClient.calls[-1]
        self.assertEqual(call["url"], "https://example.api.infobip.com/sms/3/messages")
        self.assertIn("aucun actif n'a encore été crédité", call["json"]["messages"][0]["content"]["text"])


if __name__ == "__main__":
    unittest.main()
