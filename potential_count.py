"""Test only: how many potentials remain under each narrowing rule. Nothing is published."""
import helper
import rules
import pandas as pd

now = pd.Timestamp.now(tz=rules.NY).as_unit("ns")
rows = []
for sym in helper.UNIVERSE:
    try:
        m15 = helper.pull(sym, "15m", "60d")
        daily = helper.pull(sym, "1d", "1y")
        daily.index = daily.index.tz_localize(None).normalize()
    except Exception:
        continue
    last = float(daily.close.iloc[-1]); vol = float(daily.volume.tail(20).mean())
    if last < 5 or vol < 1e6:
        continue
    pot = rules.weekly_potential(m15, daily, now)
    if not pot:
        continue
    facts = rules.daily_facts(daily)
    atr = float(facts.atr.iloc[-1]) if pd.notna(facts.atr.iloc[-1]) else None
    px = float(m15.close.iloc[-1])
    to, sw, tg, d = pot["true_open"], pot["sweep"], pot["target"], pot["dir"]
    gain = (tg - to) * d; risk = (to - sw) * d
    dist = abs(px - to) / atr if atr else 99
    rows.append((sym, d, gain >= risk, dist <= 1.0, dist <= 0.5))
n = len(rows)
print(f"Potentials (all): {n}")
print(f"Rule 1 (gain at least risk): {sum(r[2] for r in rows)}")
print(f"Rule 3 (price within 1 day range of true open): {sum(r[3] for r in rows)}")
print(f"Rule 3 at 0.5 day range: {sum(r[4] for r in rows)}")
print(f"Rule 1 + Rule 3 (1 day range): {sum(r[2] and r[3] for r in rows)}")
print(f"Rule 1 + Rule 3 (0.5 day range): {sum(r[2] and r[4] for r in rows)}")
for r in rows:
    if r[2] and r[3]:
        print("KEEP", r[0], "call" if r[1] == 1 else "put")
