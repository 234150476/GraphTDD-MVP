from pathlib import Path

from repair_mvp.graph import build_graph


def test_build_graph_collects_definitions_calls_and_tests(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_text(
        "def add_one(value):\n"
        "    return value + 1\n\n"
        "def test_add_one():\n"
        "    assert add_one(1) == 2\n",
        encoding="utf-8",
    )

    graph = build_graph(tmp_path)

    assert "module:app.py" in graph.nodes
    assert any(node.name == "add_one" and node.kind == "function" for node in graph.nodes.values())
    assert any(node.name == "test_add_one" and node.kind == "test" for node in graph.nodes.values())
    assert any(edge.kind == "tests" for edge in graph.edges)


def test_build_graph_records_parse_errors_and_continues(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    (tmp_path / "ok.py").write_text("def ready():\n    return True\n", encoding="utf-8")

    graph = build_graph(tmp_path)

    assert graph.parse_errors
    assert "module:ok.py" in graph.nodes


def test_build_graph_resolves_local_imports(tmp_path: Path) -> None:
    (tmp_path / "helpers.py").write_text("def clean(value):\n    return value.strip()\n", encoding="utf-8")
    (tmp_path / "app.py").write_text(
        "from helpers import clean\n\n"
        "def normalize(value):\n"
        "    return clean(value)\n",
        encoding="utf-8",
    )

    graph = build_graph(tmp_path)

    assert any(edge.kind == "imports" and edge.target == "module:helpers.py" for edge in graph.edges)
    assert any(edge.kind == "calls" and edge.target.endswith(":clean") for edge in graph.edges)
