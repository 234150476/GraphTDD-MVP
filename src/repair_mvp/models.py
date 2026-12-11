"""Data structures shared by the repository-repair pipeline."""

from dataclasses import asdict, dataclass, field
from pathlib import Path
import json
from typing import Any


@dataclass(frozen=True)
class CodeNode:
    """A source-code symbol or module represented in the graph."""

    id: str
    kind: str
    file: str
    name: str
    line: int
    doc: str = ""


@dataclass(frozen=True)
class CodeEdge:
    """A directed relation between two graph nodes."""

    source: str
    target: str
    kind: str


@dataclass
class CodeGraph:
    """A lightweight, serializable graph for repository-level localization."""

    nodes: dict[str, CodeNode] = field(default_factory=dict)
    edges: list[CodeEdge] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)

    def add_node(self, node: CodeNode) -> None:
        self.nodes[node.id] = node

    def add_edge(self, edge: CodeEdge) -> None:
        if edge.source in self.nodes and edge.target in self.nodes:
            if edge not in self.edges:
                self.edges.append(edge)

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": [asdict(node) for node in self.nodes.values()],
            "edges": [asdict(edge) for edge in self.edges],
            "parse_errors": list(self.parse_errors),
        }

    def write_json(self, path: Path) -> None:
        """Write a stable JSON representation for experiment artifacts."""

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
