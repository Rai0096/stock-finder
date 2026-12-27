"""Test only: run the picks with the current daily dates and with the corrected daily dates, then list the differences."""
import json, os, tempfile
import pandas as pd
import yfinance as yf
import helper
import rules

orig = helper.pull

def pull_fixed(sym, interval, period):
    if interval != "1d":
        return orig(sym, interval, period)
    df = yf.download(sym, interval=interval, period=period, auto_adjust=False, progress=False, prepost=True)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
    idx = df.index
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize().tz_localize(rules.NY).as_unit("ns")
    return df

def run_with(puller):
    helper.pull = puller
    d = tempfile.mkdtemp()
    helper.run(d)
    return json.load(open(os.path.join(d, "results.json")))

old = run_with(orig)
new = run_with(pull_fixed)
def keyed(r): return {(p["sym"], p["dir"], p["entry"], p["target"], p["exit"]) for p in r["swing"] + r["day"]}
o, n = keyed(old), keyed(new)
lines = [f"Old picks: {len(old['swing'])} swing, {len(old['day'])} day",
         f"New picks: {len(new['swing'])} swing, {len(new['day'])} day",
         f"Picks that would be removed: {len(o - n)}", f"Picks that would be added: {len(n - o)}", ""]
lines += ["Removed (old):"] + [f"  {x}" for x in sorted(o - n)]
lines += ["Added (new):"] + [f"  {x}" for x in sorted(n - o)]
lines += ["", "Swing now: " + ", ".join(p["sym"] for p in new["swing"]),
          "Swing before: " + ", ".join(p["sym"] for p in old["swing"])]
open("pick-compare.txt", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
