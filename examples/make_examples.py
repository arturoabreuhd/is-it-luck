"""Generate the example CSVs. Every number is synthetic (seeded random draws).

    python3 examples/make_examples.py
"""
import csv
import datetime as dt
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))


def weekdays(start, n):
    d, out = start, []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def noise_variants(path, n_days=1500, n_var=50, seed=1):
    """50 variants with zero true edge sharing a common market factor."""
    rng = random.Random(seed)
    days = weekdays(dt.date(2019, 1, 1), n_days)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date"] + [f"variant_{i:02d}" for i in range(1, n_var + 1)])
        for d in days:
            common = rng.gauss(0, 0.006)
            w.writerow([d.isoformat()] + [f"{0.5 * common + rng.gauss(0, 0.008):.6f}" for _ in range(n_var)])


def real_edge(path, n_days=1500, annual_sharpe=1.6, seed=2):
    """One strategy with a genuine, steady edge (true annual Sharpe ~1.6)."""
    rng = random.Random(seed)
    vol = 0.01
    mu = annual_sharpe / math.sqrt(252) * vol
    days = weekdays(dt.date(2019, 1, 1), n_days)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "return"])
        for d in days:
            w.writerow([d.isoformat(), f"{rng.gauss(mu, vol):.6f}"])


def lucky_trades(path, seed=3):
    """A trade list (entry/exit rows, like a platform export) where a few
    outsized winners carry everything; the typical trade loses a little."""
    rng = random.Random(seed)
    t = dt.datetime(2022, 1, 3, 9, 30)
    rows, cum = [], 0.0
    jackpots = {37, 141, 260}
    for i in range(1, 321):
        t += dt.timedelta(hours=rng.randint(20, 80))
        exit_t = t + dt.timedelta(hours=rng.randint(1, 30))
        pnl = rng.gauss(-6, 40)
        if i in jackpots:
            pnl = rng.uniform(1500, 2200)
        cum += pnl
        rows.append([i, "Entry long", "signal", t.strftime("%Y-%m-%d %H:%M"), "", ""])
        rows.append([i, "Exit long", "signal", exit_t.strftime("%Y-%m-%d %H:%M"),
                     f"{pnl:.2f}", f"{cum:.2f}"])
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Trade #", "Type", "Signal", "Date/Time", "Profit USD", "Cum. Profit USD"])
        w.writerows(rows)


if __name__ == "__main__":
    noise_variants(os.path.join(HERE, "noise_50_variants.csv"))
    real_edge(os.path.join(HERE, "steady_edge.csv"))
    lucky_trades(os.path.join(HERE, "lucky_trades.csv"))
    print("wrote examples/noise_50_variants.csv, steady_edge.csv, lucky_trades.csv")
