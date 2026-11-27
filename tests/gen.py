"""Generated inputs for tests/test_claims.py.

Every claim test draws its files from here instead of a few hand-picked values, so a claim is
checked across shapes: frequencies, date styles, delimiters, decimal styles, column names, kinds,
lengths, edges and option combinations. Everything is seeded.
"""
import csv
import datetime as dt
import io
import math
import os
import random
from contextlib import redirect_stderr, redirect_stdout

FREQS = {  # name -> (periods per year, step)
    "weekdays": 252.0, "calendar": 365.0, "weekly": 52.0, "monthly": 12.0, "quarterly": 4.0,
}
RESULT_NAMES = ["return", "returns", "pnl", "P&L", "Profit", "net_pnl", "Net P&L", "daily_return",
                "Strategy Return", "profit usd", "ret", "R"]
EQUITY_NAMES = ["equity", "balance", "NAV", "account_value", "Portfolio Value"]
CUMULATIVE_NAMES = ["cum_pnl", "Cumulative P&L", "running_total", "pnl acumulado", "cumret",
                    "Accumulated Profit", "Kumulierter Gewinn"]
DATE_NAMES = ["date", "Date", "DATE", "datetime", "timestamp", "exit_date", "Close Time", "Fecha", "Datum"]
CASH_TYPES = ["balance", "Deposit", "withdrawal", "Withdraw", "Transfer", "depósito", "retiro", "Saldo"]
AMBIGUOUS_TYPES = ["credit", "Bonus", "FUNDING", "adjustment", "Correction"]
BENCH_NAMES = ["benchmark_return", "spy_return", "SPY P&L", "market_return", "buy_and_hold_return", "BTC",
               "SP500 TR", "indice", "Asset Return", "Nasdaq", "passive"]
STRATEGY_NAMES = ["strategy", "my_strategy", "Estrategia", "system", "strat_a"]
COST_NAMES = ["Commission", "Fee", "fees", "Swap", "Funding", "Taxes", "Slippage"]


def dates(rng, n, freq, start=None):
    d = start or dt.date(2005 + rng.randrange(15), 1 + rng.randrange(12), 1 + rng.randrange(28))
    out = []
    while len(out) < n:
        if freq == "weekdays":
            if d.weekday() < 5:
                out.append(d)
            d += dt.timedelta(days=1)
        elif freq == "calendar":
            out.append(d)
            d += dt.timedelta(days=1)
        elif freq == "weekly":
            out.append(d)
            d += dt.timedelta(days=7)
        else:
            out.append(d)
            months = 1 if freq == "monthly" else 3
            m = d.month - 1 + months
            d = dt.date(d.year + m // 12, m % 12 + 1, min(d.day, 28))
    return out


def fmt_date(d, style):
    if style == "iso":
        return d.isoformat()
    if style == "iso-time":
        return d.isoformat() + " 16:00:00"
    if style == "compact":
        return d.strftime("%Y%m%d")
    if style == "dmy":
        return d.strftime("%d/%m/%Y")
    if style == "mdy":
        return d.strftime("%m/%d/%Y")
    if style == "dmy-dot":
        return d.strftime("%d.%m.%Y")
    if style == "epoch":
        return str(int(dt.datetime(d.year, d.month, d.day, 12, tzinfo=dt.timezone.utc).timestamp()))
    raise ValueError(style)


def settles(ds, style):
    """True when some date settles the day/month order for an a/b/yyyy style."""
    if style not in ("dmy", "mdy", "dmy-dot"):
        return True
    return any(d.day > 12 for d in ds)


def returns(rng, n, sharpe_annual=0.0, ppy=252.0, phi=0.0, vol=0.01, zero_share=0.0):
    mu = sharpe_annual / math.sqrt(ppy) * vol
    prev, out = 0.0, []
    for _ in range(n):
        prev = phi * prev + rng.gauss(0, vol * math.sqrt(1 - phi * phi))
        v = mu + prev
        out.append(0.0 if rng.random() < zero_share else v)
    return out


def number(v, decimal_comma=False, digits=6):
    s = f"{v:.{digits}f}"
    return s.replace(".", ",") if decimal_comma else s


def write(path, header, rows, delim=","):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter=delim)
        w.writerow(header)
        w.writerows(rows)
    return path


def returns_file(rng, folder, i, n=None, freq=None, style=None, name=None, sharpe=None, phi=None,
                 decimal_comma=None, index_col=None):
    """A valid returns-per-period file and its truth."""
    freq = freq or rng.choice(list(FREQS))
    n = n or rng.randrange(60, 700 if freq in ("weekdays", "calendar") else 200)
    style = style or rng.choice(["iso", "iso-time", "compact", "dmy", "mdy", "dmy-dot", "epoch"])
    ds = dates(rng, n, freq)
    while not settles(ds, style):
        ds = dates(rng, n, freq)
    ppy = FREQS[freq]
    if freq == "weekdays" and style == "epoch":
        pass
    sh = rng.choice([0.0, 0.0, 1.0, 2.5, 4.0]) if sharpe is None else sharpe
    vals = returns(rng, n, sh, ppy, phi if phi is not None else rng.choice([0.0, 0.0, 0.3]),
                   vol=0.01 * math.sqrt(252 / ppy))
    dc = rng.random() < 0.3 if decimal_comma is None else decimal_comma
    delim = ";" if dc else rng.choice([",", ",", "\t", ";"])
    col = name or rng.choice(RESULT_NAMES)
    dname = rng.choice(DATE_NAMES if style != "epoch" else ["date", "timestamp", "Date"])
    header = [dname, col]
    rows = [[fmt_date(d, style), number(v, dc)] for d, v in zip(ds, vals)]
    idx = rng.random() < 0.2 if index_col is None else index_col
    if idx:
        header = [""] + header
        rows = [[str(k)] + r for k, r in enumerate(rows)]
    path = write(os.path.join(folder, f"r{i}.csv"), header, rows, delim)
    return path, {"kind": "returns", "n": n, "ppy": ppy, "dates": ds, "values": vals, "col": col,
                  "style": style, "freq": freq}


def trades_file(rng, folder, i, n_trades=None, edge=None, with_type=None, cash=0):
    """A trade list (exit date + P&L), optionally a platform export with Type rows."""
    n_trades = n_trades or rng.randrange(60, 500)
    d = dt.date(2015 + rng.randrange(8), 1 + rng.randrange(12), 1 + rng.randrange(28))
    mu = (rng.choice([0.0, 5.0, 20.0]) if edge is None else edge)
    typ = rng.random() < 0.5 if with_type is None else with_type
    rows, total = [], 0.0
    header = ["Trade #", "Type", "Date/Time", "Profit"] if typ else ["exit_date", "pnl"]
    for k in range(n_trades):
        d += dt.timedelta(days=rng.choice([0, 1, 1, 2, 3, 5]))
        v = rng.gauss(mu, 60)
        total += v
        if typ:
            rows.append([k + 1, "Entry long", (d - dt.timedelta(days=1)).isoformat(), ""])
            rows.append([k + 1, "Exit long", d.isoformat(), f"{v:.2f}"])
        else:
            rows.append([d.isoformat(), f"{v:.2f}"])
    for c in range(cash):
        rows.insert(rng.randrange(len(rows) + 1),
                    [0, rng.choice(CASH_TYPES), d.isoformat(), f"{rng.uniform(100, 5000):.2f}"])
    path = write(os.path.join(folder, f"t{i}.csv"), header, rows)
    return path, {"kind": "trades", "n_trades": n_trades, "total": total, "typed": typ}


def equity_file(rng, folder, i, n=None, name=None, nonpositive=False):
    n = n or rng.randrange(80, 600)
    ds = dates(rng, n, "weekdays")
    e, rows = 10000.0, []
    for d in ds:
        e *= 1 + rng.gauss(0.0004, 0.01)
        rows.append([d.isoformat(), f"{e:.2f}"])
    if nonpositive:
        rows[rng.randrange(1, n)][1] = rng.choice(["0", "-15.5"])
    path = write(os.path.join(folder, f"e{i}.csv"), ["date", name or rng.choice(EQUITY_NAMES)], rows)
    return path, {"kind": "equity", "n": n - 1}


def wide_file(rng, folder, i, n_var=None, n=None, prefix=None):
    n_var = n_var or rng.randrange(10, 30)
    n = n or rng.randrange(150, 500)
    ds = dates(rng, n, "weekdays")
    prefix = prefix or rng.choice(["v", "variant_", "p", "param_"])
    cols = [returns(rng, n, rng.choice([0.0, 0.0, 2.0])) for _ in range(n_var)]
    header = ["date"] + [f"{prefix}{k}" for k in range(n_var)]
    rows = [[d.isoformat()] + [number(c[t]) for c in cols] for t, d in enumerate(ds)]
    path = write(os.path.join(folder, f"w{i}.csv"), header, rows)
    return path, {"kind": "wide", "n_var": n_var, "n": n}


def any_valid_file(rng, folder, i):
    """(path, truth, extra CLI args) for a file the tool should read."""
    pick = rng.random()
    if pick < 0.45:
        p, t = returns_file(rng, folder, i)
        return p, t, []
    if pick < 0.7:
        p, t = trades_file(rng, folder, i)
        return p, t, [] if t["typed"] else ["--kind", "trades"]
    if pick < 0.85:
        p, t = equity_file(rng, folder, i)
        return p, t, []
    p, t = wide_file(rng, folder, i)
    return p, t, ["--kind", "wide"]


def garbage_file(rng, folder, i):
    """Files that are not valid backtests, in many ways."""
    path = os.path.join(folder, f"g{i}.csv")
    kind = rng.randrange(14)
    if kind == 0:
        data = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 400)))
        with open(path, "wb") as fh:
            fh.write(data)
        return path
    if kind == 1:
        text = ""
    elif kind == 2:
        text = "date,return\n"
    elif kind == 3:
        text = "date,return\n" + "".join(f"2024-01-{d:02d},{rng.gauss(0, 1)}\n" for d in range(1, 20))
    elif kind == 4:  # random cells
        text = "\n".join(",".join(rng.choice(["", "x", "1", "-", "nan", "inf", "1e999", "2024-13-45", "(5)",
                                              "1,5", "$3", "12%", "  ", "\"", "0"])
                                  for _ in range(rng.randrange(1, 6))) for _ in range(rng.randrange(1, 80)))
    elif kind == 5:  # ragged rows
        text = "date,pnl,x\n" + "\n".join(",".join(str(rng.gauss(0, 1)) for _ in range(rng.randrange(0, 6)))
                                           for _ in range(100))
    elif kind == 6:  # constant
        text = "date,return\n" + "".join(f"{d.isoformat()},0.01\n" for d in dates(rng, 100, "weekdays"))
    elif kind == 7:  # dates only
        text = "date\n" + "".join(f"{d.isoformat()}\n" for d in dates(rng, 100, "weekdays"))
    elif kind == 8:  # unparseable dates
        text = "date,return\n" + "".join(f"day {k},{rng.gauss(0, 1)}\n" for k in range(100))
    elif kind == 9:  # header only words
        text = "name,comment\n" + "".join("a,b\n" for _ in range(50))
    elif kind == 10:  # huge numbers
        text = "date,return\n" + "".join(f"{d.isoformat()},{rng.choice(['1e300', '-1e300', '1e-300'])}\n"
                                         for d in dates(rng, 100, "weekdays"))
    elif kind == 11:  # one row repeated date
        text = "date,return\n" + "".join(f"2024-01-02,{rng.gauss(0, 1)}\n" for _ in range(100))
    elif kind == 12:  # quotes and delimiters mixed
        text = "\"date\";\"return\"\n" + "".join(f"\"{d.isoformat()}\",{rng.gauss(0, 1)};x\n"
                                                for d in dates(rng, 60, "weekdays"))
    else:  # NUL inside text
        text = "date,return\n2024-01-02,0.1\x00\n2024-01-03,0.2\n"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return path


def random_options(rng):
    pool = [["--trials", str(rng.choice([-3, 0, 1, 5, 20, 10 ** 6]))], ["--kind", rng.choice(["auto", "returns",
            "trades", "equity", "wide", "bogus"])], ["--value-col", rng.choice(["return", "nope", ""])],
            ["--date-col", rng.choice(["date", "nope"])], ["--date-format", rng.choice(["dmy", "mdy", "ymd", "x"])],
            ["--periods-per-year", rng.choice(["0", "12", "-1", "nan", "1e9", "abc"])],
            ["--strategy", "v1"], ["--equity-as-pnl"], ["--n-boot", rng.choice(["0", "100", "-5"])],
            ["--seed", rng.choice(["1", "x"])], ["--json"], ["--bogus"]]
    out = []
    for _ in range(rng.randrange(0, 4)):
        out += rng.choice(pool)
    return out


def run_cli(args):
    """Run the CLI in-process. Returns (exit code, stdout, stderr)."""
    from isitluck.cli import main
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = main(list(args))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
    return code, out.getvalue(), err.getvalue()
