# Changelog

## 0.1.0 (first public release)

The first published version. Before release the tool went through four rounds of blind review by AI
models (Claude Opus and Claude Fable), each given only the repository and asked to break it. The
pre-release history below lists what each round found and what changed; the measured size of every
attack is in `ATTACKS.md`. Pre-release iterations were never published.

## Pre-release, redesign after review round 3

Three rounds kept finding one more input that got a false all-clear. The fix was the design, not
another patch:

- **Asymmetric verdict.** The strong answer is only the negative one, NOT DISTINGUISHABLE FROM LUCK.
  CLEARED THE BAR is gone: the positive answer is DID NOT FAIL THESE CHECKS, and every report ends
  with the list of what was not tested. CAN'T TELL YET is now CAN'T TELL.
- **One reading rule.** The file must settle the result column, what a row is, the date order and
  the spacing of the rows, or an option must; otherwise the run stops and names the option. Removed
  guesses: rows with irregular dates read as trades, several result-named columns read as variants,
  files of 10 or more columns read as variants without `--kind wide`, files without dates assumed
  daily, equity curves with values at or below zero switched silently to currency changes.
- **Less surface.** PBO and the bootstrap are shown and do not vote. Removed: "how much history would
  reach 95%", `--live-fraction`, `--top-k`, `--block`, `--blocks`, `--no-fill`.
- **Generated figures.** Every rate in the README and in `ATTACKS.md` is written by
  `tools/render_docs.py` from `benchmarks/calibration-result.json`, worst row first; `check.sh` fails
  if the text differs.
- **Claims tested on generated inputs.** `tests/test_claims.py` has one test per universal sentence of
  the README, SKILL.md, ATTACKS.md and the report, run on generated files; a new such sentence without
  a test fails the suite. Its fuzzing found that values near 1e300 crashed the statistics; values
  beyond 1e15 are now refused.
- **Calibration** runs in parallel with one seed per world and adds weekly and monthly noise,
  monthly AR(1), and two rows that write a CSV and load it through the reader.
- Errors from bad options are one line, like every other error.

## Pre-release, breadth additions after round 5 (information only; none votes)

- `--holdout-from DATE`: the checks run on the rows before DATE; the rows from DATE on are reported
  apart (annual Sharpe, t with the serial correction, number of periods).
- Trade lists report how many trades are behind the days; fewer than 100 trades get a warning.
- Minimum track record length (Bailey & López de Prado 2012, eq. 13) for 95% confidence that the Sharpe
  is above zero; the tests reproduce the paper's two worked examples (59.895 months; 2.73 years).
- README: the tool is for prepared files, not raw broker exports; White's Reality Check and Hansen SPA
  are named as missing, with the round-5 reviewer's measurement marked as theirs.

## Pre-release, review round 5 (blind review of the round-4 fixes, with generated exports)

The six blocking findings were again in the file reader, each one synonym away from a round-4 fix.
The reader now accepts less instead of knowing more names:
- It picks the result column by itself only when the file has a single numeric column (date, index
  and cumulative columns aside). Any other file needs `--value-col` (or `--kind wide`). This replaces
  the lists of benchmark, strategy, price and cost names next to the result.
- A result-named column whose values cannot be read stops the run; currency signs and codes,
  apostrophe and narrow-space thousands are read; `1.250` without other clues stops unless `--decimal`.
- Any cell in any column that reads like a cash movement (deposit, transfer, funding, credit, bonus,
  interest...) stops the run, except rows typed exactly balance, deposit, withdrawal or transfer in a
  `Type` column, which are dropped.
- Repeated dates outside a trade export stop the run (no more long-format panels summed by day).
- Several date columns: the one named like an exit is used, otherwise the run stops.
- Frequencies need a median gap inside a band (weekly 5-9 days, monthly 26-35, ...); other spacings stop.
- Positions: 10 distinct values or fewer are refused outside trade lists (was 5); a picked column
  named like a position or size stops the run.
- Exit and entry words match inside labels (`Exit_Long`, `Closing`, `Ausstieg`).

## Pre-release, review round 4 (one blind review of the redesign)

All five blocking findings were in the file reader; each now stops with a one-line error:
- A column picked automatically stops the run when it, or another numeric column, is named like a
  benchmark or a strategy, when the file also holds prices (outside a trade export), or when it has
  cost columns (commission, fee, swap, funding). In a file of variants, a benchmark-named column stops
  the run unless `--strategy` names the variant.
- A column with 5 distinct values or fewer is refused as a position or signal (it was only -1/0/1).
- Decimal style: `1.234,56` is read as a decimal comma; a column that reads both ways (`1,250`) stops
  unless the new `--decimal` option settles it.
- `Type` rows: only exact cash types (balance, deposit, withdrawal, transfer) are dropped; credit,
  bonus, funding and adjustment stop the run; an exit or close word anywhere marks an exit row; entry
  rows without exits stop.
- The `%` exception is written into the rule: a `%` column is set aside only when a money column of
  the same name exists.
- Dates with a two-digit year always need `--date-format`.
- Calibration rows added: 0/100 and 0/0.5/1 position columns, and a strategy next to a benchmark
  column read through the file reader.

## Pre-release, review round 3

- Slow serial dependence is now detected, not only corrected: when the returns left after removing an
  AR(1) still show a variance ratio with z above 2.5 at any of several horizons (5 to 252 periods), the
  verdict is capped at CAN'T TELL YET with the reason. Variance ratios at those horizons also raise the
  correction when they exceed what the AR(1) explains. Before, moving-average-plus-noise, mixed AR and
  regime shapes often got false all-clears in the reviewers' runs (sizes in `ATTACKS.md`).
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
  0 was analysed as returns and could clear the bar. The Dickey-Fuller cut-off is checked by simulation in the tests.
- Columns holding only -1, 0 and 1 (a position or signal) are refused, except in trade lists
  (R-multiples).
- Files with fewer than 10 result columns no longer get a column picked automatically: name it with
  `--value-col` or `--strategy`. Before, a `fecha,estrategia,indice` file tested `indice`.
- Benchmark names are also recognised in Spanish and Portuguese (indice, mercado, referencia).
- The content-based date detector prefers an exit column (`salida`, `exit`, `close`, `cierre`) or the
  last date column.
- README: slow drift, under-declared tries and deposits declared with calibrated sizes; normal instead
  of Student t quantiles stated; the lowest false-pass figure scoped to the shapes it was measured on.

## Pre-release, review round 2

- Columns that look like levels (lag-1 above 0.9, no change of sign: a price, an equity curve under an
  unknown name, a running total) are refused, in single files and in variants files. Before, only
  files with open/high/low/close headers, and a `date,close` file could clear the bar.
- Unnamed columns and saved row indexes (0, 1, 2, ...) are ignored; before, a pandas index could win
  "best variant".
- An annual Sharpe above 10 caps the verdict at CAN'T TELL YET with a warning to check the file.
- Serial correlation: AR(1) prewhitening (Andrews & Monahan 1992) before the Newey-West estimate. With
  the fixed rule alone, AR(1) noise with phi 0.9 or 21-day overlapping returns often cleared the bar
  in the reviewer's runs. A warning is printed above lag-1 0.5.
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
