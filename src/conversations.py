"""Persistent JSON conversations on local disk or private object storage."""

import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from time import monotonic, sleep
from uuid import UUID, uuid4

from dotenv import dotenv_values

from .config import hosted
from .object_storage import StorageConflict, StorageError, object_storage

ROOT = Path(__file__).resolve().parents[1]
_MAX_HOSTED_HISTORY_BYTES = 20 * 1024 * 1024
ACCEPTED_STATUSES = {"citations_resolved", "insufficient_evidence", "no_evidence",
                     "needs_clarification"}


class HistoryError(RuntimeError):
    """Conversation storage failed or contains invalid data."""


class HistoryAccessError(PermissionError):
    """The supplied owner or document does not match the conversation."""


class HistoryConflictError(HistoryError):
    """Another request saved a newer revision of the hosted history."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _uuid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Expected a UUID string") from None


def _history_path(conversation_id):
    conversation_id = _uuid(conversation_id)
    configured = os.getenv("CLEARCLAUSE_HISTORY_DIR")
    if configured is None:
        configured = dotenv_values(ROOT / ".env").get("CLEARCLAUSE_HISTORY_DIR")
    directory = ROOT / (configured or "data/conversations")
    return directory / f"{conversation_id}.json"


def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Invalid timestamp")
    if datetime.fromisoformat(value).utcoffset() is None:
        raise ValueError("Timestamp must include a timezone")


def _validate_history(data, conversation_id):
    if not isinstance(data, dict) or data.get("conversation_id") != conversation_id:
        raise ValueError("Invalid conversation record")
    if not isinstance(data.get("document_id"), str) or not data["document_id"].strip():
        raise ValueError("Missing document ID")
    owner = data.get("user_id")
    if owner is not None and (not isinstance(owner, str) or not owner.strip()):
        raise ValueError("Invalid owner ID")
    _timestamp(data.get("created_at"))
    _timestamp(data.get("updated_at"))
    messages = data.get("messages")
    if not isinstance(messages, list) or len(messages) % 2:
        raise ValueError("History must contain complete message pairs")
    ids = set()
    request_ids = set()
    for i, message in enumerate(messages):
        expected_role = "user" if i % 2 == 0 else "assistant"
        if not isinstance(message, dict) or message.get("role") != expected_role:
            raise ValueError("Invalid message role")
        message_id = _uuid(message.get("message_id"))
        if message_id in ids:
            raise ValueError("Duplicate message ID")
        ids.add(message_id)
        if not isinstance(message.get("content"), str) or not message["content"].strip():
            raise ValueError("Invalid message content")
        if expected_role == "user" and "request_id" in message:
            request_id = _uuid(message["request_id"])
            if request_id in request_ids or not isinstance(message.get("request_options"), dict):
                raise ValueError("Invalid or duplicate request ID")
            request_ids.add(request_id)
        if expected_role == "assistant":
            status = message.get("status")
            if not isinstance(status, str) or status not in ACCEPTED_STATUSES:
                raise ValueError("Invalid assistant response status")
            citations = message.get("citations")
            validation = message.get("validation")
            if not isinstance(citations, dict) or not isinstance(validation, dict):
                raise ValueError("Invalid assistant citation metadata")
            if (validation.get("is_valid") is not True or validation.get("invalid") != []
                    or validation.get("valid") != list(citations)
                    or validation.get("has_citations") is not bool(citations)
                    or bool(citations) != (status == "citations_resolved")):
                raise ValueError("Inconsistent assistant citation metadata")
            for source in citations.values():
                if (not isinstance(source, dict) or source.get("document_id") != data["document_id"]
                        or not isinstance(source.get("source"), str)
                        or not isinstance(source.get("chunk_id"), str)
                        or type(source.get("page")) is not int or source["page"] < 1):
                    raise ValueError("Invalid historical citation source")


def _read_history(path, document_id, user_id):
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
        _validate_history(data, path.stem)
    except FileNotFoundError:
        raise FileNotFoundError("Conversation not found") from None
    except (OSError, ValueError, RecursionError):
        raise HistoryError("Conversation history could not be read or is damaged.") from None
    _check_access(data, document_id, user_id)
    return data


def _check_access(data, document_id, user_id):
    if data.get("user_id") != user_id:
        raise HistoryAccessError("Conversation access denied.")
    if document_id is not None and data["document_id"] != document_id:
        raise HistoryAccessError("Conversation belongs to a different document.")


def _history_key(conversation_id):
    return f"clearclause/conversations/{conversation_id}.json"


def _read_hosted_history(conversation_id, document_id, user_id):
    try:
        raw, version = object_storage().read(_history_key(conversation_id), _MAX_HOSTED_HISTORY_BYTES)
        data = json.loads(raw)
        _validate_history(data, conversation_id)
    except (StorageError, ValueError, RecursionError):
        raise HistoryError("Conversation history could not be read or is damaged.") from None
    _check_access(data, document_id, user_id)
    return data, version


def _write_hosted_history(conversation_id, version, data):
    try:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        if len(raw) > _MAX_HOSTED_HISTORY_BYTES:
            raise HistoryError("Conversation history exceeds the hosted storage limit.")
        object_storage().write_version(_history_key(conversation_id), raw, version)
    except StorageConflict:
        raise HistoryConflictError("Conversation changed. Try again.") from None
    except (StorageError, UnicodeError):
        raise HistoryError("Conversation history could not be saved.") from None


def _atomic_write(path, data):
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    except (OSError, UnicodeError):
        raise HistoryError("Conversation history could not be saved.") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


@contextmanager
def _history_lock(path):
    """Serialize each conversation across threads and local backend processes."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        handle = path.with_suffix(".lock").open("a+b")
    except OSError:
        raise HistoryError("Conversation storage is unavailable.") from None
    with handle:
        handle.seek(0)
        if os.name == "nt":
            from msvcrt import LK_NBLCK, locking

            def lock():
                locking(handle.fileno(), LK_NBLCK, 1)
        else:
            from fcntl import LOCK_EX, LOCK_NB, flock

            def lock():
                flock(handle, LOCK_EX | LOCK_NB)

        deadline = monotonic() + 120
        while True:
            try:
                lock()
                break
            except OSError:
                if monotonic() >= deadline:
                    raise HistoryError("Conversation is busy. Try again.") from None
                sleep(0.05)
        # Closing the descriptor releases the OS lock, including on failure.
        yield


def create_conversation(document_id: str, *, user_id: str | None = None) -> str:
    """Create a conversation and return its UUID. Pass an authenticated owner if available."""
    conversation_id = str(uuid4())
    now = _now()
    data = {"conversation_id": conversation_id, "document_id": document_id,
            "user_id": user_id, "created_at": now, "updated_at": now, "messages": []}
    _validate_history(data, conversation_id)
    if hosted():
        _write_hosted_history(conversation_id, None, data)
    else:
        _atomic_write(_history_path(conversation_id), data)
    return conversation_id


def load_history(conversation_id: str, *, document_id: str | None = None,
                 user_id: str | None = None) -> dict:
    """Return a snapshot of the conversation and its complete message pairs."""
    with _locked_history(conversation_id, document_id=document_id, user_id=user_id) as (_, history):
        return history


@contextmanager
def _locked_history(conversation_id, *, document_id=None, user_id=None):
    if hosted():
        conversation_id = _uuid(conversation_id)
        data, version = _read_hosted_history(conversation_id, document_id, user_id)
        yield partial(_write_hosted_history, conversation_id, version), data
        return

    path = _history_path(conversation_id)
    if not path.is_file():
        raise FileNotFoundError("Conversation not found")
    with _history_lock(path):
        yield partial(_atomic_write, path), _read_history(path, document_id, user_id)


def _append_history(write_history, history, messages):
    if not isinstance(messages, list) or not messages or len(messages) % 2:
        raise ValueError("Supply one or more complete user and assistant message pairs")
    updated = {**history, "updated_at": _now(), "messages": history["messages"] + messages}
    _validate_history(updated, history["conversation_id"])
    write_history(updated)
    return updated


def save_history(conversation_id: str, messages: list[dict], *,
                 document_id: str | None = None, user_id: str | None = None) -> dict:
    """Append complete validated message pairs and return the updated record."""
    with _locked_history(conversation_id, document_id=document_id, user_id=user_id) as (write_history, history):
        return _append_history(write_history, history, messages)


def select_recent_history(messages: list[dict], *, max_messages: int = 10,
                          max_chars: int = 4000) -> list[dict]:
    """Return a bounded chronological suffix of complete exchanges."""
    if type(max_messages) is not int or type(max_chars) is not int:
        raise ValueError("History limits must be integers")
    if max_messages < 0 or max_chars < 0:
        raise ValueError("History limits must be nonnegative")
    end = len(messages) - len(messages) % 2
    remaining = max_chars
    start = end
    while start >= 2 and end - start + 2 <= max_messages:
        pair = messages[start - 2:start]
        remaining -= sum(len(message["content"]) for message in pair)
        if remaining < 0:
            break
        start -= 2
    return messages[start:end]
