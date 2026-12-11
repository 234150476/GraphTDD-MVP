"""Patch generation and deterministic demo repair implementation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from repair_mvp.llm_client import LLMClient, response_json


def apply_demo_repair(repo: Path, task: dict[str, Any]) -> dict[str, Any]:
    """Apply the expected source replacement shipped with a benchmark task."""

    replacement = task.get("expected_replacement")
    if isinstance(replacement, dict):
        file_name = str(replacement.get("file", ""))
        old = str(replacement.get("old", ""))
        new = str(replacement.get("new", ""))
        if not file_name or not old or not new:
            raise ValueError("expected_replacement must include file, old and new")
        return _apply_replacement(repo, file_name, old, new, "demo")
    patch = task.get("expected_patch", task.get("patch"))
    if isinstance(patch, str) and patch:
        return patch_from_unified_diff(repo, patch)
    raise ValueError("demo mode requires expected_replacement or expected_patch")


def generate_repair(
    repo: Path,
    task: dict[str, Any],
    candidates: list[dict[str, Any]],
    client: LLMClient,
    feedback: str = "",
) -> dict[str, Any]:
    """Ask a JSON-speaking model for one replacement and apply it."""

    prompt = _repair_prompt(repo, task, candidates, feedback)
    data = _request_patch(prompt, client)
    file_name = str(data.get("file", ""))
    old = str(data.get("old", ""))
    new = str(data.get("new", ""))
    if not file_name or not old or not new:
        raise ValueError("model repair must return file, old and new")
    return _apply_replacement(repo, file_name, old, new, "llm")


def generate_single_agent_repair(
    repo: Path,
    task: dict[str, Any],
    candidates: list[dict[str, Any]],
    client: LLMClient,
    feedback: str = "",
) -> dict[str, Any]:
    """Ask one agent to diagnose and patch from the repository source files."""

    files = []
    for path in sorted(repo.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(repo).as_posix()
        files.append(f"FILE {relative}\n{path.read_text(encoding='utf-8')}")
    prompt = (
        "Return only one valid JSON object with string fields file, old, and new. "
        "Do not include markdown, explanation, or reasoning tags. Diagnose and fix the issue.\n"
        f"Issue: {task.get('description', '')}\n"
        f"Test feedback: {feedback[:8000]}\n"
        f"Graph candidates: {candidates[:5]}\n"
        + "\n".join(files)[:24000]
    )
    data = _request_patch(prompt, client)
    file_name = str(data.get("file", ""))
    old = str(data.get("old", ""))
    new = str(data.get("new", ""))
    if not file_name or not old or not new:
        raise ValueError("model repair must return file, old and new")
    return _apply_replacement(repo, file_name, old, new, "single_agent")


def _request_patch(prompt: str, client: LLMClient) -> dict[str, Any]:
    """Retry once when a provider adds prose or malformed JSON to its answer."""

    request_prompt = prompt
    for attempt in range(2):
        try:
            data = response_json(client.complete(request_prompt))
            if all(isinstance(data.get(key), str) and data[key] for key in ("file", "old", "new")):
                return data
            raise ValueError("model repair must return non-empty string fields file, old and new")
        except (ValueError, json.JSONDecodeError) as exc:
            if attempt == 1:
                raise
            request_prompt += (
                "\nThe previous response was invalid: "
                f"{exc}. Return only a valid JSON object with file, old, and new string fields."
            )
    raise ValueError("model repair response was invalid")


def _repair_prompt(
    repo: Path,
    task: dict[str, Any],
    candidates: list[dict[str, Any]],
    feedback: str = "",
) -> str:
    snippets = []
    for candidate in candidates[:5]:
        path = repo / str(candidate.get("file", ""))
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            snippets.append(f"FILE {candidate.get('file')}\n{text[:8000]}")
    return (
        "Return only one valid JSON object with string fields file, old, and new. "
        "Do not include markdown, explanation, or reasoning tags. "
        "Replace one exact source string to fix the issue.\n"
        f"Issue: {task.get('description', '')}\n"
        f"Test feedback: {feedback[:8000]}\n"
        f"Candidates: {candidates}\n" + "\n".join(snippets)
    )


def patch_from_unified_diff(repo: Path, patch: str) -> dict[str, Any]:
    """Apply the single-file unified diff format used by benchmark metadata."""

    match = re.search(
        r"^--- a/(.+)\r?\n\+\+\+ b/\1\r?\n@@[^\r\n]*\r?\n-([^\r\n]*)\r?\n\+([^\r\n]*)",
        patch,
        re.MULTILINE,
    )
    if not match:
        raise ValueError("only one-line unified diffs are supported")
    file_name, old, new = match.groups()
    return _apply_replacement(repo, file_name, old, new, "patch")


def _apply_replacement(repo: Path, file_name: str, old: str, new: str, mode: str) -> dict[str, Any]:
    root = repo.resolve()
    path = (root / file_name).resolve()
    if root not in path.parents or not path.is_file():
        raise ValueError(f"source file is outside the task repository: {file_name}")
    original = path.read_text(encoding="utf-8")
    if old not in original:
        raise ValueError(f"replacement text not found in {file_name}")
    path.write_text(original.replace(old, new, 1), encoding="utf-8")
    return {"file": file_name, "old": old, "new": new, "mode": mode}
