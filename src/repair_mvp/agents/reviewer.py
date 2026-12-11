"""Test-result review used to decide whether a generated patch is accepted."""

from __future__ import annotations

from typing import Any


def review_tests(target_result: dict[str, Any], full_result: dict[str, Any]) -> dict[str, Any]:
    """Return a concise, serializable acceptance decision."""

    target_ok = bool(target_result.get("passed"))
    full_ok = bool(full_result.get("passed"))
    return {
        "target_passed": target_ok,
        "full_passed": full_ok,
        "accepted": target_ok and full_ok,
        "reason": "all tests passed" if target_ok and full_ok else "test failure remains",
    }
