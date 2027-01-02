#!/usr/bin/env python3
"""Second-pass stop check for the QQQ order-block retest.

The first pass used a stop at the order-block low. Win rates were low, so this
pass tests two pre-set alternatives only: a wider stop and no stop.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import backtest_qqq_ob as bt

OUT = os.path.join(os.path.dirname(__file__), "results_stops.json")


def simulate_stop(bars, entries, exit_mode, last_of_day, stop_mode, atr):
    trades = []
    busy = -1
    for e in entries:
        i = e["i"]
        if i <= busy or i + 1 >= len(bars):
            continue
        entry_i = i + 1
        entry = bars[entry_i]["o"]
        a = atr[i] or 0
        if stop_mode == "wide":
            stop = e["stop"] - 0.5 * a
        elif stop_mode == "none":
            stop = None
        else:
            stop = e["stop"]
        if entry <= 0:
            continue
        if exit_mode == "next_close":
            end = bt.next_session_close_index(bars, entry_i, last_of_day)
            if end is None:
                continue
        else:
            end = last_of_day[bars[entry_i]["d"]]
        exit_i, exit_px, reason = end, bars[end]["c"], exit_mode
        if stop is not None:
            for j in range(entry_i, end + 1):
                if bars[j]["l"] <= stop:
                    exit_i, exit_px, reason = j, stop, "stop"
                    break
        ret = (exit_px / entry - 1) - bt.COST
        trades.append({"entry_d": bars[entry_i]["d"], "ret": ret, "reason": reason})
        busy = exit_i
    return trades


def main():
    daily = bt.load_yahoo(os.path.join(bt.DATA, "qqq_1d.json"))
    vix = bt.vix_map(bt.load_yahoo(os.path.join(bt.DATA, "vix_1d.json")))
    fw = bt.daily_framework(daily)
    out = {"variants": []}
    for tf, fn in [("60m", "qqq_60m.json"), ("15m", "qqq_15m.json"), ("5m", "qqq_5m.json")]:
        bars = bt.rth(bt.load_yahoo(os.path.join(bt.DATA, fn)))
        atr = bt.atr_series(bars)
        obs = bt.find_bull_obs(bars, atr)
        last = bt.session_last_index(bars)
        for mode in ["plain", "framework_high_vix"]:
            entries = bt.build_entries(bars, obs, fw, vix, mode)
            for stop_mode in ["wide", "none"]:
                for ex in ["same_close", "next_close"]:
                    trades = simulate_stop(bars, entries, ex, last, stop_mode, atr)
                    rec = {
                        "tf": tf,
                        "mode": mode,
                        "stop": stop_mode,
                        "exit": ex,
                        "dev": bt.summarize(trades, end=bt.DEV_END),
                        "holdout": bt.summarize(trades, start=bt.HOLD_START),
                    }
                    out["variants"].append(rec)
                    d = rec["dev"]
                    if d.get("n"):
                        print(
                            f"{tf:4} {mode:20} {stop_mode:5} {ex:11} n={d['n']:4} "
                            f"win={d['win_pct']:5} avg={d['avg_pct']:7} ex5={d['ex_top5_pct']} "
                            f"h1={d['h1_pct']} h2={d['h2_pct']}"
                        )
    json.dump(out, open(OUT, "w"), indent=2)


if __name__ == "__main__":
    main()
