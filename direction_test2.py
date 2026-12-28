"""Test only: 4-hour direction from the candle's close against its open. Nothing is published."""
import json, os, tempfile
import pandas as pd
import helper
import rules

orig_dt = rules.direction_track

def dt_new(h4):
    ways, times = [], []
    for c in h4.itertuples():
        w = 1 if c.close > c.open else -1 if c.close < c.open else 0
        times.append(c.Index + pd.Timedelta(hours=4))
        ways.append(w)
    return pd.Series(ways, index=pd.DatetimeIndex(times), dtype=int)

def run_with(fn):
    rules.direction_track = fn
    d = tempfile.mkdtemp()
    helper.run(d)
    return json.load(open(os.path.join(d, "results.json")))

old = run_with(orig_dt)
new = run_with(dt_new)
def keyed(r): return {(p["sym"], p["dir"], p["entry"], p["target"], p["exit"]) for p in r["swing"] + r["day"]}
o, n = keyed(old), keyed(new)
lines = [f"Now: {len(old['swing'])} swing, {len(old['day'])} day", f"New: {len(new['swing'])} swing, {len(new['day'])} day",
         f"Removed: {len(o - n)}", *[f"  - {x}" for x in sorted(o - n)],
         f"Added: {len(n - o)}", *[f"  + {x}" for x in sorted(n - o)]]
print("\n".join(lines))
