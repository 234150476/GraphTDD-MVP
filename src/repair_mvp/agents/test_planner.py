"""Select a small, reproducible test set from task metadata and graph links."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from repair_mvp.models import CodeGraph


def plan_tests(
    task: dict[str, Any],
    graph: CodeGraph | None = None,
    candidates: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Return repository-relative test paths ordered by relevance."""

    values: list[str] = []
    for key in ("target_test", "test_file", "tests"):
        value = task.get(key)
        if isinstance(value, str) and value:
            values.append(value)
        elif isinstance(value, list):
            values.extend(str(item) for item in value if item)
    if graph and candidates:
        candidate_ids = {item.get("node_id") for item in candidates}
        linked = []
        for edge in graph.edges:
            if edge.kind != "tests" or edge.target not in candidate_ids:
                continue
            source = graph.nodes.get(edge.source)
            if source:
                linked.append(source.file)
        values = linked + values
    result: list[str] = []
    for value in values:
        normalized = Path(value).as_posix()
        if normalized not in result:
            result.append(normalized)
    return result
