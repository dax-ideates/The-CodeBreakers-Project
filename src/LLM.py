import json
import os
import tempfile
import uuid
from pathlib import Path

from google.genai import types

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors

ROOT = Path(__file__).resolve().parent.parent
HISTORY_DIR = ROOT / "data" / "chat_history"
MAX_MESSAGES = 10

load_dotenv(ROOT / ".env")


def _history_path(conversation_id):
    if not isinstance(conversation_id, str):
        raise ValueError("Conversation ID must be a UUID string")

    try:
        normalized_id = str(uuid.UUID(conversation_id))
    except ValueError as exc:
        raise ValueError("Conversation ID must be a valid UUID") from exc

    return HISTORY_DIR / f"{normalized_id}.json"


def _validate_history(messages):
    if not isinstance(messages, list):
        raise ValueError("Conversation history must be a list")

    validated_messages = []
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise ValueError(f"History message {index} must be an object")

        role = message.get("role")
        content = message.get("content")
        if role not in ("user", "assistant"):
            raise ValueError(f"History message {index} has an invalid role")
        if not isinstance(content, str):
            raise ValueError(f"History message {index} content must be a string")

        validated_messages.append({"role": role, "content": content})

    return validated_messages


def load_history(conversation_id):
    history_path = _history_path(conversation_id)
    try:
        with history_path.open("r", encoding="utf-8") as history_file:
            messages = json.load(history_file)
    except FileNotFoundError:
        return []
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Conversation history is not valid JSON: {history_path.name}"
        ) from exc

    return _validate_history(messages)


def save_history(conversation_id, messages):
    history_path = _history_path(conversation_id)
    validated_messages = _validate_history(messages)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=HISTORY_DIR,
            prefix=f".{history_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(validated_messages, temporary_file, indent=2, ensure_ascii=False)
            temporary_file.write("\n")

        os.replace(temporary_path, history_path)
        temporary_path = None
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _recent_completed_messages(messages):
    max_messages = max(0, MAX_MESSAGES - (MAX_MESSAGES % 2))
    selected = []
    end = len(messages)

    if end and messages[end - 1]["role"] == "user":
        end -= 1

    while end >= 2 and len(selected) < max_messages:
        user_message = messages[end - 2]
        assistant_message = messages[end - 1]
        if user_message["role"] != "user" or assistant_message["role"] != "assistant":
            break
        selected[0:0] = [user_message, assistant_message]
        end -= 2

    return selected


def call_gemini(prompt):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt must be a non-empty string")

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("GEMINI_MODEL", "").strip()

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from .env")
    if not model_name:
        raise RuntimeError("GEMINI_MODEL is missing from .env")

    try:
        with genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=30_000),
        ) as client:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt.strip(),
            )
    except errors.APIError as exc:
        raise RuntimeError("Gemini API request failed; check the key, model, or quota") from exc
    except httpx.RequestError as exc:
        raise RuntimeError("Could not connect to Gemini; check your network") from exc

    answer = response.text
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Gemini returned no text; the response may have been blocked")

    return answer.strip()


def chat_turn(question, chunks, conversation_id):
    history = load_history(conversation_id)
    recent_history = _recent_completed_messages(history)

    if __package__:
        from .prompts import build_prompt
    else:
        from prompts import build_prompt

    prompt = build_prompt(question, chunks, history=recent_history)
    answer = call_gemini(prompt)
    updated_history = history + [
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer},
    ]

    try:
        save_history(conversation_id, updated_history)
    except OSError as exc:
        raise RuntimeError(
            "Gemini answered, but conversation history could not be saved"
        ) from exc

    return answer


if __name__ == "__main__":
    print(call_gemini("Explain what a security deposit is in 50 words."))