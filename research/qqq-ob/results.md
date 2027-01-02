# QQQ intraday order-block backtest

Prepared Saturday, January 2, 2027 (ET). Real Yahoo Finance bars only. Nothing was added to the live desk. No paid data, no orders.

## Bottom line

**No repeatable QQQ intraday edge survived.** Volume order-block retests, with or without the desk framework filters, did not clear the Stage 3 bar: positive after costs, positive in both halves, still positive without the top 5 trades, and stable across years.

The closest hourly slice is a **paper note only**, not a strategy to trade:

- Hourly bullish order-block retest, wide stop, exit next session close
- Through Dec 28, 2026: n=148, 45.9% win, **+0.120%** net, PF 1.30, both halves positive, ex-top-5 **+0.024%**
- Ordinary next-close baseline: **+0.032%**
- **2025 lost money: −0.111%** across 52 trades
- Holdout after Dec 29: 1 trade, stopped out, −0.597%

That is not repeatable enough to add to the desk.

## What was tested

The original TradingView pine file named in the desk notes (`01_swingtrader_bands_regime_vob.pine`) is not in this repo. The test uses a closed-bar reconstruction of a volume order block, plus the desk framework:

1. **Order block:** last down-close candle before a bullish displacement. Displacement = up-close, range at least 1× ATR14, volume at least 1.2× the prior 20-bar average.
2. **Retest:** price must first close above the block, then trade back into it and close back above the block low.
3. **Framework filters:** reconstructed daily red/green bands, daily 20 SMA, prior-day VIX vs its 252-day median, and no long below the daily lower green band.
4. **Long only.** Stage 3 found no short tier.
5. **Entry:** next bar open after the retest close. Cost: 2 bp round trip. One position at a time.
6. **Sample:** hourly QQQ from Feb 5, 2024 through Dec 31, 2026. 15-minute and 5-minute QQQ only cover Oct 7–Dec 31, 2026.

Development stats stop on **Dec 28, 2026**. Dec 29 onward is holdout and was not used to choose rules.

## First pass: stop at the order-block low

Hourly, through Dec 28, 2026:

| Filter | Exit | n | Win % | Avg net % | Ex-top-5 % | H1 % | H2 % |
|---|---|---:|---:|---:|---:|---:|---:|
| Plain retest | Same-day close | 168 | 38.1 | −0.070 | −0.121 | −0.070 | −0.070 |
| Plain retest | Next close | 151 | 37.7 | +0.058 | −0.040 | +0.117 | 0.000 |
| Framework + high VIX | Same-day close | 53 | 49.1 | +0.054 | −0.092 | +0.063 | +0.046 |
| Framework + high VIX | Next close | 50 | 36.0 | +0.099 | −0.193 | +0.343 | −0.145 |

Every hourly variant failed the ex-top-5 check. Same-day holds lost or went flat.

15-minute and 5-minute samples are one selloff-then-bounce stretch. Some averages beat a deeply negative ordinary-bar baseline, but every slice turned negative without its top 5 trades. That is not an edge.

## Second pass: wider stop or no stop

Only one hourly slice stayed positive after removing the top 5 trades:

| Rule | n | Win % | Avg net % | Ex-top-5 % | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Hourly plain retest, stop = block low − 0.5 ATR, next close | 148 | 45.9 | +0.120 | +0.024 | +0.242 | **−0.111** | +0.249 |

It fails 2025, has a sub-50% win rate, and the leftover edge after the top 5 trades is +0.024%. Framework + high VIX with the same wide stop was +0.089% overall and −0.048% without the top 5 trades.

## Strategy decision

Do **not** add an order-block setup to the live desk or the Stage 4 preview.

If this is paper-logged later, the only rule worth watching is the hourly plain retest with the wide stop and next-close exit. It is **untested as a live edge** and failed the 2025 year check. It is not a replacement for the frozen hourly lower-green retest lead already on the preview.

## Files

- `backtest_qqq_ob.py` — first pass
- `backtest_qqq_ob_stops.py` — wider-stop / no-stop pass
- `results.json`, `results_stops.json` — full ledgers
