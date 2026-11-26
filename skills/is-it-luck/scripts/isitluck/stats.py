"""Small, dependency-free statistics used by the battery.

All Sharpe ratios here are *per period* (e.g. per day) unless a name says
``annual``. Kurtosis is the raw (non-excess) kurtosis: 3.0 for a normal.
"""
from __future__ import annotations

import math
from statistics import NormalDist
from typing import List, Optional, Sequence, Tuple

_NORMAL = NormalDist()
EULER_MASCHERONI = 0.5772156649015329


def norm_cdf(x: float) -> float:
    return _NORMAL.cdf(x)


def norm_ppf(p: float) -> float:
    p = min(max(p, 1e-15), 1 - 1e-15)
    return _NORMAL.inv_cdf(p)


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def std(xs: Sequence[float], ddof: int = 1) -> float:
    n = len(xs)
    if n - ddof <= 0:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - ddof))


def skew_kurt(xs: Sequence[float]) -> Tuple[float, float]:
    """Population skewness and raw kurtosis (normal -> 0, 3)."""
    n = len(xs)
    m = mean(xs)
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 <= 0:
        return 0.0, 3.0
    m3 = sum((x - m) ** 3 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    return m3 / m2 ** 1.5, m4 / m2 ** 2


def sharpe(xs: Sequence[float]) -> float:
    s = std(xs)
    return mean(xs) / s if s > 0 else 0.0


def sharpe_from_sums(n: float, s1: float, s2: float, shift: float = 0.0) -> float:
    """Sharpe from count, sum and sum of squares of (x - shift), sample std ddof=1.

    Pass sums of shifted values (shift ~ the series mean) to avoid cancellation
    with large-dollar P&L; the shift is added back to the mean.
    """
    if n < 2:
        return 0.0
    m = s1 / n
    var = (s2 - n * m * m) / (n - 1)
    return (m + shift) / math.sqrt(var) if var > 1e-300 else 0.0


def _sr_denominator(sr: float, skew: float, kurt: float) -> float:
    # Mertens (2002) / Bailey & Lopez de Prado (2012) standard error term.
    return math.sqrt(max(1e-12, 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr))


def probabilistic_sharpe(sr: float, n_obs: int, skew: float, kurt: float,
                         sr_benchmark: float = 0.0) -> float:
    """PSR: probability that the true Sharpe exceeds ``sr_benchmark``.

    Bailey & Lopez de Prado (2012), "The Sharpe Ratio Efficient Frontier".
    """
    if n_obs < 2:
        return float("nan")
    z = (sr - sr_benchmark) * math.sqrt(n_obs - 1) / _sr_denominator(sr, skew, kurt)
    return norm_cdf(z)


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """Expected maximum Sharpe among ``n_trials`` zero-skill strategies.

    Bailey & Lopez de Prado (2014), "The Deflated Sharpe Ratio", eq. for SR_0.
    """
    if n_trials <= 1:
        return 0.0
    n = float(n_trials)
    g = EULER_MASCHERONI
    return math.sqrt(var_sr) * ((1 - g) * norm_ppf(1 - 1 / n) + g * norm_ppf(1 - 1 / (n * math.e)))


def deflated_sharpe(sr: float, n_obs: int, skew: float, kurt: float,
                    n_trials: int, var_sr: Optional[float] = None) -> Tuple[float, float]:
    """Return (DSR, SR_0). If ``var_sr`` is None, use the null variance 1/(T-1)."""
    if var_sr is None:
        var_sr = 1.0 / max(1, n_obs - 1)
    sr0 = expected_max_sharpe(n_trials, var_sr)
    return probabilistic_sharpe(sr, n_obs, skew, kurt, sr0), sr0


def min_track_record_length(sr: float, skew: float, kurt: float,
                            sr_benchmark: float, prob: float = 0.95) -> Optional[float]:
    """Observations needed for PSR(sr_benchmark) >= prob at the current Sharpe.

    Bailey & Lopez de Prado (2012). None if sr <= benchmark (never enough).
    """
    if sr <= sr_benchmark:
        return None
    z = norm_ppf(prob)
    return 1 + _sr_denominator(sr, skew, kurt) ** 2 * (z / (sr - sr_benchmark)) ** 2


def periods_to_clear_null_bar(sr: float, skew: float, kurt: float, n_trials: int,
                              prob: float = 0.95) -> Optional[float]:
    """Total observations T at which DSR reaches ``prob`` when the luck bar uses the
    null variance 1/(T-1), so that the bar itself shrinks as history grows.

    Solves (SR*sqrt(T-1) - c(N)) / d = z  =>  sqrt(T-1) = (z*d + c(N)) / SR, where
    c(N) is the expected-max multiplier and d the Mertens standard-error term.
    Returns None only when SR <= 0 (then no amount of data helps).
    """
    if sr <= 0:
        return None
    c = expected_max_sharpe(n_trials, 1.0)
    root = (norm_ppf(prob) * _sr_denominator(sr, skew, kurt) + c) / sr
    return 1 + root * root


def autocorrelations(xs: Sequence[float], max_lag: int) -> List[float]:
    n = len(xs)
    m = mean(xs)
    d = [x - m for x in xs]
    c0 = sum(v * v for v in d) / n
    if c0 <= 0:
        return [0.0] * max_lag
    return [sum(d[i] * d[i + k] for i in range(n - k)) / n / c0 for k in range(1, max_lag + 1)]


def newey_west_lag(n: int) -> int:
    """Newey-West (1994) rule of thumb for the number of lags."""
    return max(1, int(4 * (n / 100.0) ** (2.0 / 9.0)))


PREWHITEN_CAP = 0.97


def variance_inflation(xs: Sequence[float], max_lag: Optional[int] = None) -> Tuple[float, List[float], int]:
    """Long-run variance of the mean / short-run variance, so that T / factor is an
    effective number of independent periods.

    Method: AR(1) prewhitening (Andrews & Monahan 1992), then a Newey-West Bartlett
    estimate on the residuals with the fixed lag rule 4(T/100)^(2/9), then recolouring
    by 1 / (1 - phi)^2. For an AR(1) series this recovers (1 + phi) / (1 - phi).
    The prewhitening coefficient is capped at 0.97, and prewhitening is skipped when
    lag-1 autocorrelation is within 2 standard errors of zero.

    The factor is then raised to the largest variance ratio (Lo & MacKinlay 1988) among the
    horizons of ``vr_horizons`` that is significantly above 1, to catch slower dependence.

    Returns (factor, autocorrelations of the raw series, lags). The factor is
    floored at 1: negative autocorrelation never makes a result look stronger.
    """
    n = len(xs)
    q = max_lag or newey_west_lag(n)
    q = min(q, max(1, n // 4))
    rho = autocorrelations(xs, q)
    m = mean(xs)
    d = [x - m for x in xs]
    var_x = sum(v * v for v in d) / n
    if var_x <= 0 or n < 8:
        return 1.0, rho, q
    r1 = rho[0] if rho else 0.0
    # Prewhiten only when lag-1 is clearly non-zero (beyond 2 standard errors), so independent
    # data is not penalised for its sampling noise.
    phi = max(-PREWHITEN_CAP, min(PREWHITEN_CAP, r1)) if abs(r1) > 2 / math.sqrt(n) else 0.0
    e = [d[i] - phi * d[i - 1] for i in range(1, n)]
    var_e = sum(v * v for v in e) / len(e)
    rho_e = autocorrelations(e, q)
    lrv_e = var_e * (1 + 2 * sum((1 - k / (q + 1.0)) * r for k, r in enumerate(rho_e, start=1)))
    lrv = max(lrv_e, 0.0) / (1 - phi) ** 2
    f = lrv / var_x
    # Slow swings in the mean can hide from a short lag window. Variance ratios at several
    # horizons catch part of them; one is used only when it exceeds what the AR(1) model already
    # explains by more than two standard errors, so independent and AR(1) data are rarely affected.
    base = f
    for h in vr_horizons(n):
        vr, se = variance_ratio(xs, h)
        if vr > max(1.0, base) * (1 + 2 * se):     # clearly more than the AR(1) model explains
            f = max(f, vr)
    return max(1.0, f), rho, q


VR_HORIZONS = (5, 10, 21, 63, 126, 252)


def vr_horizons(n: int) -> List[int]:
    return [h for h in VR_HORIZONS if h <= n // 4]


def residual_dependence(xs: Sequence[float]) -> Tuple[float, int]:
    """Largest variance-ratio z-score, over several horizons, of what is left after removing an
    AR(1) (the part the correction models exactly). A large value means dependence the
    correction may not capture: slow swings, regimes, smoothed or overlapping returns.
    Returns (max z, horizon)."""
    n = len(xs)
    if n < 20:
        return 0.0, 0
    m = mean(xs)
    d = [x - m for x in xs]
    r1 = autocorrelations(xs, 1)[0]
    phi = max(-PREWHITEN_CAP, min(PREWHITEN_CAP, r1)) if abs(r1) > 2 / math.sqrt(n) else 0.0
    e = [d[i] - phi * d[i - 1] for i in range(1, n)]
    best, best_h = 0.0, 0
    for h in vr_horizons(len(e)):
        vr, se = variance_ratio(e, h)
        z = (vr - 1) / se if se > 0 else 0.0
        if z > best:
            best, best_h = z, h
    return best, best_h


DF_CRIT_5PCT = -2.86  # Dickey-Fuller tau, constant and no trend, 5% (checked by simulation in the tests)


def dickey_fuller_t(xs: Sequence[float]) -> float:
    """t-statistic of b in  x[t] - x[t-1] = a + b * x[t-1] + e  (Dickey-Fuller, constant, no lags).

    Clearly negative (below about -2.86) means the series pulls back to its mean, as returns
    do; near zero means it wanders like a price or a running total (a unit root).
    """
    n = len(xs) - 1
    if n < 8:
        return float("-inf")
    lag = xs[:-1]
    dx = [xs[i + 1] - xs[i] for i in range(n)]
    ml, md = mean(lag), mean(dx)
    sxx = sum((v - ml) ** 2 for v in lag)
    if sxx <= 0:
        return float("-inf")
    b = sum((l - ml) * (d - md) for l, d in zip(lag, dx)) / sxx
    a = md - b * ml
    rss = sum((d - a - b * l) ** 2 for l, d in zip(lag, dx))
    s2 = rss / max(1, n - 2)
    if s2 <= 0:
        return float("-inf")
    return b / math.sqrt(s2 / sxx)


def variance_ratio(xs: Sequence[float], h: int) -> Tuple[float, float]:
    """Lo-MacKinlay variance ratio of h-period sums, and its standard error under
    independence. VR above 1 means slow, persistent swings in the mean."""
    n = len(xs)
    m = mean(xs)
    d = [x - m for x in xs]
    var1 = sum(v * v for v in d) / n
    if var1 <= 0 or h < 2 or h >= n:
        return 1.0, float("inf")
    run = sum(d[:h])
    sq = run * run
    for i in range(h, n):
        run += d[i] - d[i - h]
        sq += run * run
    vr = (sq / (n - h + 1)) / (h * var1)
    se = math.sqrt(2 * (2 * h - 1) * (h - 1) / (3 * h * n))
    return vr, se


def percentile(sorted_xs: List[float], q: float) -> float:
    """Linear-interpolated percentile of an already sorted list, q in [0, 1]."""
    if not sorted_xs:
        return float("nan")
    pos = q * (len(sorted_xs) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_xs) - 1)
    frac = pos - lo
    return sorted_xs[lo] * (1 - frac) + sorted_xs[hi] * frac
