from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from pydantic import BaseModel, ValidationError

ROOT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=ROOT_ENV_PATH)

DEFAULT_MODEL = "gemini-3.5-flash-lite"


class AIServiceError(RuntimeError):
    """Raised when Gemini AI configuration or generation fails."""


client: genai.Client | None = (
    genai.Client()
    if (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    else None
)


def get_client() -> genai.Client:
    """Return the persistent Google GenAI client, initializing it on first use."""
    global client
    if client is not None:
        return client
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        raise AIServiceError(
            "GEMINI_API_KEY (or GOOGLE_API_KEY) is not set. Add it to the root .env file before calling Gemini."
        )
    client = genai.Client()
    return client


def _build_generation_config(
    temperature: float | None = None,
    max_output_tokens: int | None = None,
) -> dict[str, Any] | None:
    config: dict[str, Any] = {}
    if temperature is not None:
        config["temperature"] = temperature
    if max_output_tokens is not None:
        config["max_output_tokens"] = max_output_tokens
    return config or None


def _create_interaction(
    prompt: str,
    *,
    system_instruction: str | None = None,
    model: str = DEFAULT_MODEL,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
    response_mime_type: str | None = None,
    response_format: dict[str, Any] | None = None,
):
    if not prompt or not prompt.strip():
        raise AIServiceError("Prompt must be a non-empty string.")

    genai_client = get_client()
    kwargs: dict[str, Any] = {
        "model": model,
        "input": prompt,
    }
    if system_instruction:
        kwargs["system_instruction"] = system_instruction

    generation_config = _build_generation_config(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )
    if generation_config:
        kwargs["generation_config"] = generation_config
    if response_mime_type:
        kwargs["response_mime_type"] = response_mime_type
    if response_format is not None:
        kwargs["response_format"] = response_format

    try:
        return genai_client.interactions.create(**kwargs)
    except genai_errors.APIError as exc:
        raise AIServiceError(f"Gemini API error: {exc}") from exc
    except Exception as exc:
        raise AIServiceError(f"Unexpected error calling Gemini: {exc}") from exc


def generate_text(
    prompt: str,
    *,
    system_instruction: str | None = None,
    model: str = DEFAULT_MODEL,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
) -> str:
    """Generate a plain-text response using the Google GenAI Interactions API."""
    interaction = _create_interaction(
        prompt,
        system_instruction=system_instruction,
        model=model,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )
    text = interaction.output_text
    if not text:
        raise AIServiceError(
            f"Gemini returned an empty response (status={interaction.status})."
        )
    return text.strip()


def generate_structured(
    prompt: str,
    response_schema: dict[str, Any] | type[BaseModel],
    *,
    system_instruction: str | None = None,
    model: str = DEFAULT_MODEL,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
) -> dict[str, Any]:
    """Generate a structured JSON response conforming to a JSON Schema or Pydantic model."""
    pydantic_model: type[BaseModel] | None = None
    if isinstance(response_schema, type) and issubclass(response_schema, BaseModel):
        pydantic_model = response_schema
        schema_dict = response_schema.model_json_schema()
    elif isinstance(response_schema, dict):
        schema_dict = response_schema
    else:
        raise AIServiceError(
            "response_schema must be a JSON Schema dict or a Pydantic BaseModel class."
        )

    interaction = _create_interaction(
        prompt,
        system_instruction=system_instruction,
        model=model,
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
        response_format=schema_dict,
    )
    raw_text = interaction.output_text
    if not raw_text:
        raise AIServiceError(
            f"Gemini returned an empty structured response (status={interaction.status})."
        )

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise AIServiceError(f"Failed to parse Gemini JSON output: {exc}") from exc

    if pydantic_model is not None:
        try:
            validated = pydantic_model.model_validate(parsed)
            return validated.model_dump()
        except ValidationError as exc:
            raise AIServiceError(
                f"Gemini JSON output failed schema validation: {exc}"
            ) from exc

    if not isinstance(parsed, dict):
        raise AIServiceError("Expected structured JSON object from Gemini.")
    return parsed
