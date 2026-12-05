"""Single-request, server-side GroqCloud adapter for Atlas."""

import logging
import os
from time import monotonic

from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq, RateLimitError

logger = logging.getLogger(__name__)
# Groq Structured Outputs documentation, strict-mode generation models.
# This is a capability allowlist. Operators select the model explicitly.
STRICT_MODELS = frozenset({
    "openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "meta-models/muse-spark-open",
})


class AtlasError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def groq_settings():
    key = os.getenv("GROQ_API_KEY", "").strip()
    model = os.getenv("CLEARCLAUSE_ATLAS_MODEL", "").strip()
    if not key or not model:
        raise AtlasError(503, "Atlas requires GROQ_API_KEY and CLEARCLAUSE_ATLAS_MODEL on the server.")
    if model not in STRICT_MODELS:
        raise AtlasError(503, "Configure an Atlas model listed under Groq Structured Outputs strict mode.")
    return key, model


def _provider_schema(value):
    # Groq's strict schema requires every property, with nullable values
    # represented by their schema. Pydantic independently checks all limits.
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key in {"default", "minLength", "maxLength", "pattern", "minItems", "maxItems"}:
            continue
        if key in {"properties", "$defs"}:
            result[key] = {name: _provider_schema(schema) for name, schema in item.items()}
        elif isinstance(item, list):
            result[key] = [_provider_schema(entry) for entry in item]
        else:
            result[key] = _provider_schema(item)
    if "properties" in result:
        result["required"] = list(result["properties"])
        result["additionalProperties"] = False
    return result


def _request_rejection_reason(error):
    """Return only predefined diagnostic tags, never provider text or payload."""
    body = error.body if isinstance(error.body, dict) else {}
    details = body.get("error", body)
    if not isinstance(details, dict):
        return "unclassified"
    code = details.get("code")
    if isinstance(code, str) and code in {
        "json_validate_failed", "invalid_json_schema", "context_length_exceeded",
        "model_not_found", "model_decommissioned", "model_not_supported",
    }:
        return code
    # Some Groq 400 responses include a message but no machine-readable code.
    message = details.get("message")
    if isinstance(message, str):
        value = message.casefold()
        if any(term in value for term in ("maximum context length", "context length exceeded")):
            return "context_length"
        if any(term in value for term in ("json schema", "json_schema", "response_format", "structured output")):
            return "structured_output"
        if "failed to generate json" in value:
            return "json_generation"
    return "unclassified"


def generate_json(settings, instructions, prompt, contract):
    key, model = settings
    options = {"reasoning_effort": "low"} if model.startswith("openai/gpt-oss-") else {}
    started = monotonic()
    try:
        with Groq(api_key=key, timeout=35.0, max_retries=0) as client:
            result = client.chat.completions.create(
                model=model, max_completion_tokens=2500, temperature=0.2,
                messages=[{"role": "system", "content": instructions},
                          {"role": "user", "content": prompt}],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "clearclause_atlas", "strict": True,
                                    "schema": _provider_schema(contract.model_json_schema())},
                },
                **options,
            )
    except RateLimitError:
        raise AtlasError(503, "Groq rate limit reached. Try Atlas again later.") from None
    except APITimeoutError:
        raise AtlasError(504, "Atlas generation timed out.") from None
    except APIConnectionError:
        raise AtlasError(503, "Atlas could not reach GroqCloud.") from None
    except APIStatusError as exc:
        logger.warning("Atlas Groq request failed status=%s reason=%s", exc.status_code,
                       _request_rejection_reason(exc))
        raise AtlasError(502, "GroqCloud could not generate Atlas. Check the configured model if this persists.") from None

    usage = result.usage
    logger.info("Atlas Groq request model=%s seconds=%.2f input_tokens=%s output_tokens=%s",
                model, monotonic() - started, getattr(usage, "prompt_tokens", None),
                getattr(usage, "completion_tokens", None))
    if not result.choices or result.choices[0].finish_reason != "stop" or not result.choices[0].message.content:
        raise AtlasError(502, "Groq returned an incomplete Atlas result.")
    return result.choices[0].message.content
