# is-it-luck

**Is your backtest real, or did you try enough variants until one looked good?**

`is-it-luck` reads a backtest (returns per period, a trade list, an equity curve, or every variant
you tried) and the number of variants you say you tried, and answers in plain words with one of:

- **NOT DISTINGUISHABLE FROM LUCK**: the result is within what the best of N tries with no edge
  shows. This is the one strong answer the tool gives.
- **CAN'T TELL**: mixed results, or something in the data the tool cannot judge.
- **DID NOT FAIL THESE CHECKS**: the result passed the checks listed in the report, and nothing
  more. It is not a sign of an edge on its own, and the report always lists what was not tested.

**It is for prepared files**: a date and the net result of each period or trade (after costs, no
deposits), one column. It is not a reader of raw broker exports: when a file holds anything else (more
numeric columns, cost columns, cash rows, unclear numbers or dates), it stops and asks which column or
option to use instead of guessing.

It ships as a **Claude Code skill** (your own Claude runs it when you ask "is this real?") and as a
small Python package with **no dependencies**. MIT licensed.

## Worst cases first

The tool was run on simulated strategies with **zero edge**, where any DID NOT FAIL THESE CHECKS is a
false pass. These are the shapes where that happened most often (full table below):

<!-- worst:start -->
| Zero-edge shape (daily, 1000 days unless stated) | N declared | False passes | Worlds |
|---|---|---|---|
| deposits 3% every 21 days, zero edge | 20 | **100.0%** | 400 |
| rare big loss, zero mean, 250 days | 20 | **98.2%** | 400 |
| market exposure only (Sharpe 0.84), 4000 days | 1 | **93.0%** | 200 |
| deposits 2% every 21 days, zero edge, one series | 1 | **89.2%** | 400 |
| noise, 20 tried but 1 declared | 1 | **58.8%** | 400 |
| market exposure only (Sharpe 0.84), 4000 days | 20 | **41.5%** | 200 |
| deposits 1% every 21 days, zero edge, one series | 1 | **41.2%** | 400 |
| mean regimes +-0.1%/day, 0.5% daily switch | 20 | **32.5%** | 400 |
| rare big loss, zero mean, 1000 days | 20 | **31.5%** | 400 |
| slow drift phi 0.99, 2% of variance | 20 | **29.2%** | 400 |
| deposits 1% every 21 days, zero edge | 20 | **27.5%** | 400 |
| noise, 1000 tried but 20 declared | 20 | **20.0%** | 200 |
| slow drift phi 0.99, 1% of variance | 20 | **17.2%** | 400 |
| mean regimes, 0.5% switch, one series | 1 | **15.8%** | 400 |
| slow drift phi 0.99, 2%, one series | 1 | **10.2%** | 400 |

On the other 44 zero-edge rows of the table the false-pass rate was at most **9.5%** ("63-day moving average + 6x noise"). On independent noise with an honest N of 20 (rows "noise, iid": daily, weekly and monthly) it was at most **1.0%**.
<!-- worst:end -->

These are not bugs that a patch removes: deposits, rare losses that have not happened yet, market
exposure, unreported tries and slow swings in the mean cannot be seen in one history of results. The
report names them under "Not tested" every time.

## What it is, what it is not

**It is** a fixed battery of statistical checks for **one** backtest result plus the number of
variants **you say** you tried. It answers one question: can this result be told apart from the best
of N tries that had no edge?

**It is not**
- a strategy validator or a backtester. It never sees your rules, code, costs, fills or look-ahead
  bugs. A buggy backtest can pass;
- a forecast, or a probability that your result is luck;
- a test of alpha. The null hypothesis is "zero mean", so plain market exposure counts as an edge. To
  test excess return, give your strategy minus its benchmark as one column;
- a tool for prices, indicator values or signals. It needs the strategy's result per period;
- investment advice.

**Known limits**
- **N is self-reported.** Under-report it and the luck checks are too kind (rows "tried but ...
  declared" of the calibration). The math treats the N tries as independent: near-identical variants
  make the bar too harsh.
- **Serial dependence** is corrected for AR(1) shapes (prewhitened Newey-West) and for part of what is
  slower (variance ratios). When slow dependence is left over, the verdict is capped at CAN'T TELL.
  Slow swings in the mean over one history still pass sometimes (rows "slow drift" and "mean regimes").
- **Equity curves must be net of deposits and withdrawals**; trade lists drop rows typed as cash
  movements, but an equity curve cannot be cleaned (rows "deposits").
- **Trade lists count P&L on the exit day.** Open positions are not marked to market.
- **Calibrated on simulated data only** (Gaussian, Student t, GARCH, dependent, rare-loss and the other
  shapes in the table). No real market data.
- **Positive skew is credited** by the deflated Sharpe formula, so jackpot-style results can read
  better there than in the t-stat; the best-periods check is there for that case.
- **Short histories have little power**: real but modest edges on one or two years often get
  NOT DISTINGUISHABLE FROM LUCK or CAN'T TELL (rows "edge").
- **One-sided.** It asks whether the average period made money.
- **No White's Reality Check or Hansen SPA.** With a file of every variant, those bootstrap tests use the
  joint behaviour of the variants and can detect a real edge that the deflated Sharpe and Bonferroni bar
  miss. In a simulation by the round-5 blind reviewer (not reproduced here; measured by the round-5
  reviewer), with 20 correlated variants and one real edge of annual Sharpe 1.5, the Reality Check
  rejected at 5% in 61.5% to 80.5% of worlds while this tool said DID NOT FAIL in 9.5% to 25%. This
  costs power, not false passes.
- Normal quantiles are used, not Student t; on 30 periods this makes the single-test bar slightly
  lower than a t-based one. No risk-free rate is subtracted.

## How the file is read: one rule

<!-- rule:start -->
The tool reads a file only when the file settles these things by itself, or an option settles them:

1. **Which column holds the results**: `--value-col`; else the single numeric column of the file
   (date, row-index and cumulative-total columns aside). Two or more numeric columns stop the run.
   A column named like a result whose values cannot be read as numbers stops the run, and so does a
   picked column named like a benchmark or a position (size, quantity, signal). With `--kind wide`,
   each numeric column is a variant you tried, and a column named like a benchmark stops the run
   unless `--strategy` names your variant.
2. **What one row is**: an equity level if the column is named like equity (`equity`, `balance`,
   `nav`...) or `--kind equity`; a trade if a `Type` column marks exits or `--kind trades`; otherwise
   one period's return or P&L. Repeated dates outside a trade export stop the run. In a `Type`
   column, rows typed exactly as a cash movement (balance, deposit, withdrawal, transfer) are
   dropped; any other cell that reads like a cash movement (deposit, transfer, funding, credit,
   bonus, interest...) stops the run.
3. **Dates and numbers**: when several columns hold dates, the one named like an exit is used, and
   the run stops if that is not clear. The order of `a/b/yyyy` dates is decided once for the whole
   column; dates with a two-digit year always need `--date-format`. The decimal style is decided once
   per column (`0,5` and `1.234,5` are decimal commas; currency signs and codes, apostrophes and
   narrow spaces are dropped); a column that reads both ways, such as `1,250` or `1.250`, stops the
   run unless `--decimal` settles it.
4. **The spacing of the rows**: daily, weekly (a median gap of 5 to 9 days), monthly (26 to 35),
   quarterly (85 to 95) or yearly (355 to 370), from the dates; any other spacing stops the run;
   `--periods-per-year` when there is no date column.

When one of them is not settled, the run stops with a one-line error that names the option that
settles it. Nothing is guessed. Then the result column must look like results per period: a column
that wanders like a level (a price, an equity curve or a running total) or, outside trade lists,
holds 10 distinct values or fewer (a position or signal, such as -1/0/1 or 0/100) is refused by
``battery.py``. That last check is statistical; the rows
"running total", "price column" and "position column" of the calibration give its rates.
<!-- rule:end -->

Accepted formats: `,` `;` or tab delimiters; decimal point (`1,234.5`) or decimal comma (`0,5`,
`1.234,5`); dates as `YYYY-MM-DD` (time optional), `YYYYMMDD`, epoch seconds or milliseconds, or
`a/b/YYYY` (also with `.` or `-`). The date column is found by its name or by its content (`Fecha`,
`Datum`). Unnamed columns and columns holding 0, 1, 2, ... (a saved row index) are ignored. Duplicate
column names stop the run. In exports with a `Type` column, a row whose type contains exit or close
is an exit, and only exit rows are kept when there are any. Equity curves are turned into returns,
e[t] / e[t-1] − 1; one with a value of zero or below stops unless you pass `--equity-as-pnl`.

## The checks

| Check | What it asks | Votes | Source |
|---|---|---|---|
| **Deflated Sharpe** | How confident can we be that your Sharpe is more than the best-of-N luck effect? | yes | Bailey & López de Prado (2014); PSR from Bailey & López de Prado (2012) |
| **Multiple-testing bar** | Is your t-stat above the Bonferroni bar for N tries? What is your Sharpe after that haircut? | yes | Harvey & Liu (2015), Bonferroni variant, one-sided normal p-values |
| **Without the best periods** | Does the result survive losing its best few periods (about 1 per 300, up to 5)? | yes | Heuristic |
| **Two halves** | Did both halves of the history make money? | yes | Heuristic |
| **Overfitting of the selection (CSCV / PBO)** | With every variant's returns (`--kind wide`, 10 or more): does picking the in-sample winner help out of sample? This grades the choice among variants, not the strategy. | no | Bailey, Borwein, López de Prado & Zhu (2017) |
| **Bootstrap range** | How wide is the plausible Sharpe range when periods (or blocks) are resampled? | no | Efron (1979); Politis & Romano (1992) |
| **Minimum track record** | At this Sharpe, skew and kurtosis, how many periods give 95% confidence that the Sharpe is above zero? Assumes independent periods and ignores N, so it is a floor. | no | Bailey & López de Prado (2012), eq. 13; the tests reproduce the paper's two worked examples |
| **Held-out period** (`--holdout-from DATE`) | The checks run on the rows before DATE; the rows from DATE on are reported apart (Sharpe, t, periods). | no | — |
| **Trade count** (trade lists) | How many trades are behind the days? Fewer than 100 get a warning. | no | — |

The t-stat and deflated Sharpe use an effective sample size corrected for serial correlation: AR(1)
prewhitening (Andrews & Monahan 1992) when lag-1 is beyond two standard errors, a Newey-West Bartlett
estimate with the fixed lag rule 4(T/100)^(2/9), and variance ratios (Lo & MacKinlay 1988) at 5 to
252 periods when they exceed what the AR(1) explains.

## How the verdict is decided

- **NOT DISTINGUISHABLE FROM LUCK**: a luck check fails (deflated Sharpe below 0.5, or t-stat below
  1.645, the single-test 5% level), or neither luck check passes.
- **DID NOT FAIL THESE CHECKS**: both luck checks pass (deflated Sharpe at least 0.95, t-stat above
  the Bonferroni bar), neither robustness check fails, at most one warns, `--trials` was given, the
  annual Sharpe is at most 10, and no slow dependence is left over (a variance-ratio z above 2.5).
- **CAN'T TELL**: everything else.

Thresholds live in `THRESHOLDS` in `battery.py`. Deflated Sharpe 0.95 and the 5% family-wise level are
the conventional choices of the cited papers. The others (0.5, the best-periods rule, "keeps half its
Sharpe", the Sharpe of 10, the z of 2.5) are this tool's own judgment calls.

How strict that is: a deflated Sharpe of 0.95 requires the Sharpe to beat the *expected best* of N
zero-edge tries by 1.645 standard errors, which is stricter than the Bonferroni bar (for N = 20, about
t = 3.5 against 2.81). The Bonferroni bar itself is one-sided, which is lower than the two-sided bar
of Harvey & Liu (2.94 against 3.14 at 30 tries).

The most important input is **N, the number of variants you tried**: parameter sets, rule tweaks,
markets, timeframes, including the ones you threw away. The tool cannot see them.

## Use it with Claude Code

<!-- install-plugin -->
```
/plugin marketplace add arturoabreuhd/is-it-luck
/plugin install is-it-luck@is-it-luck
```

Or copy `skills/is-it-luck/` into `~/.claude/skills/`. Then ask:

> I exported my strategy's trade list to my_backtest.csv. I tried around 30 parameter combinations
> before settling on this one. Is this result real or just luck?

Claude loads the skill, runs the checks, and explains the verdict. It asks how many variants you tried
if you don't say. Other agents (Codex, Gemini CLI, Cursor) can follow [`AGENTS.md`](AGENTS.md).

## Use it from the command line

From a clone of this repository (Python 3.9 or newer):

<!-- install:start -->
```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install '.[dev]'
is-it-luck examples/lucky_trades.csv --trials 30
```
<!-- install:end -->

Without installing anything: `python3 skills/is-it-luck/scripts/is_it_luck.py my_backtest.csv --trials 30`.

Example on the synthetic `examples/lucky_trades.csv` (320 trades; three jackpot wins carry everything),
copied from a run by `tools/render_docs.py`, cut after the checks:

<!-- example:start -->
```
IS IT LUCK?  examples/lucky_trades.csv
Series: Profit USD · 670 days (2022-01-05 -> 2023-11-05) · 320 trades · 365 per year
Annual Sharpe 0.83 · variants tried: 30

VERDICT: NOT DISTINGUISHABLE FROM LUCK
With 30 tries, this result is within what the best of that many strategies with no edge tends to show (failed: Deflated Sharpe (30 tries), Multiple-testing bar (30 tries)). This backtest alone is not evidence of an edge. It does not prove there is none: a real but modest edge on this much history often lands here too.

  [FAIL] Deflated Sharpe (30 tries)                 DSR 0.09 (pass >= 0.95)
  [FAIL] Multiple-testing bar (30 tries)            t 1.12 vs needed 2.94
  [FAIL] Without the 2 best days                    Sharpe 0.83 -> -0.07
  [pass] Two halves                                 1.12 | 0.42
  [ n/a] Overfitting of the selection (CSCV / PBO)  needs every variant's returns
  [info] Bootstrap by day (90% range)               Sharpe -0.48 to 1.53
...
```
<!-- example:end -->

### Options

| Option | Meaning |
|---|---|
| `--trials N` | Variants tried in total. Without it the verdict is never DID NOT FAIL THESE CHECKS. |
| `--kind` | `returns`, `trades`, `equity` or `wide` (one column per variant), when the file does not settle it. |
| `--value-col`, `--date-col` | Name the columns. |
| `--date-format` | `ymd`, `mdy` or `dmy`, when the file does not settle the order. |
| `--decimal` | `point` or `comma`, when a column reads both ways. |
| `--periods-per-year` | Needed when there is no date column; otherwise read from the dates. |
| `--strategy COL` | With `--kind wide`, the variant you chose. Required with fewer than 10 variants; otherwise the best by Sharpe is tested. |
| `--equity-as-pnl` | Treat an equity column as currency changes instead of percent returns. |
| `--holdout-from DATE` | Check the rows before DATE and report the rows from DATE on apart (information, does not vote). |
| `--n-boot`, `--seed` | Bootstrap draws (5,000) and seed (7) for the range, which does not vote. |
| `--json` | Machine-readable report. |

## Calibration on simulated worlds

`python3 benchmarks/calibration.py 400 200` builds synthetic worlds, picks the best of N strategies in
each (as a researcher would) unless the row says "one series", declares N, and counts verdicts. Unless
a row says otherwise the data are daily, 1,000 days. In the zero-edge rows (first table) **DID NOT
FAIL is a false pass**; they are sorted with the worst row first. In the "edge" rows (second table)
one strategy has a real edge and DID NOT FAIL is the right answer. REFUSED counts files the tool would
not analyse. The two "CSV through the reader" rows write a file and load it with the file reader.

<!-- calibration:start -->
| Zero edge (DID NOT FAIL is a false pass), worst first | N declared | Worlds | DID NOT FAIL | CAN'T TELL | NOT DISTINGUISHABLE | REFUSED |
|---|---|---|---|---|---|---|
| deposits 3% every 21 days, zero edge | 20 | 400 | **100.0%** | 0.0% | 0.0% | 0.0% |
| rare big loss, zero mean, 250 days | 20 | 400 | **98.2%** | 1.8% | 0.0% | 0.0% |
| market exposure only (Sharpe 0.84), 4000 days | 1 | 200 | **93.0%** | 3.0% | 4.0% | 0.0% |
| deposits 2% every 21 days, zero edge, one series | 1 | 400 | **89.2%** | 0.0% | 10.8% | 0.0% |
| noise, 20 tried but 1 declared | 1 | 400 | **58.8%** | 1.2% | 40.0% | 0.0% |
| market exposure only (Sharpe 0.84), 4000 days | 20 | 200 | **41.5%** | 27.0% | 31.5% | 0.0% |
| deposits 1% every 21 days, zero edge, one series | 1 | 400 | **41.2%** | 0.8% | 58.0% | 0.0% |
| mean regimes +-0.1%/day, 0.5% daily switch | 20 | 400 | **32.5%** | 35.8% | 31.8% | 0.0% |
| rare big loss, zero mean, 1000 days | 20 | 400 | **31.5%** | 29.0% | 39.5% | 0.0% |
| slow drift phi 0.99, 2% of variance | 20 | 400 | **29.2%** | 25.2% | 45.5% | 0.0% |
| deposits 1% every 21 days, zero edge | 20 | 400 | **27.5%** | 55.5% | 17.0% | 0.0% |
| noise, 1000 tried but 20 declared | 20 | 200 | **20.0%** | 68.0% | 12.0% | 0.0% |
| slow drift phi 0.99, 1% of variance | 20 | 400 | **17.2%** | 26.8% | 56.0% | 0.0% |
| mean regimes, 0.5% switch, one series | 1 | 400 | **15.8%** | 1.2% | 83.0% | 0.0% |
| slow drift phi 0.99, 2%, one series | 1 | 400 | **10.2%** | 4.2% | 85.5% | 0.0% |
| 63-day moving average + 6x noise | 20 | 400 | **9.5%** | 13.8% | 76.8% | 0.0% |
| mean regimes +-0.1%/day, 1% daily switch | 20 | 400 | **8.2%** | 27.0% | 64.8% | 0.0% |
| slow drift phi 0.95, 5% of variance | 20 | 400 | **5.8%** | 19.2% | 75.0% | 0.0% |
| mixed AR(1) 0.5 + 0.9 + 0.99 | 20 | 400 | **4.8%** | 60.2% | 35.0% | 0.0% |
| noise, 200 tried but 20 declared | 20 | 200 | **4.0%** | 35.5% | 60.5% | 0.0% |
| noise, iid, 60 months, one series | 1 | 400 | **4.0%** | 0.0% | 96.0% | 0.0% |
| noise, iid, 1000 days, one series | 1 | 400 | **2.8%** | 0.0% | 97.2% | 0.0% |
| slow drift phi 0.90, 5% of variance | 20 | 400 | **2.8%** | 12.2% | 85.0% | 0.0% |
| rare big loss, zero mean, 1000 days, one series | 1 | 400 | **2.2%** | 11.2% | 86.5% | 0.0% |
| noise, AR(1) 0.5, 120 months | 20 | 400 | **2.0%** | 6.0% | 92.0% | 0.0% |
| noise, AR(1) 0.9, 1000 days | 20 | 400 | **1.2%** | 5.5% | 93.2% | 0.0% |
| mixed AR(1) 0.5 + 0.9 + 0.99, one series | 1 | 400 | **1.0%** | 15.2% | 83.8% | 0.0% |
| noise, iid, 120 months | 20 | 400 | **1.0%** | 3.8% | 95.2% | 0.0% |
| running total of best of 20, 120 months | 20 | 400 | **1.0%** | 1.8% | 0.0% | 97.2% |
| noise, AR(1) 0.3, 1000 days | 20 | 400 | **0.8%** | 7.0% | 92.2% | 0.0% |
| noise, AR(1) 0.5, 1000 days | 20 | 400 | **0.8%** | 6.0% | 93.2% | 0.0% |
| noise, AR(1) 0.95, 1000 days | 20 | 400 | **0.8%** | 15.0% | 84.2% | 0.0% |
| noise, Student t(3), 1000 days | 20 | 400 | **0.8%** | 4.5% | 94.8% | 0.0% |
| noise, AR(1) 0.7, 1000 days | 20 | 400 | **0.5%** | 5.2% | 94.2% | 0.0% |
| noise, GARCH(1,1), 1000 days | 20 | 400 | **0.5%** | 4.2% | 95.2% | 0.0% |
| 21-day moving average + 3x noise | 20 | 400 | **0.2%** | 15.2% | 84.5% | 0.0% |
| 63-day moving average + 3x noise, one series | 1 | 400 | **0.2%** | 7.0% | 92.8% | 0.0% |
| CSV through the reader: monthly, dd/mm/yyyy, decimal comma | 20 | 400 | **0.2%** | 4.5% | 95.2% | 0.0% |
| noise, iid, 250 days | 20 | 400 | **0.2%** | 4.2% | 95.5% | 0.0% |
| noise, iid, 260 weeks | 20 | 400 | **0.2%** | 4.5% | 95.2% | 0.0% |
| +1/-1 position column, 260 weeks | 1 | 400 | **0.0%** | 0.0% | 0.0% | 100.0% |
| 21-day moving average + equal noise | 20 | 400 | **0.0%** | 10.0% | 90.0% | 0.0% |
| 63-day moving average + 3x noise | 20 | 400 | **0.0%** | 22.2% | 77.8% | 0.0% |
| CSV through the reader: P&L in euros next to a quantity column | 20 | 400 | **0.0%** | 0.0% | 0.0% | 100.0% |
| CSV through the reader: strategy next to a benchmark column | 1 | 400 | **0.0%** | 0.0% | 0.0% | 100.0% |
| CSV through the reader: trade list, irregular exit dates | 20 | 400 | **0.0%** | 3.8% | 96.2% | 0.0% |
| noise, 126-day overlapping, 1000 days | 20 | 400 | **0.0%** | 17.5% | 5.2% | 77.2% |
| noise, 21-day overlapping, 1000 days | 20 | 400 | **0.0%** | 0.5% | 99.5% | 0.0% |
| noise, 252-day overlapping, 1000 days | 20 | 400 | **0.0%** | 15.8% | 0.5% | 83.8% |
| noise, 5-day overlapping, 1000 days | 20 | 400 | **0.0%** | 0.0% | 100.0% | 0.0% |
| noise, 63-day overlapping, 1000 days | 20 | 400 | **0.0%** | 18.8% | 58.0% | 23.2% |
| noise, AR(1) 0.99, 1000 days | 20 | 400 | **0.0%** | 46.5% | 6.5% | 47.0% |
| noise, iid, 1000 days | 20 | 400 | **0.0%** | 4.5% | 95.5% | 0.0% |
| position column 0/0.5/1, 260 weeks | 1 | 400 | **0.0%** | 0.0% | 0.0% | 100.0% |
| position column 0/100, 260 weeks | 1 | 400 | **0.0%** | 0.0% | 0.0% | 100.0% |
| price column (random walk), 60 months | 1 | 400 | **0.0%** | 6.2% | 0.0% | 93.8% |
| running total of best of 20, 1000 days | 20 | 400 | **0.0%** | 2.2% | 0.0% | 97.8% |
| running total of best of 20, 260 weeks | 20 | 400 | **0.0%** | 1.5% | 0.0% | 98.5% |
| variants file: noise, 20 variants | 20 | 200 | **0.0%** | 3.5% | 96.5% | 0.0% |

| Real edge (DID NOT FAIL is the right answer) | N declared | Worlds | DID NOT FAIL | CAN'T TELL | NOT DISTINGUISHABLE | REFUSED |
|---|---|---|---|---|---|---|
| edge 1.5, iid, 1000 days | 20 | 400 | **27.8%** | 29.8% | 42.5% | 0.0% |
| edge 1.5, AR(1) 0.3, 1000 days | 20 | 400 | **9.0%** | 23.2% | 67.8% | 0.0% |
| edge 2.0 among 100, iid, 1000 days | 100 | 400 | **36.5%** | 36.2% | 27.3% | 0.0% |
| edge 1.0, one series, 1000 days | 1 | 400 | **62.5%** | 3.0% | 34.5% | 0.0% |
| variants file: plateau of edge 2.5 | 20 | 200 | **91.5%** | 7.0% | 1.5% | 0.0% |

Rule of three: with 200 worlds, 0.0% means below about 1.5% and 400 worlds, 0.0% means below about 0.8%.
<!-- calibration:end -->

What the rows describe:
- *Overlapping*: a rolling average of noise, as with overlapping n-day returns.
- *Moving average + noise*: a 21- or 63-day moving average of noise plus independent noise 1 to 6
  times its size, the shape of smoothed or stale marks.
- *Mixed AR(1)*: the sum of three AR(1) components with φ 0.5, 0.9 and 0.99.
- *Slow drift*: zero-mean noise plus a zero-mean AR(1) component with φ 0.9 to 0.99 holding 1 to 5% of
  the variance.
- *Mean regimes*: a mean of +0.1% or −0.1% a day that switches sign with a 0.5% or 1% daily chance.
- *Rare big loss*: a small steady gain, a 0.4% daily chance of a −12.5% day and Gaussian noise of 0.2%
  a day, tuned so the true mean is zero (option selling, martingale or grid strategies).
- *Market exposure only*: one series with a positive drift; it passes because the null is "zero mean".
- *Deposits*: zero-edge returns plus a deposit of 1 to 3% of equity every 21 days, read as returns.
- *N tried but fewer declared*: the best of the true number of tries, reported with a smaller N.
- *Plateau*: 20 near-copies of one real edge.

The attacks found by the blind reviews, with their measured sizes and the tests that hold them, are in
[`ATTACKS.md`](ATTACKS.md).

## Where each claim is checked

Every sentence of this README, `SKILL.md` and `ATTACKS.md` that says *never*, *always*, *every*,
*only*, *refuses* or *stops* is listed in [`tests/test_claims.py`](tests/test_claims.py) with a test
that runs it on generated files (many shapes, not a few hand-picked ones); the test suite fails if
such a sentence has no entry. The generators draw column names and labels from lists in the tests, so a
synonym outside those lists is not covered; that is why the reader picks a column by itself only when
the file has a single numeric one. The numbers in the generated blocks of this README and in `ATTACKS.md`
are written by `tools/render_docs.py` from `benchmarks/calibration-result.json` and from real runs,
and `check.sh` fails if they differ.

## How this was reviewed

Before release the tool went through four rounds of blind review by AI models (Anthropic's Claude
Opus and Claude Fable), each given only the repository and asked to break it. Every finding was
reproduced before it was fixed or declared; [`ATTACKS.md`](ATTACKS.md) lists them and
[`CHANGELOG.md`](CHANGELOG.md) says what changed.

## Development

```bash
bash check.sh        # tests, generated docs, examples, and an install from a clean clone
python3 benchmarks/calibration.py 400 200   # re-run the calibration, then python3 tools/render_docs.py
```

## References

- Bailey, D. H., & López de Prado, M. (2012). The Sharpe ratio efficient frontier. *Journal of Risk*, 15(2).
- Bailey, D. H., & López de Prado, M. (2014). The deflated Sharpe ratio: Correcting for selection bias,
  backtest overfitting and non-normality. *Journal of Portfolio Management*, 40(5).
- Bailey, D. H., Borwein, J., López de Prado, M., & Zhu, Q. J. (2017). The probability of backtest
  overfitting. *Journal of Computational Finance*, 20(4).
- Harvey, C. R., & Liu, Y. (2015). Backtesting. *Journal of Portfolio Management*, Fall 2015. They
  offer Bonferroni, Holm and BHY haircuts on two-sided p-values with a Lo (2002) autocorrelation
  adjustment.
- Andrews, D. W. K., & Monahan, J. C. (1992). An improved heteroskedasticity and autocorrelation
  consistent covariance matrix estimator. *Econometrica*, 60(4), 953-966.
- Newey, W. K., & West, K. D. (1994). Automatic lag selection in covariance matrix estimation.
  *Review of Economic Studies*, 61(4), 631-653. This tool uses the fixed lag rule commonly attributed
  to this paper, not its automatic selection.
- Lo, A. W., & MacKinlay, A. C. (1988). Stock market prices do not follow random walks: evidence from
  a simple specification test. *Review of Financial Studies*, 1(1), 41-66.
- Dickey, D. A., & Fuller, W. A. (1979). Distribution of the estimators for autoregressive time series
  with a unit root. *Journal of the American Statistical Association*, 74, 427-431. (The 5% cut-off
  of about −2.86 used here is checked by simulation in the tests.)
- Politis, D. N., & Romano, J. P. (1992). A circular block-resampling procedure for stationary data.
  In R. LePage & L. Billard (Eds.), *Exploring the Limits of Bootstrap* (pp. 263-270). Wiley.
- Efron, B. (1979). Bootstrap methods: another look at the jackknife. *Annals of Statistics*, 7(1), 1-26.

Made by [Emergence](https://emergence.augmentedjudgment.com). MIT license.
