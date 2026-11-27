---
name: is-it-luck
description: Checks whether a trading backtest result can be told apart from luck, given how many variants were tried, and explains the verdict in plain words. Use when the user shares backtest results (a CSV of trades, daily or monthly returns, an equity curve, or several variants side by side) and asks if the strategy is real, robust, overfit, "too good to be true", or worth trading; or asks about deflated Sharpe, probability of backtest overfitting (PBO/CSCV), data snooping, or multiple testing on a strategy.
---

# Is it luck?

Runs a fixed battery of checks on a backtest and gives one of three verdicts:

- **NOT DISTINGUISHABLE FROM LUCK**: the result is within what the best of N no-edge tries shows.
  The one strong answer.
- **CAN'T TELL**: mixed results, or something in the data the tool cannot judge.
- **DID NOT FAIL THESE CHECKS**: it passed the listed checks and nothing more.

Pure Python 3.9+, no dependencies, nothing to install.

## When to use it, and when not

Use it when the user has the **results** of a strategy (returns or P&L per period, a trade list, an
equity curve, or the results of every variant) and wants to know whether the result could be luck
given how many variants they tried.

Do **not** use it, or say clearly what it cannot tell, when:
- the file holds market prices, indicator values or signals rather than strategy results. Explain that
  a backtest has to be run first and ask for the rules and how many variants they tried. Do not invent
  the user's strategy and backtest it on your own initiative. Only if the user asks you to build the
  backtest, do it, count every variant you run as a try, and say that costs and rules are your
  assumptions;
- the user asks whether the strategy will make money, is safe to trade, or how much to allocate. The
  tool does not answer that, and you should not either;
- the user wants the backtest itself audited (look-ahead, survivorship, costs, fills, bugs). The tool
  only sees results; say so and, if asked, review the backtest code separately;
- the strategy wins small and loses rarely but big (option selling, martingale, grid). You may run
  it, but say first that no test on past returns can see a crash that is not in the history;
- the question is whether it beats the market. The tool tests "made money", so market exposure counts
  as an edge. Ask for strategy minus benchmark as one column;
- the file is an equity curve with deposits or withdrawals in it. Ask for a curve net of cash flows.

## Steps

1. **Find the data.** Look in the current folder and the paths the user gave; do not search the whole
   disk. Shapes: returns or P&L per period with a date; a trade list with exit dates (Entry/Exit
   exports are fine); an equity, balance or NAV curve; a file of variants (one column per variant,
   aligned by date, no benchmark column). If the user only has a cumulative P&L column, take its
   differences first and say you did.

2. **Get the number of tries.** Ask how many variants they tried in total before picking this one:
   parameter sets, rule tweaks, markets, timeframes, including the ones they dropped. If they do not
   know, make a stated, generous estimate (20 knobs x 3 settings is not 1) and say that you assumed it.
   Never quietly use 1.

3. **Run it.** The script is in this skill's folder:
   ```bash
   python3 "<this skill's base directory>/scripts/is_it_luck.py" path/to/backtest.csv --trials N
   ```
   If it exits with `error:`, read it: the error names the option that settles what the file left
   open (`--value-col`, `--kind trades`, `--kind wide` with `--strategy`, `--date-format`,
   `--periods-per-year`, `--decimal`, `--equity-as-pnl`). Choose the option from what the user told you or ask
   them; do not pick one only to get past the error. If the tool refused the column as levels or a
   signal, do not force it through: ask for the results per period.
   Then check the `Series:` line and "How the file was read" against the file: dates, number of
   periods, periods per year, which column was used.

4. **Explain the verdict** in the user's language:
   - Lead with the verdict and one sentence on why; give the t-stat next to the bar it needed.
   - NOT DISTINGUISHABLE FROM LUCK: this backtest alone is not evidence of an edge for that many
     tries. It does not prove the strategy is worthless; a real but modest edge on a short history
     often lands there too.
   - DID NOT FAIL THESE CHECKS: say exactly that, never "it is real" or "it passed". Then read the
     report's "Not tested" list and name the items that could apply to this user (deposits, rare big
     losses, market exposure, slow regimes, uncounted tries).
   - CAN'T TELL: give the reason the report states.
   - Then the checks that failed or warned, one line each, with the report's numbers.
   - Say what would change the verdict: more history or data the strategy has never seen, an honest
     count of tries.

## Rules

- Report the tool's numbers; do not round a FAIL into a pass or add optimism it did not give.
- Do not change settings to get a different verdict. Thresholds are fixed in
  `scripts/isitluck/battery.py` (`THRESHOLDS`).
- This is a statistics check, not investment advice. Do not tell the user to trade or not trade.
- Do not call the verdict a probability of luck.
- The overfitting test (PBO), the bootstrap range, the minimum track record, the held-out period
  (`--holdout-from`) and the trade count are information: they do not vote. If the user has data the
  strategy was not built on, pass its first date with `--holdout-from` and report that part apart.
- The tool is for prepared files (a date and one net result column). If the user hands a raw broker
  export, build that file with them (net of costs, no deposits) and say what you did.
