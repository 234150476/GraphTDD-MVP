"""Issue-to-code localization based on graph evidence and lexical overlap."""

from __future__ import annotations

import re
import ast
from pathlib import Path
from typing import Any, Iterable

from repair_mvp.models import CodeGraph, CodeNode


_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[\u4e00-\u9fff]+")


def locate_candidates(
    issue: str,
    graph: CodeGraph | None,
    *,
    repo: Path | None = None,
    failing_tests: Iterable[str] = (),
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Return ranked function/class candidates with explainable evidence."""

    if graph is None:
        return _lexical_candidates(issue, repo, top_k)
    issue_words = {word.lower() for word in _WORD_RE.findall(issue)}
    failing = {path.replace("\\", "/") for path in failing_tests}
    candidates: list[dict[str, Any]] = []
    for node in graph.nodes.values():
        if node.kind not in {"function", "class"}:
            continue
        score, evidence = _score_node(node, issue_words, failing, graph)
        if score <= 0:
            continue
        candidates.append(
            {
                "node_id": node.id,
                "file": node.file,
                "name": node.name,
                "kind": node.kind,
                "line": node.line,
                "score": round(score, 3),
                "evidence": evidence,
            }
        )
    candidates.sort(key=lambda item: (-item["score"], item["file"], item["name"]))
    return candidates[:top_k]


def _score_node(
    node: CodeNode,
    issue_words: set[str],
    failing_tests: set[str],
    graph: CodeGraph,
) -> tuple[float, list[str]]:
    score = 0.0
    evidence: list[str] = []
    searchable = {word.lower() for word in _WORD_RE.findall(node.name)}
    overlap = sorted(issue_words & searchable)
    if overlap:
        score += 1.0 * len(overlap)
        evidence.append(f"issue_terms:{','.join(overlap)}")
    if any(
        edge.kind == "tests"
        and edge.target == node.id
        and graph.nodes.get(edge.source, CodeNode("", "", "", "", 0)).file
        in failing_tests
        for edge in graph.edges
    ):
        score += 2.0
        evidence.append("linked_to_failing_test")
    return score, evidence


def _lexical_candidates(
    issue: str,
    repo: Path | None,
    top_k: int,
) -> list[dict[str, Any]]:
    """Rank definitions by identifier overlap without using graph relations."""

    if repo is None or not repo.is_dir():
        return []
    issue_words = {word.lower() for word in _WORD_RE.findall(issue)}
    candidates: list[dict[str, Any]] = []
    for path in sorted(repo.rglob("*.py")):
        relative = path.relative_to(repo).as_posix()
        if "__pycache__" in path.parts or relative.startswith("tests/"):
            continue
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=relative)
        except (OSError, SyntaxError, UnicodeError):
            continue
        lines = source.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            searchable = {word.lower() for word in _WORD_RE.findall(node.name)}
            overlap = sorted(issue_words & searchable)
            if not overlap:
                continue
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            candidates.append(
                {
                    "node_id": f"lexical:{relative}:{node.name}",
                    "file": relative,
                    "name": node.name,
                    "kind": kind,
                    "line": node.lineno,
                    "score": float(len(overlap)),
                    "evidence": [f"issue_terms:{','.join(overlap)}"],
                }
            )
    candidates.sort(key=lambda item: (-item["score"], item["file"], item["name"]))
    return candidates[:top_k]
