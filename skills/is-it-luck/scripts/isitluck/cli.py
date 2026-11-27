"""Command line: ``is-it-luck backtest.csv --trials 40``."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from typing import List, Optional

from . import __version__
from .battery import Report, run_battery
from .loader import LoadError, load_csv

MARK = {"PASS": "pass", "WARN": "warn", "FAIL": "FAIL", "N/A": "n/a", "INFO": "info"}


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # one line, like every other error
        self.exit(2, f"error: {message}. See is-it-luck --help.\n")


def build_parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="is-it-luck",
        description="Say, in plain words, whether a backtest result can be told apart from luck.")
    p.add_argument("csv", help="Backtest CSV: returns per period, a trade list, an equity curve, "
                               "or one column per variant you tried (--kind wide).")
    p.add_argument("--trials", type=int, default=None,
                   help="How many variants you tried in total (parameter sets, rules, markets, "
                        "timeframes), including the ones you dropped. The most important input.")
    p.add_argument("--kind", choices=["auto", "returns", "trades", "equity", "wide"], default="auto")
    p.add_argument("--value-col", default=None, help="Column with returns or P&L.")
    p.add_argument("--date-col", default=None)
    p.add_argument("--date-format", choices=["auto", "ymd", "mdy", "dmy"], default="auto",
                   help="Order of a/b/yyyy dates. auto decides once for the whole column and stops "
                        "if the file does not settle it.")
    p.add_argument("--decimal", choices=["auto", "point", "comma"], default="auto",
                   help="Decimal style of the numbers. auto decides per column and stops if unclear.")
    p.add_argument("--periods-per-year", type=float, default=None,
                   help="Default: read from the spacing of the dates. Needed when there is no date column.")
    p.add_argument("--strategy", default=None, help="With --kind wide, the variant you chose.")
    p.add_argument("--equity-as-pnl", action="store_true",
                   help="Treat an equity column as currency changes instead of percent returns.")
    p.add_argument("--holdout-from", default=None, metavar="YYYY-MM-DD",
                   help="Run the checks on the rows before this date and report the rows from it on apart "
                        "(information; it does not vote).")
    p.add_argument("--n-boot", type=int, default=5000, help="Bootstrap draws (the range does not vote).")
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
    trades = f" · {r.n_trades:,} trades" if r.n_trades is not None else ""
    out.append(f"Series: {r.label} · {r.n_obs:,} {unit}{span}{trades} · {r.periods_per_year:.4g} per year")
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
    out.append("")
    out.append("Shown, does not vote:")
    out.append(f"  - {r.min_track_record['plain']}")
    if r.holdout:
        out.append(f"  - {r.holdout['plain']}")
    if r.notes:
        out.append("")
        out.append("How the file was read:")
        out.extend(f"  - {n}" for n in r.notes)
    out.append("")
    out.append("Not tested (whatever the verdict):")
    out.extend(f"  - {c}" for c in r.not_tested)
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.periods_per_year is not None and not (1 <= args.periods_per_year <= 100000):
        print("error: --periods-per-year must be between 1 and 100000", file=sys.stderr)
        return 2
    holdout = None
    if args.holdout_from is not None:
        try:
            holdout = dt.date.fromisoformat(args.holdout_from)
        except ValueError:
            print("error: --holdout-from must be a date written YYYY-MM-DD", file=sys.stderr)
            return 2
    try:
        series = load_csv(args.csv, kind=args.kind, date_col=args.date_col, value_col=args.value_col,
                          strategy=args.strategy, periods_per_year=args.periods_per_year,
                          date_format=args.date_format, equity_as_pnl=args.equity_as_pnl,
                          decimal=args.decimal)
        report = run_battery(series, trials=args.trials, n_boot=args.n_boot, seed=args.seed,
                             holdout_from=holdout)
    except (LoadError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # a bug: say so in one line instead of a traceback
        print(f"error: internal error ({type(exc).__name__}: {exc}). Please report it with the file's shape.",
              file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(_clean(report.to_dict()), indent=2))
    else:
        print(render_text(report, args.csv))
    return 0
