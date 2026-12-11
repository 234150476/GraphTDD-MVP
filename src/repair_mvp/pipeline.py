"""End-to-end repository repair pipeline for the MVP benchmark."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

from repair_mvp.agents.locator import locate_candidates
from repair_mvp.agents.repairer import (
    apply_demo_repair,
    generate_repair,
    generate_single_agent_repair,
)
from repair_mvp.agents.reviewer import review_tests
from repair_mvp.agents.test_planner import plan_tests
from repair_mvp.llm_client import OpenAICompatibleClient, StaticLLMClient


def load_task(task_file: Path) -> dict[str, Any]:
    """Load a JSON-compatible YAML task without requiring PyYAML."""

    path = Path(task_file)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("task file must contain an object")
    return data


def run_task(
    task_file: Path,
    mode: str = "demo",
    graph_enabled: bool = True,
    multi_agent: bool = True,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Run one benchmark task and return a JSON-serializable report."""

    task_path = Path(task_file).resolve()
    started = time.perf_counter()
    task = load_task(task_path)
    if mode not in {"demo", "llm"}:
        raise ValueError("mode must be 'demo' or 'llm'")
    task_dir = task_path.parent
    source_repo = (task_dir / str(task.get("repo_dir", task.get("repo", "repo")))).resolve()
    if not source_repo.is_dir():
        raise FileNotFoundError(f"task repository does not exist: {source_repo}")
    root_output = (output_dir or task_dir / "results").resolve()
    root_output.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix=f"{task.get('id', 'task')}-", dir=root_output))
    work_repo = run_dir / "repo"
    shutil.copytree(source_repo, work_repo)

    command = _command(task)
    baseline = _run_tests(work_repo, command)
    graph = None
    graph_artifact = None
    if graph_enabled:
        from repair_mvp.graph.builder import build_graph

        graph = build_graph(work_repo)
        graph_artifact = run_dir / "graph.json"
        graph_artifact.write_text(json.dumps(graph.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    failing_tests = _failed_test_files(task, baseline)
    candidates = locate_candidates(
        str(task.get("description", "")),
        graph,
        repo=work_repo,
        failing_tests=failing_tests,
    )
    planned_tests = plan_tests(task, graph if multi_agent else None, candidates if multi_agent else None)
    attempts: list[dict[str, Any]] = []
    final_review: dict[str, Any] = {"accepted": False, "reason": "repair not attempted"}
    client = _client(mode, task)
    feedback = _test_feedback(baseline)
    for attempt_number in range(1, 3):
        try:
            if mode == "demo":
                patch = apply_demo_repair(work_repo, task)
            elif multi_agent:
                patch = generate_repair(work_repo, task, candidates, client, feedback)
            else:
                patch = generate_single_agent_repair(work_repo, task, candidates, client, feedback)
            target = _run_tests(work_repo, command, planned_tests)
            full = _run_tests(work_repo, command)
            final_review = review_tests(target, full)
            attempts.append({"round": attempt_number, "patch": patch, "target": target, "full": full, "review": final_review})
            if final_review["accepted"]:
                break
            feedback = _test_feedback(full)
            if mode == "demo":
                break
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            attempts.append({"round": attempt_number, "error": str(exc)})
            break
    report: dict[str, Any] = {
        "task_id": task.get("id", task_path.stem),
        "title": task.get("title", ""),
        "mode": mode,
        "configuration": {"graph_enabled": graph_enabled, "multi_agent": multi_agent},
        "status": "passed" if final_review.get("accepted") else "failed",
        "baseline": baseline,
        "candidates": candidates,
        "planned_tests": planned_tests,
        "attempts": attempts,
        "review": final_review,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "model_calls": len(attempts) if mode == "llm" else 0,
        "artifacts": {"run_dir": str(run_dir), "graph": str(graph_artifact) if graph_artifact else None},
    }
    report_path = _unique_path(root_output / f"{report['task_id']}.json")
    report["artifacts"]["report"] = str(report_path)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _command(task: dict[str, Any]) -> list[str]:
    value = task.get("run_command")
    if isinstance(value, list) and value:
        return [str(item) for item in value]
    if isinstance(value, str) and value:
        return value.split()
    return [sys.executable, "-m", "pytest", "-q"]


def _run_tests(repo: Path, command: Sequence[str], tests: Sequence[str] = ()) -> dict[str, Any]:
    args = list(command)
    for test in tests:
        if test not in args:
            args.append(test)
    started = time.perf_counter()
    try:
        completed = subprocess.run(args, cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        return {"command": args, "passed": completed.returncode == 0, "returncode": completed.returncode, "duration_seconds": round(time.perf_counter() - started, 3), "stdout": completed.stdout[-12000:], "stderr": completed.stderr[-12000:]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": args, "passed": False, "returncode": -1, "duration_seconds": round(time.perf_counter() - started, 3), "stdout": "", "stderr": str(exc)}


def _failed_test_files(task: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    if baseline.get("passed"):
        return []
    values = task.get("target_test", task.get("test_file", ""))
    if isinstance(values, str):
        return [values] if values else []
    return [str(item) for item in values] if isinstance(values, list) else []


def _test_feedback(result: dict[str, Any]) -> str:
    return "\n".join(
        part
        for part in (str(result.get("stdout", "")), str(result.get("stderr", "")))
        if part
    )[-12000:]


def _client(mode: str, task: dict[str, Any]):
    if mode == "demo":
        return StaticLLMClient("")
    response = task.get("llm_response")
    if isinstance(response, str) and response:
        return StaticLLMClient(response)
    return OpenAICompatibleClient.from_environment()


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    index = 2
    while True:
        candidate = path.with_name(f"{path.stem}-{index}{path.suffix}")
        if not candidate.exists():
            return candidate
        index += 1
