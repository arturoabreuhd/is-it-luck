# Changelog

## 0.1.0 (first public release)

The first published version. Before release the tool went through three rounds of blind review by AI
models (Claude Opus and Claude Fable), each given only the repository and asked to break it. The
pre-release history below lists what each round found and what changed. Pre-release iterations were
never published; their numbers (0.1 to 0.4 during development) are replaced by the round names.

## Pre-release, review round 3

- Slow serial dependence is now detected, not only corrected: when the returns left after removing an
  AR(1) still show a variance ratio with z above 2.5 at any of several horizons (5 to 252 periods), the
  verdict is capped at CAN'T TELL YET with the reason. Variance ratios at those horizons also raise the
  correction when they exceed what the AR(1) explains. Before, moving-average-plus-noise, mixed AR and
  regime shapes got false all-clears in 13-73% of the reviewers' runs; the new rates for every shape are
  in the calibration table.
- Rows typed as cash movements (balance, deposit, withdrawal, credit) are dropped from trade lists.
- At least 30 periods with a result are required (days filled with zero do not count); five trades over
  two months no longer get an all-clear.
- Several columns named like results (`pnl_1`, `pnl_2`...) are read as variants; the report lists every
  numeric column it ignored; duplicate column names stop the run.
- `inf` cells are skipped instead of crashing; two-digit-year dates with dashes are ambiguous and stop
  the run; `--block`, `--blocks`, `--top-k`, `--periods-per-year` and `--strategy` are validated; options
  that change results are listed in the report; `Close Date` is preferred over `Open Date`.
- Benchmark names: S&P 500, QQQ, BTC, Nasdaq, DAX, IBEX, MSCI, ETF and "passive" also flagged.
- The calibration covers every zero-edge shape the reviews found, plus single-series (N = 1) rows.

- Running totals are refused by shape, not by sign: lag-1 above 0.5 and a unit root that a
  Dickey-Fuller test cannot reject at about 5%. Before, a cumulative P&L that started at 0 or crossed
  0 was analysed as returns and could clear the bar (20-30% on monthly or weekly data in the
  reviewer's runs). The Dickey-Fuller cut-off is checked by simulation in the tests.
- Columns holding only -1, 0 and 1 (a position or signal) are refused, except in trade lists
  (R-multiples).
- Files with fewer than 10 result columns no longer get a column picked automatically: name it with
  `--value-col` or `--strategy`. Before, a `fecha,estrategia,indice` file tested `indice`.
- Benchmark names are also recognised in Spanish and Portuguese (indice, mercado, referencia).
- The content-based date detector prefers an exit column (`salida`, `exit`, `close`, `cierre`) or the
  last date column.
- README: slow drift, under-declared tries and deposits declared with calibrated sizes; normal instead
  of Student t quantiles stated; the 1.4% figure scoped to the shapes it was measured on.

## Pre-release, review round 2

- Columns that look like levels (lag-1 above 0.9, no change of sign: a price, an equity curve under an
  unknown name, a running total) are refused, in single files and in variants files. Before, only
  files with open/high/low/close headers, and a `date,close` file could clear the bar.
- Unnamed columns and saved row indexes (0, 1, 2, ...) are ignored; before, a pandas index could win
  "best variant".
- An annual Sharpe above 10 caps the verdict at CAN'T TELL YET with a warning to check the file.
- Serial correlation: AR(1) prewhitening (Andrews & Monahan 1992) before the Newey-West estimate. With
  the fixed rule alone, AR(1) noise with phi 0.9 or 21-day overlapping returns cleared the bar about 40%
  of the time in the reviewer's runs. A warning is printed above lag-1 0.5.
- The date column is also found by content (`Fecha`, `Datum`...); 2-digit years and YYYYMMDD are read;
  an unreadable date column says so and lists the supported formats.
- Rows with unique but irregular dates are read as a trade list.
- `--kind equity` works with any column name.
- Decimal commas with exponents (5,3e-05) are read.
- Prewhitening only when lag-1 autocorrelation is beyond two standard errors, so independent data is not
  penalised or called "correlated".
- Clean one-line errors for binary or non-UTF-8 files, `--n-boot` below 100 and non-positive
  `--periods-per-year`. With one try, the verdict text no longer speaks of "the best of that many".
- Columns named like a benchmark (buy and hold, SPY, index...) are flagged in variants files.
- README and SKILL.md: rare-large-loss strategies, cash flows in equity curves and market exposure without
  alpha declared as limits; calibration extended to AR(1) 0.5-0.9, overlapping returns, rare-loss
  strategies and a market-exposure-only series.

## Pre-release, review round 1

- Verdicts renamed to what the tests support: DID NOT CLEAR THE BAR / CAN'T TELL YET / CLEARED THE BAR.
  They are not probabilities of luck.
- Dates in a/b/yyyy form are ordered once for the whole column; ambiguous files stop with an error
  (`--date-format`).
- Frequency (daily, weekly, monthly...) is read from the spacing of the dates.
- Equity curves become percent returns (`--equity-as-pnl` keeps currency changes).
- A variants file never counts as a declared number of tries; PBO needs at least 10 variants.
- PBO >= 0.5 fails only when the pick also loses out of sample (plateaus of good variants no longer fail).
- "Periods needed" solved with the luck bar shrinking as history grows; no more "no amount of data".
- t-stat and deflated Sharpe use a Newey-West effective sample size; bootstrap switches to blocks
  when periods are correlated. The bootstrap row no longer votes.
- Best periods removed scale with history (about 1 per 300, up to 5).
- Price files (open/high/low/close) are refused; decimal commas (0,5) are detected per column; unreadable
  files give a one-line error.
- README: "What it is / what it is not / known limits", threats to validity, and a table of claims with
  the test or citation behind each; the example output is copied from a run.
- SKILL.md: when not to use it; do not invent the user's strategy from a price file.
- `pytest` declared as a dev extra (`pip install '.[dev]'`); calibration extended (short history, AR(1), variants files).

## Pre-release, first draft

First version, before any review.
