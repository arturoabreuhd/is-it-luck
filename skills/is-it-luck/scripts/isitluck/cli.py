"""Command line: ``is-it-luck backtest.csv --trials 40``."""
from __future__ import annotations

import argparse
import json
import math
import sys
from typing import List, Optional

from . import __version__
from .battery import Report, run_battery
from .loader import LoadError, load_csv

MARK = {"PASS": "pass", "WARN": "warn", "FAIL": "FAIL", "N/A": "n/a", "INFO": "info"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="is-it-luck",
        description="Tell, in plain words, whether a backtest result is luck.")
    p.add_argument("csv", help="Backtest CSV: daily returns, a trade list, an equity curve, "
                               "or one column per variant you tried.")
    p.add_argument("--trials", type=int, default=None,
                   help="How many variants you tried in total (parameter sets, rules, markets, "
                        "timeframes), including the ones you dropped. The most important input.")
    p.add_argument("--kind", choices=["auto", "returns", "trades", "equity", "wide"], default="auto")
    p.add_argument("--date-col", default=None)
    p.add_argument("--date-format", choices=["auto", "ymd", "mdy", "dmy"], default="auto",
                   help="Order of a/b/yyyy dates. auto decides once for the whole column and stops "
                        "if the file does not settle it.")
    p.add_argument("--equity-as-pnl", action="store_true",
                   help="Treat an equity column as currency changes instead of percent returns.")
    p.add_argument("--value-col", default=None, help="Column with returns or P&L.")
    p.add_argument("--strategy", default=None, help="In a file of variants, the column you chose.")
    p.add_argument("--periods-per-year", type=float, default=None,
                   help="Default: read from the spacing of the dates (daily 252 or 365, weekly 52, "
                        "monthly 12, ...).")
    p.add_argument("--no-fill", action="store_true",
                   help="For trade lists, do not add zero days between trades.")
    p.add_argument("--live-fraction", type=float, default=None,
                   help="Optional paper-to-live haircut: share of the average edge you expect to keep "
                        "live, e.g. 0.5.")
    p.add_argument("--block", type=int, default=None,
                   help="Bootstrap block length. Default: 1, or about T^(1/3) when consecutive periods "
                        "are correlated.")
    p.add_argument("--n-boot", type=int, default=5000)
    p.add_argument("--blocks", type=int, default=16, help="CSCV blocks (even number).")
    p.add_argument("--top-k", type=int, default=None,
                   help="Best periods to remove (default: about 1 per 300 periods, at most 5). Changing it "
                        "makes the verdict non-standard.")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--json", action="store_true", help="Machine-readable output.")
    p.add_argument("--version", action="version", version=f"is-it-luck {__version__}")
    return p


def _clean(obj):
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else round(obj, 6)
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    return obj


def render_text(r: Report, path: str) -> str:
    out: List[str] = []
    out.append(f"IS IT LUCK?  {path}")
    span = f" ({r.start} -> {r.end})" if r.start else ""
    unit = r.unit + ("s" if r.n_obs != 1 else "")
    out.append(f"Series: {r.label} · {r.n_obs:,} {unit}{span} · {r.periods_per_year:.4g} per year")
    tries = f"{r.trials}"
    if not r.trials_declared:
        tries += " (not declared: pass --trials with the real count)"
    out.append(f"Annual Sharpe {r.annual_sharpe:.2f} · variants tried: {tries}")
    out.append("")
    out.append(f"VERDICT: {r.verdict}")
    out.append(r.verdict_plain)
    out.append("")
    w = max(len(c.title) for c in r.checks)
    for c in r.checks:
        out.append(f"  [{MARK[c.grade]:>4}] {c.title:<{w}}  {c.headline}")
    out.append("")
    out.append("In plain words:")
    for c in r.checks:
        out.append(f"  - {c.title}: {c.plain}")
    if r.live:
        out.append("")
        out.append("Paper -> live: " + r.live["plain"])
    if r.notes:
        out.append("")
        out.append("How the file was read:")
        out.extend(f"  - {n}" for n in r.notes)
    out.append("")
    out.append("Keep in mind:")
    out.extend(f"  - {c}" for c in r.caveats)
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    problems = []
    if args.periods_per_year is not None and args.periods_per_year < 1:
        problems.append("--periods-per-year must be at least 1")
    if args.block is not None and args.block < 1:
        problems.append("--block must be at least 1")
    if args.top_k is not None and args.top_k < 1:
        problems.append("--top-k must be at least 1")
    if args.blocks < 4 or args.blocks % 2:
        problems.append("--blocks must be an even number of at least 4")
    if problems:
        print("error: " + "; ".join(problems), file=sys.stderr)
        return 2
    if args.live_fraction is not None and not (0 <= args.live_fraction <= 1):
        print("error: --live-fraction must be between 0 and 1", file=sys.stderr)
        return 2
    try:
        series = load_csv(args.csv, kind=args.kind, date_col=args.date_col, value_col=args.value_col,
                          strategy=args.strategy, fill_gaps=not args.no_fill,
                          periods_per_year=args.periods_per_year, date_format=args.date_format,
                          equity_as_pnl=args.equity_as_pnl)
        report = run_battery(series, trials=args.trials, n_boot=args.n_boot, block=args.block,
                             seed=args.seed, n_blocks=args.blocks, top_k=args.top_k,
                             live_fraction=args.live_fraction)
    except (LoadError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    changed = [f"--{k.replace('_', '-')} {v}" for k, v, d in (
        ("kind", args.kind, "auto"), ("periods_per_year", args.periods_per_year, None),
        ("block", args.block, None), ("blocks", args.blocks, 16), ("top_k", args.top_k, None),
        ("no_fill", args.no_fill, False)) if v != d]
    if changed:
        report.notes.append("Options changed from their defaults: " + ", ".join(changed) +
                            ". Results are not comparable with a default run.")
    if args.json:
        print(json.dumps(_clean(report.to_dict()), indent=2))
    else:
        print(render_text(report, args.csv))
    return 0
