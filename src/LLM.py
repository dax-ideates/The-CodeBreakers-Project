"""Gemini gateway and public conversation storage functions for ClearClause."""

import importlib
import logging
import math
import os
import time

from .conversations import ROOT, create_conversation, load_history, save_history, select_recent_history
from .prompts import SYSTEM_INSTRUCTIONS

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Base error with a safe, user-facing message."""


class LLMConfigurationError(LLMError):
    """Missing dependencies or invalid settings."""


class LLMTimeoutError(LLMError):
    """The provider request exceeded its timeout."""


class LLMConnectionError(LLMError):
    """The provider could not be reached."""


class LLMProviderError(LLMError):
    """Gemini rejected or failed a request."""

    def __init__(self, message="Gemini could not complete the request.", *, status_code=None):
        super().__init__(message)
        self.status_code = status_code


class LLMRateLimitError(LLMProviderError):
    """The model is rate limited or the project has exhausted its quota."""


class LLMEmptyResponseError(LLMError):
    """Gemini returned no usable text."""


class LLMBlockedResponseError(LLMEmptyResponseError):
    """Gemini blocked or stopped generation for safety reasons."""


def _load_env():
    try:
        from dotenv import load_dotenv
    except ImportError:
        raise LLMConfigurationError("Install python-dotenv.") from None
    load_dotenv(ROOT / ".env", override=False)


def _number(name, default, minimum, maximum, parse=int):
    try:
        value = parse(os.environ.get(name, default))
    except (ValueError, TypeError):
        raise LLMConfigurationError(f"{name} must be a number.") from None
    if not minimum <= value <= maximum or not math.isfinite(value):
        raise LLMConfigurationError(f"{name} must be between {minimum} and {maximum}.")
    return value


def _settings():
    _load_env()
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip()
    if not key:
        raise LLMConfigurationError("Set GEMINI_API_KEY before generating an answer.")
    if not model:
        raise LLMConfigurationError("Set GEMINI_MODEL to an available Gemini model ID.")
    return (
        key, model,
        int(_number("GEMINI_TIMEOUT_SECONDS", 30, 0.1, 90, float) * 1000),
        _number("GEMINI_TEMPERATURE", 0.2, 0, 2, float),
        _number("GEMINI_MAX_OUTPUT_TOKENS", 2048, 1, 32768),
        _number("GEMINI_MAX_ATTEMPTS", 2, 1, 3),
    )


def _history_limits():
    _load_env()
    return (_number("CLEARCLAUSE_HISTORY_MESSAGES", 10, 0, 40),
            _number("CLEARCLAUSE_HISTORY_CHARS", 4000, 0, 12000))


def _transport_errors():
    # Different SDK versions use different HTTP clients.
    timeouts = [TimeoutError]
    connections = [ConnectionError]
    for name in ("httpx", "httpx2", "requests.exceptions"):
        try:
            module = importlib.import_module(name)
        except ImportError:
            continue
        if name == "requests.exceptions":
            timeouts.append(module.Timeout)
            connections.append(module.ConnectionError)
        else:
            timeouts.append(module.TimeoutException)
            connections.append(module.TransportError)
    return tuple(timeouts), tuple(connections)


def _provider_failure(error):
    code = error.code
    if code in (408, 504):
        return LLMTimeoutError("Gemini timed out. Try again."), True
    if code == 429:
        failure = LLMRateLimitError("Gemini rate limit or quota reached.", status_code=code)
        # Retry a 429 only if Gemini supplies a short Retry-After interval.
        response = getattr(error, "response", None)
        try:
            delay = float(response.headers.get("Retry-After", "")) if response is not None else -1
        except (TypeError, ValueError):
            delay = -1
        return failure, delay if 0 < delay <= 5 else False
    details = getattr(error, "details", {})
    if code == 400 and isinstance(details, dict):
        provider_error = details.get("error", {})
        if isinstance(provider_error, dict):
            reasons = provider_error.get("details") or []
            if any(isinstance(item, dict) and item.get("reason") == "API_KEY_INVALID"
                   for item in reasons):
                return LLMProviderError("Gemini authentication failed. Check the API key.",
                                        status_code=code), False
    message = {
        400: "Gemini rejected the request. Check the model and generation settings.",
        401: "Gemini authentication failed. Check the API key.",
        403: "Gemini access was denied. Check key permissions.",
        404: "The configured Gemini model is unavailable.",
    }.get(code, "Gemini could not complete the request.")
    return LLMProviderError(message, status_code=code), code in (500, 502, 503)


def _response_text(response):
    feedback = getattr(response, "prompt_feedback", None)
    candidates = getattr(response, "candidates", None) or ()
    block = getattr(feedback, "block_reason", None)
    if (block and block != "BLOCKED_REASON_UNSPECIFIED") or any(
        getattr(candidate, "finish_reason", None) in {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT"}
        for candidate in candidates
    ):
        raise LLMBlockedResponseError("Gemini blocked this response.")
    if any(getattr(candidate, "finish_reason", None) == "MAX_TOKENS" for candidate in candidates):
        raise LLMEmptyResponseError("Gemini reached the output limit before finishing.")
    answer = response.text
    if not isinstance(answer, str) or not answer.strip():
        raise LLMEmptyResponseError("Gemini returned no usable answer.")
    return answer.strip()


def _generate(contents, system_instructions):
    api_key, model, timeout_ms, temperature, max_tokens, attempts = _settings()
    try:
        from google import genai
        from google.genai import errors, types
    except ImportError:
        raise LLMConfigurationError("Install the google-genai dependency.") from None
    timeouts, connections = _transport_errors()
    config = types.GenerateContentConfig(system_instruction=system_instructions,
                                         temperature=temperature, max_output_tokens=max_tokens)
    options = types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1))
    with genai.Client(api_key=api_key, vertexai=False, http_options=options) as client:
        for attempt in range(attempts):
            started = time.monotonic()
            try:
                response = client.models.generate_content(model=model, contents=contents, config=config)
                answer = _response_text(response)
                usage = getattr(response, "usage_metadata", None)
                logger.info("Gemini succeeded model=%s attempt=%s latency_ms=%d input_tokens=%s output_tokens=%s",
                            model, attempt + 1, (time.monotonic() - started) * 1000,
                            getattr(usage, "prompt_token_count", None),
                            getattr(usage, "candidates_token_count", None))
                return answer
            except errors.APIError as exc:
                failure, retry = _provider_failure(exc)
            except timeouts:
                failure, retry = LLMTimeoutError("Gemini timed out. Try again."), True
            except connections:
                failure, retry = LLMConnectionError("Could not connect to Gemini."), True
            except LLMEmptyResponseError as exc:
                failure, retry = exc, False
            logger.info("Gemini failed model=%s attempt=%s latency_ms=%d error=%s",
                        model, attempt + 1, (time.monotonic() - started) * 1000, type(failure).__name__)
            if not retry or attempt + 1 == attempts:
                raise failure from None
            time.sleep(max(0.5 * 2**attempt, float(retry) if retry is not True else 0))


def call_gemini(prompt: str) -> str:
    """Generate text using a complete prompt. Preserve citation tags for the pipeline."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt must be a non-empty string")
    # Only strip the exact trusted prefix added by build_prompt. All remaining
    # text stays in the user content field, even if it resembles instructions.
    contents = prompt.removeprefix(SYSTEM_INSTRUCTIONS + "\n\n")
    return _generate(contents, SYSTEM_INSTRUCTIONS)


def chat_turn(question: str, conversation_id: str, **kwargs) -> dict:
    """Convenience entry point that delegates the entire turn to the pipeline."""
    from .pipeline import answer_question

    return answer_question(question, conversation_id=conversation_id, **kwargs)
