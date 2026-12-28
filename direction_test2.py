"""Test only: 4-hour direction from the candle's close against its open. Compares past day trades per stock. Nothing is published."""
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

now = pd.Timestamp.now(tz=rules.NY).as_unit("ns")
tot_old = tot_new = 0
changed = []
for sym in helper.UNIVERSE:
    try:
        m15 = helper.pull(sym, "15m", "60d")
    except Exception:
        continue
    rules.direction_track = orig_dt
    po, lo, _, _ = rules.day_trades(m15, now)
    rules.direction_track = dt_new
    pn, ln, _, _ = rules.day_trades(m15, now)
    tot_old += len(po); tot_new += len(pn)
    if len(po) != len(pn) or (lo is None) != (ln is None):
        changed.append(f"{sym}: past {len(po)} -> {len(pn)}; live {'yes' if lo else 'no'} -> {'yes' if ln else 'no'}")
rules.direction_track = orig_dt
print(f"Past day trades (60 days, all stocks): {tot_old} now, {tot_new} with the change")
print(f"Stocks whose day trades change: {len(changed)}")
print("\n".join(changed))
