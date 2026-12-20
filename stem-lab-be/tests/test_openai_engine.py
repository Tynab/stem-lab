from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.core.config import Settings
from app.services.openai_engine import OpenAIConfigurationError, OpenAIEngine


class FakeResponses:
    def __init__(self, output_text: str = '{"final_answer":"42"}') -> None:
        self.output_text = output_text
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        return SimpleNamespace(output_text=self.output_text)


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
