"""Check that the committed n8n export matches the workflow generator."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "workflow" / "shopnow-incident-routing.n8n.json"
BUILDER = ROOT / "scripts" / "build_workflow.py"


def main() -> int:
    spec = importlib.util.spec_from_file_location("build_workflow", BUILDER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load workflow builder: {BUILDER}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    if not EXPORT.exists() or json.loads(EXPORT.read_text(encoding="utf-8")) != module.build():
        print(
            "workflow export is stale: run python scripts/build_workflow.py",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
