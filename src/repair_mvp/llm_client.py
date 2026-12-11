"""Small model-client abstraction used by the repair MVP.

The demo path never needs a network connection.  The HTTP client is kept
deliberately small so an experiment can point it at an OpenAI-compatible JSON
endpoint without adding a provider SDK to the repository.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib import request


class LLMClient(Protocol):
    """Protocol implemented by a client that returns one model response."""

    def complete(self, prompt: str) -> str:
        """Return the model's text response for ``prompt``."""


@dataclass
class StaticLLMClient:
    """Deterministic client useful for tests and scripted demonstrations."""

    response: str

    def complete(self, prompt: str) -> str:
        del prompt
        return self.response


@dataclass
class OpenAICompatibleClient:
    """Minimal JSON client for chat-completion compatible endpoints."""

    base_url: str
    api_key: str
    model: str
    timeout_seconds: float = 60.0

    @classmethod
    def from_environment(cls) -> "OpenAICompatibleClient":
        _load_project_env()
        base_url = os.environ.get("REPAIR_MVP_BASE_URL", "https://api.openai.com/v1")
        api_key = os.environ.get("REPAIR_MVP_API_KEY", "")
        model = os.environ.get("REPAIR_MVP_MODEL", "")
        if not api_key:
            raise ValueError("REPAIR_MVP_API_KEY is required for llm mode")
        if not model:
            raise ValueError("REPAIR_MVP_MODEL is required for llm mode")
        return cls(base_url.rstrip("/"), api_key, model)

    def complete(self, prompt: str) -> str:
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
        }
        body = json.dumps(payload).encode("utf-8")
        last_error: ValueError | None = None
        for attempt in range(3):
            req = request.Request(
                f"{self.base_url}/chat/completions",
                data=body,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with request.urlopen(req, timeout=self.timeout_seconds) as response:
                    data = json.loads(response.read().decode("utf-8"))
                text = _extract_text(data)
                if text.strip():
                    return text
                last_error = ValueError("model response has empty text content")
            except (json.JSONDecodeError, ValueError, OSError) as exc:
                last_error = exc
            if attempt < 2:
                time.sleep(0.5 * (attempt + 1))
        raise last_error or ValueError("model request returned no text")


def _load_project_env() -> None:
    """Load simple KEY=VALUE settings while preserving existing environment values."""

    path = Path(__file__).resolve().parents[2] / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#") or "=" not in value:
            continue
        key, content = value.split("=", 1)
        key = key.strip()
        content = content.strip()
        if len(content) >= 2 and content[0] == content[-1] and content[0] in "\"'":
            content = content[1:-1]
        if key:
            os.environ.setdefault(key, content)


def _extract_text(data: dict[str, Any]) -> str:
    """Read common chat-completion response shapes."""

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("model response has no choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise ValueError("model response choice is invalid")
    message = first.get("message", {})
    if isinstance(message, dict) and isinstance(message.get("content"), str):
        return message["content"]
    if isinstance(first.get("text"), str):
        return first["text"]
    raise ValueError("model response has no text content")


def response_json(text: str) -> dict[str, Any]:
    """Parse a JSON object, accepting a fenced JSON response from a model."""

    value = _strip_reasoning(text).strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if len(lines) >= 3:
            value = "\n".join(lines[1:-1]).strip()
    try:
        data = json.loads(value)
    except json.JSONDecodeError:
        data = _find_json_object(value)
    if not isinstance(data, dict):
        raise ValueError("model response must be a JSON object")
    return data


def _strip_reasoning(text: str) -> str:
    patterns = r"(?:think|thinking|reasoning)"
    return re.sub(
        rf"</?{patterns}>.*?(?:</(?:{patterns})>|$)",
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _find_json_object(text: str) -> Any:
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start >= 0:
        try:
            value, _ = decoder.raw_decode(text[start:])
            return value
        except json.JSONDecodeError:
            start = text.find("{", start + 1)
    raise ValueError("model response contains no JSON object")
