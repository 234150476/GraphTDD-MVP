"""Build a small repository code graph with Python's standard AST module."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from repair_mvp.models import CodeEdge, CodeGraph, CodeNode


IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "build", "dist"}


@dataclass(frozen=True)
class _PendingCall:
    source: str
    file: str
    target_name: str


@dataclass(frozen=True)
class _PendingImport:
    source: str
    module_name: str


class _Collector(ast.NodeVisitor):
    """Collect definitions and unresolved relationships for one Python file."""

    def __init__(self, relative_file: str, module_id: str, module_name: str, graph: CodeGraph):
        self.relative_file = relative_file
        self.module_id = module_id
        self.module_name = module_name
        self.graph = graph
        self.scope: list[str] = [module_id]
        self.qualnames: list[str] = []
        self.pending_calls: list[_PendingCall] = []
        self.pending_imports: list[_PendingImport] = []

    @property
    def current_scope(self) -> str:
        return self.scope[-1]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_definition(node, "function")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_definition(node, "function")

    def _visit_definition(self, node: ast.FunctionDef | ast.AsyncFunctionDef, kind: str) -> None:
        qualname = ".".join([*self.qualnames, node.name])
        is_test = node.name.startswith("test") or self.relative_file.replace("\\", "/").startswith("tests/")
        node_kind = "test" if is_test else kind
        node_id = f"function:{self.relative_file}:{qualname}"
        self.graph.add_node(
            CodeNode(
                id=node_id,
                kind=node_kind,
                file=self.relative_file,
                name=qualname,
                line=node.lineno,
                doc=ast.get_docstring(node) or "",
            )
        )
        self.graph.add_edge(CodeEdge(self.current_scope, node_id, "defines"))
        self.scope.append(node_id)
        self.qualnames.append(node.name)
        self.generic_visit(node)
        self.qualnames.pop()
        self.scope.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qualname = ".".join([*self.qualnames, node.name])
        node_id = f"class:{self.relative_file}:{qualname}"
        self.graph.add_node(
            CodeNode(
                id=node_id,
                kind="class",
                file=self.relative_file,
                name=qualname,
                line=node.lineno,
                doc=ast.get_docstring(node) or "",
            )
        )
        self.graph.add_edge(CodeEdge(self.current_scope, node_id, "defines"))
        self.scope.append(node_id)
        self.qualnames.append(node.name)
        self.generic_visit(node)
        self.qualnames.pop()
        self.scope.pop()

    def visit_Call(self, node: ast.Call) -> None:
        target_name = _called_name(node.func)
        if target_name:
            self.pending_calls.append(
                _PendingCall(self.current_scope, self.relative_file, target_name)
            )
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.pending_imports.append(_PendingImport(self.module_id, alias.name))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = _relative_import_name(self.module_name, node.level, node.module)
        if base:
            self.pending_imports.append(_PendingImport(self.module_id, base))
            for alias in node.names:
                if alias.name != "*":
                    self.pending_imports.append(_PendingImport(self.module_id, f"{base}.{alias.name}"))
        self.generic_visit(node)


def build_graph(repo: Path) -> CodeGraph:
    """Parse Python files below ``repo`` and return a deterministic code graph."""

    repo = repo.resolve()
    graph = CodeGraph()
    pending_calls: list[_PendingCall] = []
    pending_imports: list[_PendingImport] = []
    module_lookup: dict[str, str] = {}
    collectors: list[_Collector] = []

    for path in _python_files(repo):
        relative = path.relative_to(repo).as_posix()
        module_name = _module_name(relative)
        module_id = f"module:{relative}"
        graph.add_node(
            CodeNode(
                id=module_id,
                kind="module",
                file=relative,
                name=module_name,
                line=1,
                doc="",
            )
        )
        module_lookup[module_name] = module_id
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        except (OSError, SyntaxError, UnicodeError) as exc:
            graph.parse_errors.append(f"{relative}: {exc}")
            continue
        collector = _Collector(relative, module_id, module_name, graph)
        collector.visit(tree)
        collectors.append(collector)
        pending_calls.extend(collector.pending_calls)
        pending_imports.extend(collector.pending_imports)

    _resolve_imports(graph, module_lookup, pending_imports)
    _resolve_calls(graph, pending_calls)
    return graph


def _python_files(repo: Path) -> list[Path]:
    return sorted(
        path
        for path in repo.rglob("*.py")
        if not any(part in IGNORED_DIRS for part in path.relative_to(repo).parts)
    )


def _module_name(relative_file: str) -> str:
    path = Path(relative_file)
    parts = list(path.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) or path.stem


def _called_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _relative_import_name(current: str, level: int, module: str | None) -> str:
    if level == 0:
        return module or ""
    current_parts = current.split(".") if current else []
    base_parts = current_parts[:-level]
    if module:
        base_parts.extend(module.split("."))
    return ".".join(part for part in base_parts if part)


def _resolve_imports(
    graph: CodeGraph,
    module_lookup: dict[str, str],
    pending: list[_PendingImport],
) -> None:
    for item in pending:
        target = module_lookup.get(item.module_name)
        if target:
            graph.add_edge(CodeEdge(item.source, target, "imports"))


def _resolve_calls(graph: CodeGraph, pending: list[_PendingCall]) -> None:
    functions = [node for node in graph.nodes.values() if node.kind in {"function", "test"}]
    for item in pending:
        candidates = [
            node
            for node in functions
            if node.file == item.file and node.name.rsplit(".", 1)[-1] == item.target_name
        ]
        if not candidates:
            candidates = [
                node for node in functions if node.name.rsplit(".", 1)[-1] == item.target_name
            ]
        if len(candidates) != 1:
            continue
        target = candidates[0]
        graph.add_edge(CodeEdge(item.source, target.id, "calls"))
        source_node = graph.nodes.get(item.source)
        if source_node and source_node.kind == "test":
            graph.add_edge(CodeEdge(item.source, target.id, "tests"))
