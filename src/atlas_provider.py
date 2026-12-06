"""One HTTP send per invocation to a fixed Atlas inference endpoint."""

import json
import os
import re
from dataclasses import dataclass, field

import httpx

from .prompts_atlas import COMPACT_INSTRUCTIONS

CF_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
FORMAT_ERRORS = {"output_format", "response_empty", "response_truncated", "response_malformed", "draft_schema"}
RECOVERABLE = FORMAT_ERRORS | {"request_size", "provider_quota", "provider_timeout",
                                "provider_network", "provider_upstream"}


class AtlasError(RuntimeError):
    def __init__(self, status, message, code="atlas_unavailable", *, provider=None, stage="local"):
        super().__init__(message)
        self.status = status
        self.code = code
        self.provider = provider
        self.stage = stage
        self.attempts = []

    def detail(self):
        return {"code": self.code, "stage": self.stage, "provider": self.provider,
                "retryable": self.code == "draft_schema" or self.stage == "provider" and self.code in RECOVERABLE,
                "action": str(self), "attempts": self.attempts}


@dataclass(frozen=True)
class Endpoint:
    name: str
    url: str
    token: str = field(repr=False)


def atlas_settings():
    account = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account or not token:
        raise AtlasError(503, "Configure CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN on the server.",
                         "config_missing", provider="cloudflare", stage="configuration")
    if not token.isascii() or not token.isprintable() or any(ch.isspace() for ch in token):
        raise AtlasError(503, "Check the server token for whitespace or invalid characters.", "config_invalid",
                         provider="cloudflare", stage="configuration")
    if not re.fullmatch("[0-9a-fA-F]{32}", account):
        raise AtlasError(503, "Check the 32-character Cloudflare account ID.", "config_invalid",
                         provider="cloudflare", stage="configuration")
    return Endpoint("cloudflare", f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{CF_MODEL}", token)


def provider_schema(contract, compact):
    """Inline our finite draft types for Cloudflare's direct Workers AI endpoint."""
    local = contract.model_json_schema()
    definitions = local.get("$defs", {})

    def inline(schema):
        if "$ref" in schema:
            return inline(definitions[schema["$ref"].split("/")[-1]])
        if "properties" in schema:
            properties = {}
            for name, field in schema["properties"].items():
                if compact and name in {"details", "timeline", "links"}:
                    properties[name] = {"type": "array", "maxItems": 0}
                else:
                    properties[name] = inline(field)
            return {"type": "object", "properties": properties, "required": list(properties),
                    "additionalProperties": False}
        if "items" in schema:
            result = {"type": "array", "items": inline(schema["items"])}
            for bound in ("minItems", "maxItems"):
                if bound in schema:
                    result[bound] = schema[bound]
            return result
        if "anyOf" in schema:
            return {"anyOf": [inline(option) for option in schema["anyOf"]]}
        result = {"type": schema["type"]}
        if "enum" in schema:
            result["enum"] = [value for value in schema["enum"] if value != "document"]
        return result

    return inline(local)


def request_body(endpoint, instructions, prompt, contract):
    compact = instructions == COMPACT_INSTRUCTIONS
    body = {"messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": prompt}],
            "temperature": 0.2, "response_format": {
                "type": "json_schema", "json_schema": provider_schema(contract, compact)}}
    body["max_tokens"] = 1500 if compact else 3500
    return body


def serialized_size(*args):
    return len(httpx.Request("POST", "https://unused.invalid", json=request_body(*args)).content)


def request_budget():
    try:
        budget = int(os.getenv("CLEARCLAUSE_ATLAS_REQUEST_BYTES", "32768"))
    except ValueError:
        budget = 0
    if not 1024 <= budget <= 131072:
        raise AtlasError(503, "Set CLEARCLAUSE_ATLAS_REQUEST_BYTES between 1024 and 131072.",
                         "config_invalid")
    return budget


def _failure(endpoint, code):
    status, action = {
        "provider_auth": (503, "Verify the server credential and its inference permissions."),
        "model_unsupported": (503, "Verify that the configured account can use the Atlas model."),
        "request_unsupported": (502, "Ask the operator to review the Atlas request configuration."),
        "request_size": (413, "Use a shorter public document section or review the Atlas request budget."),
        "provider_quota": (429, "Wait for the provider rate or quota limit to reset."),
        "provider_timeout": (504, "The inference request timed out. Try again later."),
        "provider_network": (503, "Check server connectivity and try again later."),
        "provider_upstream": (502, "The inference service is unavailable. Try again later."),
        "output_format": (502, "The provider could not produce the requested format. Consult the PDF or try later."),
        "response_truncated": (502, "The response was cut short. Try a shorter section."),
        "response_incomplete": (502, "Generation stopped before completion. Consult the source PDF."),
        "response_malformed": (502, "The provider returned invalid Atlas data. Try a shorter section."),
        "response_empty": (502, "The provider returned no Atlas content. Try again later."),
        "provider_unknown": (502, "The provider rejected Atlas for an unknown reason. Report the error code to the operator."),
    }[code]
    return AtlasError(status, action, code, provider=endpoint.name, stage="provider")


def _error_code(status, payload):
    errors = payload.get("errors") or [payload.get("error")]
    entries = [e for e in errors if isinstance(e, dict)] if isinstance(errors, list) else []
    codes = {str(e.get("code")) for e in entries}
    if status in (401, 403) or codes & {"10000", "9109", "5018", "3041"}:
        return "provider_auth"
    if status == 413 or "3006" in codes:
        return "request_size"
    if status == 429 or codes & {"3036", "3040"}:
        return "provider_quota"
    if status == 408 or codes & {"3007", "3008"}:
        return "provider_timeout"
    if status >= 500:
        return "provider_upstream"
    if codes & {"5007", "3042", "5028", "model_not_found"}:
        return "model_unsupported"
    if codes & {"3003", "5004", "invalid_json_schema"}:
        return "request_unsupported"
    if any("json mode couldn't be met" in str(e.get("message", "")).lower() for e in entries):
        return "output_format"
    return "provider_unknown"


def generate_json(endpoint, instructions, prompt, contract):
    try:
        response = httpx.post(endpoint.url, headers={"Authorization": "Bearer " + endpoint.token},
                              json=request_body(endpoint, instructions, prompt, contract),
                              timeout=35, follow_redirects=False)
    except httpx.TimeoutException:
        raise _failure(endpoint, "provider_timeout") from None
    except httpx.RequestError:
        raise _failure(endpoint, "provider_network") from None
    try:
        data = response.json()
    except ValueError:
        data = None
    envelope = data if isinstance(data, dict) else {}
    if not response.is_success or envelope.get("success") is False or envelope.get("error"):
        raise _failure(endpoint, _error_code(response.status_code, envelope))
    if not isinstance(data, dict):
        raise _failure(endpoint, "response_malformed")
    result = data.get("result")
    if data.get("success") is not True or not isinstance(result, dict):
        raise _failure(endpoint, "response_malformed")
    content = result.get("response")
    finish = result.get("finish_reason")
    if finish == "length":
        raise _failure(endpoint, "response_truncated")
    if finish not in (None, "stop"):
        raise _failure(endpoint, "response_incomplete")
    if isinstance(content, (dict, list)):
        return json.dumps(content)
    if content is None or isinstance(content, str) and not content.strip():
        raise _failure(endpoint, "response_empty")
    if not isinstance(content, str):
        raise _failure(endpoint, "response_malformed")
    return content
