"""Command-line entry point.

incident-triage --file examples/sample-incidents.json --name payment-duplicate-charge
incident-triage --description "Search shows no results" --severity medium --show-log
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from incident_triage.config import Settings, load_dotenv
from incident_triage.formatter import format_result
from incident_triage.intake import parse_intake
from incident_triage.llm import LLMError, build_provider
from incident_triage.pipeline import TriagePipeline
from incident_triage.tools import build_tools
from incident_triage.tools.sources import (
    DataIntegrityError,
    DataSource,
    GoogleSheetsSource,
    LocalJsonSource,
)


def build_source(settings: Settings) -> DataSource:
    if settings.data_source == "sheets":
        return GoogleSheetsSource(settings.google_sheet_id, settings.google_service_account_file)
    if settings.data_source == "local":
        return LocalJsonSource(settings.data_dir)
    raise ValueError(f"unknown DATA_SOURCE '{settings.data_source}' (use local or sheets)")


def _payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.file:
        items = json.loads(Path(args.file).read_text(encoding="utf-8"))
        items = items if isinstance(items, list) else [items]
        if not args.name:
            raise ValueError(
                "--name is required with --file; available: "
                + ", ".join(i.get("name", "?") for i in items)
            )
        for item in items:
            if item.get("name") == args.name:
                return item
        raise ValueError(f"no sample named '{args.name}' in {args.file}")
    return {
        "incident_description": args.description,
        "symptoms_reported": args.symptoms,
        "severity_hint": args.severity,
        "users_affected": args.users,
        "minutes_since_start": args.minutes,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="incident-triage", description=__doc__.split("\n\n")[0])
    p.add_argument("--file", help="JSON file of sample incidents")
    p.add_argument("--name", help="sample incident name inside --file")
    p.add_argument("--description", help="incident description (plain language)")
    p.add_argument("--symptoms", default="", help="exact error text customers see")
    p.add_argument("--severity", choices=["low", "medium", "high"], help="severity hint")
    p.add_argument("--users", type=int, default=0, help="customers affected")
    p.add_argument("--minutes", type=int, default=0, help="minutes since first report")
    p.add_argument("--show-log", action="store_true", help="print the execution log")
    args = p.parse_args(argv)

    load_dotenv()
    settings = Settings.from_env()
    try:
        if not args.file and not args.description:
            p.error("provide --file/--name or --description")
        incident = parse_intake(_payload(args))
        pipeline = TriagePipeline(build_provider(settings), build_tools(build_source(settings)))
    except (ValueError, DataIntegrityError, LLMError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = pipeline.run(incident)
    print(format_result(result, pipeline.directory.catch_all()))
    if args.show_log:
        print("\nEXECUTION LOG")
        for e in result.log:
            print(f"  [attempt {e.attempt}] {e.stage}: {e.detail}")
    return 0 if result.status == "routed" else 3


if __name__ == "__main__":
    raise SystemExit(main())
