import json
import math
import os
import random
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "is-it-luck", "scripts")
sys.path.insert(0, SCRIPTS)

from isitluck import stats as st  # noqa: E402
from isitluck.battery import default_top_k, run_battery  # noqa: E402
from isitluck.loader import (LoadError, Series, detect_date_format, load_csv, parse_date,
                             parse_number)  # noqa: E402
from isitluck.pbo import cscv_pbo  # noqa: E402

EX = os.path.join(ROOT, "examples")
ENTRY = os.path.join(SCRIPTS, "is_it_luck.py")


# ---- statistics against published numbers -------------------------------------------

def test_dsr_matches_bailey_lopez_de_prado_2014_example():
    # Worked example in "The Deflated Sharpe Ratio" (2014): annual SR 2.5, T=1250 days,
    # skew -3, kurtosis 10, N=100 trials, annualized variance of trial Sharpes 0.5
    # -> SR_0 ~ 0.1132 (per day) and DSR ~ 0.9004.
    sr = 2.5 / math.sqrt(250)
    dsr, sr0 = st.deflated_sharpe(sr, 1250, -3.0, 10.0, 100, 0.5 / 250)
    assert sr0 == pytest.approx(0.1132, abs=5e-4)
    assert dsr == pytest.approx(0.9004, abs=5e-4)


def test_psr_is_half_at_benchmark_and_monotone():
    assert st.probabilistic_sharpe(0.1, 500, 0, 3, 0.1) == pytest.approx(0.5)
    assert st.probabilistic_sharpe(0.12, 500, 0, 3) > st.probabilistic_sharpe(0.08, 500, 0, 3)


def test_expected_max_grows_with_trials():
    v = 1 / 999
    assert st.expected_max_sharpe(1, v) == 0
    assert st.expected_max_sharpe(10, v) < st.expected_max_sharpe(100, v) < st.expected_max_sharpe(1000, v)


def test_min_track_record_none_when_below_bar():
    assert st.min_track_record_length(0.05, 0, 3, 0.06) is None
    assert st.min_track_record_length(0.1, 0, 3, 0.0) > 1


def test_moments_of_symmetric_series():
    sk, ku = st.skew_kurt([-2, -1, 0, 1, 2])
    assert sk == pytest.approx(0)
    assert ku == pytest.approx(1.7)


# ---- PBO --------------------------------------------------------------------------------

def _noise(rng, n_var, t, edge_col=None, edge=0.0):
    return {f"v{i}": [rng.gauss(edge if i == edge_col else 0.0, 1.0) for _ in range(t)]
            for i in range(n_var)}


def test_pbo_near_half_for_pure_noise():
    rng = random.Random(5)
    vals = [cscv_pbo(_noise(rng, 20, 400), 10)["pbo"] for _ in range(6)]
    assert 0.25 < sum(vals) / len(vals) < 0.75


def test_pbo_low_when_one_variant_really_better():
    rng = random.Random(6)
    r = cscv_pbo(_noise(rng, 20, 600, edge_col=3, edge=0.25), 10)
    assert r["pbo"] < 0.05
    assert r["n_splits"] == 252  # C(10, 5)


def test_pbo_rejects_bad_input():
    with pytest.raises(ValueError):
        cscv_pbo({"a": [1.0, 2.0]}, 16)
    with pytest.raises(ValueError):
        cscv_pbo({"a": [0.1] * 50, "b": [0.1] * 40}, 16)


# ---- loader -------------------------------------------------------------------------------

def test_parse_helpers():
    assert parse_number("$1,234.50") == 1234.5
    assert parse_number("(12.5)") == -12.5
    assert parse_number("−3%") == -3.0
    assert parse_number("") is None
    assert parse_date("2024-03-05 14:00").isoformat() == "2024-03-05"
    assert parse_date("2024-03-05T14:00:00Z").isoformat() == "2024-03-05"
    assert parse_date("1709647200").isoformat() == "2024-03-05"
    assert parse_date("31/12/2023", "dmy").isoformat() == "2023-12-31"
    assert parse_date("01/02/2024", "dmy").isoformat() == "2024-02-01"
    assert parse_date("01/02/2024", "mdy").isoformat() == "2024-01-02"
    assert parse_date("not a date") is None


def test_load_returns_file():
    s = load_csv(os.path.join(EX, "steady_edge.csv"))
    assert s.kind == "returns" and len(s.values) == 1500 and s.periods_per_year == 252


def test_load_trade_export_keeps_exits_and_fills_days(tmp_path):
    s = load_csv(os.path.join(EX, "lucky_trades.csv"))
    assert s.kind == "trades"
    assert s.label == "Profit USD"            # not the cumulative column
    assert any("exit rows" in n for n in s.notes)
    assert len(s.values) > 320                # zero days added between trades


def test_load_wide_picks_best_variant():
    s = load_csv(os.path.join(EX, "noise_50_variants.csv"), kind="wide")
    assert s.kind == "wide" and len(s.variants) == 50
    assert s.label == max(s.variants, key=lambda k: st.sharpe(s.variants[k]))


def test_load_equity_curve_as_returns(tmp_path):
    p = tmp_path / "eq.csv"
    p.write_text("date,equity\n2024-01-01,100\n2024-01-02,101\n2024-01-03,100.5\n")
    s = load_csv(str(p))
    assert s.kind == "equity" and s.values == pytest.approx([0.01, -0.5 / 101])
    s = load_csv(str(p), equity_as_pnl=True)
    assert s.values == pytest.approx([1.0, -0.5])


def test_load_errors(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("name,comment\nfoo,bar\nbaz,qux\n")
    with pytest.raises(LoadError):
        load_csv(str(p))
    with pytest.raises(LoadError):
        load_csv(os.path.join(EX, "steady_edge.csv"), value_col="nope")


# ---- battery and verdicts ------------------------------------------------------------------

def _series(vals, ppy=252.0):
    return Series(list(vals), None, "x", "returns", ppy)


def test_best_of_noise_does_not_clear():
    s = load_csv(os.path.join(EX, "noise_50_variants.csv"), kind="wide")
    r = run_battery(s, n_boot=300)
    assert r.verdict == "NOT DISTINGUISHABLE FROM LUCK"


def test_steady_edge_clears_with_few_tries():
    s = load_csv(os.path.join(EX, "steady_edge.csv"))
    r = run_battery(s, trials=10, n_boot=500)
    assert r.verdict == "DID NOT FAIL THESE CHECKS"


def test_jackpot_trades_do_not_clear():
    s = load_csv(os.path.join(EX, "lucky_trades.csv"))
    r = run_battery(s, trials=10, n_boot=300)
    assert r.verdict == "NOT DISTINGUISHABLE FROM LUCK"
    assert {c.key: c.grade for c in r.checks}["top_days"] == "FAIL"


def test_undeclared_trials_never_gives_all_clear():
    rng = random.Random(1)
    r = run_battery(_series(rng.gauss(0.002, 0.01) for _ in range(1500)), n_boot=300)
    assert r.verdict != "DID NOT FAIL THESE CHECKS"
    assert not r.trials_declared


def test_more_trials_lower_the_deflated_sharpe():
    s = load_csv(os.path.join(EX, "steady_edge.csv"))
    dsr = [next(c for c in run_battery(s, trials=n, n_boot=200).checks
                if c.key == "deflated_sharpe").details["dsr"] for n in (1, 10, 100, 1000)]
    assert dsr == sorted(dsr, reverse=True)


def test_trials_below_variant_count_rejected():
    s = load_csv(os.path.join(EX, "noise_50_variants.csv"), kind="wide")
    with pytest.raises(ValueError):
        run_battery(s, trials=5, n_boot=100)


def test_short_or_flat_series_rejected():
    with pytest.raises(ValueError):
        run_battery(_series([0.01] * 10))
    with pytest.raises(ValueError):
        run_battery(_series([0.0] * 100))


def test_results_are_reproducible():
    s = load_csv(os.path.join(EX, "steady_edge.csv"))
    a = run_battery(s, trials=20, n_boot=300, seed=3).to_dict()
    b = run_battery(s, trials=20, n_boot=300, seed=3).to_dict()
    assert a == b


# ---- command line ---------------------------------------------------------------------------

def _cli(*args):
    return subprocess.run([sys.executable, ENTRY, *args], capture_output=True, text=True)


def test_cli_text_and_json():
    out = _cli(os.path.join(EX, "steady_edge.csv"), "--trials", "10", "--n-boot", "300")
    assert out.returncode == 0 and "VERDICT: DID NOT FAIL THESE CHECKS" in out.stdout
    js = _cli(os.path.join(EX, "lucky_trades.csv"), "--trials", "10", "--n-boot", "300", "--json")
    data = json.loads(js.stdout)
    assert data["verdict"] == "NOT DISTINGUISHABLE FROM LUCK" and len(data["checks"]) == 6


def test_cli_errors_are_clean():
    out = _cli(os.path.join(EX, "does_not_exist.csv"))
    assert out.returncode == 2 and "error:" in out.stderr and "Traceback" not in out.stderr
    out = _cli(os.path.join(EX, "steady_edge.csv"), "--periods-per-year", "0")
    assert out.returncode == 2


# ---- dates, frequency, equity curves, PBO plateaus ------------------------------------------

def _weekdays(n, start=None):
    import datetime as dt
    d, out = start or dt.date(2020, 1, 1), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def test_european_dates_read_once_for_whole_column(tmp_path):
    rng = random.Random(4)
    days = _weekdays(504)
    p = tmp_path / "eu.csv"
    p.write_text("date,return\n" + "".join(f"{d.strftime('%d/%m/%Y')},{rng.gauss(0.001, 0.01):.6f}\n"
                                            for d in days))
    s = load_csv(str(p))
    assert s.dates == days                       # same order, nothing shuffled
    assert any("day/month/year" in n for n in s.notes)
    assert s.periods_per_year == 252


def test_ambiguous_dates_stop_instead_of_guessing(tmp_path):
    p = tmp_path / "amb.csv"
    p.write_text("date,return\n01/02/2024,0.01\n02/03/2024,-0.01\n03/04/2024,0.02\n")
    with pytest.raises(LoadError):
        load_csv(str(p))
    assert len(load_csv(str(p), date_format="dmy").values) == 3
    with pytest.raises(LoadError):
        detect_date_format(["13/01/2024", "01/13/2024"])


def test_monthly_data_annualized_monthly(tmp_path):
    import datetime as dt
    rng = random.Random(8)
    lines = ["date,return"]
    for i in range(120):
        y, m = 2015 + i // 12, i % 12 + 1
        last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
        lines.append(f"{last.isoformat()},{rng.gauss(0.012, 0.03):.6f}")
    p = tmp_path / "monthly.csv"
    p.write_text("\n".join(lines) + "\n")
    s = load_csv(str(p))
    assert s.periods_per_year == 12 and s.unit == "month"
    r = run_battery(s, trials=1, n_boot=200)
    assert r.annual_sharpe == pytest.approx(st.sharpe(s.values) * math.sqrt(12))
    assert r.annual_sharpe < 2.5                 # was ~4.4-4.8 when annualized as daily
    assert "month" in r.checks[2].title


def test_compounding_equity_curve_uses_returns(tmp_path):
    rng = random.Random(9)
    rets = [rng.gauss(0.0012, 0.02) for _ in range(2500)]
    eq, e = [], 100.0
    for r_ in rets:
        e *= 1 + r_
        eq.append(e)
    days = _weekdays(2501)
    p = tmp_path / "eq.csv"
    p.write_text("date,equity\n" + f"{days[0].isoformat()},100\n" +
                 "".join(f"{d.isoformat()},{v:.6f}\n" for d, v in zip(days[1:], eq)))
    s = load_csv(str(p))
    assert st.sharpe(s.values) == pytest.approx(st.sharpe(rets), rel=1e-4)


def test_pbo_plateau_of_good_variants_is_not_called_overfit():
    # 20 near-identical variants of one real edge (annual Sharpe ~2.5): PBO ~0.5 but the
    # pick wins out of sample, so PBO must not fail the strategy.
    rng = random.Random(11)
    base = [rng.gauss(2.5 / math.sqrt(252) * 0.01, 0.01) for _ in range(1500)]
    variants = {f"v{i}": [b + rng.gauss(0, 0.001) for b in base] for i in range(20)}
    s = Series(variants["v0"], None, "v0", "wide", 252.0, [], variants=variants)
    r = run_battery(s, trials=20, n_boot=200)
    pbo = next(c for c in r.checks if c.key == "overfitting_pbo")
    assert pbo.grade != "FAIL"
    assert r.verdict != "NOT DISTINGUISHABLE FROM LUCK"


def test_periods_needed_is_where_dsr_reaches_95():
    rng = random.Random(12)
    x = [rng.gauss(0.0006, 0.01) for _ in range(800)]
    sr = st.sharpe(x)
    sk, ku = st.skew_kurt(x)
    need = st.periods_to_clear_null_bar(sr, sk, ku, 30)
    dsr, _ = st.deflated_sharpe(sr, int(round(need)), sk, ku, 30)
    assert dsr == pytest.approx(0.95, abs=0.005)
    assert st.periods_to_clear_null_bar(-0.01, 0, 3, 30) is None


def test_serial_correlation_shrinks_effective_sample():
    rng = random.Random(13)
    x, prev = [], 0.0
    for _ in range(2000):
        prev = 0.3 * prev + rng.gauss(0, 1)
        x.append(prev)
    f, rho, _ = st.variance_inflation(x)
    assert rho[0] == pytest.approx(0.3, abs=0.06)
    assert 1.4 < f < 2.1                          # theory (1+phi)/(1-phi) = 1.86
    iid = [rng.gauss(0, 1) for _ in range(2000)]
    assert st.variance_inflation(iid)[0] < 1.15
    r = run_battery(_series(v * 0.01 + 0.0004 for v in x), trials=5, n_boot=200)
    assert r.serial["effective_periods"] < 2000 * 0.8
    assert next(c for c in r.checks if c.key == "bootstrap").details["block"] > 1


def test_top_k_scales_with_history():
    assert default_top_k(126) == 1 and default_top_k(670) == 2 and default_top_k(1500) == 5


def test_no_plural_errors_and_single_try_wording():
    rng = random.Random(14)
    r = run_battery(_series(rng.gauss(0.001, 0.01) for _ in range(500)), trials=1, n_boot=200)
    text = " ".join(c.title + " " + c.plain for c in r.checks)
    assert "1 tries" not in text and "1 variants" not in text and "Bonferroni" not in text


# ---- edge inputs: clear errors, never a silent wrong reading ------------------------------

def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return str(p)


def test_price_file_is_refused(tmp_path):
    rows = "".join(f"2024-01-{i + 1:02d},{100 + i},{101 + i},{99 + i},{100 + i},{1000 + i}\n" for i in range(28))
    p = _write(tmp_path, "prices.csv", "date,open,high,low,close,volume\n" + rows)
    with pytest.raises(LoadError, match="market prices"):
        load_csv(p)


def test_decimal_comma_and_thousands(tmp_path):
    p = _write(tmp_path, "eu.csv", "date;return\n2024-01-01;0,5\n2024-01-02;-1,25\n2024-01-03;2\n")
    s = load_csv(p)
    assert s.values == pytest.approx([0.5, -1.25, 2.0])
    assert any("decimal comma" in n for n in s.notes)
    p = _write(tmp_path, "us.csv", 'date,pnl\n2024-01-01,"1,234.50"\n2024-01-02,"-2,000"\n2024-01-03,15\n')
    assert load_csv(p).values == pytest.approx([1234.5, -2000.0, 15.0])


@pytest.mark.parametrize("text", ["", "date,return\n", "date,return\n2024-01-01,abc\n2024-01-02,x\n",
                                  "date,return\n2024-02-30,0.01\n2024-13-01,0.02\n"])
def test_unreadable_files_give_clean_errors(tmp_path, text):
    p = _write(tmp_path, "bad.csv", text)
    out = _cli(p, "--trials", "3")
    assert out.returncode == 2 and out.stderr.startswith("error:") and "Traceback" not in out.stderr


def test_constant_and_short_series_give_clean_errors(tmp_path):
    zeros = "date,return\n" + "".join(f"2024-01-{i + 1:02d},0\n" for i in range(31))
    out = _cli(_write(tmp_path, "z.csv", zeros), "--trials", "3")
    assert out.returncode == 2 and ("nothing to test" in out.stderr or "too few" in out.stderr)
    short = "date,return\n" + "".join(f"2024-01-{i + 1:02d},{(i % 3 - 1) / 100}\n" for i in range(10))
    out = _cli(_write(tmp_path, "s.csv", short), "--trials", "3")
    assert out.returncode == 2 and "too short" in out.stderr



# ---- level series, index columns, dates by content --------------------------------------------------------------------------

def _random_walk(n=1000, seed=3):
    rng = random.Random(seed)
    p, out = 100.0, []
    for _ in range(n):
        p *= 1 + rng.gauss(0, 0.01)
        out.append(p)
    return out


@pytest.mark.parametrize("header", ["close", "BTCUSD", "value"])
def test_level_series_is_refused(tmp_path, header):
    days = _weekdays(1000)
    p = _write(tmp_path, "lv.csv", f"date,{header}\n" +
               "".join(f"{d.isoformat()},{v:.4f}\n" for d, v in zip(days, _random_walk())))
    out = _cli(p, "--trials", "30", "--n-boot", "100")
    assert out.returncode == 2 and ("looks like levels" in out.stderr or "benchmark" in out.stderr)
    out = _cli(p, "--trials", "30", "--n-boot", "100", "--value-col", header)
    assert out.returncode == 2 and "looks like levels" in out.stderr


def test_equity_with_unknown_header_works_with_kind_equity(tmp_path):
    days = _weekdays(1000)
    p = _write(tmp_path, "eq.csv", "date,value\n" +
               "".join(f"{d.isoformat()},{v:.4f}\n" for d, v in zip(days, _random_walk())))
    s = load_csv(p, kind="equity")
    assert s.kind == "equity" and abs(st.mean(s.values)) < 0.01


def test_pandas_index_column_is_ignored(tmp_path):
    rng = random.Random(15)
    days = _weekdays(600)
    lines = [",date," + ",".join(f"v{i}" for i in range(12))]
    for k, d in enumerate(days):
        lines.append(f"{k},{d.isoformat()}," + ",".join(f"{rng.gauss(0, 0.01):.6f}" for _ in range(12)))
    s = load_csv(_write(tmp_path, "pd.csv", "\n".join(lines) + "\n"), kind="wide")
    assert len(s.variants) == 12 and "" not in s.variants
    assert any("index" in n for n in s.notes)


def test_absurd_sharpe_caps_verdict():
    rng = random.Random(16)
    r = run_battery(_series(abs(rng.gauss(0.01, 0.002)) * (1 if i % 2 else 0.9) for i in range(500)),
                    trials=1, n_boot=100)
    assert r.verdict == "CAN'T TELL"
    assert any("far outside" in n for n in r.notes)


def test_date_column_found_by_content(tmp_path):
    rng = random.Random(17)
    days = _weekdays(300)
    p = _write(tmp_path, "fecha.csv", "Fecha;Rendimiento\n" + "".join(
        f"{d.strftime('%d/%m/%Y')};{str(round(rng.gauss(0.0005, 0.01), 6)).replace('.', ',')}\n" for d in days))
    s = load_csv(p)
    assert s.dates == days and s.periods_per_year == 252


def test_irregular_dates_stop_unless_kind_trades(tmp_path):
    import datetime as dt
    rng = random.Random(18)
    t, lines = dt.date(2021, 1, 4), ["exit_date,pnl"]
    for _ in range(250):
        t += dt.timedelta(days=rng.randint(1, 8))
        lines.append(f"{t.isoformat()},{rng.gauss(5, 60):.2f}")
    p = _write(tmp_path, "t.csv", "\n".join(lines) + "\n")
    with pytest.raises(LoadError, match="--kind trades"):
        load_csv(p)
    s = load_csv(p, kind="trades")
    assert s.kind == "trades" and s.unit == "day"


def test_more_date_formats_and_clear_date_error(tmp_path):
    assert parse_date("05/01/24", "dmy").isoformat() == "2024-01-05"
    assert parse_date("20240105").isoformat() == "2024-01-05"
    p = _write(tmp_path, "m.csv", "date,ret\nJan 5 2024,0.01\nJan 6 2024,-0.01\n")
    with pytest.raises(LoadError, match="Could not read the dates"):
        load_csv(p)


@pytest.mark.parametrize("phi", [0.9])
def test_strong_autocorrelation_inflation_matches_theory(phi):
    rng = random.Random(19)
    x, p = [], 0.0
    for _ in range(5000):
        p = phi * p + rng.gauss(0, 1)
        x.append(p)
    f, _, _ = st.variance_inflation(x)
    assert f == pytest.approx((1 + phi) / (1 - phi), rel=0.25)


def test_overlapping_returns_are_deflated():
    rng = random.Random(21)
    z = [rng.gauss(0, 1) for _ in range(3020)]
    x = [sum(z[i:i + 21]) / 21 for i in range(3000)]
    f, _, _ = st.variance_inflation(x)
    assert f > 10                                 # an MA(20) has true inflation ~21


def test_independent_data_is_not_called_correlated():
    hits = 0
    for seed in range(40):
        rng = random.Random(100 + seed)
        r = run_battery(_series(rng.gauss(0.0005, 0.01) for _ in range(1000)), trials=5, n_boot=100)
        hits += any("correlated" in n for n in r.notes)
    assert hits <= 4                              # about 2.5% expected from the 2-standard-error gate


def test_more_clean_errors(tmp_path):
    good = os.path.join(EX, "steady_edge.csv")
    for args in (["--n-boot", "0"], ["--periods-per-year", "0"], ["--periods-per-year", "-5"]):
        out = _cli(good, "--trials", "3", *args)
        assert out.returncode == 2 and out.stderr.startswith("error:") and "Traceback" not in out.stderr
    nul = tmp_path / "nul.csv"
    nul.write_bytes(b"date,return\n2024-01-01,0.1\x00\n")
    latin = tmp_path / "latin.csv"
    latin.write_bytes("date,rendimiento\n2024-01-01,0.1\n2024-01-02,caf\xe9\n".encode("latin-1"))
    for p in (nul, latin):
        out = _cli(str(p), "--trials", "3")
        assert out.returncode == 2 and out.stderr.startswith("error:") and "Traceback" not in out.stderr


def test_single_try_wording():
    rng = random.Random(23)
    r = run_battery(_series(rng.gauss(0, 0.01) for _ in range(500)), trials=1, n_boot=100)
    assert r.verdict == "NOT DISTINGUISHABLE FROM LUCK"
    assert "best of that many" not in r.verdict_plain and "single strategy" in r.verdict_plain



# ---- running totals, signals, small variant files ------------------------------------------------------------------------------

def _two_col(tmp_path, h1, h2, mu2=0.0004, n=300, seed=22):
    rng = random.Random(seed)
    days = _weekdays(n)
    return _write(tmp_path, "two.csv", f"date,{h1},{h2}\n" + "".join(
        f"{d.isoformat()},{rng.gauss(0.001, 0.01):.6f},{rng.gauss(mu2, 0.01):.6f}\n" for d in days))


@pytest.mark.parametrize("h1,h2", [("my_strategy", "spy"), ("estrategia", "indice"), ("a", "b")])
def test_small_wide_file_requires_naming_the_column(tmp_path, h1, h2):
    p = _two_col(tmp_path, h1, h2)
    with pytest.raises(LoadError, match="--value-col"):
        load_csv(p)
    assert load_csv(p, value_col=h1).label == h1
    s = load_csv(p, kind="wide", strategy=h1)
    assert s.label == h1 and s.named_pick is True
    r = run_battery(s, n_boot=100)
    assert r.verdict != "DID NOT FAIL THESE CHECKS"                    # tries not declared
    assert {c.key: c.grade for c in r.checks}["overfitting_pbo"] == "N/A"


def test_benchmark_names_are_flagged_in_several_languages(tmp_path):
    for h in ("buy_hold", "indice", "mercado"):
        notes = load_csv(_two_col(tmp_path, "mine", h), kind="wide", strategy="mine").notes
        assert any("benchmark" in n and h in n for n in notes)


def test_named_pick_is_false_when_the_tool_picks():
    rng = random.Random(24)
    cols = {f"v{i}": [rng.gauss(0, 0.01) for _ in range(300)] for i in range(12)}
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as fh:
        fh.write("date," + ",".join(cols) + "\n")
        for i, d in enumerate(_weekdays(300)):
            fh.write(d.isoformat() + "," + ",".join(f"{cols[c][i]:.6f}" for c in cols) + "\n")
    assert load_csv(fh.name, kind="wide").named_pick is False


def _running_total(n, seed, start_at_zero=True, sd=0.04):
    rng = random.Random(seed)
    tot, out = 0.0, []
    for _ in range(n):
        out.append(tot)
        tot += rng.gauss(0, sd)
    return out if start_at_zero else out[1:]


@pytest.mark.parametrize("seed", range(1, 11))
def test_running_totals_are_refused_even_when_they_cross_zero(seed):
    x = _running_total(120, seed)
    with pytest.raises(ValueError, match="looks like levels"):
        run_battery(Series(x, None, "pnl", "returns", 12.0, unit="month"), trials=20, n_boot=100)


def test_selected_running_total_is_refused(tmp_path):
    import datetime as dt
    def sh(x):
        m = sum(x) / len(x)
        return m / (sum((v - m) ** 2 for v in x) / (len(x) - 1)) ** .5
    rng = random.Random(1)
    best = max(([rng.gauss(0, 0.04) for _ in range(120)] for _ in range(20)), key=sh)
    cum = [0.0]
    for v in best[:-1]:
        cum.append(cum[-1] + v)
    p = _write(tmp_path, "rt.csv", "date,pnl\n" + "".join(
        f"{dt.date(2015 + i // 12, 1 + i % 12, 28).isoformat()},{c:.6f}\n" for i, c in enumerate(cum)))
    out = _cli(p, "--trials", "20", "--n-boot", "100")
    assert out.returncode == 2 and "looks like levels" in out.stderr


def test_stationary_autocorrelated_returns_are_not_refused():
    rng = random.Random(25)
    x, p = [], 0.0
    for _ in range(1000):
        p = 0.9 * p + rng.gauss(0, 0.01)
        x.append(p)
    run_battery(_series(x), trials=20, n_boot=100)         # must not raise


def test_dickey_fuller_5pct_critical_value_by_simulation():
    rng = random.Random(26)
    ts = []
    for _ in range(1500):
        w, x = 0.0, []
        for _ in range(250):
            w += rng.gauss(0, 1)
            x.append(w)
        ts.append(st.dickey_fuller_t(x))
    ts.sort()
    assert -3.0 < ts[int(0.05 * len(ts))] < -2.7              # the constant used is -2.86


def test_signal_column_is_refused_but_r_multiple_trades_are_not(tmp_path):
    rng = random.Random(27)
    sig = [1.0 if rng.random() < 0.7 else -1.0 for _ in range(260)]
    with pytest.raises(ValueError, match="position or a signal"):
        run_battery(Series(sig, None, "signal", "returns", 52.0, unit="week"), trials=1, n_boot=100)
    trades = Series([rng.choice([1.0, -1.0, 0.0]) for _ in range(500)], None, "R", "trades", 252.0)
    run_battery(trades, trials=1, n_boot=100)               # must not raise


def test_slow_drift_raises_the_inflation_factor():
    rng = random.Random(28)
    u, x = 0.0, []
    for _ in range(3000):
        u = 0.99 * u + rng.gauss(0, math.sqrt(0.05 * (1 - 0.99 ** 2)))
        x.append(rng.gauss(0, math.sqrt(0.95)) + u)
    f, rho, _ = st.variance_inflation(x)
    assert abs(rho[0]) < 0.1 and f > 2                        # lag-1 is small, but the swings are caught


def test_exit_date_column_preferred_over_entry(tmp_path):
    rng = random.Random(29)
    days = _weekdays(200)
    lines = ["Fecha entrada,Fecha salida,Ganancia"]
    for d0, d1 in zip(days, days[2:]):
        lines.append(f"{d0.isoformat()},{d1.isoformat()},{rng.gauss(5, 50):.2f}")
    s = load_csv(_write(tmp_path, "es.csv", "\n".join(lines) + "\n"))
    assert s.dates[0] == days[2]



# ---- slow dependence, cash rows, real observations, column handling ------------------------------

def test_slow_dependence_never_gets_an_all_clear(tmp_path):
    # 63-day moving average plus three times as much daily noise: lag-1 is small, the long-run
    # variance is not. With N = 1 such a file cleared the bar in about a quarter of seeds before.
    cleared = 0
    for seed in range(1, 41):
        w, r = 63, random.Random(seed)
        z = [r.gauss(0, 0.01) for _ in range(1000 + w)]
        x = [sum(z[i:i + w]) / w + r.gauss(0, 0.01 / w ** .5 * 3) for i in range(1000)]
        cleared += run_battery(_series(x), trials=1, n_boot=100).verdict == "DID NOT FAIL THESE CHECKS"
    assert cleared <= 2


def test_residual_dependence_is_quiet_on_independent_and_ar1_data():
    rng = random.Random(30)
    iid = [rng.gauss(0, 1) for _ in range(1000)]
    assert st.residual_dependence(iid)[0] < 2.5
    p, ar = 0.0, []
    for _ in range(1000):
        p = 0.7 * p + rng.gauss(0, 1)
        ar.append(p)
    assert st.residual_dependence(ar)[0] < 2.5


def test_cash_rows_in_a_trade_list_are_dropped(tmp_path):
    rng = random.Random(31)
    days = _weekdays(400)
    lines = ["Ticket,Type,Close Time,Profit"]
    for i in range(300):
        lines.append(f"{i},{'buy' if i % 2 else 'sell'},{days[i].isoformat()} 16:00,{rng.gauss(0, 40):.2f}")
        if i % 25 == 0:
            lines.append(f"d{i},balance,{days[i].isoformat()} 17:00,500.00")
    s = load_csv(_write(tmp_path, "mt.csv", "\n".join(lines) + "\n"))
    assert any("cash movement" in n for n in s.notes)
    assert max(s.values) < 500


def test_five_trades_are_too_few(tmp_path):
    p = _write(tmp_path, "five.csv", "exit_date,pnl\n2024-01-05,120\n2024-01-05,60\n2024-02-01,95\n"
                                     "2024-03-08,130\n2024-04-02,110\n")
    out = _cli(p, "--trials", "1", "--kind", "trades")
    assert out.returncode == 2 and "too few" in out.stderr


def test_several_result_columns_stop_unless_named_or_wide(tmp_path):
    rng = random.Random(32)
    days = _weekdays(300)
    head = ",".join(f"pnl_{i}" for i in range(1, 13))
    p = _write(tmp_path, "pw.csv", "date," + head + "\n" + "".join(
        d.isoformat() + "," + ",".join(f"{rng.gauss(0, 1):.4f}" for _ in range(12)) + "\n" for d in days))
    with pytest.raises(LoadError, match="--kind wide"):
        load_csv(p)
    s = load_csv(p, kind="wide")
    assert s.kind == "wide" and len(s.variants) == 12


def test_duplicate_headers_and_inf_cells(tmp_path):
    with pytest.raises(LoadError, match="Duplicate"):
        load_csv(_write(tmp_path, "dup.csv", "date,return,return\n2024-01-01,0.1,0.2\n"))
    rows = "".join(f"{d.isoformat()},{(-1) ** i * 0.01}\n" for i, d in enumerate(_weekdays(60)))
    out = _cli(_write(tmp_path, "inf.csv", "date,return\n2024-12-31,inf\n" + rows), "--trials", "1",
               "--n-boot", "100")
    assert "Traceback" not in out.stderr


def test_two_digit_year_with_dashes_is_ambiguous(tmp_path):
    p = _write(tmp_path, "yy.csv", "date,ret\n20-01-01,0.01\n20-01-02,-0.01\n20-01-03,0.02\n")
    with pytest.raises(LoadError, match="year-month-day"):
        load_csv(p)
    assert parse_date("20-01-03", "ymd").isoformat() == "2020-01-03"


def test_bad_options_are_refused():
    good = os.path.join(EX, "steady_edge.csv")
    for args in (["--block", "0"], ["--top-k", "2"], ["--n-boot", "5"], ["--trials", "0"],
                 ["--periods-per-year", "0.001"], ["--strategy", "x"], ["--kind", "nope"]):
        out = _cli(good, "--trials", "3", "--n-boot", "100", *args)
        assert out.returncode == 2 and out.stderr.startswith("error:"), args


def test_close_date_preferred_over_open_date(tmp_path):
    rng = random.Random(33)
    days = _weekdays(200)
    lines = ["Open Date,Close Date,Profit"] + [f"{a.isoformat()},{b.isoformat()},{rng.gauss(5, 50):.2f}"
                                               for a, b in zip(days, days[3:])]
    assert load_csv(_write(tmp_path, "oc.csv", "\n".join(lines) + "\n")).dates[0] == days[3]


def test_sp500_column_flagged(tmp_path):
    notes = load_csv(_two_col(tmp_path, "my_strategy", "SP500 TR"), kind="wide", strategy="my_strategy").notes
    assert any("benchmark" in n and "SP500 TR" in n for n in notes)
