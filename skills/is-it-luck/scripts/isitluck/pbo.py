"""Probability of Backtest Overfitting via Combinatorially Symmetric
Cross-Validation (CSCV).

Bailey, Borwein, Lopez de Prado & Zhu (2017), "The Probability of Backtest
Overfitting", Journal of Computational Finance 20(4).

The rows (periods) are cut into S contiguous blocks. For every way of choosing
S/2 blocks as "in-sample" (the rest is "out-of-sample"), we pick the variant
with the best in-sample Sharpe and look at where it ranks out-of-sample. PBO
is the share of splits in which that pick lands at or below the out-of-sample
median: how often "choosing the best backtest" chose a below-average strategy.

PBO grades the *selection among variants*, not the chosen strategy: if all
variants are equally good, the in-sample winner is arbitrary and PBO sits near
0.5. That is why the out-of-sample Sharpe of the pick is reported too.
Conventions: lambda = 0 (pick exactly at the median, odd N) counts as overfit,
slightly conservative versus the paper's integral up to 0; "median" values are
upper medians.
"""
from __future__ import annotations

import math
from itertools import combinations
from typing import Dict, List, Sequence

from .stats import sharpe_from_sums


def cscv_pbo(variants: Dict[str, Sequence[float]], n_blocks: int = 16) -> Dict[str, object]:
    names = list(variants)
    n_var = len(names)
    if n_var < 2:
        raise ValueError("PBO needs at least two variants.")
    t = len(variants[names[0]])
    if any(len(variants[k]) != t for k in names):
        raise ValueError("All variants must have the same number of rows.")

    s = int(n_blocks)
    if s % 2:
        s -= 1
    # Each block should hold at least ~4 rows so a block Sharpe means something.
    while s > 2 and t // s < 4:
        s -= 2
    if s < 2 or t < 8:
        raise ValueError(f"Too few rows ({t}) for CSCV.")

    size = t // s
    drop = t - size * s  # equal blocks, as in the paper: the oldest remainder rows are dropped
    bounds = [(drop + i * size, drop + (i + 1) * size) for i in range(s)]
    # Per variant, a shift (its mean) keeps sums of squares numerically stable.
    shift = [sum(variants[k]) / t for k in names]
    # Per block, per variant: n, sum and sum of squares of (x - shift).
    blk = []
    for a, b in bounds:
        row = []
        for j, k in enumerate(names):
            xs = [x - shift[j] for x in variants[k][a:b]]
            row.append((b - a, sum(xs), sum(x * x for x in xs)))
        blk.append(row)
    tot = [(sum(blk[i][j][0] for i in range(s)), sum(blk[i][j][1] for i in range(s)),
            sum(blk[i][j][2] for i in range(s))) for j in range(n_var)]

    logits: List[float] = []
    oos_of_pick: List[float] = []
    is_of_pick: List[float] = []
    for combo in combinations(range(s), s // 2):
        is_sr, oos_sr = [], []
        for j in range(n_var):
            n = s1 = s2 = 0.0
            for i in combo:
                bn, b1, b2 = blk[i][j]
                n += bn
                s1 += b1
                s2 += b2
            is_sr.append(sharpe_from_sums(n, s1, s2, shift[j]))
            oos_sr.append(sharpe_from_sums(tot[j][0] - n, tot[j][1] - s1, tot[j][2] - s2, shift[j]))
        best = max(range(n_var), key=lambda j: is_sr[j])
        target = oos_sr[best]
        below = sum(1 for v in oos_sr if v < target)
        ties = sum(1 for v in oos_sr if v == target) - 1
        rank = below + 1 + ties / 2.0           # 1 = worst ... n_var = best
        omega = rank / (n_var + 1.0)
        logits.append(math.log(omega / (1.0 - omega)))
        oos_of_pick.append(target)
        is_of_pick.append(is_sr[best])

    n_splits = len(logits)
    pbo = sum(1 for x in logits if x <= 0) / n_splits
    oos_sorted = sorted(oos_of_pick)
    return {
        "pbo": pbo,
        "rows_dropped": drop,
        "n_splits": n_splits,
        "n_blocks": s,
        "n_variants": n_var,
        "median_oos_sharpe_of_pick": oos_sorted[n_splits // 2],
        "median_is_sharpe_of_pick": sorted(is_of_pick)[n_splits // 2],
        "share_oos_loss": sum(1 for v in oos_of_pick if v < 0) / n_splits,
    }
