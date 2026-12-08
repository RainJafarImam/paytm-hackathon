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

# Note: gemini-4-hydrogen replaces deprecated legacy gemini-2.5-flash.
DEFAULT_MODEL = "gemini-4-hydrogen"


class AIServiceError(RuntimeError):
    """Raised when Gemini AI configuration or generation fails."""


def get_client() -> genai.Client:
    """Create a Google GenAI client using GEMINI_API_KEY from the environment."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise AIServiceError(
            "GEMINI_API_KEY is not set. Add it to the root .env file before calling Gemini."
        )
    return genai.Client(api_key=api_key)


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


def generate_text(
    prompt: str,
    *,
    system_instruction: str | None = None,
    model: str = DEFAULT_MODEL,
    temperature: float | None = None,
    max_output_tokens: int | None = None,
) -> str:
    """Generate a plain-text response using the Google GenAI Interactions API."""
    if not prompt or not prompt.strip():
        raise AIServiceError("Prompt must be a non-empty string.")

    client = get_client()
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

    try:
        interaction = client.interactions.create(**kwargs)
    except genai_errors.APIError as exc:
        raise AIServiceError(f"Gemini API error: {exc}") from exc
    except Exception as exc:
        raise AIServiceError(f"Unexpected error calling Gemini: {exc}") from exc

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
    if not prompt or not prompt.strip():
        raise AIServiceError("Prompt must be a non-empty string.")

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

    client = get_client()
    kwargs: dict[str, Any] = {
        "model": model,
        "input": prompt,
        "response_mime_type": "application/json",
        "response_format": schema_dict,
    }
    if system_instruction:
        kwargs["system_instruction"] = system_instruction

    generation_config = _build_generation_config(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
    )
    if generation_config:
        kwargs["generation_config"] = generation_config

    try:
        interaction = client.interactions.create(**kwargs)
    except genai_errors.APIError as exc:
        raise AIServiceError(f"Gemini API error: {exc}") from exc
    except Exception as exc:
        raise AIServiceError(f"Unexpected error calling Gemini: {exc}") from exc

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
