"""CLI for the local eval harness: collect, report, review, compare."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from src.eval.aggregates import cost_for_run
from src.eval.collector import EmptyDatasetError, collect_run
from src.eval.compare import compare_run_ids, format_comparison_table
from src.eval.report_html import render_comparison_html
from src.eval.store import PromptLoadError, load_config, load_run, run_json_path
from src.utils.model_selection import ModelSelection


def _print_report(run_id: str, root: Optional[Path] = None) -> int:
    try:
        run = load_run(run_id, root)
    except FileNotFoundError:
        print(f"Run not found: {run_id}", file=sys.stderr)
        return 1
    path = run_json_path(run.run_id, root)
    agg = run.aggregates
    print(f"run:        {run.run_id}")
    print(f"path:       {path}")
    print(f"status:     {run.status}")
    print(f"model:      {run.configuration.model} ({run.configuration.api_model})")
    if run.configuration.prompt_file:
        print(f"prompt:     {run.configuration.prompt_file}")
    elif run.configuration.prompt_text:
        print("prompt:     (inline template)")
    else:
        print("prompt:     (production default)")
    print(f"cases:      {agg.case_count} ({agg.success_count} ok / {agg.failed_count} failed)")
    print(f"validity:   {agg.validity_rate}")
    print(f"ing. F1:    {agg.mean_ingredient_f1}")
    print(f"amount MAE: {agg.mean_amount_mae}")
    print(f"duration:   {agg.mean_duration_ms}")
    print(f"retries:    {agg.retry_rate}")
    print(f"tokens:     {agg.total_input_tokens} in / {agg.total_output_tokens} out")
    config = load_config(root)
    cost = cost_for_run(run, config.model_prices_usd_per_m_tok)
    print(f"cost USD:   {cost}")
    print(f"human:      {agg.mean_human_grade} ({agg.graded_count} graded)")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m src.eval", description="Recipe conversion eval harness"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    collect_p = sub.add_parser(
        "collect", help="Run conversion over evals/cases and save a run JSON"
    )
    collect_p.add_argument(
        "--model",
        choices=ModelSelection.list_model_ids(),
        default=ModelSelection.get_default_model(),
    )
    collect_p.add_argument("--cases", type=Path, default=None, help="Override cases directory")
    collect_p.add_argument(
        "--prompt",
        type=Path,
        default=None,
        help="Prompt template file (overrides evals/config.json promptFile)",
    )

    dump_p = sub.add_parser(
        "dump-prompt",
        help="Print the production conversion prompt (system + user) for copying into a file",
    )
    dump_p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Write to this path instead of stdout",
    )

    report_p = sub.add_parser("report", help="Print a saved run summary")
    report_p.add_argument("run_id")

    review_p = sub.add_parser("review", help="Serve HTML review + grade forms")
    review_p.add_argument("run_id")
    review_p.add_argument("--port", type=int, default=8765)

    compare_p = sub.add_parser("compare", help="Compare two or more saved runs")
    compare_p.add_argument("run_ids", nargs="+")
    compare_p.add_argument(
        "--html", action="store_true", help="Print HTML instead of a terminal table"
    )

    args = parser.parse_args(argv)

    if args.command == "collect":
        try:
            run = collect_run(model=args.model, cases_directory=args.cases, prompt_file=args.prompt)
        except EmptyDatasetError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        except PromptLoadError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return _print_report(run.run_id)

    if args.command == "dump-prompt":
        from src.services.bedrock_client import production_prompt_file

        template = production_prompt_file()
        if args.output:
            args.output.write_text(template, encoding="utf-8")
            print(f"Wrote {args.output}")
        else:
            print(template, end="" if template.endswith("\n") else "\n")
        return 0

    if args.command == "report":
        return _print_report(args.run_id)

    if args.command == "review":
        from src.eval.review_server import serve_review

        try:
            load_run(args.run_id)
        except FileNotFoundError:
            print(f"Run not found: {args.run_id}", file=sys.stderr)
            return 1
        serve_review(args.run_id, port=args.port)
        return 0

    if args.command == "compare":
        if len(args.run_ids) < 2:
            print("Comparison requires at least two run IDs. Single-run summary:", file=sys.stderr)
            return _print_report(args.run_ids[0]) if args.run_ids else 1
        try:
            comparison = compare_run_ids(args.run_ids)
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if args.html:
            print(render_comparison_html(comparison))
        else:
            print(format_comparison_table(comparison))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
