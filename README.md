# is-it-luck

**Is your backtest real, or did you try enough variants until one looked good?**

`is-it-luck` reads a backtest (a trade list, returns per period, an equity curve, or all the variants you
tried) and says in plain words whether the result clears the bar for luck, given how many variants you
tried: **DID NOT CLEAR THE BAR**, **CAN'T TELL YET**, or **CLEARED THE BAR**.

It ships as a **Claude Code skill** (your own Claude runs it when you ask "is this real?") and as a small
Python package with **no dependencies**. MIT licensed.

## What it is, what it is not, known limits

**It is** a battery of statistical checks for **one** backtest result (returns or P&L per period, a
trade list, or an equity curve), plus the number of variants **you say** you tried. It answers one
question: can this result be told apart from the best of N tries that had no edge?

**It is not**
- a strategy validator or a backtester. It never sees your rules, code, data quality, costs, fills or
  look-ahead bugs. A buggy backtest can clear the bar;
- a forecast. Clearing the bar says nothing about future returns;
- a probability that your result is luck. The verdict says whether a bar was cleared;
- a tool for price series, indicator values or signals. It needs the strategy's results per period. It
  refuses files with open/high/low/close headers, columns that look like levels (a price, or a running
  total even when it starts at 0 or crosses 0) and columns that hold only −1, 0 and 1 (a position or
  signal). The level test is statistical, so a few such columns get through; see the "files that are
  not returns" rows of the calibration;
- able to see a loss that has not happened yet. Strategies that win small and lose rarely but big
  (option selling, martingale, grid) can clear the bar on a calm history: in the calibration, the best
  of 20 zero-mean strategies of that shape cleared it 31.5% of the time over 1,000 days and
  98.2% over 250 days (a single such series: 2.0%);
- a test of alpha. Without a benchmark the null hypothesis is "zero mean", so plain market exposure
  counts as an edge: a series with only market exposure (annual Sharpe 0.84, 4,000 days) cleared the bar
  93.0% of the time declared as one try, and 41.5% declared as 20. To test excess return, pass
  your strategy minus its benchmark as one column;
- investment advice.

**Known limits**
- **N is self-reported.** Under-report it and the luck checks are too kind. In the calibration, the
  best of 20 zero-edge tries declared as 1 cleared the bar 59.8% of the time; the best of 200 declared
  as 20, 3.5%; the best of 1,000 declared as 20, 18.5%. The math treats the N tries as
  independent: near-identical variants make the bar too harsh.
- **Serial dependence is corrected for AR(1) shapes and detected, not corrected, beyond them.** The
  effective sample size uses AR(1) prewhitening, Newey-West and variance ratios at several horizons. When
  what is left after the AR(1) part still shows dependence (a variance-ratio z above 2.5 at some horizon),
  the verdict is capped at CAN'T TELL YET with the reason. **The worst simulated dependent shape still
  cleared the bar 32.0% of the time** (a mean that switches between +0.1% and −0.1% a day with a 0.5% daily chance, best of 20; one such series alone: 20.5%): slow swings in the mean over one history
  cannot be told from an edge that existed in that period. Every dependent shape and its rate is in the
  calibration table.
- **Equity curves must be net of cash flows**, and trade lists should not contain them. Rows typed as
  balance, deposit, withdrawal or credit are dropped from trade lists; an equity curve cannot be cleaned.
  A zero-edge curve with a deposit every 21 days cleared the bar 41.5% (1% deposits) and 88.5%
  (2%) of the time as a single series, and 28.2% (1%) and 100% (3%) as the best of 20.
- **Trade lists count P&L on the exit day.** Open positions are not marked to market, so day-to-day
  risk and streaks inside a trade are invisible. Give daily marked-to-market returns if you have them.
- **Calibrated on simulated data only.** Gaussian, Student-t, GARCH and the dependent and rare-loss
  shapes listed in the table. No real market data.
- **Positive skew is credited.** The deflated Sharpe formula rewards positive skew, so for jackpot-style
  results (a few huge wins) it can read higher than the t-stat. The best-periods check is there for
  that case.
- **One history.** The two-halves check is a crude look at stability, not out-of-sample validation.
- **Short histories have little power.** At least 30 periods, and at least 30 periods with a result
  (days filled with zero between trades do not count), are required; real edges on one or two years of
  data often get CAN'T TELL YET or DID NOT CLEAR THE BAR.
- **One-sided.** It asks whether the average period made money, not whether a short strategy lost it.
- **The overfitting test (PBO) needs at least 10 variants**, with their returns aligned on the same
  dates.
- No risk-free rate is subtracted.
- The tests use normal quantiles, not Student t, even for short samples; on 30 periods this makes the
  single-test bar slightly lower than a t-based one.

## How this was reviewed

Before release, the tool went through three rounds of blind review by AI models (Anthropic's Claude Opus
and Claude Fable), each given only the repository and asked to break it: to find zero-edge inputs that
get CLEARED THE BAR, claims the code does not back, and limits the README does not state. Every finding
was reproduced before it was fixed or declared. What changed in each round is in
[`CHANGELOG.md`](CHANGELOG.md), and every zero-edge shape the reviewers found is a row in the
calibration table, with whatever rate it got.

## The checks

| # | Check | What it asks | Source |
|---|---|---|---|
| 1 | **Deflated Sharpe** | How confident can we be that your Sharpe is more than the best-of-N luck effect? And how much history at this Sharpe would reach 95%? Assumes the N tries are independent and that, without an edge, each would look like noise of the same length: similar variants make it too harsh, unreported ones too kind. | Bailey & López de Prado (2014); PSR from Bailey & López de Prado (2012) |
| 2 | **Multiple-testing bar** | Is your t-stat above the Bonferroni bar for N tries? What is your Sharpe after that haircut? | Harvey & Liu (2015), Bonferroni variant, one-sided normal p-values (the paper uses two-sided t) |
| 3 | **Overfitting of the selection** | Split history into in/out-of-sample every possible way (CSCV): does picking the in-sample winner help out of sample? This grades the *choice among variants*, not the strategy: near-identical good variants score about 0.5, so a high score only counts against you when the pick also loses out of sample. A low score alone is not evidence of skill: the verdict also needs the first two checks. Needs at least 10 variants. | Bailey, Borwein, López de Prado & Zhu (2017) |
| 4 | **Without the best periods** | Does the result survive losing its best few periods (about 1 per 300 periods, up to 5)? | Heuristic |
| 5 | **Two halves** | Did both halves of the history make money? | Heuristic |
| 6 | **Bootstrap** (shown, does not vote) | Resample periods (or blocks, if they are correlated) thousands of times: how wide is the plausible Sharpe range? | Efron (1979); circular block bootstrap of Politis & Romano (1992) |
| + | **Paper → live** (optional) | Arithmetic: if live trading kept only a fraction of the backtest's average edge, what would be left? | McLean & Pontiff (2016) measured published predictors earning about 26% less out of sample and 58% less after publication |

The t-stat and deflated Sharpe use an effective sample size corrected for serial correlation (AR(1)
prewhitening as in Andrews & Monahan 1992 when lag-1 autocorrelation is beyond two standard errors,
then a Newey-West Bartlett estimate with the fixed lag rule 4(T/100)^(2/9)), so streaky P&L is not counted as more evidence than it is. Two guards protect the
verdict: a column that looks like levels or a signal is refused, and an annual Sharpe above 10 caps the
verdict at CAN'T TELL YET with a warning to check the file.

The most important input is **N, the number of variants you tried**: parameter sets, rule tweaks,
markets, timeframes, including the ones you threw away. The tool cannot see them; only you can count them.

## Use it with Claude Code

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

```bash
python3 skills/is-it-luck/scripts/is_it_luck.py my_backtest.csv --trials 30
# or, after `pip install .`:
is-it-luck my_backtest.csv --trials 30 --json
```

Example on the synthetic `examples/lucky_trades.csv` (320 trades; three jackpot wins carry everything).
Output copied from a run, cut after the explanation of the best-days check:

```
IS IT LUCK?  examples/lucky_trades.csv
Series: Profit USD · 670 days (2022-01-05 -> 2023-11-05) · 365 per year
Annual Sharpe 0.83 · variants tried: 30

VERDICT: DID NOT CLEAR THE BAR
With 30 tries, this result is within what the best of that many strategies with no edge tends to show (failed: Deflated Sharpe (30 tries), Multiple-testing bar (30 tries)). That does not prove there is no edge: a real but modest edge on this much history often lands here too. It means this backtest alone is not evidence of one.

  [FAIL] Deflated Sharpe (30 tries)                 DSR 0.09 (pass >= 0.95)
  [FAIL] Multiple-testing bar (30 tries)            t 1.12 vs needed 2.94
  [ n/a] Overfitting of the selection (CSCV / PBO)  needs every variant's returns
  [FAIL] Without the 2 best days                    Sharpe 0.83 -> -0.07
  [pass] Two halves                                 1.12 | 0.42
  [info] Bootstrap by day (90% range)               Sharpe -0.48 to 1.53

In plain words:
  - Deflated Sharpe (30 tries): The best of 30 strategies with no edge would show an annual Sharpe of about 1.53 on this much history. Yours is 0.83. Confidence (deflated Sharpe) that yours is more than that luck effect: 9%. If the Sharpe stayed where it is, about 5,551 days in total would reach 95% (670 now).
  - Multiple-testing bar (30 tries): With 30 tries, a result needs t = 2.94 to keep the chance of any false find among them under 5% (Bonferroni, one-sided); yours is 1.12. Sharpe after this haircut: 0.83 -> 0.00.
  - Overfitting of the selection (CSCV / PBO): Not run: this test needs the returns of every variant you tried, side by side (one column each).
  - Without the 2 best days: Your 2 best days out of 670 made 105% of the total. Without them the total is -158.8 and the annual Sharpe -0.07 (was 0.83).
  ...
```

### Options

| Option | Meaning |
|---|---|
| `--trials N` | Variants tried in total. Without it the tool never says CLEARED THE BAR. |
| `--strategy COL` | In a variants file, the one you chose. Default: the best by Sharpe, but only with 10 or more result columns; with fewer, name the column with `--strategy` or `--value-col`. |
| `--value-col`, `--date-col` | Pick the columns explicitly (e.g. your strategy column in a file that also holds a benchmark). |
| `--date-format` | `auto` (default: decided once for the whole column; stops if the file does not settle it), `ymd`, `mdy`, `dmy`. |
| `--periods-per-year` | Default: read from the spacing of the dates (252 or 365 daily, 52 weekly, 12 monthly...). |
| `--kind` | Force `returns`, `trades`, `equity` or `wide` if auto-detection guesses wrong. |
| `--equity-as-pnl` | Treat an equity column as currency changes instead of percent returns. |
| `--no-fill` | For trade lists, do not add zero days between trades. |
| `--live-fraction F` | Paper-to-live arithmetic: keep a share `F` of the average edge, same noise. |
| `--block B` | Bootstrap block length. Default: 1, or about T^(1/3) when consecutive periods are correlated. |
| `--n-boot`, `--seed` | Bootstrap draws (5,000) and seed (7). Output is deterministic for a given seed. |
| `--blocks` | CSCV blocks (16; an even number of at least 4). |
| `--top-k` | Best periods to remove (1 to a tenth of the periods). |

Any option that changes results (`--kind`, `--periods-per-year`, `--block`, `--blocks`, `--top-k`,
`--no-fill`) is listed in the report as "changed from its default".
| `--json` | Machine-readable report. |

### Input formats

- **Returns or P&L per period**: `date,return` (or `pnl`, `profit`...), daily or any regular frequency.
  Percent or currency both work if position size is constant. If the account compounds, give percent
  returns or the equity curve.
- **Trade list**: one row per trade with an exit date and P&L. Trades are summed per day; days without
  trades count as zero. Exports with separate Entry/Exit rows (a `Type` column) are handled: only exit
  rows are used. Rows whose `Type` is a cash movement (balance, deposit, withdrawal, credit) are dropped.
  A column named like a cumulative total is not picked as the result column, and a running total under
  any name is refused as levels (see above).
- **Equity curve**: `date,equity` (or `balance`, `nav`; any other name with `--kind equity`) is turned into
  period returns, e[t] / e[t-1] − 1. It must be net of deposits and withdrawals.
- **All variants** (enables the overfitting test): `date,variant_a,variant_b,...` with one column per
  variant, aligned by date. Do not include a benchmark column. With fewer than 10 result columns the
  tool will not choose one by itself.
- Dates: `YYYY-MM-DD` (with or without time), `YYYYMMDD`, epoch seconds or milliseconds, or `a/b/YYYY`
  (also `a.b.YYYY`, `a-b-YYYY` and 2-digit years), whose order is decided once for the whole column. The
  date column is found by its name or, failing that, by its content (so `Fecha` or `Datum` work).
- Rows with irregular dates and no steady daily, weekly or monthly spacing are read as a trade list.
- Unnamed columns and columns holding 0, 1, 2, ... (a saved row index) are ignored. Duplicate column
  names stop the run. Several columns named like results (`pnl_1`, `pnl_2`...) are read as variants.
  "How the file was read" lists the column used and every numeric column ignored.
- Two-digit-year dates with dashes (`20-01-01`) are ambiguous and stop the run: pass `--date-format`.

## How the verdict is decided

All thresholds live in one place (`THRESHOLDS` in `battery.py`). DSR ≥ 0.95 and the 5% family-wise
level are the conventional choices of the cited papers. The others (DSR warning at 0.5, PBO < 0.2 to pass
and ≥ 0.5 to fail, 1 best period per 300, "keeps half its Sharpe") are this tool's own judgment calls, not
published values.

- **DID NOT CLEAR THE BAR**: a core check fails (deflated Sharpe < 0.5; t-stat below 1.645, the
  single-test 5% level; or PBO ≥ 0.5 with a pick that loses out of sample), or none of the core checks
  passes.
- **CLEARED THE BAR**: every core check that ran passes (DSR ≥ 0.95, t-stat above the Bonferroni bar,
  PBO < 0.2 if it ran), neither robustness check (best periods, halves) fails, at most one warns, and
  `--trials` was given.
- **CAN'T TELL YET**: everything in between.

How strict that is: passing DSR ≥ 0.95 requires the Sharpe to beat the *expected best* of N
zero-edge tries by 1.645 standard errors, which is stricter than the Bonferroni bar (for N = 20, about
t ≈ 3.5 against 2.81). With a single series the DSR gate is usually the binding one. The calibration
below shows what that strictness buys and where it does not hold: false all-clears on zero-edge data
range from 0% to 100% depending on the shape of the data. The worst rows are the limits listed at the
top. The price of the strictness is power: real but modest edges often do not clear it.

## Calibration on simulated worlds

`benchmarks/calibration.py 400 200` builds synthetic worlds, picks the best of N strategies in each (as
a researcher would) unless the row says "one series", declares N, and counts verdicts. Unless a row says
otherwise the data are daily, 1,000 days, with zero true edge, so **CLEARED THE BAR is a false
all-clear**. In the "real edges" rows one strategy has a real annual Sharpe of 1.0 to 2.0 and CLEARED is
the right answer. REFUSED counts files the tool would not analyse. Every row is published as it came
out; the rows include every zero-edge shape that the blind reviews found.

| Scenario | N declared | Worlds | CLEARED THE BAR | CAN'T TELL YET | DID NOT CLEAR | REFUSED |
|---|---|---|---|---|---|---|
| **Independent noise** | | | | | | |
| noise, iid, 1000 days | 20 | 400 | **0.0%** | 5.2% | 94.8% | 0.0% |
| noise, iid, 250 days | 20 | 400 | **0.5%** | 5.0% | 94.5% | 0.0% |
| noise, iid, 1000 days, one series | 1 | 400 | **6.2%** | 0.2% | 93.5% | 0.0% |
| noise, GARCH(1,1), 1000 days | 20 | 400 | **0.5%** | 4.0% | 95.5% | 0.0% |
| noise, Student t(3), 1000 days | 20 | 400 | **0.0%** | 2.2% | 97.8% | 0.0% |
| **Serial dependence** | | | | | | |
| noise, AR(1) 0.3, 1000 days | 20 | 400 | **0.8%** | 5.0% | 94.2% | 0.0% |
| noise, AR(1) 0.5, 1000 days | 20 | 400 | **0.5%** | 3.2% | 96.2% | 0.0% |
| noise, AR(1) 0.7, 1000 days | 20 | 400 | **1.0%** | 4.8% | 94.2% | 0.0% |
| noise, AR(1) 0.9, 1000 days | 20 | 400 | **1.8%** | 7.2% | 91.0% | 0.0% |
| noise, AR(1) 0.95, 1000 days | 20 | 400 | **0.8%** | 14.2% | 85.0% | 0.0% |
| noise, AR(1) 0.99, 1000 days | 20 | 400 | **0.0%** | 42.5% | 4.5% | 53.0% |
| noise, 5-day overlapping, 1000 days | 20 | 400 | **0.0%** | 0.2% | 99.8% | 0.0% |
| noise, 21-day overlapping, 1000 days | 20 | 400 | **0.0%** | 0.8% | 99.2% | 0.0% |
| noise, 63-day overlapping, 1000 days | 20 | 400 | **0.0%** | 13.5% | 58.2% | 28.2% |
| noise, 126-day overlapping, 1000 days | 20 | 400 | **0.0%** | 20.8% | 5.0% | 74.2% |
| noise, 252-day overlapping, 1000 days | 20 | 400 | **0.0%** | 14.5% | 0.0% | 85.5% |
| 21-day moving average + equal noise | 20 | 400 | **0.0%** | 13.5% | 86.5% | 0.0% |
| 21-day moving average + 3x noise | 20 | 400 | **0.2%** | 12.8% | 87.0% | 0.0% |
| 63-day moving average + 3x noise | 20 | 400 | **0.2%** | 21.8% | 78.0% | 0.0% |
| 63-day moving average + 6x noise | 20 | 400 | **8.5%** | 16.5% | 75.0% | 0.0% |
| 63-day moving average + 3x noise, one series | 1 | 400 | **0.0%** | 11.0% | 89.0% | 0.0% |
| mixed AR(1) 0.5 + 0.9 + 0.99 | 20 | 400 | **2.2%** | 59.2% | 38.5% | 0.0% |
| mixed AR(1) 0.5 + 0.9 + 0.99, one series | 1 | 400 | **0.0%** | 15.8% | 84.2% | 0.0% |
| slow drift phi 0.99, 1% of variance | 20 | 400 | **18.2%** | 23.5% | 58.2% | 0.0% |
| slow drift phi 0.99, 2% of variance | 20 | 400 | **27.8%** | 28.2% | 44.0% | 0.0% |
| slow drift phi 0.95, 5% of variance | 20 | 400 | **6.2%** | 17.2% | 76.5% | 0.0% |
| slow drift phi 0.90, 5% of variance | 20 | 400 | **2.8%** | 10.0% | 87.2% | 0.0% |
| slow drift phi 0.99, 2%, one series | 1 | 400 | **14.5%** | 3.5% | 82.0% | 0.0% |
| mean regimes +-0.1%/day, 0.5% daily switch | 20 | 400 | **32.0%** | 31.8% | 36.2% | 0.0% |
| mean regimes +-0.1%/day, 1% daily switch | 20 | 400 | **9.0%** | 20.8% | 70.2% | 0.0% |
| mean regimes, 0.5% switch, one series | 1 | 400 | **20.5%** | 0.5% | 79.0% | 0.0% |
| **Shapes no return-based test can see** | | | | | | |
| rare big loss, zero mean, 1000 days | 20 | 400 | **31.5%** | 29.0% | 39.5% | 0.0% |
| rare big loss, zero mean, 250 days | 20 | 400 | **98.2%** | 1.8% | 0.0% | 0.0% |
| rare big loss, zero mean, 1000 days, one series | 1 | 400 | **2.0%** | 9.8% | 88.2% | 0.0% |
| market exposure only (Sharpe 0.84), 4000 days | 20 | 200 | **41.5%** | 28.0% | 30.5% | 0.0% |
| market exposure only (Sharpe 0.84), 4000 days | 1 | 200 | **93.0%** | 3.0% | 4.0% | 0.0% |
| deposits 1% every 21 days, zero edge, one series | 1 | 400 | **41.5%** | 0.5% | 58.0% | 0.0% |
| deposits 2% every 21 days, zero edge, one series | 1 | 400 | **88.5%** | 0.8% | 10.8% | 0.0% |
| deposits 1% every 21 days, zero edge | 20 | 400 | **28.2%** | 52.2% | 19.5% | 0.0% |
| deposits 3% every 21 days, zero edge | 20 | 400 | **100.0%** | 0.0% | 0.0% | 0.0% |
| noise, 20 tried but 1 declared | 1 | 400 | **59.8%** | 0.5% | 39.8% | 0.0% |
| noise, 200 tried but 20 declared | 20 | 200 | **3.5%** | 35.0% | 61.5% | 0.0% |
| noise, 1000 tried but 20 declared | 20 | 200 | **18.5%** | 68.0% | 13.5% | 0.0% |
| **Files that are not returns** | | | | | | |
| running total of best of 20, 1000 days | 20 | 400 | **0.0%** | 3.2% | 0.0% | 96.8% |
| running total of best of 20, 120 months | 20 | 400 | **0.2%** | 0.8% | 0.0% | 99.0% |
| running total of best of 20, 260 weeks | 20 | 400 | **0.0%** | 2.5% | 0.0% | 97.5% |
| price column (random walk), 60 months | 1 | 400 | **0.0%** | 6.0% | 0.0% | 94.0% |
| +1/-1 position column, 260 weeks | 1 | 400 | **0.0%** | 0.0% | 0.0% | 100.0% |
| **Real edges (power: CLEARED is the right answer)** | | | | | | |
| edge 1.5, iid, 1000 days | 20 | 400 | 27.5% | 28.5% | 44.0% | 0.0% |
| edge 1.5, AR(1) 0.3, 1000 days | 20 | 400 | 8.8% | 21.0% | 70.2% | 0.0% |
| edge 2.0 among 100, iid, 1000 days | 100 | 400 | 42.0% | 30.0% | 28.0% | 0.0% |
| edge 1.0, one series, 1000 days | 1 | 400 | 62.3% | 1.0% | 36.8% | 0.0% |
| **Variants files** | | | | | | |
| variants file: noise, 20 variants | 20 | 200 | **0.0%** | 5.5% | 94.5% | 0.0% |
| variants file: plateau of edge 2.5 | 20 | 200 | **4.5%** | 94.5% | 1.0% | 0.0% |

Raw output: [`benchmarks/calibration-result.txt`](benchmarks/calibration-result.txt). With 400 worlds,
0% means "below about 0.75%"; with 200, "below about 1.5%" (rule of three). The bootstrap does not vote,
so the runs use 100 bootstrap draws.

What the rows describe:
- *Moving average + noise*: a 21- or 63-day moving average of noise plus independent noise 1 to 6 times
  its size, the shape of smoothed or stale marks on top of daily noise.
- *Mixed AR(1)*: the sum of three AR(1) components with φ 0.5, 0.9 and 0.99.
- *Slow drift*: zero-mean noise plus a zero-mean AR(1) component with φ 0.9 to 0.99 holding 1-5% of the
  variance.
- *Mean regimes*: a mean of +0.1% or −0.1% a day that switches sign with a 0.5% or 1% daily chance.
- *Rare big loss*: a small steady gain, a 0.4% daily chance of a −12.5% day and Gaussian noise of 0.2%
  a day, tuned so the true mean is zero (option selling, martingale or grid strategies).
- *Market exposure only*: one series with a positive drift and no selection; it clears because the null
  is "zero mean", not "no better than the market".
- *Deposits*: zero-edge returns plus a deposit of 1-3% of equity every 21 days, read as returns.
- *N tried but fewer declared*: the best of the true number of tries, reported with a smaller N.
- *Plateau*: 20 near-copies of one real edge; it clears the deflated-Sharpe and Bonferroni bars, but
  PBO is near 0.5 because the variants are interchangeable, so the tool says CAN'T TELL YET.

## Threats to validity

| Threat | What the tool does | What it does not do |
|---|---|---|
| Selection among many tries (data snooping) | Deflated Sharpe and Bonferroni bar for the N you declare; PBO if you give the variants | Count tries you did not report, or tell how similar they were |
| Serial dependence (streaks, multi-day holds, overlapping or smoothed returns) | AR(1)-prewhitened Newey-West plus variance ratios at several horizons for the effective sample size; block bootstrap when consecutive periods are correlated; caps the verdict at CAN'T TELL YET when dependence beyond AR(1) is detected | Remove the effect fully; detect every slow swing (see the dependent rows of the calibration) |
| Rare large losses not yet seen | Nothing beyond the sample skew | See a crash that is not in the history (see the rare-big-loss rows above) |
| Market exposure mistaken for skill | Will not pick a column by itself in files with fewer than 10 result columns; flags columns named like a benchmark (several languages) | Separate alpha from beta: give strategy minus benchmark |
| Slow swings or regimes in the mean | Variance ratios raise the correction and cap the verdict when significant | Tell a slow swing from a real edge over one history (see the slow-drift and regime rows) |
| Deposits and withdrawals | Drops cash-movement rows from trade lists | Clean an equity curve: deposits in it are read as returns |
| Fat tails and skew | Deflated Sharpe uses the sample skew and kurtosis | Model regime changes or volatility clusters explicitly |
| A few lucky periods carry everything | Removes the best periods and re-measures | Tell a lucky period from an intended payoff (e.g. a tail hedge that pays rarely) |
| The period you happened to test | Two halves must both make money | Replace data the strategy has never seen |
| Look-ahead, survivorship, costs, fills | Nothing: it only sees the results | Audit how the backtest was built |
| Wrong reading of the file | Decides date order and decimal style once per column and stops when unclear; finds the date by name or content; reads frequency from date spacing; reads irregular dates as trades; ignores index columns; refuses OHLC files, level-like columns (prices, running totals) and −1/0/1 columns; caps the verdict when the Sharpe is implausible; prints how the file was read | Guess a column it cannot identify (pass `--value-col`) |

## Claims in this README and where they are checked

| Claim | Evidence |
|---|---|
| The deflated Sharpe matches the published formula | `test_dsr_matches_bailey_lopez_de_prado_2014_example` reproduces the paper's worked example (DSR 0.9004, SR₀ 0.1132) |
| "Periods needed" is where the deflated Sharpe reaches 95% | `test_periods_needed_is_where_dsr_reaches_95` |
| More declared tries lower the deflated Sharpe (checked for N = 1, 10, 100, 1000) | `test_more_trials_lower_the_deflated_sharpe` |
| Without `--trials` there is no CLEARED THE BAR | `test_undeclared_trials_never_gives_all_clear`, `test_strategy_plus_benchmark_file_never_gets_all_clear` |
| Near-identical good variants are not failed by PBO | `test_pbo_plateau_of_good_variants_is_not_called_overfit` and the plateau row of the calibration |
| Serial correlation shrinks the effective sample | `test_serial_correlation_shrinks_effective_sample` |
| Dates, decimals, frequency, equity curves and price files are read as described | the loader tests in `tests/test_isitluck.py` |
| Running totals are refused even when they start at 0 or cross 0; −1/0/1 position columns are refused; files with fewer than 10 result columns need the column named | `test_running_totals_are_refused_even_when_they_cross_zero`, `test_round3_running_total_repro_is_refused`, `test_signal_column_is_refused_but_r_multiple_trades_are_not`, `test_small_wide_file_requires_naming_the_column` |
| Stationary autocorrelated returns are not refused as levels | `test_stationary_autocorrelated_returns_are_not_refused` |
| The Dickey-Fuller cut-off −2.86 is the 5% point for a random walk | `test_dickey_fuller_5pct_critical_value_by_simulation` (simulated 5% quantile between −3.0 and −2.7) |
| Slow swings raise the correction | `test_slow_drift_raises_the_inflation_factor` |
| Slow dependence never gets an all-clear in the tested shape; the dependence check is quiet on independent and AR(1) data | `test_slow_dependence_never_gets_an_all_clear` (at most 2 of 40 seeds), `test_residual_dependence_is_quiet_on_independent_and_ar1_data` |
| Cash rows dropped; fewer than 30 periods with a result refused; several result columns read as variants; duplicate headers, `inf`, ambiguous 2-digit years and bad options stop cleanly | `test_cash_rows_in_a_trade_list_are_dropped`, `test_five_trades_are_too_few`, `test_several_result_columns_are_read_as_variants`, `test_duplicate_headers_and_inf_cells`, `test_two_digit_year_with_dashes_is_ambiguous`, `test_bad_options_are_refused` |
| Level-like columns (prices, running totals) are refused; index columns ignored; date found by content; irregular dates read as trades | `test_level_series_is_refused`, `test_pandas_index_column_is_ignored`, `test_date_column_found_by_content`, `test_trade_list_with_unique_irregular_dates_is_read_as_trades` |
| An implausible Sharpe caps the verdict | `test_absurd_sharpe_caps_verdict` |
| The prewhitened correction matches theory for AR(1) | `test_strong_autocorrelation_inflation_matches_theory` (φ = 0.9: (1+φ)/(1−φ) = 19, within 25%) |
| Bad files and bad options give an error, not a traceback | `test_unreadable_files_give_clean_errors`, `test_constant_and_short_series_give_clean_errors`, `test_cli_errors_are_clean`, `test_more_clean_errors` (binary, non-UTF-8, `--n-boot 0`, `--periods-per-year 0`) |
| Overlapping returns are deflated; independent data is not penalised | `test_overlapping_returns_are_deflated`, `test_independent_data_is_not_called_correlated` |
| False all-clear and detection rates | `benchmarks/calibration.py`, output in `benchmarks/calibration-result.txt` |
| Published figures (McLean & Pontiff, Harvey & Liu) | the references below |

## Development

```bash
python3 -m pip install '.[dev]'       # editable (-e) needs pip >= 21.3
python3 -m pytest -q tests            # Python 3.9+
python3 examples/make_examples.py     # regenerate the synthetic examples
python3 benchmarks/calibration.py 400 200   # reproduces the calibration table (about an hour)
```

## References

- Bailey, D. H., & López de Prado, M. (2012). The Sharpe ratio efficient frontier. *Journal of Risk*, 15(2).
- Bailey, D. H., & López de Prado, M. (2014). The deflated Sharpe ratio: Correcting for selection bias,
  backtest overfitting and non-normality. *Journal of Portfolio Management*, 40(5).
- Bailey, D. H., Borwein, J., López de Prado, M., & Zhu, Q. J. (2017). The probability of backtest
  overfitting. *Journal of Computational Finance*, 20(4).
- Harvey, C. R., & Liu, Y. (2015). Backtesting. *Journal of Portfolio Management*, Fall 2015. They offer
  Bonferroni, Holm and BHY haircuts on two-sided p-values with a Lo (2002) autocorrelation adjustment.
  This tool uses Bonferroni on one-sided p-values, which is a lower bar than theirs (2.94 instead of 3.14
  at 30 tries), and corrects for autocorrelation with prewhitened Newey-West instead.
- McLean, R. D., & Pontiff, J. (2016). Does academic research destroy stock return predictability?
  *Journal of Finance*, 71(1), 5-32.
- Andrews, D. W. K., & Monahan, J. C. (1992). An improved heteroskedasticity and autocorrelation
  consistent covariance matrix estimator. *Econometrica*, 60(4), 953-966. (AR(1) prewhitening.)
- Newey, W. K., & West, K. D. (1994). Automatic lag selection in covariance matrix estimation.
  *Review of Economic Studies*, 61(4), 631-653. This tool uses the fixed lag rule 4(T/100)^(2/9) commonly
  attributed to this paper, not its automatic selection.
- Politis, D. N., & Romano, J. P. (1992). A circular block-resampling procedure for stationary data. In
  R. LePage & L. Billard (Eds.), *Exploring the Limits of Bootstrap* (pp. 263-270). Wiley.
- Efron, B. (1979). Bootstrap methods: another look at the jackknife. *Annals of Statistics*, 7(1), 1-26.
- Lo, A. W., & MacKinlay, A. C. (1988). Stock market prices do not follow random walks: evidence from a
  simple specification test. *Review of Financial Studies*, 1(1), 41-66. (Variance ratio.)
- Dickey, D. A., & Fuller, W. A. (1979). Distribution of the estimators for autoregressive time series
  with a unit root. *Journal of the American Statistical Association*, 74, 427-431. (The 5% cut-off of
  about −2.86 used here is checked by simulation in the tests.)

Made by [Emergence](https://emergence.augmentedjudgment.com). MIT license.
