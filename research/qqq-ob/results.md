# QQQ intraday order-block backtest

Prepared Saturday, January 2, 2027 (ET). Real Yahoo Finance bars only. Nothing was added to the live desk. No paid data, no orders.

## Script used

The follow-up source is TradingView **VOB + Market Delta** by ant187:
https://www.tradingview.com/script/vWVjWkvP-VOB-Market-Delta/

That script is closed-source. Pine source requests returned unauthorized. The retest below follows the script's public inputs, not hidden code:

- Structure pivot length 5. An order block forms when a bar closes through the last unbroken pivot.
- Max leg search 100 bars. Zone height defaults to ATR cap, multiplier 1.
- Max 4 order blocks per side. Overlap filter skips a new overlapping zone.
- Mitigation default is close beyond the zone.
- Market delta resets on the RTH session. Confirmed z-score is off by default; z threshold 0.5 when used.
- Premium/discount uses a 50-bar dealing range. FVG is the 3-bar wick gap.

Chart-bar delta here is an estimate (`+volume` on an up-close, `−volume` on a down-close). The script says its built-in delta matches MD+OH v1.5, but that formula is not public in this workspace. True lower-timeframe delta is therefore **untested**.

## Bottom line

**No repeatable QQQ intraday edge survived.** Neither the first order-block reconstruction nor the later VOB + Market Delta reconstruction cleared the Stage 3 bar: positive after costs, positive in both halves, still positive without the top 5 trades, and stable across years.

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

## VOB + Market Delta reconstruction on QQQ

Hourly, through Dec 28, 2026, stop at the zone low, 2 bp cost:

| Rule | Exit | n | Win % | Avg net % | Ex-top-5 % | H1 % | H2 % |
|---|---|---:|---:|---:|---:|---:|---:|
| Bull OB tap | Same-day close | 77 | 39.0 | −0.010 | −0.105 | −0.080 | +0.058 |
| Bull OB tap | Next close | 75 | 25.3 | −0.079 | −0.233 | −0.103 | −0.055 |
| Tap + session cum delta > 0 | Next close | 36 | 38.9 | +0.170 | −0.160 | +0.322 | +0.018 |
| Tap + discount | Next close | 48 | 20.8 | −0.080 | −0.290 | −0.131 | −0.030 |
| Tap + desk framework | Next close | 44 | 20.5 | −0.195 | −0.422 | −0.216 | −0.174 |
| Tap + z-score ≥ 0.5 | Next close | 17 | 23.5 | −0.019 | −0.591 | −0.216 | +0.157 |

No hourly slice stayed positive without its top 5 trades. 15-minute and 5-minute taps also failed that check. FVG overlap produced only 1 hourly trade, so that confluence is untested.

## Strategy decision

Do **not** add an order-block setup to the live desk or the Stage 4 preview. The published VOB + Market Delta script did not produce a repeatable QQQ intraday edge under these reconstructed rules.

If this is paper-logged later, the only rule worth watching is the hourly plain retest with the wide stop and next-close exit. It is **untested as a live edge** and failed the 2025 year check. It is not a replacement for the frozen hourly lower-green retest lead already on the preview.

## Files

- `backtest_qqq_ob.py` — first-pass reconstruction
- `backtest_qqq_ob_stops.py` — wider-stop / no-stop pass
- `backtest_vob_md.py` — VOB + Market Delta reconstruction
- `results.json`, `results_stops.json`, `results_vob_md.json` — full ledgers
