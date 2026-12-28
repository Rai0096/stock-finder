"""Fetches history from Yahoo Finance and writes results.json for the stock finder page.

Run with Trading Coach's bundled Python, so nothing else needs installing.
Writes results.json next to this file's output folder, given as the first argument.
All prices are stock prices, not option prices.
"""
import json, os, sys, datetime as dt
import pandas as pd
import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rules  # noqa: E402

UNIVERSE = ("ADBE AMD ABNB GOOGL GOOG AMZN AEP AMGN ADI AAPL AMAT APP ARM ASML ALAB ADSK ADP AXON BKR BKNG AVGO "
            "CDNS CTAS CSCO CCEP CMCSA CEG CPRT COST CRWD CSX DDOG FANG DASH EA EXC FAST FER FTNT GEHC GILD HON IDXX "
            "INTC INTU ISRG KDP KLAC KHC LRCX LIN LITE MAR MRVL MELI META MU MSFT MSTR MDLZ MPWR MNST NBIS NFLX NVDA "
            "NXPI ORLY PCAR PLTR PANW PAYX PYPL PDD PEP QCOM REGN RKLB ROP ROST SNDK STX SHOP SBUX SNPS TMUS TTWO TER "
            "TSLA TXN TRI VRTX WMT WBD WDC WDAY XEL ANT GM HLT KMB MDLN IWM").split()


def pull(sym, interval, period):
    df = yf.download(sym, interval=interval, period=period, auto_adjust=False, progress=False, prepost=True)
    if df is None or df.empty:
        raise ValueError("no data")
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
    idx = df.index
    if interval == "1d":
        # Daily candles are dated by their trading day. Converting time zones would move them back a day.
        if idx.tz is not None:
            idx = idx.tz_localize(None)
        df.index = idx.normalize().tz_localize(rules.NY).as_unit("ns")
        return df
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    df.index = idx.tz_convert(rules.NY).as_unit("ns")
    return df


def candles(df, n, cur, to, pat_ts=None):
    """Last n finished candles with Strat numbers. If the week went past the true open, the furthest poke is marked as a sweep."""
    wk = rules.week_key(df.index)
    wdf = df[wk == cur]
    marks = {}
    if len(wdf):
        hi_t, lo_t = wdf.high.idxmax(), wdf.low.idxmin()
        hi, lo = float(wdf.high.max()), float(wdf.low.min())
        if to is not None and hi > to and hi - to >= to - lo:
            marks[hi_t] = "sweep up"
        elif to is not None and lo < to:
            marks[lo_t] = "sweep down"
        else:
            marks[hi_t] = "week high"
            marks[lo_t] = "week low"
    d = df.tail(n + 1)
    rows = []
    for i in range(1, len(d)):
        c, p, ts = d.iloc[i], d.iloc[i - 1], d.index[i]
        rows.append({"t": ts.strftime("%a %b %d %H:%M"), "o": round(float(c.open), 2), "h": round(float(c.high), 2),
                     "l": round(float(c.low), 2), "c": round(float(c.close), 2),
                     "s": int(rules.strat_number(c, p)), "mk": marks.get(ts, ""), "pat": ts == pat_ts})
    return rows


def iwm_chart(m15, cand=None):
    """Data for the IWM learning chart: 4-hour and 15-minute candles, the weekly true open, and the 15-minute pattern found."""
    cur = rules.week_key(m15.index)[-1]
    wdf = m15[rules.week_key(m15.index) == cur]
    to = round(float(wdf.open.iloc[0]), 2) if len(wdf) else None
    h4 = rules.four_hour(m15)
    pat = None
    pat_ts = None
    if cand is not None:
        pat_ts = cand.when - rules.M15
        pat = {"name": cand.pattern, "dir": cand.dir, "entry": round(float(cand.entry), 2),
               "target": round(float(cand.target), 2), "exit": round(float(cand.exit), 2),
               "strike": int(round(float(cand.entry))), "gain": round(float(cand.gain), 2), "risk": round(float(cand.risk), 2),
               "time": cand.when.strftime("%a %b %d %H:%M")}
    return {"true_open": to, "h4": candles(h4, 30, cur, to), "m15": candles(m15, 60, cur, to, pat_ts), "pattern": pat}


def expiry_date():
    """Nearest Friday that is at least 7 days after today (New York date)."""
    from zoneinfo import ZoneInfo
    today = dt.datetime.now(ZoneInfo("America/New_York")).date()
    m = today + dt.timedelta(days=7)
    f = m + dt.timedelta(days=(4 - m.weekday()) % 7)
    return f.strftime("%a, %b ") + str(f.day) + f.strftime(", %Y")


def run(outdir):
    now = pd.Timestamp.now(tz=rules.NY).as_unit("ns")
    out = {"updated": now.strftime("%b %d, %Y at %I:%M %p") + " New York time",
           "updated_ms": int(now.timestamp() * 1000),
           "swing": [], "day": [], "skipped": [], "iwm": None, "potential_swing": [], "potential_day": []}
    atr_by_sym = {}
    for sym in UNIVERSE:
        try:
            m15 = pull(sym, "15m", "60d")
            daily = pull(sym, "1d", "1y")
            daily.index = daily.index.tz_localize(None).normalize()
        except Exception as e:  # network or missing data
            out["skipped"].append(f"{sym}: data failed to load ({e})")
            continue
        last = float(daily.close.iloc[-1])
        try:
            atr_by_sym[sym] = float(rules.daily_facts(daily).atr.iloc[-1])
        except Exception:
            pass
        vol = float(daily.volume.tail(20).mean())
        if last < 5 or vol < 1e6:
            out["skipped"].append(f"{sym}: under $5 or low volume, left out")
            continue
        try:
            s, why, _ = rules.weekly_now(m15, daily, now)
            if not s:
                pot = rules.weekly_potential(m15, daily, now)
                if pot:
                    # Keep a potential only if the gain is at least the risk, and price is within one day's range of the true open.
                    gain = (pot["target"] - pot["true_open"]) * pot["dir"]
                    risk = (pot["true_open"] - pot["sweep"]) * pot["dir"]
                    atr = float(rules.daily_facts(daily).atr.iloc[-1])
                    near = abs(last - pot["true_open"]) <= atr
                    pot = pot if (gain >= risk and near) else None
                if pot:
                    out["potential_swing"].append({"sym": sym, "dir": pot["dir"], "strike": int(round(pot["true_open"])),
                                                   "entry": pot["true_open"], "target": pot["target"], "exit": pot["sweep"],
                                                   "note": f"Swept the true open at {pot['sweep']:.2f}. Waiting for a 4-hour candle to close back across {pot['true_open']:.2f}."})
            if s:
                out["swing"].append({"sym": sym, "dir": s.dir, "strike": int(round(float(s.entry))), "entry": round(float(s.entry), 2),
                                     "target": round(float(s.target), 2), "exit": round(float(s.exit), 2),
                                     "why": s.why})
            else:
                out["skipped"].append(f"{sym} (swing): {why}")
            past, live, reason, cand = rules.day_trades(m15, now)
            if not live:
                dp = rules.day_potential(m15, now)
                if dp and ((dp["target"] - dp["entry"]) * dp["dir"]) > 0:
                    out["potential_day"].append({"sym": sym, "dir": dp["dir"], "strike": int(round(dp["entry"])), "entry": dp["entry"],
                                                 "target": dp["target"], "exit": dp["exit"],
                                                 "note": "The 4-hour direction is set. Waiting for a 15-minute Strat pattern."})
            if live:
                out["day"].append({"sym": sym, "dir": live.dir, "strike": int(round(float(live.entry))), "entry": round(float(live.entry), 2),
                                   "target": round(float(live.target), 2), "exit": round(float(live.exit), 2),
                                   "why": live.why, "grade": live.grade})
            else:
                out["skipped"].append(f"{sym} (day): {reason}")
            if sym == "IWM":
                out["iwm"] = {"last": round(last, 2), "reason_swing": why if not s else "setup ready",
                              "reason_day": reason if not live else "pattern ready",
                              "chart": iwm_chart(m15, cand)}
        except Exception as e:
            out["skipped"].append(f"{sym}: could not run the rules ({e})")
    out["swing"].sort(key=lambda x: -abs(x["target"] - x["entry"]) / max(1e-9, abs(x["entry"] - x["exit"])))
    out["day"].sort(key=lambda x: (x["grade"] != "Strong", -abs(x["target"] - x["entry"]) / max(1e-9, abs(x["entry"] - x["exit"]))))
    exp = expiry_date()
    low = []
    for kind, items in (("Swing pick", out["swing"]), ("Day pick", out["day"]),
                        ("Swing potential", out["potential_swing"]), ("Day potential", out["potential_day"])):
        for p in items:
            atr = atr_by_sym.get(p["sym"])
            if atr is None:
                continue
            est = round(0.9 * atr * 100)
            p["est"] = est
            p["exp"] = exp
            if est <= 100:
                low.append({"sym": p["sym"], "kind": kind, "dir": p["dir"], "strike": p["strike"], "est": est,
                            "entry": p["entry"], "target": p["target"], "exit": p["exit"], "exp": exp})
    out["low_cost"] = sorted(low, key=lambda x: x["est"])
    out["potential_swing"] = sorted(out["potential_swing"], key=lambda x: x["sym"])[:8]
    out["potential_day"] = sorted(out["potential_day"], key=lambda x: x["sym"])[:8]
    out["swing"] = out["swing"][:5]
    out["day"] = out["day"][:5]
    with open(os.path.join(outdir, "results.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(f"Done. {len(out['swing'])} swing and {len(out['day'])} day picks. Results saved.")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else HERE
    run(target)
