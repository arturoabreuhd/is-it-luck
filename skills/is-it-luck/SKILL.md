---
name: is-it-luck
description: Checks whether a trading backtest result clears the bar for luck and overfitting, given how many variants were tried, and explains the verdict in plain words. Use when the user shares backtest results (a CSV of trades, daily or monthly returns, an equity curve, or several variants side by side) and asks if the strategy is real, robust, overfit, "too good to be true", or worth trading; or asks about deflated Sharpe, probability of backtest overfitting (PBO/CSCV), data snooping, or multiple testing on a strategy.
---

# Is it luck?

Runs a fixed battery of checks on a backtest and gives one of three verdicts:
**DID NOT CLEAR THE BAR**, **CAN'T TELL YET**, or **CLEARED THE BAR**. Pure Python 3.9+, no
dependencies, nothing to install.

## When to use it, and when not

Use it when the user has the **results** of a strategy (returns or P&L per period, a trade list, an
equity curve, or the results of every variant) and wants to know whether the result could be luck
given how many variants they tried.

Do **not** use it, or say clearly what it cannot tell, when:
- the file holds market prices, indicator values or signals rather than strategy results (the tool
  refuses files with open/high/low/close headers, columns that look like levels, such as a
  single price column or a running total of P&L, and columns holding only -1, 0 and 1). Explain that a backtest has to be run first and ask for the exact rules and
  how many variants they tried. Do not invent the user's strategy and backtest it on your own
  initiative: an answer about a strategy you made up is not an answer about theirs. Only if the user
  asks you to build the backtest, do it, count every variant you run as a try, and say that costs,
  slippage and the rules are your assumptions;
- the user asks whether the strategy will make money, is safe to trade, or how much to allocate. The
  tool does not answer that, and you should not either;
- the user wants the backtest itself audited (look-ahead bias, survivorship, costs, fills, bugs). The
  tool only sees the results; say so and, if asked, review the backtest code separately;
- there are fewer than 30 periods, or fewer than 30 periods with a result (a few trades spread over
  months). The tool will refuse; say more history or more trades are needed.
- the strategy wins small and loses rarely but big (option selling, martingale, grid, averaging down).
  You may run it, but say first that no test on past returns can see a crash that is not in the
  history, and that such strategies clear the bar easily on a calm sample.
- the question is whether the strategy beats the market. Without a benchmark the tool tests "made
  money", so a long-only strategy in a rising market can clear the bar with no skill. Ask for the
  strategy minus its benchmark as one column, or say that the verdict does not separate alpha from beta.
- the file is an equity curve with deposits or withdrawals in it. Ask for a curve net of cash flows,
  or returns, before running.

For jackpot-style results (a few huge wins), the deflated Sharpe can read higher than the t-stat,
because its formula credits positive skew; point to the best-periods check, which covers that case.

Always say, in one line, the limits that apply to this file: the count of tries is self-reported;
trade lists only see P&L on exit days; serial correlation is only partly corrected; one history is
not out-of-sample evidence.

## Steps

1. **Find the data.** Locate the CSV the user means: look in the current folder and the paths the user
   gave; do not search the whole disk. Accepted shapes (auto-detected):
   - returns or P&L per period (daily, weekly, monthly...): a date column and one value column;
   - a trade list: one row per trade with an exit date and a P&L or return column
     (platform exports with separate Entry/Exit rows are fine: only exit rows are used);
   - an equity / balance / NAV curve (turned into percent returns);
   - a file of variants: a date column and one column per variant tried (needed for the
     overfitting test, which wants at least 10). If the user has their variants in separate files,
     merge them into one such file, aligned by date. Do not put a benchmark column in it.
     With fewer than 10 result columns the tool will not pick one by itself: ask the user which
     column is their strategy and pass it with `--value-col`.
   - not a running total or cumulative P&L, and not a position or signal column: the tool needs
     results per period and refuses those shapes. If the user only has a cumulative column, take
     its differences first (and say you did).
   If there is no CSV, help the user export one from their backtester before going further.

2. **Get the number of tries.** Ask how many variants they tried in total before picking this
   one: parameter sets, rule tweaks, markets, timeframes, including ones they dropped. This is
   the most important input. If they genuinely do not know, make a stated, generous estimate
   (e.g. 20 knobs x 3 settings tried is not 1) and say that you assumed it. Never quietly use 1.
   Without `--trials` the tool never gives CLEARED THE BAR.

3. **Run it.** The script is in this skill's folder:
   ```bash
   python3 "<this skill's base directory>/scripts/is_it_luck.py" path/to/backtest.csv --trials N
   ```
   Useful options: `--json` (structured output), `--value-col` / `--date-col` (if auto-detection
   picks the wrong column), `--date-format dmy|mdy` (when the tool says the dates are ambiguous),
   `--periods-per-year` (if the frequency it read is wrong), `--strategy COL` (the variant they chose
   in a file of variants; otherwise the best by Sharpe is tested, with 10 or more columns), `--live-fraction 0.5` (optional
   paper-to-live arithmetic).
   Then check the `Series:` line and the "How the file was read" lines against the file: start and
   end dates, number of periods, periods per year (252/365 daily, 52 weekly, 12 monthly), which
   column was used. If the file was read as variants but one column is a benchmark or buy-and-hold,
   re-run with `--value-col` and the real `--trials`. If the script exits with `error:`, read it: it
   says what shape it saw and what to give instead. Fix the input and re-run; do not force a file
   the tool refused through by other means.

4. **Explain the verdict** in plain language, in the user's language:
   - Lead with the verdict and one sentence on why. Give the t-stat next to the bar it needed.
   - DID NOT CLEAR THE BAR means the backtest alone is not evidence of an edge for that many tries.
     It does not prove the strategy is worthless: a real but modest edge on a short history often
     lands there too. Say so.
   - CLEARED THE BAR means the result is hard to explain as the best of N tries with no edge, under
     the tool's assumptions. It says nothing about costs, slippage, capacity or the future, and some
     zero-edge shapes still clear it (rare big losses, market exposure, slow regimes, deposits,
     under-reported tries: the README gives the rates). Name the ones that could apply to this user.
   - CAN'T TELL YET because of slow dependence (the reason names a variance ratio) means the returns
     move in slow swings that one history cannot separate from an edge. Say so plainly.
   - Then the checks that failed or warned, one line each, with the numbers from the report.
   - Say what would change the verdict (more history or out-of-sample data, an honest lower count of
     tries, the variants file so PBO can run).

## Rules

- Report the tool's numbers; do not round a FAIL into a pass or add optimism it did not give.
- Do not change settings to get a different verdict. Thresholds are fixed in
  `scripts/isitluck/battery.py` (`THRESHOLDS`) and documented in the README.
- This is a statistics check, not investment advice. Do not tell the user to trade or not trade.
- Do not call the verdict a probability of luck. The tool computes no such probability.
- If PBO shows `n/a`, say that the selection-overfitting test could not run and what file it needs.
  If PBO is high but the pick still made money out of sample, say the variants were probably
  near-identical and that PBO grades the choice among them, not the strategy.
- If the report notes that consecutive periods are correlated, say that the tool corrected for it
  (AR(1) prewhitening plus Newey-West) and that strongly streaky results can still look better than
  they are. If the report says the Sharpe is implausibly high, check the file before anything else.

## What the checks mean (for your explanation)

| Check | Question it answers |
|---|---|
| Deflated Sharpe | How confident can we be that the Sharpe is more than the best-of-N luck effect? Also: how much history at this Sharpe would reach 95%. (Bailey & Lopez de Prado 2014) |
| Multiple-testing bar | Is the t-stat above the Bonferroni bar for N tries, and what is the Sharpe after that haircut? (Harvey & Liu 2015) |
| Overfitting of the selection (PBO) | Across many in-sample/out-of-sample splits, does picking the in-sample winner help out of sample? (Bailey, Borwein, Lopez de Prado & Zhu 2017) |
| Without the best periods | Does the result survive dropping its best few periods (about 1 per 300, up to 5)? |
| Two halves | Did both halves of the history make money? |
| Bootstrap (info) | How wide is the range of plausible Sharpes when periods are resampled? Does not vote. |
