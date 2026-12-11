import json
from pathlib import Path

import pytest

from repair_mvp.pipeline import load_task, run_task
from repair_mvp.agents.locator import locate_candidates
from repair_mvp.llm_client import response_json


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TASK_FILES = [
    PROJECT_ROOT / "benchmarks" / "tasks" / "B001" / "task.yaml",
    PROJECT_ROOT / "benchmarks" / "tasks" / "B002" / "task.yaml",
    PROJECT_ROOT / "benchmarks" / "tasks" / "B003" / "task.yaml",
]


@pytest.mark.parametrize("task_file", TASK_FILES, ids=lambda path: path.parent.name)
def test_demo_repairs_each_benchmark_in_an_isolated_copy(task_file: Path, tmp_path: Path) -> None:
    task = load_task(task_file)
    original_repo = task_file.parent / task["repo_dir"]
    original_text = (original_repo / task["bug_file"]).read_text(encoding="utf-8")

    report = run_task(task_file, output_dir=tmp_path)

    assert report["status"] == "passed"
    assert report["baseline"]["passed"] is False
    assert report["review"]["target_passed"] is True
    assert report["review"]["full_passed"] is True
    assert report["candidates"][0]["name"].rsplit(".", 1)[-1] == task["bug_symbol"]
    assert json.loads(Path(report["artifacts"]["report"]).read_text(encoding="utf-8"))["status"] == "passed"
    assert (original_repo / task["bug_file"]).read_text(encoding="utf-8") == original_text


def test_graph_disabled_locator_uses_issue_terms() -> None:
    task = load_task(TASK_FILES[0])
    candidates = locate_candidates(
        "calculate average",
        None,
        repo=TASK_FILES[0].parent / task["repo_dir"],
    )

    assert candidates[0]["name"] == "average"
    assert candidates[0]["evidence"] == ["issue_terms:average"]


def test_response_json_strips_reasoning_and_preamble() -> None:
    text = "<think>internal step</think>Here is the patch:\n```json\n{\"file\": \"a.py\", \"old\": \"x\", \"new\": \"y\"}\n```"

    assert response_json(text) == {"file": "a.py", "old": "x", "new": "y"}
