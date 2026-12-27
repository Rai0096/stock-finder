"""Test only: the direction comes from the side that swept the true open. Nothing is published."""
import json, os, tempfile
import pandas as pd
import yfinance as yf
import helper
import rules
from rules import Setup, SWEEP, week_key, before, four_hour

orig_week = rules.weekly_week

def weekly_week_dir(m15, h4, facts, monday, now):
    in_week = h4[week_key(h4.index) == monday]
    if in_week.empty:
        return None, "no prices yet this week", 0
    true_open = in_week.open.iloc[0]
    old = facts[facts.index < monday]
    last_week = old[old.index >= monday - pd.Timedelta(days=7)]
    if last_week.empty:
        return None, "last week's candles are missing", 0
    hi, lo = last_week.high.max(), last_week.low.min()
    extreme = {1: None, -1: None}
    for t, c in in_week.iterrows():
        f = before(facts, t.tz_localize(None).normalize())
        if f is None or pd.isna(f.atr) or pd.isna(f.avg):
            return None, "not enough daily candles", 0
        finished = t + pd.Timedelta(hours=4) <= now
        fresh = {1: False, -1: False}
        for side in (1, -1):
            far = c.low if side == 1 else c.high
            if extreme[side] is None:
                if (true_open - far) * side >= SWEEP * f.atr:
                    extreme[side], fresh[side] = far, True
            else:
                extreme[side] = min(extreme[side], far) if side == 1 else max(extreme[side], far)
        for side in (1, -1):
            if extreme[side] is None or fresh[side] or not finished:
                continue
            if (c.close - true_open) * side > 0:
                s = Setup("weekly swing", side, c.close, hi if side == 1 else lo, extreme[side], t + pd.Timedelta(hours=4))
                if s.gain <= 0:
                    return None, "price was already past last week's extreme when the setup confirmed", 4
                if s.risk > s.gain:
                    return None, "risk was larger than the gain", 4
                return s, "", 5
    if extreme[1] is None and extreme[-1] is None:
        return None, "no big enough sweep of the true open", 2
    return None, "swept the true open, but no 4-hour candle finished back across it", 3

orig = helper.pull
def pull_fixed(sym, interval, period):
    if interval != "1d":
        return orig(sym, interval, period)
    df = yf.download(sym, interval=interval, period=period, auto_adjust=False, progress=False, prepost=True)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
    idx = df.index.tz_localize(None) if df.index.tz is not None else df.index
    df.index = idx.normalize().tz_localize(rules.NY).as_unit("ns")
    return df

def run_with(week_fn):
    rules.weekly_week = week_fn
    d = tempfile.mkdtemp()
    helper.run(d)
    return json.load(open(os.path.join(d, "results.json")))

helper.pull = pull_fixed
old = run_with(orig_week)
new = run_with(weekly_week_dir)
def keyed(r): return {(p["sym"], p["dir"], p["entry"], p["target"], p["exit"]) for p in r["swing"]}
o, n = keyed(old), keyed(new)
lines = [f"Swing picks now: {len(old['swing'])}; with the direction change: {len(new['swing'])}",
         f"Picks removed: {len(o - n)}", *[f"  - {x}" for x in sorted(o - n)],
         f"Picks added: {len(n - o)}", *[f"  + {x}" for x in sorted(n - o)]]

# QCOM, week of Dec 14
rules.weekly_week = orig_week
q15 = helper.pull("QCOM", "15m", "60d"); qd = pull_fixed("QCOM", "1d", "1y")
qd.index = qd.index.tz_localize(None).normalize()
facts = rules.daily_facts(qd); h4 = four_hour(q15)
mon = pd.Timestamp("2026-12-14"); now = pd.Timestamp("2026-12-18 16:00", tz=rules.NY)
ov = orig_week(q15, h4, facts, mon, now); nv = weekly_week_dir(q15, h4, facts, mon, now)
lines += ["", "QCOM week of Dec 14:",
          f"  now: {'pick ' + str(ov[0].dir) if ov[0] else ov[1]}",
          f"  with the direction change: {'pick dir ' + str(nv[0].dir) + ', entry ' + str(round(nv[0].entry,2)) + ', target ' + str(round(nv[0].target,2)) + ', get out ' + str(round(nv[0].exit,2)) if nv[0] else nv[1]}"]
print("\n".join(lines))
