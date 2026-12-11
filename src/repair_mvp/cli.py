"""Command-line entry points for single-task and matrix experiments."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from repair_mvp.pipeline import load_task, run_task


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            report = run_task(
                args.task,
                mode=args.mode,
                graph_enabled=args.graph,
                multi_agent=args.multi_agent,
                output_dir=_output_dir(args.output_dir),
            )
            print(f"{report['task_id']}: {report['status']}")
            print(f"report: {report['artifacts']['report']}")
            return 0 if report["status"] == "passed" else 1
        return _run_matrix(args.config, args.mode, args.output_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="repair-mvp")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run one benchmark task")
    run.add_argument("--task", type=Path, required=True)
    run.add_argument("--mode", choices=("demo", "llm"), default="demo")
    run.add_argument("--output-dir", type=Path)
    run.add_argument("--graph", action=argparse.BooleanOptionalAction, default=True)
    run.add_argument("--multi-agent", action=argparse.BooleanOptionalAction, default=True)

    matrix = commands.add_parser("matrix", help="run all configured ablations")
    matrix.add_argument("--config", type=Path, required=True)
    matrix.add_argument("--mode", choices=("demo", "llm"), default="demo")
    matrix.add_argument("--output-dir", type=Path)
    return parser


def _run_matrix(config_path: Path, mode: str, requested_output: Path | None) -> int:
    config_file = config_path.resolve()
    config = json.loads(config_file.read_text(encoding="utf-8"))
    project_root = config_file.parent.parent
    output_dir = _output_dir(requested_output or project_root / config.get("output_dir", "results"))
    tasks = config.get("tasks", [])
    ablations = config.get("ablations", [])
    if not tasks or not ablations:
        raise ValueError("matrix config needs non-empty tasks and ablations")

    rows: list[dict[str, Any]] = []
    for ablation in ablations:
        for task_value in tasks:
            task_path = Path(task_value)
            if not task_path.is_absolute():
                task_path = project_root / task_path
            task = load_task(task_path)
            report = run_task(
                task_path,
                mode=mode,
                graph_enabled=bool(ablation.get("graph", True)),
                multi_agent=bool(ablation.get("multi_agent", True)),
                output_dir=output_dir,
            )
            rows.append(_matrix_row(task, str(ablation.get("name", "unnamed")), report))
            print(f"{ablation.get('name')} / {report['task_id']}: {report['status']}")

    csv_path = _write_csv(output_dir, rows)
    json_path = _write_json(output_dir, rows)
    print(f"summary CSV: {csv_path}")
    print(f"summary JSON: {json_path}")
    return 0 if all(row["status"] == "passed" for row in rows) else 1


def _matrix_row(task: dict[str, Any], ablation: str, report: dict[str, Any]) -> dict[str, Any]:
    expected_file = str(task.get("bug_file", "")).replace("\\", "/")
    expected_symbol = str(task.get("bug_symbol", ""))
    candidates = report.get("candidates", [])
    matches = [
        candidate
        for candidate in candidates
        if str(candidate.get("file", "")).replace("\\", "/") == expected_file
        and str(candidate.get("name", "")).rsplit(".", 1)[-1] == expected_symbol
    ]
    attempts = report.get("attempts", [])
    return {
        "task_id": report["task_id"],
        "ablation": ablation,
        "graph_enabled": report["configuration"]["graph_enabled"],
        "multi_agent": report["configuration"]["multi_agent"],
        "status": report["status"],
        "top1_hit": bool(candidates and candidates[0] in matches),
        "top3_hit": any(candidate in matches for candidate in candidates[:3]),
        "patch_at_1": bool(attempts and attempts[0].get("review", {}).get("accepted")),
        "patch_at_2": bool(report.get("review", {}).get("accepted")),
        "full_tests_passed": bool(report.get("review", {}).get("full_passed")),
        "duration_seconds": report.get("duration_seconds", 0),
        "model_calls": report.get("model_calls", 0),
    }


def _output_dir(path: Path | None) -> Path:
    root = Path(__file__).resolve().parents[2]
    return (path if path is not None else root / "results").resolve()


def _write_csv(output_dir: Path, rows: list[dict[str, Any]]) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    headers = list(rows[0])
    for index in range(1, 10000):
        suffix = "" if index == 1 else f"-{index}"
        path = output_dir / f"matrix_summary{suffix}.csv"
        try:
            with path.open("x", newline="", encoding="utf-8-sig") as stream:
                writer = csv.DictWriter(stream, fieldnames=headers)
                writer.writeheader()
                writer.writerows(rows)
            return path
        except FileExistsError:
            continue
    raise FileExistsError("could not allocate a unique matrix CSV name")


def _write_json(output_dir: Path, rows: list[dict[str, Any]]) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    for index in range(1, 10000):
        suffix = "" if index == 1 else f"-{index}"
        path = output_dir / f"matrix_summary{suffix}.json"
        try:
            with path.open("x", encoding="utf-8") as stream:
                json.dump(rows, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            return path
        except FileExistsError:
            continue
    raise FileExistsError("could not allocate a unique matrix JSON name")
