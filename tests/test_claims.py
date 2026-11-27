"""One test per universal sentence of README.md, SKILL.md, ATTACKS.md and the report.

Each test runs its claim on files from tests/gen.py (many generated shapes, seeded), not on a few
hand-picked values. `test_every_universal_sentence_is_registered` scans the documents and the
report text for never / always / every / all / only / refuses / stops / none / nothing / any and fails
if such a sentence is neither in CLAIMS (with its test) nor in NOT_CLAIMS (with the reason it does not
describe the tool's behaviour).
"""
import datetime as dt
import json
import math
import os
import random
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "is-it-luck", "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "benchmarks"))

import gen  # noqa: E402
from isitluck import stats as st  # noqa: E402
from isitluck.battery import (FAIL, LUCK, NOT_TESTED, PASS, SURVIVED, THRESHOLDS, UNSURE, VERDICTS,  # noqa: E402
                              WARN, _verdict, run_battery)
from isitluck.loader import LoadError, Series, load_csv  # noqa: E402
from dataclasses import replace  # noqa: E402

SEVERITY = {LUCK: 0, UNSURE: 1, SURVIVED: 2}


def _json(args):
    code, out, err = gen.run_cli(list(args) + ["--json", "--n-boot", "100"])
    return code, (json.loads(out) if code == 0 else None), err


# ---------------------------------------------------------------- the verdict -------------

def test_claim_no_trials_never_passes(tmp_path):
    """Without --trials the verdict is never DID NOT FAIL THESE CHECKS."""
    rng = random.Random(101)
    would_pass = 0
    for i in range(70):
        p, truth, extra = gen.any_valid_file(rng, str(tmp_path), i)
        code, rep, _ = _json([p] + extra)
        if code != 0:
            continue
        assert rep["verdict"] != SURVIVED, p
        code, rep2, _ = _json([p, "--trials", "1"] + extra)
        would_pass += code == 0 and rep2["verdict"] == SURVIVED
    for i in range(30):  # strong edges, so the check is not vacuous
        p, _ = gen.returns_file(rng, str(tmp_path), 1000 + i, sharpe=4.0, phi=0.0, n=600, freq="weekdays")
        code, rep, _ = _json([p])
        assert code == 0 and rep["verdict"] != SURVIVED
        would_pass += _json([p, "--trials", "1"])[1]["verdict"] == SURVIVED
    assert would_pass >= 15


def test_claim_every_report_lists_what_was_not_tested(tmp_path):
    """Every report, text or --json, ends with the list of what was not tested."""
    rng = random.Random(102)
    seen = 0
    for i in range(50):
        p, _, extra = gen.any_valid_file(rng, str(tmp_path), i)
        trials = ["--trials", str(rng.choice([1, 5, 50]))]
        code, out, _ = gen.run_cli([p, "--n-boot", "100"] + trials + extra)
        if code != 0:
            continue
        seen += 1
        tail = out.split("Not tested (whatever the verdict):")
        assert len(tail) == 2 and all(item in tail[1] for item in NOT_TESTED)
        code, rep, _ = _json([p] + trials + extra)
        assert rep["not_tested"] == NOT_TESTED
    assert seen >= 35


def test_claim_more_tries_never_kinder():
    """Declaring more tries never makes the verdict kinder."""
    rng = random.Random(103)
    for i in range(60):
        n = rng.randrange(60, 900)
        x = gen.returns(rng, n, rng.choice([0.0, 1.0, 2.0, 3.0, 5.0]), 252, rng.choice([0.0, 0.3, 0.7]))
        s = Series(x, None, "x", "returns", 252.0)
        last = None
        for trials in (1, 2, 5, 20, 100, 1000, 10 ** 5):
            try:
                v = SEVERITY[run_battery(s, trials=trials, n_boot=100).verdict]
            except ValueError:
                break
            assert last is None or v <= last, (i, trials)
            last = v


def _grades(rep):
    return {c["key"]: c["grade"] for c in rep["checks"]}


def test_claim_verdict_follows_the_written_rules(tmp_path):
    """NOT DISTINGUISHABLE FROM LUCK exactly when a luck check fails or neither passes; DID NOT FAIL only
    when both pass, no robustness check fails, at most one warns, --trials given, annual Sharpe <= 10 and
    no residual dependence above the z bar. Checked on generated files and series."""
    rng = random.Random(104)
    counts = {v: 0 for v in VERDICTS}
    reports = []
    for i in range(60):
        p, _, extra = gen.any_valid_file(rng, str(tmp_path), i)
        args = [p] + extra + (["--trials", str(rng.choice([1, 3, 30]))] if rng.random() < 0.8 else [])
        code, rep, _ = _json(args)
        if code == 0:
            reports.append(rep)
    for i in range(80):
        x = gen.returns(rng, rng.randrange(60, 900), rng.choice([0.0, 2.0, 4.0, 30.0]), 252,
                        rng.choice([0.0, 0.5]))
        r = run_battery(Series(x, None, "x", "returns", 252.0), trials=rng.choice([None, 1, 10]), n_boot=100)
        reports.append(json.loads(json.dumps(r.to_dict(), default=str)))
    for rep in reports:
        g = _grades(rep)
        core = [g["deflated_sharpe"], g["multiple_testing"]]
        robust = [g["top_days"], g["halves"]]
        luck = FAIL in core or PASS not in core
        survived = (core == [PASS, PASS] and FAIL not in robust and robust.count(WARN) <= 1
                    and rep["trials_declared"] and abs(rep["annual_sharpe"]) <= THRESHOLDS["absurd_annual_sharpe"]
                    and rep["serial"]["residual_dependence_z"] <= THRESHOLDS["dependence_z"])
        assert (rep["verdict"] == LUCK) == luck
        assert (rep["verdict"] == SURVIVED) == survived
        assert "periods_needed_for_95" not in json.dumps(rep)
        counts[rep["verdict"]] += 1
    assert all(c >= 5 for c in counts.values()), counts


def test_claim_pbo_and_bootstrap_do_not_vote():
    """The overfitting test (PBO) and the bootstrap range are shown and do not vote."""
    rng = random.Random(105)
    for i in range(40):
        n_var = rng.randrange(10, 25)
        cols = {f"v{k}": gen.returns(rng, 300, rng.choice([0.0, 0.0, 3.0])) for k in range(n_var)}
        pick = max(cols, key=lambda c: st.sharpe(cols[c]))
        s = Series(cols[pick], None, pick, "wide", 252.0, variants=cols)
        r = run_battery(s, trials=n_var + rng.randrange(0, 50), n_boot=100, seed=i)
        by = {c.key: c for c in r.checks}
        assert by["overfitting_pbo"].grade in ("INFO", "N/A") and by["bootstrap"].grade == "INFO"
        for g in (PASS, WARN, FAIL):
            by["overfitting_pbo"].grade = g
            by["bootstrap"].grade = g
            v, _ = _verdict(r.checks, r.trials, True)
            assert v == _verdict([c for c in r.checks if c.key not in ("overfitting_pbo", "bootstrap")] +
                                 [by["overfitting_pbo"], by["bootstrap"]], r.trials, True)[0]
        r2 = run_battery(s, trials=r.trials, n_boot=1000, seed=i + 1)
        assert r2.verdict == r.verdict


def test_claim_reports_are_reproducible_and_text_matches_json(tmp_path):
    """The same file, options and seed give the same report; text and --json give the same verdict."""
    rng = random.Random(106)
    for i in range(25):
        p, _, extra = gen.any_valid_file(rng, str(tmp_path), i)
        args = [p, "--trials", "7", "--n-boot", "100", "--seed", str(i)] + extra
        a, b = gen.run_cli(args + ["--json"]), gen.run_cli(args + ["--json"])
        assert a == b
        text = gen.run_cli(args)
        if a[0] == 0:
            assert f"VERDICT: {json.loads(a[1])['verdict']}\n" in text[1]


# ---------------------------------------------------------------- errors --------------------

def test_claim_errors_are_one_line(tmp_path):
    """Errors are one line that starts with `error:`, with exit code 2; there is no traceback."""
    rng = random.Random(107)
    files = [gen.garbage_file(rng, str(tmp_path), i) for i in range(120)]
    files += [gen.any_valid_file(rng, str(tmp_path), 500 + i)[0] for i in range(40)]
    files += [str(tmp_path / "missing.csv"), str(tmp_path)]
    for i in range(400):
        args = [rng.choice(files)] + gen.random_options(rng)
        code, out, err = gen.run_cli(args)
        assert code in (0, 2), args
        assert "Traceback" not in out + err
        if code == 2:
            assert err.startswith("error:") and err.count("\n") == 1 and out == "", (args, err)
            assert "internal error" not in err, (args, err)
        else:
            assert out and err == "", args


# ---------------------------------------------------------------- the reading rule ----------

def test_claim_nothing_is_guessed(tmp_path):
    """When the file leaves one of the four things of the reading rule unsettled, the run stops with a
    one-line error naming the option that settles it, and the option makes it run."""
    rng = random.Random(122)
    for i in range(40):
        case = i % 4
        ds = gen.dates(rng, rng.randrange(60, 250), "weekdays")
        if case == 0:      # which column: two result-named columns
            names = rng.sample(gen.RESULT_NAMES, 2)
            p = gen.write(str(tmp_path / f"q{i}.csv"), ["date"] + names,
                          [[d.isoformat(), f"{rng.gauss(0, 1):.3f}", f"{rng.gauss(0, 1):.3f}"] for d in ds])
            fix = ["--value-col", names[0]]
        elif case == 1:    # what a row is: irregular unique dates
            d, rows = dt.date(2020, 1, 6), []
            for _ in range(len(ds)):
                d += dt.timedelta(days=rng.choice([1, 2, 5, 8, 11]))
                rows.append([d.isoformat(), f"{rng.gauss(0, 1):.3f}"])
            p = gen.write(str(tmp_path / f"q{i}.csv"), ["date", "pnl"], rows)
            fix = ["--kind", "trades"]
        elif case == 2:    # date order: no day above 12
            ds = sorted({d.replace(day=rng.randrange(1, 13)) for d in ds})
            p = gen.write(str(tmp_path / f"q{i}.csv"), ["date", "pnl"],
                          [[d.strftime("%d/%m/%Y"), f"{rng.gauss(0, 1):.3f}"] for d in ds])
            fix = ["--date-format", "dmy"]
        else:              # spacing: no date column
            p = gen.write(str(tmp_path / f"q{i}.csv"), ["pnl"], [[f"{rng.gauss(0, 1):.3f}"] for _ in ds])
            fix = ["--periods-per-year", "252"]
        code, out, err = gen.run_cli([p, "--trials", "1", "--n-boot", "100"])
        assert code == 2 and fix[0] in err and err.count("\n") == 1, (case, err)
        code, out, err = gen.run_cli([p, "--trials", "1", "--n-boot", "100"] + fix)
        assert code == 0 or "too few" in err or "too short" in err, (case, err)


def test_claim_date_order_is_decided_once_or_stops(tmp_path):
    """The order of a/b/yyyy dates is decided once for the whole column; when no row settles it, the
    run stops and names --date-format."""
    rng = random.Random(108)
    for i in range(60):
        style = rng.choice(["dmy", "mdy", "dmy-dot"])
        freq = rng.choice(["weekdays", "weekly", "monthly"])
        ds = gen.dates(rng, rng.randrange(40, 300), freq)
        if rng.random() < 0.4:  # every day 12 or below: nothing settles it
            ds = [d.replace(day=rng.randrange(1, 13)) for d in ds]
            ds = sorted(set(ds))
            p = gen.write(str(tmp_path / f"a{i}.csv"), ["date", "pnl"],
                          [[gen.fmt_date(d, style), f"{rng.gauss(0, 1):.4f}"] for d in ds])
            with pytest.raises(LoadError, match="--date-format"):
                load_csv(p)
            continue
        if not gen.settles(ds, style):
            continue
        rows = [[gen.fmt_date(d, style), f"{rng.gauss(0, 1):.4f}"] for d in ds]
        rng.shuffle(rows)
        p = gen.write(str(tmp_path / f"d{i}.csv"), ["date", "pnl"], rows)
        s = load_csv(p)
        assert s.dates == ds


def test_claim_two_digit_years_need_date_format(tmp_path):
    """Dates with a two-digit year always need --date-format."""
    rng = random.Random(109)
    for i in range(40):
        ds = gen.dates(rng, 80, rng.choice(["weekdays", "monthly"]))
        sep = rng.choice(["-", "/", "."])
        style = sep.join(rng.choice([["%y", "%m", "%d"], ["%d", "%m", "%y"], ["%m", "%d", "%y"]]))
        p = gen.write(str(tmp_path / f"y{i}.csv"), ["date", "pnl"],
                      [[d.strftime(style), f"{rng.gauss(0, 1):.4f}"] for d in ds])
        with pytest.raises(LoadError, match="--date-format"):
            load_csv(p)
        fmt = {"%y": "ymd", "%d": "dmy", "%m": "mdy"}[style[:2]]
        assert load_csv(p, date_format=fmt).dates == ds


def test_claim_spacing_is_read_from_dates_or_stops(tmp_path):
    """The spacing of the rows is read from the dates (daily, weekly, monthly, quarterly or yearly);
    irregular dates stop the run unless --kind trades or --periods-per-year."""
    rng = random.Random(110)
    for i in range(60):
        p, t = gen.returns_file(rng, str(tmp_path), i)
        s = load_csv(p)
        assert s.periods_per_year == t["ppy"] and len(s.values) == t["n"], (t["freq"], t["style"])
    for i in range(30):
        d, rows = dt.date(2020, 1, 6), []
        for _ in range(rng.randrange(40, 300)):
            d += dt.timedelta(days=rng.choice([1, 2, 3, 4, 6, 9, 13]))
            rows.append([d.isoformat(), f"{rng.gauss(0, 1):.3f}"])
        p = gen.write(str(tmp_path / f"irr{i}.csv"), ["date", "pnl"], rows)
        with pytest.raises(LoadError, match="--kind trades"):
            load_csv(p)
        assert load_csv(p, kind="trades").kind == "trades"
        assert load_csv(p, kind="returns", periods_per_year=100).periods_per_year == 100
    for i in range(20):  # steady gaps that are not a regular frequency
        gap = rng.choice([2, 3, 4, 12, 14, 15, 20, 45, 60, 180])
        ds = [dt.date(2015, 1, 5) + dt.timedelta(days=gap * k) for k in range(rng.randrange(40, 150))]
        p = gen.write(str(tmp_path / f"gap{i}.csv"), ["date", "pnl"], [[d.isoformat(), f"{rng.gauss(0, 1):.3f}"]
                                                                       for d in ds])
        with pytest.raises(LoadError, match="irregular"):
            load_csv(p)


def test_claim_no_date_column_stops(tmp_path):
    """Without a date column the run stops unless --periods-per-year is given."""
    rng = random.Random(111)
    for i in range(20):
        name = rng.choice(gen.RESULT_NAMES)
        p = gen.write(str(tmp_path / f"n{i}.csv"), [name], [[f"{rng.gauss(0, 1):.4f}"] for _ in range(200)])
        with pytest.raises(LoadError, match="--periods-per-year"):
            load_csv(p)
        assert load_csv(p, periods_per_year=12).periods_per_year == 12


def test_claim_several_result_columns_stop(tmp_path):
    """Two or more columns named like results stop the run unless --value-col names one or --kind wide
    reads them as variants; with fewer than 10 variants --kind wide needs --strategy."""
    rng = random.Random(112)
    for i in range(40):
        k = rng.randrange(2, 14)
        names = rng.sample(gen.RESULT_NAMES, min(k, len(gen.RESULT_NAMES))) if rng.random() < 0.5 else \
            [f"{rng.choice(['pnl', 'return', 'profit'])}_{j}" for j in range(k)]
        names = [n for n in dict.fromkeys(names)]
        if len(names) < 2:
            continue
        ds = gen.dates(rng, 120, "weekdays")
        rows = [[d.isoformat()] + [f"{rng.gauss(0, 1):.4f}" for _ in names] for d in ds]
        p = gen.write(str(tmp_path / f"m{i}.csv"), ["date"] + names, rows)
        with pytest.raises(LoadError, match="--value-col"):
            load_csv(p)
        assert load_csv(p, value_col=names[-1]).label == names[-1]
        if len(names) < 10:
            with pytest.raises(LoadError, match="--strategy"):
                load_csv(p, kind="wide")
        assert load_csv(p, kind="wide", strategy=names[0]).label == names[0]


def test_claim_cumulative_names_are_not_picked(tmp_path):
    """A column named like a cumulative total is not picked as the result column."""
    rng = random.Random(113)
    for i, name in enumerate(gen.CUMULATIVE_NAMES * 3):
        ds = gen.dates(rng, 150, "weekdays")
        other = rng.random() < 0.5
        header = ["date", name] + (["pnl"] if other else [])
        rows = [[d.isoformat(), f"{rng.gauss(0, 1) * k:.4f}"] + ([f"{rng.gauss(0, 1):.4f}"] if other else [])
                for k, d in enumerate(ds)]
        p = gen.write(str(tmp_path / f"c{i}.csv"), header, rows)
        if other:
            assert load_csv(p).label == "pnl"
        else:
            with pytest.raises(LoadError, match="cumulative"):
                load_csv(p)


def test_claim_price_files_are_refused(tmp_path):
    """A file with two or more of open/high/low/close/adj close/volume/price columns and no column named
    like results is refused."""
    rng = random.Random(114)
    base = ["open", "high", "low", "close", "adj close", "volume", "price"]
    for i in range(30):
        cols = rng.sample(base, rng.randrange(2, len(base) + 1))
        cols = [c.upper() if rng.random() < 0.3 else c.title() if rng.random() < 0.3 else c for c in cols]
        ds = gen.dates(rng, 100, "weekdays")
        rows = [[d.isoformat()] + [f"{100 + rng.random():.2f}" for _ in cols] for d in ds]
        p = gen.write(str(tmp_path / f"px{i}.csv"), ["date"] + cols, rows)
        with pytest.raises(LoadError, match="market prices"):
            load_csv(p)


def test_claim_signal_columns_are_refused(tmp_path):
    """A column holding 10 distinct values or fewer (a position or signal) is refused, except in trade lists."""
    rng = random.Random(115)
    for i in range(60):
        scale = rng.choice([1, 2, 100, 0.5, 0.01, 1000])
        levels = rng.sample([-2, -1, -0.5, 0, 0.5, 1, 2, 3], rng.randrange(2, 6))
        vals = [scale * rng.choice(levels) for _ in range(rng.randrange(60, 500))]
        if len(set(vals)) < 2:
            continue
        s = Series([float(v) for v in vals], None, "signal", rng.choice(["returns", "equity", "wide"]), 252.0)
        with pytest.raises(ValueError, match="distinct values"):
            run_battery(s, trials=1, n_boot=100)


def test_claim_equity_curves_become_returns(tmp_path):
    """Equity curves are turned into returns e[t]/e[t-1] - 1; one with a value of zero or below stops
    unless --equity-as-pnl."""
    rng = random.Random(116)
    for i in range(30):
        p, t = gen.equity_file(rng, str(tmp_path), i)
        s = load_csv(p)
        vals = [float(r.split(",")[1]) for r in open(p).read().splitlines()[1:]]
        assert s.kind == "equity" and s.values == pytest.approx([b / a - 1 for a, b in zip(vals, vals[1:])])
        p, _ = gen.equity_file(rng, str(tmp_path), 100 + i, nonpositive=True)
        with pytest.raises(LoadError, match="--equity-as-pnl"):
            load_csv(p)
        assert load_csv(p, equity_as_pnl=True).kind == "equity"


def test_claim_index_columns_are_ignored(tmp_path):
    """Unnamed columns and columns holding 0, 1, 2, ... are ignored."""
    rng = random.Random(117)
    for i in range(30):
        p, t = gen.returns_file(rng, str(tmp_path), i, index_col=True)
        s = load_csv(p)
        assert s.label == t["col"] and len(s.values) == t["n"]
        ds = gen.dates(rng, 100, "weekdays")
        p = gen.write(str(tmp_path / f"ix{i}.csv"), ["date", rng.choice(["row", "Trade #", "index", "n"]), "pnl"],
                      [[d.isoformat(), str(k + rng.randrange(2)), f"{rng.gauss(0, 1):.3f}"]
                       for k, d in enumerate(ds)])
        rows = open(p).read().splitlines()
        hdr = rows[0].split(",")[1]
        consecutive = [int(r.split(",")[1]) for r in rows[1:]]
        is_index = hdr.lower() in ("row", "trade #", "index") or all(b - a == 1 for a, b in
                                                                     zip(consecutive, consecutive[1:]))
        if is_index:
            assert load_csv(p).label == "pnl"


def test_claim_duplicate_columns_stop(tmp_path):
    """Duplicate column names stop the run."""
    rng = random.Random(118)
    for i in range(15):
        name = rng.choice(gen.RESULT_NAMES + ["date", "x"])
        p = gen.write(str(tmp_path / f"dup{i}.csv"), ["date", name, name],
                      [[d.isoformat(), "1", "2"] for d in gen.dates(rng, 40, "weekdays")])
        with pytest.raises(LoadError, match="Duplicate"):
            load_csv(p)


def test_claim_short_histories_are_refused(tmp_path):
    """Fewer than 30 periods, or fewer than 30 periods with a non-zero result, are refused."""
    rng = random.Random(119)
    for i in range(60):
        n = rng.randrange(5, 120)
        nonzero = rng.randrange(1, n + 1)
        x = [rng.gauss(0.01, 0.01) for _ in range(nonzero)] + [0.0] * (n - nonzero)
        rng.shuffle(x)
        s = Series(x, None, "x", "trades", 252.0)
        if n < 30 or nonzero < 30:
            with pytest.raises(ValueError, match="too short|too few"):
                run_battery(s, trials=1, n_boot=100)
        else:
            run_battery(s, trials=1, n_boot=100)
    for i in range(10):  # a handful of winning trades over months (round 3)
        p, _ = gen.trades_file(rng, str(tmp_path), i, n_trades=rng.randrange(3, 29), edge=100.0)
        code, out, err = gen.run_cli([p, "--kind", "trades", "--trials", "1", "--n-boot", "100"])
        assert code == 2 and ("too few" in err or "too short" in err)


def test_claim_cash_rows_are_dropped(tmp_path):
    """Rows whose Type is a cash movement (balance, deposit, withdrawal, credit...) are dropped."""
    rng = random.Random(120)
    for i in range(25):
        k = rng.randrange(1, 15)
        p, t = gen.trades_file(rng, str(tmp_path), i, with_type=True, cash=k)
        s = load_csv(p)
        assert sum(s.values) == pytest.approx(t["total"], abs=0.01 * t["n_trades"])
        assert any(f"Dropped {k} rows" in n for n in s.notes)


def test_claim_ambiguous_row_types_stop(tmp_path):
    """Cells that read like a cash movement (credit, bonus, funding, deposit... in any column) stop the run;
    Credit Spread is a trade; entry rows without any exit row stop; an exit word anywhere marks an exit."""
    rng = random.Random(123)
    for i in range(30):
        p, t = gen.trades_file(rng, str(tmp_path), i, with_type=True)
        rows = open(p).read().splitlines()
        k = rng.randrange(1, len(rows))
        cells = rows[k].split(",")
        cells[1] = rng.choice(gen.AMBIGUOUS_TYPES)
        rows[k] = ",".join(cells)
        open(p, "w").write("\n".join(rows) + "\n")
        with pytest.raises(LoadError, match="cash movement"):
            load_csv(p)
    for i in range(15):
        d, rows = dt.date(2020, 1, 6), []
        for k in range(rng.randrange(60, 200)):
            d += dt.timedelta(days=rng.choice([1, 2, 3]))
            rows.append([d.isoformat(), rng.choice(["Credit Spread", "Debit Spread"]), f"{rng.gauss(0, 50):.2f}"])
        p = gen.write(str(tmp_path / f"cs{i}.csv"), ["Date", "Type", "P&L"], rows)
        assert len(load_csv(p, kind="trades").values) > 0
        word = rng.choice(["Long Entry", "Buy to open", "Entrada"])
        p = gen.write(str(tmp_path / f"en{i}.csv"), ["Date", "Type", "P&L"], [[r[0], word, r[2]] for r in rows])
        with pytest.raises(LoadError, match="no row reads as an exit"):
            load_csv(p)
        both = []
        for r in rows:
            both += [[r[0], rng.choice(["Long Entry", "Entry_Long", "Opening"]), r[2]],
                     [r[0], rng.choice(["Long Exit", "Exit_Long", "ExitLong", "close", "Closing", "Ausstieg"]), r[2]]]
        p = gen.write(str(tmp_path / f"le{i}.csv"), ["Date", "Type", "P&L"], both)
        s = load_csv(p)
        assert sum(s.values) == pytest.approx(sum(float(r[2]) for r in rows), abs=0.05 * len(rows))


def test_claim_one_numeric_column_or_stop(tmp_path):
    """The tool picks the result column by itself only when the file has a single numeric column (date,
    row-index and cumulative columns aside); two or more stop the run, and --value-col settles it. A picked
    column named like a benchmark or a position stops; a result-named column that cannot be read as
    numbers stops. In a file of variants, a benchmark-named column stops unless --strategy names one."""
    rng = random.Random(124)
    extras = gen.BENCH_NAMES + gen.STRATEGY_NAMES + gen.COST_NAMES + ["close", "Price", "qty", "Size", "model",
                                                                     "returns", "Volume", "position", "x", "Notes2"]
    for i in range(60):
        ds = gen.dates(rng, 150, "weekdays")
        res = rng.choice(gen.RESULT_NAMES)
        header = ["date", res] + rng.sample([e for e in extras if e != res], rng.randrange(1, 4))
        rows = [[d.isoformat()] + [f"{rng.gauss(0, 1):.4f}" for _ in header[1:]] for d in ds]
        p = gen.write(str(tmp_path / f"n{i}.csv"), header, rows)
        with pytest.raises(LoadError, match="numeric columns|market prices"):
            load_csv(p)
        try:
            assert load_csv(p, value_col=res).label == res
        except LoadError as exc:
            assert "market prices" in str(exc)
    for i in range(30):
        ds = gen.dates(rng, 150, "weekdays")
        name = rng.choice(gen.BENCH_NAMES + ["position", "qty", "Size", "signal", "Contracts", "weight"])
        p = gen.write(str(tmp_path / f"s{i}.csv"), ["date", name],
                      [[d.isoformat(), f"{rng.gauss(0, 1):.4f}"] for d in ds])
        with pytest.raises(LoadError, match="benchmark|position"):
            load_csv(p)
        res = rng.choice(gen.RESULT_NAMES)
        fmt = rng.choice(["{:.2f} pts", "~{:.2f}", "{:.2f}*", "approx {:.2f}"])
        p = gen.write(str(tmp_path / f"u{i}.csv"), ["date", res, "qty"],
                      [[d.isoformat(), fmt.format(rng.gauss(0, 9)), str(rng.randrange(1, 9))] for d in ds])
        with pytest.raises(LoadError, match="cannot be read as numbers"):
            load_csv(p)
    for i in range(10):
        p, _ = gen.wide_file(rng, str(tmp_path), 100 + i)
        rows = open(p).read().splitlines()
        rows = [rows[0] + "," + rng.choice(gen.BENCH_NAMES)] + [r + f",{rng.gauss(0.001, 0.01):.5f}" for r in rows[1:]]
        open(p, "w").write("\n".join(rows) + "\n")
        with pytest.raises(LoadError, match="benchmark"):
            load_csv(p, kind="wide")
        name = rows[0].split(",")[1]
        assert load_csv(p, kind="wide", strategy=name).label == name


def test_claim_currency_formats_are_read(tmp_path):
    """Currency signs and codes, apostrophes and narrow spaces are dropped from numbers; 1.250 and 1,250
    without other clues stop unless --decimal."""
    rng = random.Random(127)
    for i in range(40):
        ds = gen.dates(rng, 120, "weekdays")
        vals = [round(rng.gauss(0, 900), 2) for _ in ds]
        style = rng.choice(["{:.2f} €", "€{:.2f}", "{:.2f} USD", "${:,.2f}", "{:,.2f}".replace(",", "'"), "USD {:.2f}"])
        txt = [style.format(v) if "'" not in style else f"{v:,.2f}".replace(",", "'") for v in vals]
        p = gen.write(str(tmp_path / f"cur{i}.csv"), ["date", "pnl"], [[d.isoformat(), t] for d, t in zip(ds, txt)])
        assert load_csv(p).values == pytest.approx(vals)
    for i in range(10):
        ds = gen.dates(rng, 120, "weekdays")
        vals = [rng.randrange(1000, 9999) * rng.choice([-1, 1]) for _ in ds]
        p = gen.write(str(tmp_path / f"eu{i}.csv"), ["date", "pnl"], [[d.isoformat(), f"{v:,}".replace(",", ".")]
                                                                      for d, v in zip(ds, vals)])
        with pytest.raises(LoadError, match="--decimal"):
            load_csv(p)
        assert load_csv(p, decimal="comma").values == pytest.approx(vals)
def test_claim_decimal_style_is_decided_or_stops(tmp_path):
    """The decimal style is decided once per column (0,5 and 1.234,5 are decimal commas); a column that
    reads both ways, such as 1,250, stops the run unless --decimal settles it."""
    rng = random.Random(126)
    for i in range(40):
        ds = gen.dates(rng, rng.randrange(40, 200), "weekdays")
        vals = [rng.gauss(0, 3000) for _ in ds]
        style = i % 3
        if style == 0:      # 1.234,56
            txt = [f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") for v in vals]
        elif style == 1:    # 1,234.56
            txt = [f"{v:,.2f}" for v in vals]
        else:               # integers with thousands only: 1,250 reads both ways
            vals = [float(round(v)) for v in vals]
            txt = [f"{v:,.0f}" for v in vals]
        p = gen.write(str(tmp_path / f"dc{i}.csv"), ["date", "pnl"], [[d.isoformat(), t] for d, t in zip(ds, txt)],
                      delim=";")
        if style == 2 and any("," in t for t in txt):
            with pytest.raises(LoadError, match="--decimal"):
                load_csv(p)
            assert load_csv(p, decimal="point").values == pytest.approx(vals)
        else:
            assert load_csv(p).values == pytest.approx([round(v, 2) for v in vals], abs=0.006)


def test_claim_min_track_record_matches_the_paper():
    """Minimum track record (Bailey & Lopez de Prado 2012, eq. 13) reproduces the paper's two worked
    examples, equals the length at which PSR(0) is 95% on generated series, and does not vote."""
    # Appendix A.3: monthly SR 2/sqrt(12), skew -0.72, kurtosis 5.78, benchmark 1/sqrt(12) -> 59.895 months.
    assert st.min_track_record_length(2 / 12 ** 0.5, -0.72, 5.78, 1 / 12 ** 0.5, 0.95) == pytest.approx(59.895, abs=1e-3)
    # Section 5: daily IID Normal, annual Sharpe 2 against 1 -> 2.73 years.
    assert st.min_track_record_length(2 / 252 ** 0.5, 0, 3, 1 / 252 ** 0.5, 0.95) / 252 == pytest.approx(2.73, abs=0.005)
    rng = random.Random(128)
    for i in range(40):
        x = gen.returns(rng, rng.randrange(60, 800), rng.choice([0.5, 1.0, 2.0, 4.0]), 252)
        r = run_battery(Series(x, None, "x", "returns", 252.0), trials=rng.choice([1, 20]), n_boot=100)
        m = r.min_track_record
        sk, ku = st.skew_kurt(x)
        if m["periods"] is None:
            assert st.sharpe(x) <= 0
            continue
        assert st.probabilistic_sharpe(st.sharpe(x), m["periods"], sk, ku, 0.0) == pytest.approx(0.95, abs=1e-9)
        assert "does not vote" in m["plain"]
        assert _verdict(r.checks, r.trials, True)[0] in VERDICTS


def test_claim_holdout_does_not_vote(tmp_path):
    """--holdout-from runs the checks on the rows before the date and reports the rows from it on apart;
    the held-out rows do not change the verdict."""
    rng = random.Random(129)
    for i in range(30):
        p, t = gen.returns_file(rng, str(tmp_path), i, freq=rng.choice(["weekdays", "weekly"]),
                                n=rng.randrange(200, 500))
        ds = t["dates"]
        cut = ds[rng.randrange(40, len(ds) - 5)]
        code, rep, err = _json([p, "--trials", "5", "--holdout-from", cut.isoformat()])
        assert code == 0, err
        s = load_csv(p)
        k = next(j for j, d in enumerate(s.dates) if d >= cut)
        alone = run_battery(Series(s.values[:k], s.dates[:k], s.label, s.kind, s.periods_per_year, unit=s.unit),
                            trials=5, n_boot=100)
        assert rep["verdict"] == alone.verdict and rep["n_obs"] == k
        assert rep["holdout"]["n_obs"] == len(s.values) - k
        assert rep["holdout"]["annual_sharpe"] == pytest.approx(st.sharpe(s.values[k:]) * s.periods_per_year ** 0.5,
                                                              abs=1e-5)
        code, out, err = gen.run_cli([p, "--trials", "5", "--n-boot", "100", "--holdout-from", "1990-01-01"])
        assert code == 2 and "no rows on one side" in err


def test_claim_trades_are_counted_and_few_get_a_warning(tmp_path):
    """In a trade list the report counts the trades; fewer than 100 get a warning, which does not change
    the verdict."""
    rng = random.Random(130)
    for i in range(30):
        n = rng.randrange(40, 260)
        p, t = gen.trades_file(rng, str(tmp_path), i, n_trades=n)
        args = [p, "--trials", "3"] + ([] if t["typed"] else ["--kind", "trades"])
        code, rep, err = _json(args)
        if code != 0:
            assert "too few" in err
            continue
        assert rep["n_trades"] == n
        warned = any("trades. Fewer than 100" in x for x in rep["notes"])
        assert warned == (n < 100)
        s = load_csv(p, kind="trades")
        bare = run_battery(replace(s, trades_per_period=None), trials=3, n_boot=100)
        assert bare.verdict == rep["verdict"]


# ---------------------------------------------------------------- the documents -------------

def test_claim_readme_thresholds_match_the_code():
    """The thresholds the README names are the ones in THRESHOLDS."""
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    assert THRESHOLDS["dsr_pass"] == 0.95 and "at least 0.95" in readme
    assert THRESHOLDS["dsr_warn"] == 0.5 and "deflated Sharpe below 0.5" in readme
    assert THRESHOLDS["warn_t"] == 1.645 and "t-stat below\n  1.645" in readme
    assert THRESHOLDS["absurd_annual_sharpe"] == 10 and "annual Sharpe is at most 10" in readme
    assert THRESHOLDS["dependence_z"] == 2.5 and "z above 2.5" in readme
    assert THRESHOLDS["min_nonzero_periods"] == 30 and THRESHOLDS["pbo_min_variants"] == 10
    assert THRESHOLDS["family_alpha"] == 0.05 and THRESHOLDS["top_k_per"] == 300 and THRESHOLDS["top_k_max"] == 5
    assert "about 1 per 300, up to 5" in readme
    skill = open(os.path.join(ROOT, "skills", "is-it-luck", "SKILL.md"), encoding="utf-8").read()
    assert "THRESHOLDS" in skill


def test_claim_readme_constants():
    """2.94 against 3.14 at 30 tries (one- vs two-sided Bonferroni) and t = 3.5 against 2.81 at N = 20."""
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    assert f"{st.norm_ppf(1 - 0.05 / 30):.2f} against {st.norm_ppf(1 - 0.025 / 30):.2f} at 30 tries" in readme
    assert f"{st.norm_ppf(1 - 0.05 / 20):.2f}" == "2.81" and "t = 3.5 against 2.81" in readme
    assert round(st.expected_max_sharpe(20, 1.0) + st.norm_ppf(0.95), 1) == 3.5


def test_claim_generated_docs_match():
    """The generated blocks of the README and ATTACKS.md equal what tools/render_docs.py writes."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import render_docs
    for name, text in render_docs.render().items():
        assert open(os.path.join(ROOT, name), encoding="utf-8").read() == text, name


GENERATED = re.compile(r"<!-- (worst|calibration|example):start -->.*?<!-- \1:end -->", re.S)


def _prose(name):
    text = open(os.path.join(ROOT, name), encoding="utf-8").read()
    text = GENERATED.sub("", text)
    return re.sub(r"```.*?```", "", text, flags=re.S)


def test_claim_no_hand_typed_rates():
    """Outside the generated blocks, the README, SKILL.md, AGENTS.md and CHANGELOG.md type no rate."""
    allowed = {"5%", "95%", "90%", "0.5%", "1%", "0.1%", "0.4%", "12.5%", "0.2%", "3%", "1 to 3%", "1 to 5%"}
    for name in ("README.md", os.path.join("skills", "is-it-luck", "SKILL.md"), "AGENTS.md", "CHANGELOG.md"):
        text = _prose(name)
        # A figure measured by a reviewer may be quoted only in a sentence that says so.
        text = "\n".join(ln for ln in re.split(r"(?<=\.)\s+", text) if "measured by the round-5" not in ln)
        found = set(re.findall(r"\d+(?:\.\d+)?%", text))
        found = {f for f in found if f not in allowed}
        assert not found, (name, found)


def test_attacks_name_existing_tests():
    from attacks import ATTACKS
    names = set()
    for f in ("test_claims.py", "test_isitluck.py"):
        names |= set(re.findall(r"^def (test_\w+)", open(os.path.join(ROOT, "tests", f)).read(), re.M))
    for *_, tests in ATTACKS:
        for t in tests:
            assert t in names or t.startswith("check.sh"), t


# ---------------------------------------------------------------- the registry --------------

# Sentence fragment (as written) -> the test that runs it on generated inputs.
CLAIMS = {
    # README.md
    "the report always lists what was not tested": test_claim_every_report_lists_what_was_not_tested,
    "The report names them under \"Not tested\" every time": test_claim_every_report_lists_what_was_not_tested,
    "It never sees your rules, code, costs": test_claim_every_report_lists_what_was_not_tested,
    "Two or more candidates stop": test_claim_several_result_columns_stop,
    "When one of them is not settled, the run stops": test_claim_nothing_is_guessed,
    "Nothing is guessed": test_claim_nothing_is_guessed,
    "The tool reads a file only when the file settles these things": test_claim_nothing_is_guessed,
    "year always need `--date-format`": test_claim_two_digit_years_need_date_format,
    "Two or more numeric columns stop the run": test_claim_one_numeric_column_or_stop,
    "the reader picks a column by itself only when": test_claim_one_numeric_column_or_stop,
    "values cannot be read as numbers stops the run": test_claim_one_numeric_column_or_stop,
    "Repeated dates outside a trade export stop the run": test_claim_ambiguous_row_types_stop,
    "the run stops if that is not clear": test_claim_ambiguous_row_types_stop,
    "any other spacing stops the run": test_claim_spacing_is_read_from_dates_or_stops,
    "currency signs and codes, apostrophes and\n   narrow spaces are dropped": test_claim_currency_formats_are_read,
    "bonus, interest...) stops the run": test_claim_ambiguous_row_types_stop,
    "a column named like a benchmark stops the run\n   unless `--strategy`": test_claim_one_numeric_column_or_stop,
    "unless `--decimal` settles it": test_claim_decimal_style_is_decided_or_stops,
    "(a position or signal, such as -1/0/1 or 0/100) is refused": test_claim_signal_columns_are_refused,
    "Unnamed columns and columns holding 0, 1, 2": test_claim_index_columns_are_ignored,
    "Duplicate column names stop the run": test_claim_duplicate_columns_stop,
    "only exit rows are kept when there are any": test_claim_ambiguous_row_types_stop,
    "one with a value of zero or\nbelow stops": test_claim_equity_curves_become_returns,
    "Without it the verdict is never DID NOT FAIL": test_claim_no_trials_never_passes,
    "`check.sh` fails if they differ": test_claim_generated_docs_match,
    "everything else": test_claim_verdict_follows_the_written_rules,
    "**DID NOT FAIL THESE CHECKS**: both luck checks pass": test_claim_verdict_follows_the_written_rules,
    "Normal quantiles are used, not Student t": test_claim_readme_constants,
    "**One-sided.** It asks whether the average period made money": test_claim_readme_constants,
    "The tool cannot see them": test_claim_more_tries_never_kinder,
    # SKILL.md
    "The one strong answer": test_claim_verdict_follows_the_written_rules,
    "it passed the listed checks and nothing more": test_claim_every_report_lists_what_was_not_tested,
    "the error names the option that settles what the file left": test_claim_errors_are_one_line,
    "The tool\n  only sees results": test_claim_every_report_lists_what_was_not_tested,
    "they do not vote": test_claim_pbo_and_bootstrap_do_not_vote,
    "This is the one strong answer the tool gives": test_claim_verdict_follows_the_written_rules,
    # ATTACKS.md (generated)
    "the input is refused with a one-line error": test_claim_errors_are_one_line,
    "refused by a statistical test": test_claim_signal_columns_are_refused,
    "a limit no return-based test removes": test_claim_every_report_lists_what_was_not_tested,
    # the report
    "Not tested (whatever the verdict)": test_claim_every_report_lists_what_was_not_tested,
    "The tool only sees the results": test_claim_every_report_lists_what_was_not_tested,
    "That is all it shows": test_claim_verdict_follows_the_written_rules,
    "a smaller N makes every luck check kinder": test_claim_more_tries_never_kinder,
    "neither luck check passed": test_claim_verdict_follows_the_written_rules,
    "It would not vote anyway": test_claim_pbo_and_bootstrap_do_not_vote,
    "it does not vote": test_claim_pbo_and_bootstrap_do_not_vote,
    "Every period has the same value": test_claim_errors_are_one_line,
    "days without trades count as 0": test_claim_cash_rows_are_dropped,
    "(entry rows ignored)": test_claim_cash_rows_are_dropped,
    "ignored the other numeric columns": test_claim_index_columns_are_ignored,
    "Ignored column": test_claim_index_columns_are_ignored,
    "for the whole column": test_claim_date_order_is_decided_once_or_stops,
    "it stops and asks which column or\noption to use instead of guessing": test_claim_nothing_is_guessed,
    "the rows from DATE on are reported apart": test_claim_holdout_does_not_vote,
    "none, because the Sharpe is not above zero": test_claim_min_track_record_matches_the_paper,
    "the trade count are information: they do not vote": test_claim_trades_are_counted_and_few_get_a_warning,
    "Shown for the range only": test_claim_pbo_and_bootstrap_do_not_vote,
    "--strategy only applies to a file of variants": "test_bad_options_are_refused",
    "too short to say anything": test_claim_short_histories_are_refused,
}

# Sentences with a universal word that do not describe what the tool does, and why.
NOT_CLAIMS = {
    "Every sentence of this README": "describes this test; enforced by the test itself",
    "such a sentence has no entry": "describes this test; enforced by the test itself",
    "including the ones you threw away": "instruction to the user",
    "including the ones they dropped": "instruction to the agent",
    "Never quietly use 1": "instruction to the agent",
    "count every variant you run as a try": "instruction to the agent",
    "do not search the whole\n   disk": "instruction to the agent",
    "Only if the user asks you to build": "instruction to the agent",
    "make the bar too harsh": "property of the cited formula (independent tries), stated as an assumption",
    "the rows include": "description of the table",
    "These are not bugs that a patch removes": "statement about what one history of results can show",
    "the tool does not answer that": "scope statement",
    "no test on past returns can see a crash": "statement about any return-based test",
    "Slow swings in the mean over one history still pass sometimes": "points to calibration rows",
    "and nothing more": "scope statement backed by the Not tested list",
    "never \"it is real\"": "instruction to the agent",
    "ask them; do not pick one only": "instruction to the agent",
    "do not force it through": "instruction to the agent",
    "the plausible Sharpe range": "description of a check",
    "every variant's returns": "description of what PBO needs",
    "all calendar days": "report text naming the calendar",
    "Every finding was\nreproduced": "process statement (see ATTACKS.md)",
    "Every finding was reproduced": "process statement (see ATTACKS.md)",
    "only the\n  results": "scope statement",
    "No risk-free rate is subtracted": "scope statement",
    "No real market data": "scope statement",
    "nothing to install": "the package has no dependencies (pyproject.toml)",
    "(rows \"noise, iid\"": "generated from the calibration",
    "only with the": "n/a",
    "do not edit by hand": "instruction",
    "only\n  sees results": "scope statement",
    "Calibrated on simulated data only": "scope statement",
    "a deposit of 1 to 3% of equity every 21 days": "description of a simulated row",
    "*Market exposure only*": "name of a simulated row",
    "given only the repository": "process statement",
    "REFUSED counts files the tool would not analyse": "column description",
    "where any DID NOT FAIL THESE CHECKS is a false pass": "definition",
    "or every variant\nyou tried": "description of accepted inputs",
    "the chance of any false find among them": "definition of the family-wise error rate",
    "needs the returns of every variant you tried": "description of what PBO needs",
    "a market that trades every day": "advice in the report",
    "It does not prove there is none": "states a limit of the negative answer",
    "data the strategy has never seen": "advice",
    "If the user only has a cumulative": "instruction to the agent",
    "the results of every variant": "description of accepted inputs",
    "With a file of every variant, those bootstrap tests": "description of tests the tool does not have",
    "ignores the number of tries": "states a limit of the minimum track record",
    "Assumes independent periods and ignores N": "states a limit of the minimum track record",
}


def _sentences(text):
    text = GENERATED.sub("", text)
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    out = []
    for block in re.split(r"\n\s*\n|\n(?=\s*[-*|] )|\n(?=\d+\. )", text):
        out += re.split(r"(?<=[.;!?])\s+(?=[A-Z*`\"(])", block)
    return [s for s in out if s.strip()]


UNIVERSAL = re.compile(r"(?i)\b(never|always|every|all|only|refuses?|refused|stops?|none|nothing|any)\b")


def _report_texts(tmp_path):
    rng = random.Random(121)
    texts = []
    for i in range(30):
        p, _, extra = gen.any_valid_file(rng, str(tmp_path), i)
        code, out, err = gen.run_cli([p, "--n-boot", "100", "--trials", str(rng.choice([1, 20]))] + extra)
        texts.append(out or err)
    for i in range(30):
        code, out, err = gen.run_cli([gen.garbage_file(rng, str(tmp_path), i)] + gen.random_options(rng))
        texts.append(out or err)
    return texts


def test_every_universal_sentence_is_registered(tmp_path):
    docs = {n: open(os.path.join(ROOT, n), encoding="utf-8").read()
            for n in ("README.md", os.path.join("skills", "is-it-luck", "SKILL.md"), "ATTACKS.md")}
    docs["report"] = "\n\n".join(_report_texts(tmp_path))
    keys = list(CLAIMS) + list(NOT_CLAIMS)
    missing = []
    for name, text in docs.items():
        for s in _sentences(text):
            if "`test_" in s or "`check.sh" in s:   # an ATTACKS.md row names its own tests
                continue
            if UNIVERSAL.search(s) and not any(k.replace("\n", " ") in re.sub(r"\s+", " ", s) or k in s
                                               for k in keys):
                missing.append((name, re.sub(r"\s+", " ", s)[:160]))
    assert not missing, "\n".join(f"{n}: {s}" for n, s in sorted(set(missing)))
    pkg = os.path.join(ROOT, "skills", "is-it-luck", "scripts", "isitluck")
    source = "\n".join(open(os.path.join(pkg, f), encoding="utf-8").read() for f in os.listdir(pkg)
                       if f.endswith(".py"))
    alltext = "\n".join(docs.values()) + "\n" + re.sub(r'"\s*\n\s*(f?)"', "", source)
    flat = re.sub(r"\s+", " ", alltext)
    names = set(re.findall(r"^def (test_\w+)", open(os.path.join(ROOT, "tests", "test_isitluck.py")).read(), re.M))
    for k, t in CLAIMS.items():
        assert callable(t) or t in names, t
        assert k in alltext or k.replace("\n", " ") in flat, f"registered claim not found in any document: {k}"
