from __future__ import annotations

from typing import Any

from app.core.config import Settings


class OpenAIConfigurationError(RuntimeError):
    pass


class OpenAIGenerationError(RuntimeError):
    pass


class OpenAIEngine:
    """OpenAI Responses API adapter used by the reasoning pipeline."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: Any | None = None

    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        do_sample: bool,
        seed: int,
    ) -> str:
        # `do_sample` and `seed` remain part of the engine contract so fake engines and the
        # self-consistency pipeline can identify independent samples. The
        # Responses API does not promise seed-based determinism.
        del do_sample
        del seed
        if not self.settings.openai_api_key:
            raise OpenAIConfigurationError("OPENAI_API_KEY is not configured.")

        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise OpenAIConfigurationError(
                    "The OpenAI SDK is not installed. Run: pip install -r requirements.txt"
                ) from exc
            self._client = OpenAI(
                api_key=self.settings.openai_api_key,
                timeout=self.settings.openai_timeout_seconds,
                max_retries=2,
            )

        instructions, input_text = _split_messages(messages)
        try:
            response = self._client.responses.create(
                model=self.settings.openai_model,
                instructions=instructions,
                input=input_text,
                max_output_tokens=self.settings.openai_max_output_tokens,
                reasoning={"effort": self.settings.openai_reasoning_effort},
                store=False,
            )
        except Exception as exc:
            raise OpenAIGenerationError(f"OpenAI inference failed: {exc}") from exc

        content = response.output_text
        if not content or not content.strip():
            raise OpenAIGenerationError("OpenAI returned an empty response.")
        return content.strip()


def _split_messages(messages: list[dict[str, str]]) -> tuple[str, str]:
    instructions = "\n\n".join(
        item["content"] for item in messages if item.get("role") in {"system", "developer"}
    ).strip()
    input_text = "\n\n".join(
        item["content"] for item in messages if item.get("role") not in {"system", "developer"}
    ).strip()
    if not input_text:
        raise OpenAIGenerationError("The model input is empty.")
    return instructions, input_text


_cached_engine: OpenAIEngine | None = None


def get_openai_engine(settings: Settings) -> OpenAIEngine:
    global _cached_engine
    if _cached_engine is None or _cached_engine.settings != settings:
        _cached_engine = OpenAIEngine(settings)
    return _cached_engine
