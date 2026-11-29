from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from google.genai import errors

from src import LLM


def make_mock_client(response=None, error=None):
    client = MagicMock()
    client.__enter__.return_value = client

    if error is not None:
        client.models.generate_content.side_effect = error
    else:
        client.models.generate_content.return_value = response

    return client


def set_valid_config(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")


def test_call_gemini_returns_response_text(monkeypatch):
    set_valid_config(monkeypatch)
    client = make_mock_client(SimpleNamespace(text="  Test answer.  "))

    with patch("src.LLM.genai.Client", return_value=client) as client_factory:
        answer = LLM.call_gemini("  Test question?  ")

    assert answer == "Test answer."
    client_factory.assert_called_once_with(api_key="test-key")
    client.models.generate_content.assert_called_once_with(
        model="test-model",
        contents="Test question?",
    )


def test_call_gemini_rejects_empty_prompt():
    with pytest.raises(ValueError, match="non-empty"):
        LLM.call_gemini("   ")


def test_call_gemini_rejects_missing_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "test-model")

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        LLM.call_gemini("Question?")


def test_call_gemini_rejects_missing_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    with pytest.raises(RuntimeError, match="GEMINI_MODEL"):
        LLM.call_gemini("Question?")


def test_call_gemini_rejects_empty_response(monkeypatch):
    set_valid_config(monkeypatch)
    client = make_mock_client(SimpleNamespace(text="  "))

    with patch("src.LLM.genai.Client", return_value=client):
        with pytest.raises(RuntimeError, match="no text"):
            LLM.call_gemini("Question?")


def test_call_gemini_wraps_api_error_and_preserves_cause(monkeypatch):
    set_valid_config(monkeypatch)
    api_error = errors.APIError(
        400,
        {"error": {"message": "Bad request", "status": "INVALID_ARGUMENT"}},
    )
    client = make_mock_client(error=api_error)

    with patch("src.LLM.genai.Client", return_value=client):
        with pytest.raises(RuntimeError, match="API request failed") as caught:
            LLM.call_gemini("Question?")

    assert caught.value.__cause__ is api_error


def test_call_gemini_wraps_network_error_and_preserves_cause(monkeypatch):
    set_valid_config(monkeypatch)
    network_error = httpx.RequestError(
        "Connection failed",
        request=httpx.Request("POST", "https://example.test"),
    )
    client = make_mock_client(error=network_error)

    with patch("src.LLM.genai.Client", return_value=client):
        with pytest.raises(RuntimeError, match="Could not connect") as caught:
            LLM.call_gemini("Question?")

    assert caught.value.__cause__ is network_error