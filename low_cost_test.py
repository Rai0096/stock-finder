"""Test only: rough contract cost from the daily range, for each potential and pick. Nothing is published."""
import json, os, tempfile
import pandas as pd
import helper
import rules

d = tempfile.mkdtemp()
helper.run(d)
res = json.load(open(os.path.join(d, "results.json")))
rows = []
for kind in ("swing", "day", "potential_swing", "potential_day"):
    for p in res.get(kind, []):
        sym = p["sym"]
        daily = helper.pull(sym, "1d", "1y")
        daily.index = daily.index.tz_localize(None).normalize()
        atr = float(rules.daily_facts(daily).atr.iloc[-1])
        est = round(0.9 * atr * 100)
        rows.append((kind, sym, p["dir"], p["strike"], round(atr, 2), est))
print(f"Checked {len(rows)} picks and potentials")
for r in rows:
    flag = "UNDER $100" if r[5] <= 100 else "over $100"
    print(f"ROW {r[0]} {r[1]} {'call' if r[2]==1 else 'put'} strike {r[3]} daily range {r[4]} est contract ${r[5]} {flag}")
print(f"Under $100: {sum(1 for r in rows if r[5] <= 100)}")
