"""How often is the verdict wrong? Simulate many synthetic worlds.

Most scenarios build N strategies, test the best one (by Sharpe) and declare N tries. In
zero-edge scenarios nothing has an edge, so DID NOT FAIL THESE CHECKS is a false pass. In
"edge" scenarios one strategy (or, for plateaus, all of them) has a real edge. REFUSED counts
files the tool would not analyse. Every world has its own seed, so rows are reproducible and
can run in parallel.

    python3 benchmarks/calibration.py 400 200     # the table in the README (minutes on 8+ cores)

Writes benchmarks/calibration-result.json (read by tools/render_docs.py) and prints a table.
"""
import csv
import datetime as dt
import json
import math
import multiprocessing as mp
import os
import random
import sys
import tempfile
import time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "is-it-luck", "scripts"))

from isitluck.battery import LUCK, SURVIVED, UNSURE, run_battery  # noqa: E402
from isitluck.loader import LoadError, Series, load_csv  # noqa: E402
from isitluck.stats import sharpe  # noqa: E402

VOL = 0.01


def path(rng, days, mu, phi):
    out, prev = [], 0.0
    scale = math.sqrt(1 - phi * phi)          # keep the same marginal volatility
    for _ in range(days):
        prev = phi * prev + rng.gauss(0, VOL * scale)
        out.append(mu + prev)
    return out


def overlapping(rng, days, window):
    """Rolling-window average of independent noise, as with overlapping n-day returns."""
    z = [rng.gauss(0, VOL) for _ in range(days + window)]
    run = sum(z[:window])
    out = []
    for i in range(days):
        out.append(run / window)
        run += z[i + window] - z[i]
    return out


def rare_loss(rng, days):
    """Zero true mean: a small steady gain, and on 0.4% of days a -12.5% loss
    (the shape of option selling, martingale or grid strategies)."""
    p_loss, loss = 0.004, -0.125
    gain = -loss * p_loss / (1 - p_loss)
    return [(loss if rng.random() < p_loss else gain) + rng.gauss(0, 0.002) for _ in range(days)]


def slow_drift(rng, days, phi, share):
    """Zero-mean noise plus a zero-mean AR(1) component with high phi and a small share of the
    variance: slow swings in the mean that look like a temporary edge."""
    se = VOL * math.sqrt(1 - share)
    su = VOL * math.sqrt(share * (1 - phi * phi))
    u, out = 0.0, []
    for _ in range(days):
        u = phi * u + rng.gauss(0, su)
        out.append(rng.gauss(0, se) + u)
    return out


def with_deposits(rng, days, size, every=21):
    """Zero-edge returns of an equity curve that also receives a deposit of `size` of equity
    every `every` days (read as a return when cash flows are not removed)."""
    return [rng.gauss(0, VOL) + (size if (i + 1) % every == 0 else 0.0) for i in range(days)]


def running_total(x):
    out, tot = [], 0.0
    for v in x:
        out.append(tot)
        tot += v
    return out


def signal(rng, n, stay):
    s, out = 1.0, []
    for _ in range(n):
        if rng.random() > stay:
            s = 1.0 if rng.random() < 0.7 else -1.0
        out.append(s)
    return out


def ma_plus_noise(rng, days, window, k):
    """A `window`-day moving average of noise plus independent noise k times its size
    (smoothed or stale marks on top of daily noise)."""
    z = [rng.gauss(0, VOL) for _ in range(days + window)]
    run = sum(z[:window])
    out = []
    for i in range(days):
        out.append(run / window + rng.gauss(0, VOL / math.sqrt(window) * k))
        run += z[i + window] - z[i]
    return out


def mixed_ar(rng, days):
    """Sum of three AR(1) components with phi 0.5, 0.9 and 0.99."""
    parts = [path(rng, days, 0.0, phi) for phi in (0.5, 0.9, 0.99)]
    return [sum(v) / math.sqrt(3) for v in zip(*parts)]


def regime(rng, days, p_switch):
    """Mean of +0.1% or -0.1% a day that switches with probability p_switch (zero on average)."""
    s, out = 1.0, []
    for _ in range(days):
        if rng.random() < p_switch:
            s = -s
        out.append(0.001 * s + rng.gauss(0, VOL))
    return out


def garch(rng, days):
    w, a, b = VOL * VOL * 0.05, 0.08, 0.87
    h, out = VOL * VOL, []
    for _ in range(days):
        e = rng.gauss(0, 1) * math.sqrt(h)
        out.append(e)
        h = w + a * e * e + b * h
    return out


def student_t3(rng, days):
    out = []
    for _ in range(days):
        chi = sum(rng.gauss(0, 1) ** 2 for _ in range(3))
        out.append(rng.gauss(0, 1) / math.sqrt(chi / 3) * VOL / math.sqrt(3))
    return out


def price_walk(rng, n):
    p, out = 100.0, []
    for _ in range(n):
        p *= 1 + rng.gauss(0, 0.05)
        out.append(p)
    return out


def mu_for(sharpe_annual):
    return sharpe_annual / math.sqrt(252) * VOL


def best_of(strategies, label="best", ppy=252.0, unit="day"):
    return Series(max(strategies, key=sharpe), None, label, "returns", ppy, unit=unit)


def wide(rng, n, days, edge, plateau):
    if plateau:  # one real edge, every variant a slightly perturbed copy of it
        base = path(rng, days, mu_for(edge), 0.0)
        cols = {f"v{i}": [b + rng.gauss(0, VOL * 0.1) for b in base] for i in range(n)}
    else:
        cols = {f"v{i}": path(rng, days, mu_for(edge) if (edge and i == 0) else 0.0, 0.0) for i in range(n)}
    pick = max(cols, key=lambda k: sharpe(cols[k]))
    return Series(cols[pick], None, pick, "wide", 252.0, variants=cols)


def noise(days, phi=0.0, mu_first=0.0, n=20):
    return lambda r: best_of([path(r, days, mu_first if i == 0 else 0.0, phi) for i in range(n)])


def sampled(n, vol, ppy, unit, phi=0.0, tries=20):
    """Best of `tries` zero-edge series sampled weekly or monthly (vol per period)."""
    def gen(r):
        cols = []
        for _ in range(tries):
            prev, out = 0.0, []
            for _ in range(n):
                prev = phi * prev + r.gauss(0, vol * math.sqrt(1 - phi * phi))
                out.append(prev)
            cols.append(out)
        return best_of(cols, ppy=ppy, unit=unit)
    return gen


def _dates(n, step):
    d, out = dt.date(2010, 1, 4), []
    while len(out) < n:
        if step == "weekday":
            if d.weekday() < 5:
                out.append(d)
            d += dt.timedelta(days=1)
        else:
            out.append(d)
            d = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 28) if step == "month" else d + dt.timedelta(7)
    return out


def via_reader(kind):
    """Write the best of 20 zero-edge strategies to a CSV the way a user would export it, and load
    it with the file reader (date order, frequency and trade-list rules included)."""
    def gen(r):
        fd, name = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with open(name, "w", newline="") as fh:
                w = csv.writer(fh, delimiter=";" if kind == "monthly-eu" else ",")
                if kind == "benchmark":
                    w.writerow(["date", "strategy", "benchmark_return"])
                    for d in _dates(1000, "weekday"):
                        w.writerow([d.isoformat(), f"{r.gauss(0, VOL):.6f}", f"{r.gauss(mu_for(0.7), VOL):.6f}"])
                elif kind == "euro-qty":
                    best = max(([r.gauss(0, 50) for _ in range(1000)] for _ in range(20)), key=sharpe)
                    w.writerow(["date", "qty", "profit"])
                    for d, v in zip(_dates(1000, "weekday"), best):
                        w.writerow([d.isoformat(), r.choice((1, 2, 3, 4, 5, -1, -2)), f"{v:.2f} €"])
                elif kind == "monthly-eu":
                    best = max(([r.gauss(0, 0.04) for _ in range(120)] for _ in range(20)), key=sharpe)
                    w.writerow(["Fecha", "Rendimiento"])
                    for d, v in zip(_dates(120, "month"), best):
                        w.writerow([d.strftime("%d/%m/%Y"), f"{v:.6f}".replace(".", ",")])
                else:
                    _write_trades(w, r)
            return load_csv(name, kind="trades") if kind == "trades" else load_csv(name)
        finally:
            os.unlink(name)
    return gen


def _write_trades(w, r):
    """400 zero-mean trades (best of 20 by Sharpe) on irregular exit dates."""
    trades = max(([r.gauss(0, 50) for _ in range(400)] for _ in range(20)), key=sharpe)
    w.writerow(["Ticket", "Close Time", "Profit"])
    d = dt.date(2021, 1, 4)
    for i, v in enumerate(trades):
        d += dt.timedelta(days=r.choice((0, 1, 1, 2, 3)))
        w.writerow([i + 1, d.isoformat(), f"{v:.2f}"])


B20 = lambda make: (lambda r: best_of([make(r) for _ in range(20)]))  # noqa: E731
ONE = lambda make: (lambda r: best_of([make(r)]))  # noqa: E731

# label, generator, declared N, slow (use the smaller number of worlds)
SCENARIOS = [
    # independent noise (daily unless the label says otherwise)
    ("noise, iid, 1000 days", noise(1000), 20, False),
    ("noise, iid, 250 days", noise(250), 20, False),
    ("noise, iid, 1000 days, one series", ONE(lambda r: path(r, 1000, 0.0, 0.0)), 1, False),
    ("noise, GARCH(1,1), 1000 days", B20(lambda r: garch(r, 1000)), 20, False),
    ("noise, Student t(3), 1000 days", B20(lambda r: student_t3(r, 1000)), 20, False),
    ("noise, iid, 260 weeks", sampled(260, 0.02, 52.0, "week"), 20, False),
    ("noise, iid, 120 months", sampled(120, 0.04, 12.0, "month"), 20, False),
    ("noise, iid, 60 months, one series", sampled(60, 0.04, 12.0, "month", tries=1), 1, False),
    ("noise, AR(1) 0.5, 120 months", sampled(120, 0.04, 12.0, "month", phi=0.5), 20, False),
    ("CSV through the reader: monthly, dd/mm/yyyy, decimal comma", via_reader("monthly-eu"), 20, False),
    ("CSV through the reader: trade list, irregular exit dates", via_reader("trades"), 20, False),
    # serial dependence
    ("noise, AR(1) 0.3, 1000 days", noise(1000, 0.3), 20, False),
    ("noise, AR(1) 0.5, 1000 days", noise(1000, 0.5), 20, False),
    ("noise, AR(1) 0.7, 1000 days", noise(1000, 0.7), 20, False),
    ("noise, AR(1) 0.9, 1000 days", noise(1000, 0.9), 20, False),
    ("noise, AR(1) 0.95, 1000 days", noise(1000, 0.95), 20, False),
    ("noise, AR(1) 0.99, 1000 days", noise(1000, 0.99), 20, False),
    ("noise, 5-day overlapping, 1000 days", B20(lambda r: overlapping(r, 1000, 5)), 20, False),
    ("noise, 21-day overlapping, 1000 days", B20(lambda r: overlapping(r, 1000, 21)), 20, False),
    ("noise, 63-day overlapping, 1000 days", B20(lambda r: overlapping(r, 1000, 63)), 20, False),
    ("noise, 126-day overlapping, 1000 days", B20(lambda r: overlapping(r, 1000, 126)), 20, False),
    ("noise, 252-day overlapping, 1000 days", B20(lambda r: overlapping(r, 1000, 252)), 20, False),
    ("21-day moving average + equal noise", B20(lambda r: ma_plus_noise(r, 1000, 21, 1)), 20, False),
    ("21-day moving average + 3x noise", B20(lambda r: ma_plus_noise(r, 1000, 21, 3)), 20, False),
    ("63-day moving average + 3x noise", B20(lambda r: ma_plus_noise(r, 1000, 63, 3)), 20, False),
    ("63-day moving average + 6x noise", B20(lambda r: ma_plus_noise(r, 1000, 63, 6)), 20, False),
    ("63-day moving average + 3x noise, one series", ONE(lambda r: ma_plus_noise(r, 1000, 63, 3)), 1, False),
    ("mixed AR(1) 0.5 + 0.9 + 0.99", B20(lambda r: mixed_ar(r, 1000)), 20, False),
    ("mixed AR(1) 0.5 + 0.9 + 0.99, one series", ONE(lambda r: mixed_ar(r, 1000)), 1, False),
    ("slow drift phi 0.99, 1% of variance", B20(lambda r: slow_drift(r, 1000, 0.99, 0.01)), 20, False),
    ("slow drift phi 0.99, 2% of variance", B20(lambda r: slow_drift(r, 1000, 0.99, 0.02)), 20, False),
    ("slow drift phi 0.95, 5% of variance", B20(lambda r: slow_drift(r, 1000, 0.95, 0.05)), 20, False),
    ("slow drift phi 0.90, 5% of variance", B20(lambda r: slow_drift(r, 1000, 0.90, 0.05)), 20, False),
    ("slow drift phi 0.99, 2%, one series", ONE(lambda r: slow_drift(r, 1000, 0.99, 0.02)), 1, False),
    ("mean regimes +-0.1%/day, 0.5% daily switch", B20(lambda r: regime(r, 1000, 0.005)), 20, False),
    ("mean regimes +-0.1%/day, 1% daily switch", B20(lambda r: regime(r, 1000, 0.01)), 20, False),
    ("mean regimes, 0.5% switch, one series", ONE(lambda r: regime(r, 1000, 0.005)), 1, False),
    # shapes no return-based test can see
    ("rare big loss, zero mean, 1000 days", B20(lambda r: rare_loss(r, 1000)), 20, False),
    ("rare big loss, zero mean, 250 days", B20(lambda r: rare_loss(r, 250)), 20, False),
    ("rare big loss, zero mean, 1000 days, one series", ONE(lambda r: rare_loss(r, 1000)), 1, False),
    ("market exposure only (Sharpe 0.84), 4000 days", ONE(lambda r: path(r, 4000, mu_for(0.84), 0.0)), 20, True),
    ("market exposure only (Sharpe 0.84), 4000 days", ONE(lambda r: path(r, 4000, mu_for(0.84), 0.0)), 1, True),
    ("deposits 1% every 21 days, zero edge, one series", ONE(lambda r: with_deposits(r, 1000, 0.01)), 1, False),
    ("deposits 2% every 21 days, zero edge, one series", ONE(lambda r: with_deposits(r, 1000, 0.02)), 1, False),
    ("deposits 1% every 21 days, zero edge", B20(lambda r: with_deposits(r, 1000, 0.01)), 20, False),
    ("deposits 3% every 21 days, zero edge", B20(lambda r: with_deposits(r, 1000, 0.03)), 20, False),
    ("noise, 20 tried but 1 declared", noise(1000), 1, False),
    ("noise, 200 tried but 20 declared", noise(1000, n=200), 20, True),
    ("noise, 1000 tried but 20 declared", noise(1000, n=1000), 20, True),
    # files that are not returns
    ("running total of best of 20, 1000 days",
     lambda r: Series(running_total(max(([r.gauss(0, VOL) for _ in range(1000)] for _ in range(20)), key=sharpe)),
                      None, "pnl", "returns", 252.0), 20, False),
    ("running total of best of 20, 120 months",
     lambda r: Series(running_total(max(([r.gauss(0, 0.04) for _ in range(120)] for _ in range(20)), key=sharpe)),
                      None, "pnl", "returns", 12.0, unit="month"), 20, False),
    ("running total of best of 20, 260 weeks",
     lambda r: Series(running_total(max(([r.gauss(0, 0.02) for _ in range(260)] for _ in range(20)), key=sharpe)),
                      None, "pnl", "returns", 52.0, unit="week"), 20, False),
    ("price column (random walk), 60 months",
     lambda r: Series(price_walk(r, 60), None, "close", "returns", 12.0, unit="month"), 1, False),
    ("position column 0/100, 260 weeks",
     lambda r: Series([100.0 * (v > 0) for v in signal(r, 260, 0.9)], None, "position", "returns", 52.0,
                      unit="week"), 1, False),
    ("position column 0/0.5/1, 260 weeks",
     lambda r: Series([r.choice((0.5, 1.0)) * (v > 0) for v in signal(r, 260, 0.9)], None, "position", "returns",
                      52.0, unit="week"), 1, False),
    ("CSV through the reader: strategy next to a benchmark column", via_reader("benchmark"), 1, False),
    ("CSV through the reader: P&L in euros next to a quantity column", via_reader("euro-qty"), 20, False),
    ("+1/-1 position column, 260 weeks",
     lambda r: Series(signal(r, 260, 0.9), None, "signal", "returns", 52.0, unit="week"), 1, False),
    # real edges (power)
    ("edge 1.5, iid, 1000 days", noise(1000, mu_first=mu_for(1.5)), 20, False),
    ("edge 1.5, AR(1) 0.3, 1000 days", noise(1000, 0.3, mu_for(1.5)), 20, False),
    ("edge 2.0 among 100, iid, 1000 days", noise(1000, mu_first=mu_for(2.0), n=100), 100, False),
    ("edge 1.0, one series, 1000 days", ONE(lambda r: path(r, 1000, mu_for(1.0), 0.0)), 1, False),
    # variants files
    ("variants file: noise, 20 variants", lambda r: wide(r, 20, 1000, 0.0, False), 20, True),
    ("variants file: plateau of edge 2.5", lambda r: wide(r, 20, 1000, 2.5, True), 20, True),
]


POWER = ("edge ", "variants file: plateau")
KEYS = {SURVIVED: "passed", UNSURE: "cant_tell", LUCK: "luck"}


def zero_edge(label):
    return not label.startswith(POWER)


def _world(job):
    i, k = job
    label, gen, n, _ = SCENARIOS[i]
    rng = random.Random(1_000_003 * (100 + i) + k)
    try:
        return i, KEYS[run_battery(gen(rng), trials=n, n_boot=100, seed=k).verdict]
    except (ValueError, LoadError):
        return i, "refused"


def main():
    worlds = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    slow_worlds = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    jobs = [(i, k) for i, s in enumerate(SCENARIOS) for k in range(slow_worlds if s[3] else worlds)]
    t0 = time.time()
    counts = [Counter() for _ in SCENARIOS]
    with mp.Pool() as pool:
        for i, key in pool.imap_unordered(_world, jobs, chunksize=8):
            counts[i][key] += 1
    rows = []
    print(f"{'scenario':<62} {'N':>4} {'worlds':>6} {'PASSED':>7} {'CANT':>6} {'LUCK':>6} {'REFUSED':>8}")
    for (label, _, n, _), c in zip(SCENARIOS, counts):
        w = sum(c.values())
        rates = {k: c[k] / w for k in ("passed", "cant_tell", "luck", "refused")}
        rows.append({"label": label, "trials": n, "worlds": w, "zero_edge": zero_edge(label), **rates})
        print(f"{label:<62} {n:>4} {w:>6} {rates['passed']:>7.1%} {rates['cant_tell']:>6.1%} "
              f"{rates['luck']:>6.1%} {rates['refused']:>8.1%}")
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calibration-result.json")
    with open(out, "w") as fh:
        json.dump({"worlds": worlds, "slow_worlds": slow_worlds, "rows": rows}, fh, indent=1)
        fh.write("\n")
    print(f"[{time.time() - t0:.0f}s] wrote {out}")


if __name__ == "__main__":
    main()
