"""The battery: four checks that vote, two shown for information, and a verdict.

Thresholds live in ``THRESHOLDS``. DSR >= 0.95 and the 5% family-wise level are
the conventional choices of the cited papers; the rest are this tool's own
judgment calls (see the README). Changing one is a new version of the tool.

The verdict is asymmetric. Only the negative answer is a strong statement:

* NOT DISTINGUISHABLE FROM LUCK - a luck check fails (deflated Sharpe < 0.5 or
  t-stat below the single-test 5% level), or neither luck check passes. The
  result is within what the best of N tries with no edge shows.
* DID NOT FAIL THESE CHECKS - both luck checks pass, neither robustness check
  (best periods, halves) fails, at most one warns, --trials was given, the
  Sharpe is plausible and no slow dependence was detected. It says only that;
  every report also lists what was not tested.
* CAN'T TELL - everything else.

The overfitting test (CSCV / PBO) and the bootstrap range are shown and do not vote.

Serial correlation: t-stat and deflated Sharpe use an effective number of
periods T / f, where f is the long-run variance inflation of the mean (AR(1)
prewhitening + Newey-West Bartlett + variance ratios), floored at 1.

Guards: a series that looks like levels (lag-1 > 0.9 with no change of sign, or
lag-1 > 0.5 with a unit root by Dickey-Fuller) is refused, and so is a column holding 10 distinct
values or fewer (a position or signal) outside trade lists.
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, field, replace
from typing import Dict, List, Optional

from . import stats as st
from .loader import Series
from .pbo import cscv_pbo

THRESHOLDS = {
    "family_alpha": 0.05,          # family-wise error rate across all variants tried (convention)
    "dsr_pass": 0.95,              # deflated Sharpe (convention in Bailey & Lopez de Prado)
    "dsr_warn": 0.50,              # own choice
    "pbo_min_variants": 10,        # own choice: below this PBO is not shown
    "top_k_max": 5,                # best periods removed: about 1 per 300, at most 5
    "top_k_per": 300,
    "top_k_sharpe_keep": 0.5,      # own choice: PASS if Sharpe without them keeps >= half
    "boot_ci": 0.90,               # two-sided bootstrap interval (display only)
    "warn_t": 1.645,               # one-sided 5% for a single test
    "level_lag1": 0.9,             # lag-1 above this and no change of sign: levels (a price)
    "unit_root_lag1": 0.5,         # lag-1 above this and a unit root (Dickey-Fuller): a running total
    "absurd_annual_sharpe": 10.0,  # above this the verdict is capped at CAN'T TELL
    "dependence_z": 2.5,           # own choice: residual variance-ratio z above this caps the verdict
    "min_nonzero_periods": 30,     # periods with a result (trades or non-zero returns)
    "min_trades_warning": 100,     # own choice: fewer trades get a warning (does not change the verdict)
    "max_signal_values": 10,       # own choice: outside trade lists, this many distinct values or fewer is a signal
}

PASS, WARN, FAIL, NA, INFO = "PASS", "WARN", "FAIL", "N/A", "INFO"
CORE = ("deflated_sharpe", "multiple_testing")
ROBUST = ("top_days", "halves")

LUCK = "NOT DISTINGUISHABLE FROM LUCK"
UNSURE = "CAN'T TELL"
SURVIVED = "DID NOT FAIL THESE CHECKS"
VERDICTS = (LUCK, UNSURE, SURVIVED)   # from strongest negative to the weak positive

NOT_TESTED = [
    "How the backtest was built: rules, code, costs, slippage, fills, look-ahead or survivorship. "
    "The tool only sees the results.",
    "Tries you did not count. N is your number; a smaller N makes every luck check kinder.",
    "Losses that are not in this history. Strategies that win small and lose rarely but big "
    "(option selling, martingale, grid) look good until the loss comes.",
    "Whether it beats the market. The null is a zero mean, so plain market exposure counts as an edge; "
    "give strategy minus benchmark to test that.",
    "Slow swings or regimes in the mean. Over one history they cannot be told from an edge that "
    "existed in that period.",
    "Deposits or withdrawals inside an equity curve. They are read as returns.",
    "The future. One history is not out-of-sample evidence.",
]


@dataclass
class Check:
    key: str
    title: str
    grade: str
    headline: str
    plain: str
    details: Dict[str, object] = field(default_factory=dict)


@dataclass
class Report:
    label: str
    n_obs: int
    unit: str
    start: Optional[str]
    end: Optional[str]
    periods_per_year: float
    trials: int
    trials_declared: bool
    annual_sharpe: float
    annual_mean: float
    total: float
    serial: Dict[str, object]
    verdict: str
    verdict_plain: str
    checks: List[Check]
    notes: List[str]
    not_tested: List[str]
    n_trades: Optional[int] = None
    min_track_record: Optional[Dict[str, object]] = None
    holdout: Optional[Dict[str, object]] = None

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _ann(sr: float, ppy: float) -> float:
    return sr * math.sqrt(ppy)


def _tries(n: int) -> str:
    return f"{n} {'try' if n == 1 else 'tries'}"


def _plural(unit: str, n: int = 2) -> str:
    return unit if n == 1 else unit + "s"


def check_deflated_sharpe(x, ppy, trials, variants, t_eff, unit) -> Check:
    sr = st.sharpe(x)
    sk, ku = st.skew_kurt(x)
    null_var = 1.0 / max(1.0, t_eff - 1)
    var_sr, measured = null_var, False
    source = "null: each try is pure noise of the same length"
    if variants and len(variants) >= THRESHOLDS["pbo_min_variants"]:
        mv = st.std([st.sharpe(v) for v in variants.values()]) ** 2
        if mv > null_var:
            var_sr, measured = mv, True
            source = f"measured across the {len(variants)} variants in your file (wider than pure noise)"
        else:
            source = (f"null: the {len(variants)} variants in your file spread less than pure noise, "
                      "so the noise spread is kept")
    n_int = max(2, int(round(t_eff)))
    dsr, sr0 = st.deflated_sharpe(sr, n_int, sk, ku, trials, var_sr)
    grade = PASS if dsr >= THRESHOLDS["dsr_pass"] else WARN if dsr >= THRESHOLDS["dsr_warn"] else FAIL
    luck_bar = _ann(sr0, ppy)
    if trials == 1:
        plain = (f"With a single try there is no selection to deflate; this is the probabilistic Sharpe. "
                 f"Confidence that the Sharpe ({_ann(sr, ppy):.2f}) is above zero: {dsr:.0%}.")
    else:
        plain = (f"The best of {trials} strategies with no edge would show an annual Sharpe of about "
                 f"{luck_bar:.2f} on this much history. Yours is {_ann(sr, ppy):.2f}. Confidence "
                 f"(deflated Sharpe) that yours is more than that luck effect: {dsr:.0%}.")
    return Check("deflated_sharpe", f"Deflated Sharpe ({_tries(trials)})", grade,
                 f"DSR {dsr:.2f} (pass >= {THRESHOLDS['dsr_pass']})", plain,
                 {"dsr": dsr, "luck_bar_annual_sharpe": luck_bar, "skew": sk, "kurtosis": ku,
                  "variance_source": source, "effective_periods": t_eff})


def check_multiple_testing(x, ppy, trials, t_eff) -> Check:
    sr = st.sharpe(x)
    tstat = sr * math.sqrt(t_eff)
    p = 1 - st.norm_cdf(tstat)
    alpha = THRESHOLDS["family_alpha"] / trials
    t_needed = st.norm_ppf(1 - alpha)
    p_adj = min(1.0, p * trials)
    t_adj = max(0.0, st.norm_ppf(1 - p_adj)) if p_adj < 1 else 0.0
    hc_sr = _ann(t_adj / math.sqrt(t_eff), ppy) if sr > 0 else _ann(sr, ppy)
    haircut = 1 - hc_sr / _ann(sr, ppy) if sr > 0 else float("nan")
    grade = PASS if tstat >= t_needed else WARN if tstat >= THRESHOLDS["warn_t"] else FAIL
    if trials == 1:
        plain = (f"For a single test, the one-sided 5% level is t = {t_needed:.2f}; yours is {tstat:.2f}.")
    else:
        plain = (f"With {trials} tries, a result needs t = {t_needed:.2f} to keep the chance of any false "
                 f"find among them under {THRESHOLDS['family_alpha']:.0%} (Bonferroni, one-sided); "
                 f"yours is {tstat:.2f}.")
        if sr > 0:
            plain += f" Sharpe after this haircut: {_ann(sr, ppy):.2f} -> {hc_sr:.2f}."
    return Check("multiple_testing", f"Multiple-testing bar ({_tries(trials)})", grade,
                 f"t {tstat:.2f} vs needed {t_needed:.2f}", plain,
                 {"t_stat": tstat, "t_needed": t_needed, "p_single": p, "p_bonferroni": p_adj,
                  "haircut_annual_sharpe": hc_sr, "haircut_share": haircut})


def check_pbo(variants, n_blocks, ppy, named_pick) -> Check:
    title = "Overfitting of the selection (CSCV / PBO)"
    need = THRESHOLDS["pbo_min_variants"]
    if not variants:
        return Check("overfitting_pbo", title, NA, "needs every variant's returns",
                     "Not run: this test needs the returns of every variant you tried, side by side "
                     "(one column each, --kind wide). It would not vote anyway.")
    if len(variants) < need:
        return Check("overfitting_pbo", title, NA, f"needs >= {need} variants",
                     f"Not run: {len(variants)} variants are too few for the ranks to mean anything "
                     f"(at least {need} are needed).")
    try:
        r = cscv_pbo(variants, n_blocks)
    except ValueError as exc:
        return Check("overfitting_pbo", title, NA, str(exc), f"Not run: {exc}")
    pbo = r["pbo"]
    oos = _ann(r["median_oos_sharpe_of_pick"], ppy)
    loss = r["share_oos_loss"]
    plain = (f"Across {r['n_splits']:,} ways of splitting the history in two, the variant that looked best "
             f"in one half ranked at or below the median of the other half {pbo:.0%} of the time. "
             f"Out of sample, that pick had a median annual Sharpe of {oos:.2f} and lost money in "
             f"{loss:.0%} of splits. This grades the choice among your variants, not the strategy: "
             "near-identical variants score about 50%. Shown for information; it does not vote.")
    if named_pick:
        plain += " (It measures the pick-the-best procedure, not the column you named.)"
    return Check("overfitting_pbo", f"{title}, {r['n_variants']} variants", INFO,
                 f"PBO {pbo:.2f}", plain, dict(r, median_oos_annual_sharpe_of_pick=oos))


def default_top_k(n: int) -> int:
    return int(min(THRESHOLDS["top_k_max"], max(1, round(n / THRESHOLDS["top_k_per"]))))


def check_top_days(x, ppy, k, unit) -> Check:
    total = sum(x)
    srt = sorted(x, reverse=True)
    top = srt[:k]
    rest = srt[k:]
    sr_all = _ann(st.sharpe(x), ppy)
    sr_rest = _ann(st.sharpe(rest), ppy) if len(rest) > 2 else float("nan")
    share = sum(top) / total if total > 0 else float("nan")
    if sum(rest) <= 0:
        grade = FAIL
    elif sr_all > 0 and sr_rest >= THRESHOLDS["top_k_sharpe_keep"] * sr_all:
        grade = PASS
    else:
        grade = WARN
    word = _plural(unit, k)
    plain = f"Your {k} best {word} out of {len(x):,}"
    plain += (f" made {share:.0%} of the total." if total > 0 else f" summed to {sum(top):.4g}.")
    plain += f" Without them the total is {sum(rest):.4g} and the annual Sharpe {sr_rest:.2f} (was {sr_all:.2f})."
    return Check("top_days", f"Without the {k} best {word}", grade,
                 f"Sharpe {sr_all:.2f} -> {sr_rest:.2f}", plain,
                 {"k": k, "total": total, "total_without": sum(rest), "share_from_top": share,
                  "annual_sharpe_without": sr_rest, "top_values": top})


def check_halves(x, ppy, dates) -> Check:
    h = len(x) // 2
    a, b = x[:h], x[h:]
    sa, sb = _ann(st.sharpe(a), ppy), _ann(st.sharpe(b), ppy)
    pos = (st.mean(a) > 0) + (st.mean(b) > 0)
    grade = PASS if pos == 2 else WARN if pos == 1 else FAIL
    when = f" (split at {dates[h].isoformat()})" if dates else ""
    plain = f"First half annual Sharpe {sa:.2f}, second half {sb:.2f}{when}."
    if pos == 1:
        plain += " One half lost money: the result rests on one stretch of time."
    return Check("halves", "Two halves", grade, f"{sa:.2f} | {sb:.2f}", plain,
                 {"first_half_annual_sharpe": sa, "second_half_annual_sharpe": sb,
                  "split_index": h, "split_date": dates[h].isoformat() if dates else None})


def bootstrap(x, ppy, n_boot, block, seed) -> Dict[str, float]:
    rng = random.Random(seed)
    t = len(x)
    block = max(1, int(block))
    means, srs = [], []
    for _ in range(n_boot):
        if block == 1:
            sample = [x[rng.randrange(t)] for _ in range(t)]
        else:  # circular block bootstrap keeps streaks together
            sample = []
            while len(sample) < t:
                s0 = rng.randrange(t)
                sample.extend(x[(s0 + i) % t] for i in range(block))
            sample = sample[:t]
        means.append(st.mean(sample) * ppy)
        srs.append(_ann(st.sharpe(sample), ppy))
    means.sort()
    srs.sort()
    lo = (1 - THRESHOLDS["boot_ci"]) / 2
    return {"mean_lo": st.percentile(means, lo), "mean_hi": st.percentile(means, 1 - lo),
            "sharpe_lo": st.percentile(srs, lo), "sharpe_hi": st.percentile(srs, 1 - lo),
            "p_mean_positive": sum(1 for m in means if m > 0) / n_boot}


def check_bootstrap(x, ppy, n_boot, block, seed, unit, auto_block) -> Check:
    r = bootstrap(x, ppy, n_boot, block, seed)
    ci = f"{THRESHOLDS['boot_ci']:.0%}"
    by = unit if block == 1 else f"block of {block} {_plural(unit)}"
    plain = (f"Resampling your history {n_boot:,} times (by {by}): {ci} range of the annual Sharpe "
             f"{r['sharpe_lo']:.2f} to {r['sharpe_hi']:.2f}; the average {unit} made money in "
             f"{r['p_mean_positive']:.0%} of resamples. Shown for the range only: it ignores how many "
             "variants you tried and does not count toward the verdict.")
    if auto_block:
        plain += f" Blocks were used because consecutive {_plural(unit)} are correlated."
    return Check("bootstrap", f"Bootstrap by {by} ({ci} range)", INFO,
                 f"Sharpe {r['sharpe_lo']:.2f} to {r['sharpe_hi']:.2f}", plain,
                 dict(r, n_boot=n_boot, block=block, seed=seed))


def looks_like_levels(x, lag1: float) -> bool:
    """A price, an equity curve or a running total rather than returns per period. Two shapes:
    lag-1 above 0.9 with no change of sign (a price), or lag-1 above 0.5 with a unit root that
    Dickey-Fuller cannot reject at about 5% (a running total, even one that starts at 0 or crosses
    0). Judged by shape, not by name or sign."""
    if lag1 > THRESHOLDS["level_lag1"] and (all(v > 0 for v in x) or all(v < 0 for v in x)):
        return True
    return lag1 > THRESHOLDS["unit_root_lag1"] and st.dickey_fuller_t(x) > st.DF_CRIT_5PCT


def _refuse_non_returns(name, x, lag1, kind) -> None:
    if looks_like_levels(x, lag1):
        raise ValueError(
            f"Column '{name}' looks like levels (a price, an equity curve or a running total), not returns "
            f"per period: consecutive values are close (lag-1 {lag1:+.2f}) and wander instead of returning to "
            "an average. If it is an equity curve, pass --kind equity. If it is a running total of P&L, give "
            "the P&L per period. If it holds overlapping (rolling) returns, give returns per period. If it is "
            "a price, run a backtest first.")
    if kind != "trades" and len(set(x)) <= THRESHOLDS["max_signal_values"]:
        raise ValueError(
            f"Column '{name}' holds only {len(set(x))} distinct values ({', '.join(f'{v:g}' for v in sorted(set(x)))}): "
            "it looks like a position or a signal, not returns. "
            "Give the strategy's returns or P&L per period. If these are results per trade in R-multiples, "
            "pass them as a trade list with exit dates (--kind trades).")


def min_track_record(x, ppy, unit, f) -> Dict[str, object]:
    """Minimum Track Record Length (Bailey & Lopez de Prado 2012, eq. 13): periods needed for 95%
    confidence that the true Sharpe is above zero, at the observed Sharpe, skew and kurtosis, assuming
    independent periods and ignoring the number of tries. Information only; it does not vote."""
    sr = st.sharpe(x)
    sk, ku = st.skew_kurt(x)
    need = st.min_track_record_length(sr, sk, ku, 0.0, 0.95)
    out = {"periods": need, "have": len(x), "with_serial_correction": need * f if need and f > 1.1 else None}
    if need is None:
        out["plain"] = ("Minimum track record (Bailey & Lopez de Prado 2012): none, because the Sharpe is not above "
                        "zero. Shown for information; it does not vote.")
        return out
    plain = (f"Minimum track record (Bailey & Lopez de Prado 2012): at this Sharpe, skew and kurtosis, about "
             f"{math.ceil(need):,} {_plural(unit)} give 95% confidence that the Sharpe is above zero "
             f"({len(x):,} here). It assumes independent periods and ignores the number of tries, so it is "
             "a floor, not a target.")
    if out["with_serial_correction"]:
        plain += (f" With this tool's serial-correlation factor ({f:.1f}) it would be about "
                  f"{math.ceil(need * f):,}.")
    out["plain"] = plain + " Shown for information; it does not vote."
    return out


def holdout_report(x, dates, ppy, unit, start) -> Dict[str, object]:
    n = len(x)
    sr = st.sharpe(x) if n > 1 else 0.0
    f = st.variance_inflation(x)[0] if n >= 8 else 1.0
    t = sr * math.sqrt(n / f) if n > 1 else 0.0
    plain = (f"Held out from {start}: {n:,} {_plural(unit)} ({dates[0].isoformat()} -> {dates[-1].isoformat()}), "
             f"annual Sharpe {_ann(sr, ppy):.2f}, t {t:.2f}, total {sum(x):.4g}. These rows are not in the checks "
             "above; this is shown for information and does not vote. It is out of sample only if the strategy "
             "was built without looking at them.")
    if n < 30:
        plain += f" With {n} periods it says little."
    return {"from": start, "n_obs": n, "annual_sharpe": _ann(sr, ppy), "t_stat": t, "total": sum(x),
            "variance_inflation": f, "plain": plain}


def run_battery(series: Series, trials: Optional[int] = None, n_boot: int = 5000,
                seed: int = 7, holdout_from=None) -> Report:
    holdout = None
    if holdout_from is not None:
        if not series.dates:
            raise ValueError("--holdout-from needs a date column.")
        cut = next((i for i, d in enumerate(series.dates) if d >= holdout_from), len(series.dates))
        if cut == len(series.dates) or cut == 0:
            raise ValueError(f"--holdout-from {holdout_from.isoformat()} leaves no rows on one side "
                             f"(dates run {series.dates[0].isoformat()} -> {series.dates[-1].isoformat()}).")
        h_vals, h_dates = series.values[cut:], series.dates[cut:]
        tpp = series.trades_per_period
        series = replace(series, values=series.values[:cut], dates=series.dates[:cut],
                         trades_per_period=tpp[:cut] if tpp is not None else None,
                         variants={k: v[:cut] for k, v in series.variants.items()} if series.variants else None,
                         notes=list(series.notes) + [f"The checks use the rows before {holdout_from.isoformat()} "
                                                     f"({cut:,}); {len(h_vals):,} rows from that date on are "
                                                     "held out (--holdout-from)."])
        holdout = holdout_report(h_vals, h_dates, series.periods_per_year, series.unit, holdout_from.isoformat())
    x = series.values
    ppy = series.periods_per_year
    unit = series.unit
    variants = series.variants
    declared = trials is not None
    if trials is None:
        trials = len(variants) if variants else 1
    if variants and trials < len(variants):
        raise ValueError(f"You declared {trials} tries but the file holds {len(variants)} variants.")
    if trials < 1:
        raise ValueError("--trials must be at least 1.")
    if n_boot < 100:
        raise ValueError("--n-boot must be at least 100.")
    if not ppy or ppy < 1 or not math.isfinite(ppy):
        raise ValueError("Periods per year must be a number of at least 1.")
    if any(not math.isfinite(v) or abs(v) > 1e15 for v in x):
        raise ValueError("The series holds values that are not finite or are beyond 1e15 in size: "
                         "these are not returns or P&L per period.")
    if len(x) < 30:
        raise ValueError(f"Only {len(x)} {'period' if len(x) == 1 else 'periods'}: too short to say anything (need at least 30).")
    nonzero = sum(1 for v in x if v != 0)
    if nonzero < THRESHOLDS["min_nonzero_periods"]:
        raise ValueError(f"Only {nonzero} periods with a result (trades or non-zero returns) out of {len(x)}: "
                         f"too few to say anything (need at least {THRESHOLDS['min_nonzero_periods']}). "
                         "Days filled with zero between trades do not count.")
    if st.std(x) == 0:
        raise ValueError("Every period has the same value: nothing to test.")

    f, rho, lags = st.variance_inflation(x)
    dep_z, dep_h = st.residual_dependence(x)
    dep_flag = dep_z > THRESHOLDS["dependence_z"]
    lag1 = rho[0] if rho else 0.0
    _refuse_non_returns(series.label, x, lag1, series.kind)
    for name, col in (variants or {}).items():
        if name != series.label and len(col) > 2:
            _refuse_non_returns(name, col, st.autocorrelations(col, 1)[0], series.kind)
    t_eff = len(x) / f
    block, auto_block = 1, False
    if rho and rho[0] > 2 / math.sqrt(len(x)):
        block = max(2, int(math.ceil(len(x) ** (1 / 3))))
        auto_block = True
    serial = {"lag1_autocorrelation": lag1, "variance_inflation": f,
              "residual_dependence_z": dep_z, "residual_dependence_horizon": dep_h,
              "lags": lags, "effective_periods": t_eff}
    k = default_top_k(len(x))
    notes = list(series.notes)
    if series.n_trades is not None and series.n_trades < THRESHOLDS["min_trades_warning"]:
        notes.append(f"Only {series.n_trades} trades. Fewer than {THRESHOLDS['min_trades_warning']} trades is thin "
                     "for any Sharpe-based check, whatever the verdict says.")
    ann_sr = _ann(st.sharpe(x), ppy)
    absurd = abs(ann_sr) > THRESHOLDS["absurd_annual_sharpe"]
    if absurd:
        notes.append(f"An annual Sharpe of {ann_sr:.1f} is far outside what real strategies show. Check that the "
                     "column holds returns or P&L per period, not prices, levels or a running total.")
    if f > 1.1 and lag1 > 2 / math.sqrt(len(x)):
        notes.append(f"Consecutive {_plural(unit)} are correlated (lag-1 {lag1:+.2f}). The t-stat and "
                     f"deflated Sharpe use {t_eff:,.0f} effective {_plural(unit)} instead of {len(x):,}.")

    checks = [
        check_deflated_sharpe(x, ppy, trials, variants, t_eff, unit),
        check_multiple_testing(x, ppy, trials, t_eff),
        check_top_days(x, ppy, k, unit),
        check_halves(x, ppy, series.dates),
        check_pbo(variants, 16, ppy, named_pick=series.named_pick),
        check_bootstrap(x, ppy, n_boot, block, seed, unit, auto_block),
    ]
    verdict, plain = _verdict(checks, trials, declared)
    if verdict == SURVIVED and absurd:
        verdict, plain = UNSURE, (f"The luck checks pass, but an annual Sharpe of {ann_sr:.1f} is implausible "
                                  "for strategy results. Check the file before reading anything into this.")
    if verdict == SURVIVED and dep_flag:
        verdict, plain = UNSURE, (
            f"The luck checks pass, but the returns show slow dependence that the correction does not model "
            f"(variance ratio at {dep_h} {_plural(unit)}, z = {dep_z:.1f}). Slow swings in the mean can look "
            "like an edge over one history, so the tool cannot tell.")
    return Report(
        label=series.label, n_obs=len(x), unit=unit,
        start=series.dates[0].isoformat() if series.dates else None,
        end=series.dates[-1].isoformat() if series.dates else None,
        periods_per_year=ppy, trials=trials, trials_declared=declared,
        annual_sharpe=ann_sr, annual_mean=st.mean(x) * ppy, total=sum(x),
        serial=serial, verdict=verdict, verdict_plain=plain, checks=checks,
        notes=notes, not_tested=list(NOT_TESTED), n_trades=series.n_trades,
        min_track_record=min_track_record(x, ppy, unit, f), holdout=holdout)


def _verdict(checks: List[Check], trials: int, declared: bool):
    by = {c.key: c for c in checks}
    core = [by[k] for k in CORE]
    core_fail = [c for c in core if c.grade == FAIL]
    robust = [by[k] for k in ROBUST]
    tries = _tries(trials)
    if core_fail or not any(c.grade == PASS for c in core):
        why = (f" (failed: {', '.join(c.title for c in core_fail)})" if core_fail
               else " (neither luck check passed)")
        within = ("what a single strategy with no edge can show by chance" if trials == 1 else
                  "what the best of that many strategies with no edge tends to show")
        return (LUCK,
                f"With {tries}, this result is within {within}{why}. This backtest alone is not evidence of an "
                "edge. It does not prove there is none: a real but modest edge on this much history often "
                "lands here too.")
    if all(c.grade == PASS for c in core) and not any(c.grade == FAIL for c in robust) \
            and sum(c.grade == WARN for c in robust) <= 1:
        if not declared:
            return (UNSURE,
                    "The luck checks pass, but the number of tries was not declared, so the bar may be too low. "
                    "Re-run with --trials set to the real number of variants you tested.")
        return (SURVIVED,
                f"For {tries}, the result is above both luck bars, and neither robustness check (best periods, "
                "two halves) failed. That is all it shows. It is not evidence of an edge on its own: some "
                "shapes with no edge also get this answer (see 'Not tested' below and the README's "
                "calibration table).")
    weak = ", ".join(c.title for c in checks if c.grade in (FAIL, WARN))
    return (UNSURE,
            f"Mixed results for {tries} ({weak}). More history, or data the strategy has never seen, "
            "would settle it.")
