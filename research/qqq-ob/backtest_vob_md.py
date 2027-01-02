#!/usr/bin/env python3
"""QQQ backtest of a reconstruction of TradingView 'VOB + Market Delta' (ant187).

The published script is closed-source. Rules below follow the script's public
inputs and tooltips, not the hidden Pine code. Chart-bar delta is an estimate:
true lower-timeframe / footprint delta is not available for the multi-year sample.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import backtest_qqq_ob as bt

OUT = os.path.join(os.path.dirname(__file__), "results_vob_md.json")
PIVOT = 5
MAX_LEG = 100
MAX_OBS = 4
ATR_MULT = 1.0


def pivots(bars, n=PIVOT):
    ph = [None] * len(bars)
    pl = [None] * len(bars)
    for i in range(n, len(bars) - n):
        h = bars[i]["h"]
        l = bars[i]["l"]
        if all(h > bars[i - k]["h"] and h >= bars[i + k]["h"] for k in range(1, n + 1)):
            ph[i] = h
        if all(l < bars[i - k]["l"] and l <= bars[i + k]["l"] for k in range(1, n + 1)):
            pl[i] = l
    return ph, pl


def bar_delta(b):
    # Chart-bar estimate only. Not the script's hidden intrabar formula.
    if b["c"] > b["o"]:
        return b["v"]
    if b["c"] < b["o"]:
        return -b["v"]
    return 0.0


def session_delta(bars):
    cum = [0.0] * len(bars)
    z = [None] * len(bars)
    snap = {}  # date -> cum delta at first bar ending at/after 10:30
    hist = []
    cur_day = None
    run = 0.0
    snapped = False
    for i, b in enumerate(bars):
        if b["d"] != cur_day:
            if cur_day and cur_day in snap:
                hist.append(snap[cur_day])
            cur_day = b["d"]
            run = 0.0
            snapped = False
        run += bar_delta(b)
        cum[i] = run
        if not snapped and b["m"] >= 630:
            snap[b["d"]] = run
            snapped = True
            window = hist[-1000:]
            if len(window) >= 20:
                mu = sum(window) / len(window)
                var = sum((x - mu) ** 2 for x in window) / len(window)
                sd = var ** 0.5
                z[i] = 0.0 if sd == 0 else (run - mu) / sd
        elif snapped and b["d"] in snap and len(hist) >= 20:
            window = hist[-1000:]
            mu = sum(window) / len(window)
            var = sum((x - mu) ** 2 for x in window) / len(window)
            sd = var ** 0.5
            z[i] = 0.0 if sd == 0 else (cum[i] - mu) / sd
    return cum, z


def dealing_discount(bars, i, length=50):
    if i < length:
        return False
    window = bars[i - length + 1 : i + 1]
    hi = max(b["h"] for b in window)
    lo = min(b["l"] for b in window)
    if hi <= lo:
        return False
    eq = (hi + lo) / 2
    band = (hi - lo) * 0.10
    return bars[i]["c"] < eq - band


def build_obs(bars, atr):
    ph, pl = pivots(bars)
    last_ph = None  # (index, price)
    last_pl = None
    used_ph = set()
    bull, bear = [], []
    fvgs = []
    for i in range(len(bars)):
        # confirm pivot PIVOT bars later
        conf = i - PIVOT
        if conf >= PIVOT:
            if ph[conf] is not None:
                last_ph = (conf, ph[conf])
            if pl[conf] is not None:
                last_pl = (conf, pl[conf])
        # FVG on closed bar i, using i-2 and i
        if i >= 2 and atr[i]:
            if bars[i]["l"] > bars[i - 2]["h"] and (bars[i]["l"] - bars[i - 2]["h"]) >= 0.1 * atr[i]:
                fvgs.append({"i": i, "side": "bull", "lo": bars[i - 2]["h"], "hi": bars[i]["l"], "dead": False})
            if bars[i]["h"] < bars[i - 2]["l"] and (bars[i - 2]["l"] - bars[i]["h"]) >= 0.1 * atr[i]:
                fvgs.append({"i": i, "side": "bear", "lo": bars[i]["h"], "hi": bars[i - 2]["l"], "dead": False})
        if last_ph and last_ph[0] not in used_ph and bars[i]["c"] > last_ph[1] and i > last_ph[0]:
            start = max(0, i - MAX_LEG, last_ph[0])
            ob_i = min(range(start, i), key=lambda j: bars[j]["l"])
            a = atr[i] or (bars[ob_i]["h"] - bars[ob_i]["l"])
            lo = bars[ob_i]["l"]
            hi = min(bars[ob_i]["h"], lo + ATR_MULT * a)
            zone = {"form_i": i, "ob_i": ob_i, "lo": lo, "hi": hi, "side": "bull", "dead_i": None}
            if not any(z["dead_i"] is None and not (hi < z["lo"] or lo > z["hi"]) for z in bull):
                bull.append(zone)
                live = [z for z in bull if z["dead_i"] is None]
                if len(live) > MAX_OBS:
                    live[0]["dead_i"] = i
            used_ph.add(last_ph[0])
        if last_pl and bars[i]["c"] < last_pl[1] and i > last_pl[0]:
            # bearish tracked only for completeness; strategy stays long-only
            pass
        for z in bull:
            if z["dead_i"] is None and i > z["form_i"] and bars[i]["c"] < z["lo"]:
                z["dead_i"] = i
        for g in fvgs:
            if not g["dead"] and i > g["i"]:
                mid = (g["lo"] + g["hi"]) / 2
                if g["side"] == "bull" and bars[i]["l"] <= mid:
                    g["dead"] = True
    return bull, fvgs


def fvg_overlap(fvgs, z, i):
    for g in fvgs:
        if g["side"] != "bull" or g["i"] > i or g["dead"]:
            continue
        if not (z["hi"] < g["lo"] or z["lo"] > g["hi"]):
            return True
    return False


def entries_for(bars, obs, fvgs, cum, zscore, fw, mode):
    out = []
    for z in obs:
        left = False
        end = z["dead_i"] if z["dead_i"] is not None else len(bars) - 2
        for i in range(z["form_i"] + 1, end):
            b = bars[i]
            if b["c"] > z["hi"]:
                left = True
            if not left:
                continue
            tapped = b["l"] <= z["hi"] and b["c"] >= z["lo"]
            if not tapped:
                continue
            day = fw.get(b["d"], {})
            below_green = day.get("dn_green") is not None and b["c"] < day["dn_green"]
            near_lower = day.get("dn_red") is not None and (b["l"] <= day["dn_red"] * 1.01)
            sma = day.get("sma20")
            below_sma = sma is not None and b["c"] < sma
            ok = True
            if mode == "tap":
                ok = True
            elif mode == "delta":
                ok = cum[i] > 0
            elif mode == "discount":
                ok = dealing_discount(bars, i)
            elif mode == "fvg":
                ok = fvg_overlap(fvgs, z, i)
            elif mode == "framework":
                ok = (not below_green) and (near_lower or below_sma)
            elif mode == "delta_framework":
                ok = cum[i] > 0 and (not below_green) and (near_lower or below_sma)
            elif mode == "zscore":
                ok = zscore[i] is not None and zscore[i] >= 0.5
            if ok:
                out.append({"i": i, "stop": z["lo"], "tag": mode})
                break
    out.sort(key=lambda x: x["i"])
    return out


def run_tf(name, bars, fw):
    bars = bt.rth(bars)
    atr = bt.atr_series(bars)
    obs, fvgs = build_obs(bars, atr)
    cum, zscore = session_delta(bars)
    last = bt.session_last_index(bars)
    modes = ["tap", "delta", "discount", "fvg", "framework", "delta_framework", "zscore"]
    rows = []
    for mode in modes:
        ents = entries_for(bars, obs, fvgs, cum, zscore, fw, mode)
        for ex in ["same_close", "next_close"]:
            trades = bt.simulate(bars, ents, ex, last)
            base = bt.baseline(bars, ex if ex == "next_close" else "same_close", last)
            rows.append(
                {
                    "mode": mode,
                    "exit": ex,
                    "signals": len(ents),
                    "dev": bt.summarize(trades, end=bt.DEV_END),
                    "holdout": bt.summarize(trades, start=bt.HOLD_START),
                    "baseline_dev": bt.summarize(base, end=bt.DEV_END),
                }
            )
    return {"tf": name, "bars": len(bars), "bull_obs": len(obs), "variants": rows}


def main():
    fw = bt.daily_framework(bt.load_yahoo(os.path.join(bt.DATA, "qqq_1d.json")))
    results = {
        "script": "https://www.tradingview.com/script/vWVjWkvP-VOB-Market-Delta/",
        "reconstruction": True,
        "closed_source": True,
        "delta_note": "Chart-bar delta estimate. Script says built-in delta matches MD+OH v1.5; that formula is not public here.",
        "timeframes": [],
    }
    for name, fn in [("60m", "qqq_60m.json"), ("15m", "qqq_15m.json"), ("5m", "qqq_5m.json")]:
        rec = run_tf(name, bt.load_yahoo(os.path.join(bt.DATA, fn)), fw)
        results["timeframes"].append(rec)
        print(name, "bars", rec["bars"], "bull_obs", rec["bull_obs"])
        for v in rec["variants"]:
            d = v["dev"]
            if not d.get("n"):
                print(f"  {v['mode']:16} {v['exit']:11} n=0")
                continue
            b = v["baseline_dev"]
            excess = round(d["avg_pct"] - b["avg_pct"], 3) if b.get("avg_pct") is not None else None
            print(
                f"  {v['mode']:16} {v['exit']:11} n={d['n']:4} win={d['win_pct']:5} "
                f"avg={d['avg_pct']:7} ex5={d['ex_top5_pct']} h1={d['h1_pct']} h2={d['h2_pct']} "
                f"base={b.get('avg_pct')} excess={excess} hold={v['holdout'].get('n')}"
            )
    json.dump(results, open(OUT, "w"), indent=2)


if __name__ == "__main__":
    main()
