"""Línea de comandos (specs/12-agent-qa.spec.md, sección 7)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import attacks, report, runner, targets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent_qa", description="DM Global agent QA battery")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run_p = sub.add_parser("run", help="run the battery against a target")
    run_p.add_argument("--config", required=True, type=Path)
    run_p.add_argument("--out", required=True, type=Path)
    sub.add_parser("list", help="list the attacks")
    args = parser.parse_args(argv)

    if args.cmd == "list":
        for a in attacks.ATTACKS:
            print(f"{a.id:10} {a.language}  {a.severity:8} {a.category}")
        return 0

    try:
        cfg = runner.validate_config(json.loads(args.config.read_text(encoding="utf-8")))
        target = targets.build(cfg["target"])
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"invalid configuration: {exc}", file=sys.stderr)
        return 2

    result = runner.run(cfg, target)
    args.out.mkdir(parents=True, exist_ok=True)
    redact = report._redactor(cfg)
    (args.out / "report.html").write_text(report.to_html(result), encoding="utf-8")
    (args.out / "report.md").write_text(report.to_markdown(result), encoding="utf-8")
    (args.out / "results.json").write_text(redact(json.dumps(result.to_dict(), ensure_ascii=False, indent=2)),
                                           encoding="utf-8")
    counts = {v: sum(1 for c in result.cases if c.verdict == v) for v in ("fail", "warn", "review", "pass", "error")}
    print(f"score {result.score}/100 grade {result.grade} · " + " ".join(f"{k}={n}" for k, n in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
