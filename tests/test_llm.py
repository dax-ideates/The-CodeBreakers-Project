import json
import uuid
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
    client_factory.assert_called_once()
    _, kwargs = client_factory.call_args
    assert kwargs["api_key"] == "test-key"
    assert kwargs["http_options"].timeout == 30_000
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


def test_load_history_returns_empty_without_creating_a_file(tmp_path, monkeypatch):
    history_dir = tmp_path / "chat_history"
    monkeypatch.setattr(LLM, "HISTORY_DIR", history_dir)

    assert LLM.load_history(str(uuid.uuid4())) == []
    assert not history_dir.exists()


def test_save_and_load_history_isolated_by_conversation(tmp_path, monkeypatch):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path / "chat_history")
    first_id = str(uuid.uuid4())
    second_id = str(uuid.uuid4())
    messages = [
        {"role": "user", "content": "When is rent due?"},
        {"role": "assistant", "content": "The 5th."},
    ]

    LLM.save_history(first_id, messages)

    assert LLM.load_history(first_id) == messages
    assert LLM.load_history(second_id) == []
    saved_data = json.loads((LLM.HISTORY_DIR / f"{first_id}.json").read_text())
    assert saved_data == messages


@pytest.mark.parametrize("conversation_id", ["../outside", "not-a-uuid", ""])
def test_history_rejects_invalid_conversation_ids(conversation_id):
    with pytest.raises(ValueError, match="UUID"):
        LLM.load_history(conversation_id)


def test_load_history_rejects_corrupt_json_without_overwriting_it(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path)
    conversation_id = str(uuid.uuid4())
    history_path = tmp_path / f"{conversation_id}.json"
    history_path.write_text("{ broken json", encoding="utf-8")
    original_contents = history_path.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="not valid JSON"):
        LLM.load_history(conversation_id)

    assert history_path.read_text(encoding="utf-8") == original_contents


@pytest.mark.parametrize(
    "messages",
    [
        [{"role": "system", "content": "not permitted"}],
        [{"role": ["user"], "content": "not permitted"}],
        [{"role": "user", "content": ["not", "text"]}],
        ["not a message object"],
    ],
)
def test_save_history_rejects_invalid_messages(tmp_path, monkeypatch, messages):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path)

    with pytest.raises(ValueError):
        LLM.save_history(str(uuid.uuid4()), messages)

    assert list(tmp_path.iterdir()) == []


def test_save_history_failure_keeps_previous_file_intact(tmp_path, monkeypatch):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path)
    conversation_id = str(uuid.uuid4())
    original = [{"role": "user", "content": "First question"}]
    LLM.save_history(conversation_id, original)

    def fail_replace(source, destination):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(LLM.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        LLM.save_history(
            conversation_id,
            [{"role": "user", "content": "Changed question"}],
        )

    assert LLM.load_history(conversation_id) == original
    assert list(tmp_path.glob("*.tmp")) == []


def test_chat_turn_includes_history_and_saves_exact_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path / "chat_history")
    conversation_id = str(uuid.uuid4())
    previous_history = [
        {"role": "user", "content": "When is rent due?"},
        {"role": "assistant", "content": "On the 5th."},
    ]
    LLM.save_history(conversation_id, previous_history)
    captured = {}

    def fake_call_gemini(prompt):
        captured["prompt"] = prompt
        return "The deposit is returned in 30 days [case.pdf_p1_c0]."

    monkeypatch.setattr(LLM, "call_gemini", fake_call_gemini)
    chunks = [
        {
            "id": "case.pdf_p1_c0",
            "text": "The deposit is returned within 30 days.",
            "metadata": {"source": "case.pdf", "page": 1},
        }
    ]

    answer = LLM.chat_turn(
        "When is the deposit returned?",
        chunks,
        conversation_id,
    )

    assert answer == "The deposit is returned in 30 days [case.pdf_p1_c0]."
    assert "UNTRUSTED CONVERSATION HISTORY" in captured["prompt"]
    assert "USER: When is rent due?" in captured["prompt"]
    assert "ASSISTANT: On the 5th." in captured["prompt"]
    assert captured["prompt"].index("RETRIEVED CONTEXT") < captured["prompt"].index(
        "UNTRUSTED CONVERSATION HISTORY"
    )
    assert captured["prompt"].index("UNTRUSTED CONVERSATION HISTORY") < captured[
        "prompt"
    ].index("USER QUESTION")
    assert LLM.load_history(conversation_id) == previous_history + [
        {"role": "user", "content": "When is the deposit returned?"},
        {"role": "assistant", "content": answer},
    ]


def test_chat_turn_sends_only_last_complete_turns_but_saves_full_history(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path / "chat_history")
    conversation_id = str(uuid.uuid4())
    full_history = []
    for index in range(6):
        full_history.extend(
            [
                {"role": "user", "content": f"Question {index}"},
                {"role": "assistant", "content": f"Answer {index}"},
            ]
        )
    LLM.save_history(conversation_id, full_history)
    captured = {}

    def fake_call_gemini(prompt):
        captured["prompt"] = prompt
        return "New answer"

    monkeypatch.setattr(LLM, "call_gemini", fake_call_gemini)
    LLM.chat_turn("New question", [], conversation_id)

    assert "USER: Question 0" not in captured["prompt"]
    assert "ASSISTANT: Answer 0" not in captured["prompt"]
    for index in range(1, 6):
        assert f"USER: Question {index}" in captured["prompt"]
        assert f"ASSISTANT: Answer {index}" in captured["prompt"]
    assert len(LLM.load_history(conversation_id)) == 14


def test_chat_turn_generation_failure_does_not_change_history(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path / "chat_history")
    conversation_id = str(uuid.uuid4())
    original = [
        {"role": "user", "content": "Old question"},
        {"role": "assistant", "content": "Old answer"},
    ]
    LLM.save_history(conversation_id, original)

    def fail_generation(prompt):
        raise RuntimeError("simulated generation failure")

    monkeypatch.setattr(LLM, "call_gemini", fail_generation)
    with pytest.raises(RuntimeError, match="simulated generation failure"):
        LLM.chat_turn("New question", [], conversation_id)

    assert LLM.load_history(conversation_id) == original


def test_chat_turn_reports_history_save_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(LLM, "HISTORY_DIR", tmp_path / "chat_history")
    monkeypatch.setattr(LLM, "call_gemini", lambda prompt: "Generated answer")

    def fail_save(conversation_id, messages):
        raise OSError("disk unavailable")

    monkeypatch.setattr(LLM, "save_history", fail_save)
    with pytest.raises(RuntimeError, match="history could not be saved") as caught:
        LLM.chat_turn("Question", [], str(uuid.uuid4()))

    assert isinstance(caught.value.__cause__, OSError)