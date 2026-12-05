"""Offline tests for the OMNIA visitor guide (no network, no real API key)."""
from __future__ import annotations

import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from backend.guide import (
    GuideChatRequest,
    GuideMessage,
    SlidingWindowLimiter,
    _build_conversation_input,
    _extract_text_delta,
    _is_market_question,
    _requested_crypto_symbols,
    _OMNIA_RATE_INTENT,
    _get_market_context,
    _append_market_context,
    _format_market_number,
    _append_google_finance_links,
    _market_data_fallback_answer,
    _model,
    _model_candidates,
    _question_difficulty,
    _purchase_quote_lines,
    _USD_AMOUNT,
    generate_guide_completion,
    GuideProviderError,
    _provider_error_details,
    _provider_error_message,
    _sse,
    _system_prompt,
    guide_chat,
    guide_status,
)
from backend.main import app


class GuideConfigurationTests(unittest.TestCase):
    def test_status_is_unavailable_without_a_key(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            status = asyncio.run(guide_status())
        self.assertFalse(status["available"])
        self.assertFalse(status["configured"])
        self.assertEqual(status["provider"], "Google Gemini")
        self.assertEqual(status["languages"], ["fr", "mg", "en"])
        self.assertEqual(status["language_detection"], "automatic")
        self.assertIsNone(status["model"])
        self.assertEqual(status["readiness"], "not_configured")
        self.assertEqual(
            status["missing_configuration"], ["GEMINI_API_KEY", "GEMINI_MODEL"]
        )
        self.assertIn("GEMINI_MODEL", status["notice"])
        self.assertNotIn("AIza", json.dumps(status))

    def test_status_requires_a_model_even_with_a_key(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-only"}, clear=True):
            status = asyncio.run(guide_status())
        self.assertFalse(status["available"])
        self.assertEqual(status["missing_configuration"], ["GEMINI_MODEL"])
        self.assertEqual(status["readiness"], "not_configured")
        self.assertIn("GEMINI_MODEL", status["notice"])

    def test_configured_guide_is_not_marked_ready_before_a_real_reply(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-only", "GEMINI_MODEL": "primary"},
            clear=True,
        ):
            status = asyncio.run(guide_status())
        self.assertTrue(status["available"])
        self.assertTrue(status["configured"])
        self.assertEqual(status["readiness"], "configured_unverified")
        self.assertEqual(status["fallback_models"], ["gemini-3.8-flash", "gemini-3.5-flash-lite"])

    def test_model_is_read_from_environment(self) -> None:
        with patch.dict(os.environ, {"GEMINI_MODEL": "test-model"}, clear=True):
            self.assertEqual(_model(), "test-model")

    def test_fallback_models_are_added_after_primary_without_duplicates(self) -> None:
        with patch.dict(
            os.environ,
            {
                "GEMINI_MODEL": "gemini-3.6-flash",
                "GEMINI_FALLBACK_MODELS": "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-3.8-flash",
            },
            clear=True,
        ):
            self.assertEqual(
                _model_candidates(),
                ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"],
            )

    def test_guide_completion_retries_next_model_after_provider_error(self) -> None:
        async def run():
            with patch.dict(
                os.environ,
                {"GEMINI_MODEL": "primary", "GEMINI_FALLBACK_MODELS": "backup"},
                clear=True,
            ):
                with patch(
                    "backend.guide._request_gemini_completion",
                    new=AsyncMock(
                        side_effect=[
                            GuideProviderError("GUIDE_MODEL_NOT_FOUND", "missing"),
                            "Une réponse complète.",
                        ]
                    ),
                ) as request:
                    result = await generate_guide_completion(
                        api_key="test-key", prompt="Bonjour", total_timeout=2.0
                    )
                    return result, request

        result, request = asyncio.run(run())
        self.assertEqual(result["text"], "Une réponse complète.")
        self.assertEqual(result["model"], "backup")
        self.assertTrue(result["fallback_used"])
        self.assertEqual(request.await_count, 2)

    def test_chat_returns_a_clear_503_without_a_key(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(HTTPException) as captured:
                asyncio.run(guide_chat(GuideChatRequest(message="Bonjour"), None))
        self.assertEqual(captured.exception.status_code, 503)
        self.assertEqual(captured.exception.detail["code"], "GUIDE_NOT_CONFIGURED")

    def test_chat_requires_a_model_even_with_a_key(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-only"}, clear=True):
            with self.assertRaises(HTTPException) as captured:
                asyncio.run(guide_chat(GuideChatRequest(message="Bonjour"), None))
        self.assertEqual(captured.exception.status_code, 503)
        self.assertIn("GEMINI_MODEL", captured.exception.detail["message"])

    def test_chat_rejects_a_whitespace_only_message_before_calling_anyone(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-only", "GEMINI_MODEL": "test-model"},
            clear=True,
        ):
            with self.assertRaises(HTTPException) as captured:
                asyncio.run(guide_chat(GuideChatRequest(message="   "), None))
        self.assertEqual(captured.exception.status_code, 422)

    def test_status_route_is_registered(self) -> None:
        paths = app.openapi()["paths"]
        self.assertIn("/api/guide/status", paths)
        self.assertIn("/api/guide/chat", paths)

    def test_dedicated_chat_page_route_is_registered(self) -> None:
        paths = [getattr(route, "path", "") for route in app.routes]
        self.assertIn("/chat", paths)


class GuideMarketIntentTests(unittest.TestCase):
    def test_detects_usd_mga_exchange_rate_questions(self) -> None:
        needs_data, wants_crypto, symbols = _is_market_question(
            "Quel est le taux de change du dollar en ariary (USD/MGA) ?"
        )
        self.assertTrue(needs_data)
        self.assertFalse(wants_crypto)
        self.assertEqual(symbols, [])

    def test_detects_specific_crypto_symbols_and_aliases(self) -> None:
        self.assertEqual(
            _requested_crypto_symbols("Combien vaut Bitcoin et ETH en ariary ?"),
            ["BTC", "ETH"],
        )
        needs_data, wants_crypto, symbols = _is_market_question("Quel est le cours du BTC ?")
        self.assertTrue(needs_data)
        self.assertTrue(wants_crypto)
        self.assertEqual(symbols, ["BTC"])

    def test_detects_omnia_buy_sell_rate_requests(self) -> None:
        self.assertTrue(_OMNIA_RATE_INTENT.search("Quels sont les cours d'achat et de vente chez OMNIA ?"))

    def test_market_context_includes_live_omnia_buy_sell_rates(self) -> None:
        payload = {
            "fx_reference": {"usd_mga": 4600.0, "date": "2026-12-04", "provider": "BFM"},
            "assets": [{
                "symbol": "BTC", "name": "Bitcoin", "pair_symbol": "BTCUSDT",
                "buy_price_mga": 400000000.0, "sell_price_mga": 450000000.0,
            }],
            "refresh_interval_seconds": 15,
        }
        async def run():
            with patch(
                "backend.guide._guide_fx_reference",
                new=AsyncMock(return_value={"rate": 4600.0, "date": "2026-12-04", "provider": "BFM"}),
            ), patch(
                "backend.guide.build_omnia_rates_payload",
                new=AsyncMock(return_value=payload),
            ):
                return await _get_market_context("Quels sont les cours d'achat et de vente chez OMNIA ?")
        context = asyncio.run(run())
        self.assertIn("1 USD = 4 600,00 MGA", context)
        self.assertIn("OMNIA achète : 400 000 000,00 MGA", context)
        self.assertIn("OMNIA vend : 450 000 000,00 MGA", context)

    def test_member_account_routes_are_registered(self) -> None:
        paths = [getattr(route, "path", "") for route in app.routes]
        self.assertIn("/account", paths)
        self.assertIn("/client", paths)
        self.assertIn("/admin", paths)

    def test_detects_general_crypto_market_questions(self) -> None:
        needs_data, wants_crypto, symbols = _is_market_question(
            "Donnez-moi les cours des principales cryptomonnaies."
        )
        self.assertTrue(needs_data)
        self.assertTrue(wants_crypto)
        self.assertEqual(symbols, [])

    def test_does_not_fetch_quotes_for_general_crypto_explanations(self) -> None:
        needs_data, wants_crypto, symbols = _is_market_question(
            "Expliquez-moi simplement ce qu'est Bitcoin."
        )
        self.assertFalse(needs_data)
        self.assertFalse(wants_crypto)
        self.assertEqual(symbols, [])

    def test_appends_server_quote_context_without_mutating_plain_prompts(self) -> None:
        self.assertEqual(_append_market_context("Question", ""), "Question")
        prompt = _append_market_context("Question", "USD/MGA : 1 USD = 4 500 MGA")
        self.assertIn("USD/MGA", prompt)
        self.assertTrue(prompt.startswith("Question"))

    def test_formats_rates_with_french_decimal_and_thousands_separators(self) -> None:
        self.assertEqual(_format_market_number(4605.25, decimals=2), "4 605,25")

    def test_attaches_direct_google_finance_links_to_quote_answers(self) -> None:
        answer = _append_google_finance_links(
            "Le cours de Bitcoin est indicatif.",
            "Quel est le cours du Bitcoin en ariary ?",
        )
        self.assertIn("https://www.google.com/finance/quote/USD-MGA?hl=fr", answer)
        self.assertIn("https://www.google.com/finance/quote/BTC-USD?hl=fr", answer)

    def test_does_not_add_google_finance_links_to_unrelated_answers(self) -> None:
        self.assertEqual(
            _append_google_finance_links("Bienvenue sur OMNIA.", "Que fait OMNIA ?"),
            "Bienvenue sur OMNIA.",
        )

    def test_returns_sourced_market_data_if_gemini_is_unavailable(self) -> None:
        context = (
            "CONTEXTE DE COTATION RÉCUPÉRÉ PAR LE SERVEUR (données factuelles).\n"
            "Heure de collecte : 2026-12-04T07:00:00+00:00 UTC.\n"
            "USD/MGA : 1 USD = 4 600,00 MGA ; source : BFM ; date de valeur : 2026-12-03.\n"
            "Bitcoin (BTC) : 50 000,00 USD ; environ 230 000 000 MGA."
        )
        answer = _market_data_fallback_answer(
            context, "Quel est le cours du Bitcoin en Ariary ?"
        )
        self.assertIn("service de rédaction IA est momentanément indisponible", answer)
        self.assertIn("4 600,00 MGA", answer)
        self.assertIn("50 000,00 USD", answer)
        self.assertIn("https://www.google.com/finance/quote/BTC-USD?hl=fr", answer)


class GuidePromptTests(unittest.TestCase):
    def test_prompt_is_grounded_in_repository_facts_and_languages(self) -> None:
        prompt = _system_prompt().lower()
        for fact in (
            "lecture seule",
            "mga",
            "coinmarketcap",
            "frankfurter",
            "français",
            "malagasy",
            "anglais",
            "conseil financier",
            "n'invente",
            "ne révèle jamais",
        ):
            self.assertIn(fact, prompt)

    def test_history_is_compacted_and_explicitly_untrusted(self) -> None:
        prompt = _build_conversation_input(
            [
                GuideMessage(role="user", content="Première question"),
                GuideMessage(role="assistant", content="Première réponse"),
            ],
            "Deuxième question",
        )
        self.assertIn("non fiable", prompt)
        self.assertIn("Visiteur: Première question", prompt)
        self.assertIn("Guide OMNIA: Première réponse", prompt)
        self.assertTrue(prompt.endswith("Nouvelle question du visiteur : Deuxième question"))
 
    def test_first_turn_allows_only_one_brief_greeting(self) -> None:
        prompt = _system_prompt(conversation_started=False)
        self.assertIn("premier échange", prompt.lower())
        self.assertIn("une seule salutation", prompt.lower())
        self.assertIn("ne commence pas chaque réponse par", prompt.lower())

    def test_follow_up_turn_explicitly_forbids_repeated_greetings(self) -> None:
        prompt = _system_prompt(conversation_started=True)
        self.assertIn("conversation est déjà en cours", prompt.lower())
        self.assertIn("ne redis jamais", prompt.lower())
        self.assertIn("réponds directement", prompt.lower())
        self.assertIn("ne commence pas chaque réponse par", prompt.lower())

    def test_generate_guide_completion_passes_continuation_state_to_provider(self) -> None:
        async def run():
            with patch.dict(
                os.environ,
                {"GEMINI_MODEL": "primary", "GEMINI_FALLBACK_MODELS": ""},
                clear=True,
            ):
                with patch(
                    "backend.guide._request_gemini_completion",
                    new=AsyncMock(return_value="Réponse directe, sans nouvelle salutation."),
                ) as request:
                    result = await generate_guide_completion(
                        api_key="test-key",
                        prompt="Question de suivi",
                        total_timeout=2.0,
                        conversation_started=True,
                    )
                    return result, request

        result, request = asyncio.run(run())
        self.assertIn("Réponse directe", result["text"])
        self.assertTrue(request.await_args.kwargs["conversation_started"])



    def test_question_difficulty_routes_simple_standard_and_complex(self) -> None:
        self.assertEqual(_question_difficulty("Bonjour"), "simple")
        self.assertEqual(_question_difficulty("Quel est le cours du Bitcoin ?"), "standard")
        self.assertEqual(_question_difficulty("Faites une analyse approfondie de Bitcoin."), "complex")

    def test_model_candidates_prioritize_tier_for_question_difficulty(self) -> None:
        with patch.dict(
            os.environ,
            {
                "GEMINI_MODEL": "standard-model",
                "GEMINI_MODEL_SIMPLE": "simple-model",
                "GEMINI_MODEL_COMPLEX": "complex-model",
                "GEMINI_FALLBACK_MODELS": "backup-model",
            },
            clear=True,
        ):
            self.assertEqual(_model_candidates("Bonjour")[0], "simple-model")
            self.assertEqual(_model_candidates("Cours Bitcoin ?")[0], "standard-model")
            self.assertEqual(_model_candidates("Analyse approfondie de BTC")[0], "complex-model")

    def test_detects_a_three_dollar_crypto_purchase_for_quote_simulation(self) -> None:
        self.assertEqual(_is_market_question("Je veux acheter 3$ de BTC."), (True, True, ["BTC"]))
        match = _USD_AMOUNT.search("Je veux acheter 3$ de BTC.")
        self.assertIsNotNone(match)
        self.assertEqual(float(match.group(1)), 3.0)

    def test_accepts_any_explicit_uppercase_crypto_ticker_for_purchase_quotes(self) -> None:
        self.assertEqual(
            _requested_crypto_symbols("Je veux acheter 3$ de PEPE."),
            ["PEPE"],
        )
        self.assertEqual(
            _is_market_question("Je veux acheter 3$ de XAUT."),
            (True, True, ["XAUT"]),
        )

    def test_purchase_quote_shows_only_the_final_amount_to_pay(self) -> None:
        lines = _purchase_quote_lines(
            "Je veux acheter 3$.",
            {"rate": 4500.0, "date": "2026-12-04"},
            [],
        )
        joined = " ".join(lines)
        self.assertIn("14 310 MGA", joined)
        self.assertIn("Montant total indicatif à payer", joined)
        self.assertNotIn("13 500 MGA", joined)
        self.assertNotIn("810 MGA", joined)
        self.assertNotIn("marge", joined.casefold())
        self.assertNotIn("6 %", joined)
        self.assertIn("aucun ordre créé", joined.casefold())

    def test_purchase_quote_can_include_the_requested_crypto_quantity(self) -> None:
        lines = _purchase_quote_lines(
            "Je veux acheter 3$ de BTC.",
            {"rate": 4500.0, "date": "2026-12-04"},
            [{"name": "Bitcoin", "symbol": "BTC", "price_usd": 60000.0}],
        )
        joined = " ".join(lines)
        self.assertIn("14 310 MGA", joined)
        self.assertIn("BTC", joined)
        self.assertIn("0,00005000", joined)


class GuideValidationTests(unittest.TestCase):
    def test_message_and_history_limits_are_enforced(self) -> None:
        with self.assertRaises(ValidationError):
            GuideChatRequest(message="x" * 801)
        with self.assertRaises(ValidationError):
            GuideChatRequest(
                message="Question",
                history=[{"role": "user", "content": "old"} for _ in range(7)],
            )
        with self.assertRaises(ValidationError):
            GuideMessage(role="system", content="not allowed")

    def test_text_delta_is_extracted_only_for_text_steps(self) -> None:
        self.assertEqual(
            _extract_text_delta(
                {"event_type": "step.delta", "delta": {"type": "text", "text": "Bonjour"}}
            ),
            "Bonjour",
        )
        self.assertIsNone(
            _extract_text_delta(
                {"event_type": "step.delta", "delta": {"type": "image", "text": "x"}}
            )
        )
        self.assertIsNone(_extract_text_delta({"event_type": "interaction.completed"}))

    def test_sse_frame_is_parseable(self) -> None:
        frame = _sse("delta", {"delta": "Bonjour"})
        self.assertTrue(frame.startswith("event: delta\n"))
        data_line = [line for line in frame.splitlines() if line.startswith("data:")][0]
        self.assertEqual(json.loads(data_line[5:].strip()), {"delta": "Bonjour"})


class GuideGuardrailTests(unittest.TestCase):
    def test_sliding_window_limiter_blocks_after_the_limit(self) -> None:
        limiter = SlidingWindowLimiter(2, 60)
        self.assertTrue(limiter.allow("client", now=0))
        self.assertTrue(limiter.allow("client", now=1))
        self.assertFalse(limiter.allow("client", now=2))
        self.assertTrue(limiter.allow("client", now=62))

    def test_provider_error_details_use_an_allowlist(self) -> None:
        details = _provider_error_details(
            {
                "error": {
                    "type": "invalid_request_error",
                    "code": "invalid_value",
                    "message": "Invalid request",
                    "secret": "must not be copied",
                }
            }
        )
        self.assertEqual(set(details), {"type", "code", "message"})
        self.assertNotIn("secret", details)

    def test_common_provider_statuses_are_mapped(self) -> None:
        self.assertEqual(_provider_error_message(401)[0], "GUIDE_AUTH_FAILED")
        self.assertEqual(_provider_error_message(404)[0], "GUIDE_MODEL_NOT_FOUND")
        self.assertEqual(_provider_error_message(429)[0], "GUIDE_QUOTA_EXCEEDED")
        self.assertEqual(_provider_error_message(503)[0], "GUIDE_PROVIDER_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
