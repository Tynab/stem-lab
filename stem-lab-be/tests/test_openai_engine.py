from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.core.config import Settings
from app.services.openai_engine import OpenAIConfigurationError, OpenAIEngine, OpenAIGenerationError


class FakeResponses:
    def __init__(self, output_text: str = '{"final_answer":"42"}', status: str = "completed") -> None:
        self.output_text = output_text
        self.status = status
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        return SimpleNamespace(
            output_text=self.output_text,
            status=self.status,
            incomplete_details=SimpleNamespace(reason="max_output_tokens"),
        )


class BrokenResponses:
    def create(self, **kwargs: object) -> SimpleNamespace:
        raise RuntimeError("secret upstream detail https://api.example/v1 key=sk-123")


class OpenAIEngineTests(unittest.TestCase):
    def test_uses_responses_api_contract(self) -> None:
        settings = Settings(_env_file=None, OPENAI_API_KEY="test-key")
        engine = OpenAIEngine(settings)
        responses = FakeResponses()
        engine._client = SimpleNamespace(responses=responses)

        result = engine.generate(
            [
                {"role": "system", "content": "System instruction"},
                {"role": "user", "content": "Solve this problem"},
            ],
            do_sample=False,
            seed=42,
        )

        self.assertEqual(result, '{"final_answer":"42"}')
        self.assertEqual(len(responses.calls), 1)
        call = responses.calls[0]
        self.assertEqual(call["model"], "gpt-6-luna")
        self.assertEqual(call["instructions"], "System instruction")
        self.assertEqual(call["input"], "Solve this problem")
        self.assertEqual(call["reasoning"], {"effort": "low"})
        self.assertFalse(call["store"])
        self.assertEqual(call["text"], {"format": {"type": "json_object"}})

    def test_incomplete_response_is_an_error(self) -> None:
        engine = OpenAIEngine(Settings(_env_file=None, OPENAI_API_KEY="test-key"))
        engine._client = SimpleNamespace(responses=FakeResponses('{"final_answer": "4', status="incomplete"))
        with self.assertRaises(OpenAIGenerationError):
            engine.generate([{"role": "user", "content": "hi"}], do_sample=False, seed=1)

    def test_upstream_error_text_is_not_exposed(self) -> None:
        engine = OpenAIEngine(Settings(_env_file=None, OPENAI_API_KEY="test-key"))
        engine._client = SimpleNamespace(responses=BrokenResponses())
        with self.assertLogs("app.services.openai_engine", level="ERROR"):
            with self.assertRaises(OpenAIGenerationError) as caught:
                engine.generate([{"role": "user", "content": "hi"}], do_sample=False, seed=1)
        self.assertNotIn("sk-123", str(caught.exception))

    def test_requires_api_key(self) -> None:
        engine = OpenAIEngine(Settings(_env_file=None, OPENAI_API_KEY=None))
        with self.assertRaises(OpenAIConfigurationError):
            engine.generate(
                [{"role": "user", "content": "hello"}],
                do_sample=False,
                seed=42,
            )


if __name__ == "__main__":
    unittest.main()
