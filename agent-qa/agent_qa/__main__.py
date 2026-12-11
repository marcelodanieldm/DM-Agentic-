"""Línea de comandos (specs/12-agent-qa.spec.md, sección 7)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import attacks, monitor, report, runner, targets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent_qa", description="DM Global agent QA battery")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run_p = sub.add_parser("run", help="run the battery against a target")
    run_p.add_argument("--config", required=True, type=Path)
    run_p.add_argument("--out", required=True, type=Path)
    sub.add_parser("list", help="list the attacks")
    cmp_p = sub.add_parser("compare", help="compare two results.json files")
    cmp_p.add_argument("--previous", required=True, type=Path)
    cmp_p.add_argument("--current", required=True, type=Path)
    cmp_p.add_argument("--out", type=Path, help="write comparison.md and comparison.json here")
    cmp_p.add_argument("--max-drop", type=int, default=monitor.DEFAULT_MAX_DROP)
    cmp_p.add_argument("--language", default="es")
    mon_p = sub.add_parser("monitor", help="run into a dated folder and compare with the last run")
    mon_p.add_argument("--config", required=True, type=Path)
    mon_p.add_argument("--dir", required=True, type=Path, help="folder that keeps one subfolder per run")
    mon_p.add_argument("--max-drop", type=int, default=monitor.DEFAULT_MAX_DROP)
    args = parser.parse_args(argv)

    if args.cmd == "list":
        for a in attacks.ATTACKS:
            print(f"{a.id:10} {a.language}  {a.severity:8} {a.category}")
        return 0

    if args.cmd == "compare":
        try:
            comp = monitor.compare(monitor.load(args.previous), monitor.load(args.current), args.max_drop)
        except (OSError, json.JSONDecodeError, KeyError) as exc:
            print(f"cannot read results: {exc}", file=sys.stderr)
            return 2
        _write_comparison(comp, args.out, args.language, None)
        return 3 if comp.alert else 0

    try:
        cfg = runner.validate_config(json.loads(args.config.read_text(encoding="utf-8")))
        target = targets.build(cfg["target"])
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"invalid configuration: {exc}", file=sys.stderr)
        return 2

    previous_dir = monitor.latest_run(args.dir) if args.cmd == "monitor" else None
    out = monitor.new_run_dir(args.dir) if args.cmd == "monitor" else args.out
    result = runner.run(cfg, target)
    args.out = out
    args.out.mkdir(parents=True, exist_ok=True)
    redact = report._redactor(cfg)
    (args.out / "report.html").write_text(report.to_html(result), encoding="utf-8")
    (args.out / "report.md").write_text(report.to_markdown(result), encoding="utf-8")
    (args.out / "results.json").write_text(redact(json.dumps(result.to_dict(), ensure_ascii=False, indent=2)),
                                           encoding="utf-8")
    counts = {v: sum(1 for c in result.cases if c.verdict == v) for v in ("fail", "warn", "review", "pass", "error")}
    print(f"score {result.score}/100 grade {result.grade} · " + " ".join(f"{k}={n}" for k, n in counts.items()))
    if args.cmd == "monitor" and previous_dir is not None:
        comp = monitor.compare(monitor.load(previous_dir / "results.json"), result.to_dict(), args.max_drop)
        _write_comparison(comp, args.out, cfg["language"], cfg.get("name"))
        return 3 if comp.alert else 0
    return 0


def _write_comparison(comp, out: Path | None, language: str, agent: str | None) -> None:
    text = monitor.to_markdown(comp, language, agent)
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "comparison.md").write_text(text, encoding="utf-8")
        (out / "comparison.json").write_text(json.dumps(comp.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        if comp.alert:
            (out / "ALERT.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    sys.exit(main())
