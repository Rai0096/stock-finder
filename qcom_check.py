"""One-time check: QCOM daily trend around the week of Dec 14, with the raw Yahoo dates and the trading-day dates."""
import pandas as pd
import yfinance as yf
import rules

raw = yf.download("QCOM", interval="1d", period="1y", auto_adjust=False, progress=False)
if isinstance(raw.columns, pd.MultiIndex):
    raw.columns = [c[0] for c in raw.columns]
raw = raw.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()

out = ["QCOM daily trend check, raw Yahoo daily dates (no time zone change)",
       f"Pulled {pd.Timestamp.now(tz=rules.NY):%b %d, %Y %I:%M %p} New York time",
       f"Raw index: tz={raw.index.tz}, first={raw.index[0]}, last={raw.index[-1]}", ""]

d = raw.copy()
d.index = (d.index.tz_localize(None) if d.index.tz is not None else d.index).normalize()
f = rules.daily_facts(d)
f["slope"] = f.avg - f.avg.shift(5)

out += ["Trend rule: up if close is above the 20-day average and that average rose over the last 5 days;",
        "down if close is below it and the average fell; otherwise mixed (skipped).", "",
        "Day        Close   20-day avg   Avg 5 days earlier   Slope    Trend"]
for day in pd.date_range("2026-12-01", "2026-12-18"):
    if day not in f.index:
        continue
    r = f.loc[day]
    trend = {1: "up", -1: "down", 0: "mixed"}[int(r.trend)]
    prev5 = r.avg - r.slope if pd.notna(r.slope) else float("nan")
    out.append(f"{day:%a %b %d}  {r.close:8.2f}  {r.avg:10.2f}  {prev5:18.2f}  {r.slope:+7.2f}   {trend}")

ref = rules.before(f, pd.Timestamp("2026-12-14"))
out += ["", f"Week of Dec 14 uses the last finished day before it: {ref.name:%a %b %d}.",
        f"  Close {ref.close:.2f}, 20-day average {ref.avg:.2f}, slope {ref.slope:+.2f}, trend: "
        + {1: "up", -1: "down", 0: "mixed"}[int(ref.trend)] + "."]
open("qcom-check.txt", "w").write("\n".join(out) + "\n")
print("\n".join(out))
