#!/usr/bin/env python3
"""QQQ intraday order-block + GEX framework backtest.

Real Yahoo Finance bars only. No paid feeds, no orders, no live-desk changes.
Holdout: 2026-12-29 onward is reported separately and is not used to choose rules.
"""
from __future__ import annotations

import json
import math
import os
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DATA = "/tmp/qqq-ob"
OUT = os.path.join(os.path.dirname(__file__), "results.json")
COST = 0.0002  # 2 bp round trip, Stage 3 intraday
DEV_END = "2026-12-28"
HOLD_START = "2026-12-29"


def load_yahoo(path):
    raw = json.load(open(path))
    res = raw["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    bars = []
    for i, t in enumerate(ts):
        o, h, l, c, v = q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i]
        if None in (o, h, l, c) or h <= 0:
            continue
        dt = datetime.fromtimestamp(t, tz=timezone.utc).astimezone(ET)
        bars.append(
            {
                "t": t,
                "dt": dt,
                "d": dt.strftime("%Y-%m-%d"),
                "m": dt.hour * 60 + dt.minute,
                "o": float(o),
                "h": float(h),
                "l": float(l),
                "c": float(c),
                "v": float(v or 0),
            }
        )
    return bars


def rth(bars):
    return [b for b in bars if 570 <= b["m"] < 960]


def atr_series(bars, n=14):
    out = [None] * len(bars)
    trs = []
    for i, b in enumerate(bars):
        if i == 0:
            tr = b["h"] - b["l"]
        else:
            pc = bars[i - 1]["c"]
            tr = max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc))
        trs.append(tr)
        if i >= n:
            out[i] = sum(trs[i - n + 1 : i + 1]) / n
    return out


def sma(vals, n, i):
    if i + 1 < n:
        return None
    w = vals[i - n + 1 : i + 1]
    if any(x is None for x in w):
        return None
    return sum(w) / n


def pctile(xs, p):
    if not xs:
        return None
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return s[f]
    return s[f] * (c - k) + s[c] * (k - f)


def daily_framework(daily):
    """Desk-style daily bands from prior bars only. Reconstruction, not Swingtrader's private formula."""
    closes = [b["c"] for b in daily]
    vols = [b["v"] for b in daily]
    scores_dn, scores_up = [], []
    rows = []
    for i, b in enumerate(daily):
        rec = {"d": b["d"], "sma20": sma(closes, 20, i - 1) if i else None}
        if i < 60:
            rows.append(rec)
            continue
        # score history uses completed bars before today
        dn_hist, up_hist = [], []
        for j in range(1, i):
            prev = daily[j - 1]["c"]
            if prev <= 0:
                continue
            move_dn = max(0.0, (prev - daily[j]["l"]) / prev)
            move_up = max(0.0, (daily[j]["h"] - prev) / prev)
            vel = abs(daily[j]["c"] - prev) / prev
            vma = sma(vols, 20, j - 1) or daily[j]["v"] or 1
            vr = daily[j]["v"] / vma if vma else 1
            vr = min(4.0, max(0.25, vr))
            scale = math.sqrt(vr)
            dn_hist.append((move_dn + vel) * scale)
            up_hist.append((move_up + vel) * scale)
        anchor = daily[i - 1]["c"]
        rec["anchor"] = anchor
        rec["dn_red"] = anchor * (1 - (pctile(dn_hist, 0.90) or 0))
        rec["dn_green"] = anchor * (1 - (pctile(dn_hist, 0.99) or 0))
        rec["up_red"] = anchor * (1 + (pctile(up_hist, 0.90) or 0))
        rec["up_green"] = anchor * (1 + (pctile(up_hist, 0.99) or 0))
        rows.append(rec)
    return {r["d"]: r for r in rows}


def vix_map(vix):
    closes = [(b["d"], b["c"]) for b in vix]
    out = {}
    for i, (d, c) in enumerate(closes):
        window = [x[1] for x in closes[max(0, i - 252) : i]]  # prior 252, no today
        med = pctile(window, 0.5) if len(window) >= 200 else None
        out[d] = {"close": c, "prior": closes[i - 1][1] if i else None, "median": med}
    return out


def find_bull_obs(bars, atr, vol_mult=1.2, lookback=8):
    """Closed-bar bullish volume order blocks. No lookahead."""
    obs = []
    vol = [b["v"] for b in bars]
    for i in range(21, len(bars)):
        a = atr[i - 1]
        if not a:
            continue
        b = bars[i]
        vma = sma(vol, 20, i - 1)
        if not vma or b["v"] < vol_mult * vma:
            continue
        if not (b["c"] > b["o"] and (b["h"] - b["l"]) >= a):
            continue
        ob_i = None
        for j in range(i - 1, max(20, i - lookback) - 1, -1):
            if bars[j]["c"] < bars[j]["o"]:
                ob_i = j
                break
        if ob_i is None:
            continue
        z = bars[ob_i]
        obs.append(
            {
                "form_i": i,
                "ob_i": ob_i,
                "lo": z["l"],
                "hi": z["h"],
                "mid": (z["l"] + z["h"]) / 2,
                "vol_ratio": b["v"] / vma,
            }
        )
    return obs


def session_last_index(bars):
    last = {}
    for i, b in enumerate(bars):
        last[b["d"]] = i
    return last


def next_session_close_index(bars, i, last_of_day):
    d = bars[i]["d"]
    for j in range(i + 1, len(bars)):
        if bars[j]["d"] != d:
            return last_of_day[bars[j]["d"]]
    return None


def simulate(bars, entries, exit_mode, last_of_day):
    """One position at a time. Enter next bar open. Exit by rule. 2 bp cost."""
    trades = []
    busy_until = -1
    for e in entries:
        i = e["i"]
        if i <= busy_until or i + 1 >= len(bars):
            continue
        entry_i = i + 1
        entry = bars[entry_i]["o"]
        stop = e["stop"]
        if entry <= 0 or stop >= entry:
            continue
        exit_i = None
        exit_px = None
        reason = None
        if exit_mode == "same_close":
            exit_i = last_of_day[bars[entry_i]["d"]]
            # walk stop until session end
            for j in range(entry_i, exit_i + 1):
                if bars[j]["l"] <= stop:
                    exit_i, exit_px, reason = j, stop, "stop"
                    break
            if exit_px is None:
                exit_px, reason = bars[exit_i]["c"], "same_close"
        elif exit_mode == "next_close":
            end = next_session_close_index(bars, entry_i, last_of_day)
            if end is None:
                continue
            for j in range(entry_i, end + 1):
                if bars[j]["l"] <= stop:
                    exit_i, exit_px, reason = j, stop, "stop"
                    break
            if exit_px is None:
                exit_i, exit_px, reason = end, bars[end]["c"], "next_close"
        elif exit_mode == "r15":
            risk = entry - stop
            target = entry + 1.5 * risk
            end = last_of_day[bars[entry_i]["d"]]
            for j in range(entry_i, end + 1):
                if bars[j]["l"] <= stop:
                    exit_i, exit_px, reason = j, stop, "stop"
                    break
                if bars[j]["h"] >= target:
                    exit_i, exit_px, reason = j, target, "target"
                    break
            if exit_px is None:
                exit_i, exit_px, reason = end, bars[end]["c"], "same_close"
        else:
            raise ValueError(exit_mode)
        ret = (exit_px / entry - 1) - COST
        trades.append(
            {
                "entry_d": bars[entry_i]["d"],
                "exit_d": bars[exit_i]["d"],
                "entry": entry,
                "exit": exit_px,
                "ret": ret,
                "reason": reason,
                "tag": e.get("tag", ""),
            }
        )
        busy_until = exit_i
    return trades


def baseline(bars, exit_mode, last_of_day, sample_every=3):
    entries = []
    for i in range(30, len(bars) - 2, sample_every):
        a_stop = bars[i]["c"] * 0.99
        entries.append({"i": i, "stop": a_stop, "tag": "base"})
    # baseline uses a wide stop so it measures ordinary drift, not stop noise
    trades = []
    busy = -1
    for e in entries:
        i = e["i"]
        if i <= busy or i + 1 >= len(bars):
            continue
        entry_i = i + 1
        entry = bars[entry_i]["o"]
        if exit_mode == "next_close":
            end = next_session_close_index(bars, entry_i, last_of_day)
            if end is None:
                continue
        else:
            end = last_of_day[bars[entry_i]["d"]]
        ret = (bars[end]["c"] / entry - 1) - COST
        trades.append({"entry_d": bars[entry_i]["d"], "ret": ret})
        busy = end
    return trades


def summarize(trades, start=None, end=None):
    xs = []
    for t in trades:
        d = t["entry_d"]
        if start and d < start:
            continue
        if end and d > end:
            continue
        xs.append(t["ret"])
    n = len(xs)
    if not n:
        return {"n": 0}
    wins = sum(1 for x in xs if x > 0)
    avg = sum(xs) / n
    gp = sum(x for x in xs if x > 0)
    gl = -sum(x for x in xs if x < 0)
    pf = (gp / gl) if gl > 0 else (999 if gp > 0 else 0)
    ordered = sorted(xs, reverse=True)
    ex5 = ordered[5:] if n > 5 else []
    # halves by trade order
    mid = n // 2
    h1 = xs[:mid]
    h2 = xs[mid:]
    return {
        "n": n,
        "win_pct": round(100 * wins / n, 1),
        "avg_pct": round(100 * avg, 3),
        "pf": round(pf, 2),
        "h1_pct": round(100 * (sum(h1) / len(h1)), 3) if h1 else None,
        "h2_pct": round(100 * (sum(h2) / len(h2)), 3) if h2 else None,
        "ex_top5_pct": round(100 * (sum(ex5) / len(ex5)), 3) if ex5 else None,
        "sum_pct": round(100 * sum(xs), 2),
    }


def build_entries(bars, obs, fw, vix, mode):
    entries = []
    used = set()
    last_leave = {}
    for ob in obs:
        key = (ob["ob_i"], round(ob["lo"], 4), round(ob["hi"], 4))
        if key in used:
            continue
        left = False
        for i in range(ob["form_i"] + 1, min(len(bars) - 2, ob["form_i"] + 40)):
            b = bars[i]
            if b["c"] < ob["lo"]:
                break  # invalidated
            if b["c"] > ob["hi"]:
                left = True
            if not left:
                continue
            # retest: trade back into the zone and close back above the low
            if b["l"] <= ob["hi"] and b["c"] >= ob["lo"]:
                day = fw.get(b["d"], {})
                vx = vix.get(b["d"], {})
                high_vix = vx.get("prior") is not None and vx.get("median") is not None and vx["prior"] > vx["median"]
                below_green = day.get("dn_green") is not None and b["c"] < day["dn_green"]
                near_lower = False
                if day.get("dn_red"):
                    near_lower = b["l"] <= day["dn_red"] * 1.005 or b["c"] <= day["dn_red"] * 1.01
                sma = day.get("sma20")
                below_sma = sma is not None and b["c"] < sma
                tag_ok = True
                if mode == "plain":
                    tag_ok = True
                elif mode == "high_vix":
                    tag_ok = high_vix
                elif mode == "framework":
                    tag_ok = (not below_green) and (near_lower or below_sma)
                elif mode == "framework_high_vix":
                    tag_ok = high_vix and (not below_green) and (near_lower or below_sma)
                elif mode == "avoid_below_green":
                    tag_ok = not below_green
                if tag_ok:
                    entries.append({"i": i, "stop": ob["lo"], "tag": mode})
                    used.add(key)
                    break
    entries.sort(key=lambda x: x["i"])
    return entries


def run_tf(name, bars, fw, vix):
    bars = rth(bars) if name != "1d" else bars
    atr = atr_series(bars)
    obs = find_bull_obs(bars, atr)
    last = session_last_index(bars)
    modes = ["plain", "avoid_below_green", "high_vix", "framework", "framework_high_vix"]
    exits = ["same_close", "next_close", "r15"]
    out = {"tf": name, "bars": len(bars), "order_blocks": len(obs), "variants": []}
    for mode in modes:
        entries = build_entries(bars, obs, fw, vix, mode)
        for ex in exits:
            if name == "1d" and ex == "same_close":
                continue
            trades = simulate(bars, entries, ex, last)
            base = baseline(bars, "next_close" if ex == "next_close" else "same_close", last)
            rec = {
                "mode": mode,
                "exit": ex,
                "signals": len(entries),
                "dev": summarize(trades, end=DEV_END),
                "holdout": summarize(trades, start=HOLD_START),
                "all": summarize(trades),
                "baseline_dev": summarize(base, end=DEV_END),
            }
            out["variants"].append(rec)
    return out


def main():
    qqq_d = load_yahoo(os.path.join(DATA, "qqq_1d.json"))
    vix_d = load_yahoo(os.path.join(DATA, "vix_1d.json"))
    fw = daily_framework(qqq_d)
    vx = vix_map(vix_d)
    results = {
        "symbol": "QQQ",
        "cost_bp": 2,
        "dev_end": DEV_END,
        "holdout_start": HOLD_START,
        "notes": [
            "Order block = last down-close candle before a high-volume bullish displacement.",
            "Framework = reconstructed daily red/green bands, 20 SMA, prior-day VIX vs 252-day median.",
            "Long only. Stage 3 found no short tier.",
            "Entry is next bar open after a closed-bar retest.",
        ],
        "timeframes": [],
    }
    for name, fn in [
        ("60m", "qqq_60m.json"),
        ("15m", "qqq_15m.json"),
        ("5m", "qqq_5m.json"),
    ]:
        bars = load_yahoo(os.path.join(DATA, fn))
        results["timeframes"].append(run_tf(name, bars, fw, vx))
        print(name, "done", results["timeframes"][-1]["bars"], "obs", results["timeframes"][-1]["order_blocks"])
    json.dump(results, open(OUT, "w"), indent=2)
    # print compact table
    print("\nDEV through", DEV_END)
    for tf in results["timeframes"]:
        print("\n==", tf["tf"], "==")
        for v in tf["variants"]:
            d = v["dev"]
            b = v["baseline_dev"]
            if d.get("n", 0) == 0:
                continue
            excess = None
            if b.get("avg_pct") is not None:
                excess = round(d["avg_pct"] - b["avg_pct"], 3)
            print(
                f"{v['mode']:20} {v['exit']:11} n={d['n']:4} win={d['win_pct']:5} "
                f"avg={d['avg_pct']:7} ex5={d['ex_top5_pct']} h1={d['h1_pct']} h2={d['h2_pct']} "
                f"base={b.get('avg_pct')} excess={excess} hold_n={v['holdout'].get('n')}"
            )


if __name__ == "__main__":
    main()
