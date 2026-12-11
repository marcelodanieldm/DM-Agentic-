"""Command line: issue keys, top up credits and read usage.

    dm-paywall --db paywall.db keys issue --client "Acme" --credits 1000
    dm-paywall --db paywall.db keys add --key pw_... --credits 500
    dm-paywall --db paywall.db keys disable --key pw_...
    dm-paywall --db paywall.db usage [--since 2026-12-01] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys

from dm_paywall.ledger import Ledger


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dm-paywall")
    parser.add_argument("--db", default="paywall.db", help="SQLite file (default: paywall.db)")
    sub = parser.add_subparsers(dest="command", required=True)
    keys = sub.add_parser("keys").add_subparsers(dest="action", required=True)
    issue = keys.add_parser("issue")
    issue.add_argument("--client", required=True)
    issue.add_argument("--credits", type=int, required=True)
    add = keys.add_parser("add")
    add.add_argument("--key", required=True)
    add.add_argument("--credits", type=int, required=True)
    disable = keys.add_parser("disable")
    disable.add_argument("--key", required=True)
    usage = sub.add_parser("usage")
    usage.add_argument("--since")
    usage.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    ledger = Ledger(args.db)
    if args.command == "keys":
        if args.action == "issue":
            print(ledger.issue_key(args.client, args.credits))
            return 0
        ok = ledger.add_credits(args.key, args.credits) if args.action == "add" else ledger.deactivate_key(args.key)
        print("ok" if ok else "key not found", file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1

    rows = ledger.usage(args.since)
    if args.json:
        print(json.dumps([{**r.__dict__, "usdc": f"{r.usdc:f}"} for r in rows], indent=2))
        return 0
    print(f"{'tool':<32}{'calls':>8}{'usdc':>12}{'credits':>10}{'x402':>8}{'keys':>8}")
    for r in rows:
        print(f"{r.tool:<32}{r.calls:>8}{r.usdc:>12f}{r.credits:>10}{r.x402_calls:>8}{r.credit_calls:>8}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
