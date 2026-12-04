from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from backend.cmc import CmcConfig
from backend.cmc_ai import citation_line, coin_insights_latest
from backend.main import app


class CmcAiCitationTests(unittest.TestCase):
    def test_citation_line_uses_real_total_and_truncation_flag(self) -> None:
        self.assertEqual(
            citation_line({"sources": [{"url": "https://example.com"}], "sources_count": 1, "sources_truncated": False}),
            "1 source",
        )
        self.assertEqual(
            citation_line({"sources": [], "sources_count": 27, "sources_truncated": True}),
            "Affichage de 0 source(s) sur 27",
        )

    def test_coin_insights_route_is_gated_to_enterprise_plan(self) -> None:
        with patch.dict(
            os.environ,
            {"CMC_API_KEY": "test-key", "CMC_API_PLAN": "professional"},
            clear=True,
        ):
            with self.assertRaises(HTTPException) as captured:
                asyncio.run(coin_insights_latest(slug="bitcoin", sources_limit=0))
        self.assertEqual(captured.exception.status_code, 403)
        self.assertEqual(captured.exception.detail["code"], "CMC_AI_PLAN_RESTRICTED")

    def test_coin_insights_route_is_registered(self) -> None:
        self.assertIn("/api/cmc-ai/coins/latest", app.openapi()["paths"])


if __name__ == "__main__":
    unittest.main()
