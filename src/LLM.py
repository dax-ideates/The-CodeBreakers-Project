import os
from pathlib import Path
from google.genai import types

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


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