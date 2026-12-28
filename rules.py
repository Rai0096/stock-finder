"""Power of 3 (AMD) and Strat rules. No network here, so the rules can be tested alone.

Candle tables are pandas DataFrames indexed by New York time (candle start), with
open, high, low, close, volume. All prices are stock prices.
"""
from dataclasses import dataclass, field
import pandas as pd

SWEEP = 0.5        # smallest sweep, in average daily candles
ATR_DAYS = 14      # days in the average daily candle
HOLD_DAYS = 3      # trading days a weekly swing is held in the past-results count
M15 = pd.Timedelta(minutes=15)
NY = "America/New_York"


@dataclass
class Setup:
    kind: str                 # "weekly swing" or "day trade"
    dir: int                  # 1 call, -1 put
    entry: float
    target: float
    exit: float
    when: pd.Timestamp        # when the setup was confirmed
    why: str = ""
    grade: str = ""
    against: list = field(default_factory=list)
    pattern: str = ""

    @property
    def risk(self): return (self.entry - self.exit) * self.dir
    @property
    def gain(self): return (self.target - self.entry) * self.dir
    @property
    def ratio(self): return self.gain / self.risk if self.risk > 0 else 0.0


def group(df, key):
    g = df.groupby(key)
    return g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                 close=("close", "last"), volume=("volume", "sum"))


def four_hour(m15):
    """4-hour candles from 4am New York time, the way a chart with extended hours draws them."""
    return group(m15, m15.index.floor("D") + pd.to_timedelta((m15.index.hour // 4) * 4, unit="h"))


def week_key(idx):
    """The Monday of the trading week. Sunday from 6pm belongs to the next day's week."""
    shifted = (idx + pd.Timedelta(hours=6)).tz_localize(None).normalize()
    return shifted - pd.to_timedelta(shifted.weekday, unit="D")


def daily_facts(daily):
    """Trend and average candle after each finished day. trend: 1 up, -1 down, 0 mixed."""
    d = daily.copy()
    avg = d.close.rolling(20).mean()
    rising = avg - avg.shift(5)
    d["trend"] = 0
    d.loc[(d.close > avg) & (rising > 0), "trend"] = 1
    d.loc[(d.close < avg) & (rising < 0), "trend"] = -1
    prev = d.close.shift()
    tr = pd.concat([d.high - d.low, (d.high - prev).abs(), (d.low - prev).abs()], axis=1).max(axis=1)
    d["atr"] = tr.rolling(ATR_DAYS).mean()
    d["avg"] = avg
    return d


def before(facts, day):
    """The last row finished before this calendar day."""
    rows = facts[facts.index < day]
    return rows.iloc[-1] if len(rows) else None


def walk(bars, s):
    """What happened first after entry: 'target', 'exit' or None. Both in one candle counts as the exit."""
    for r in bars.itertuples():
        if (r.low <= s.exit) if s.dir == 1 else (r.high >= s.exit):
            return "exit", r
        if (r.high >= s.target) if s.dir == 1 else (r.low <= s.target):
            return "target", r
    return None, None


def weekly_week(m15, h4, facts, monday, now, keep_risky=False):
    """Run Step 1 on one trading week. The side that swept the true open sets the direction. Returns (setup or None, reason, rules passed)."""
    in_week = h4[week_key(h4.index) == monday]
    if in_week.empty:
        return None, "no prices yet this week", 0
    true_open = in_week.open.iloc[0]
    old = facts[facts.index < monday]
    last_week = old[old.index >= monday - pd.Timedelta(days=7)]
    if last_week.empty:
        return None, "last week's candles are missing", 0
    hi, lo = last_week.high.max(), last_week.low.min()

    # Both directions are followed all week. Whichever side swept the true open is the direction.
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
        # Confirmation has to come on a later, finished candle, back across the true open.
        for side in (1, -1):
            if extreme[side] is None or fresh[side] or not finished:
                continue
            if (c.close - true_open) * side > 0:
                s = Setup("weekly swing", side, c.close, hi if side == 1 else lo, extreme[side], t + pd.Timedelta(hours=4))
                side_word, back = ("below", "above") if side == 1 else ("above", "below")
                s.why = (f"The sweep was {side_word} the true open (stock price ${true_open:,.2f}), "
                         f"then a 4-hour candle finished back {back} it.")
                if s.gain <= 0:
                    return None, f"price was already past last week's {'high' if side == 1 else 'low'} when the setup confirmed", 4
                if s.risk > s.gain and not keep_risky:
                    return None, f"risk was larger than the gain (gain is {s.ratio:.1f} times the risk)", 4
                return s, "", 5
    if extreme[1] is None and extreme[-1] is None:
        return None, "no big enough sweep of the true open", 2
    return None, "swept the true open, but no 4-hour candle finished back across it", 3


def weekly_now(m15, daily, now):
    """Step 1 for this week, checked against what price has done since."""
    facts, h4 = daily_facts(daily), four_hour(m15)
    monday = week_key(pd.DatetimeIndex([now]))[0]
    s, why, n = weekly_week(m15, h4, facts, monday, now)
    if not s:
        return s, why, n
    after = m15[m15.index >= s.when]
    result, _ = walk(after, s)
    if result:
        return None, "the setup already finished: price reached " + ("the target" if result == "target" else "the get-out price"), 4
    px = m15.close.iloc[-1]
    if (s.target - px) * s.dir < (px - s.exit) * s.dir:
        return None, "too late: price has moved, so the risk is now larger than the gain", 4
    s.entry = px                       # what it would cost to get in now
    return s, "", 5


def weekly_past(m15, daily, now):
    """How finished weekly setups turned out, one per week, held up to HOLD_DAYS trading days."""
    facts, h4 = daily_facts(daily), four_hour(m15)
    this = week_key(pd.DatetimeIndex([now]))[0]
    weeks = sorted(set(week_key(h4.index)))[1:]
    out = []
    for w in weeks:
        if w >= this:
            continue
        s, _, _ = weekly_week(m15, h4, facts, w, now, keep_risky=True)   # the indicator counts these as filled
        if not s:
            continue
        days = [d for d in daily.index if d > s.when.tz_localize(None).normalize()][:HOLD_DAYS]
        if len(days) < HOLD_DAYS:
            continue                   # not finished yet
        end = days[-1].tz_localize(m15.index.tz) + pd.Timedelta(hours=16)
        held = m15[(m15.index >= s.when) & (m15.index < end)]
        out.append(outcome(held, s))
    return out


def outcome(held, s):
    """Profit or loss per share. A gap past the get-out price counts at the worse price."""
    if held.empty:
        return 0.0
    result, r = walk(held, s)
    if result == "target":
        return s.gain
    if result == "exit":
        price = min(r.open, s.exit) if s.dir == 1 else max(r.open, s.exit)
        return (price - s.entry) * s.dir
    return (held.close.iloc[-1] - s.entry) * s.dir


# ───── Step 2: the Strat ─────
def strat_number(c, p):
    up, down = c.high > p.high, c.low < p.low
    return 3 if up and down else 2 if up else -2 if down else 1


def direction_track(h4):
    """The 4-hour direction: a close above its open is up (1), below is down (-1), equal keeps no direction (0). Keyed by when each candle finished."""
    ways, times = [], []
    for c in h4.itertuples():
        ways.append(1 if c.close > c.open else -1 if c.close < c.open else 0)
        times.append(c.Index + pd.Timedelta(hours=4))
    return pd.Series(ways, index=pd.DatetimeIndex(times), dtype=int)


def pattern(p2, p1, c, n1, n, d):
    """The pattern the next candle would finish by breaking this candle: (name, target) or None."""
    word = "Bullish" if d == 1 else "Bearish"
    goal = p1.high if d == 1 else p1.low
    if n == 1 and n1 == 3:
        name = f"3-1-2 {word} Reversal"
    elif n == 1 and abs(n1) == 2:
        name = f"2-1-2 {word} " + ("Continuation" if n1 == 2 * d else "Reversal")
    elif n == -2 * d and n1 == 1:
        name, goal = f"Rev Strat 1-2-2 {word}", (p2.high if d == 1 else p2.low)
    elif n == -2 * d and n1 == 3:
        name = f"3-2-2 {word} Reversal"
    elif n == -2 * d:
        name = f"2-2 Reversal {word}"
    else:
        return None
    return name, goal


def day_trades(m15, now):
    """All day-trade patterns in the regular session. Returns (past results, the one waiting now or None, reason)."""
    h4 = four_hour(m15)
    track = direction_track(h4)
    reg = m15.between_time("09:30", "15:59")
    all_m = m15.copy()
    day = pd.Series(all_m.index.normalize(), index=all_m.index)
    wk = pd.Series(week_key(all_m.index), index=all_m.index)
    mo = pd.Series(all_m.index.strftime("%Y-%m"), index=all_m.index)
    opens = {"day": all_m.open.groupby(day.values).transform("first"),
             "week": all_m.open.groupby(wk.values).transform("first"),
             "month": all_m.open.groupby(mo.values).transform("first")}
    first_month = mo.iloc[0]
    past, live, reason, cand = [], None, "no Strat pattern on the latest 15-minute candle", None
    rows = list(reg.itertuples())
    busy_until = None
    for i in range(3, len(rows)):
        p3, p2, p1, c = rows[i-3:i+1]
        done = c.Index + M15
        if done > now:
            break
        is_last = i == len(rows) - 1
        if c.Index.date() != p1.Index.date():
            continue
        k = track.index.searchsorted(done, side="right") - 1
        d = int(track.iloc[k]) if k >= 0 else 0
        if d == 0:
            if is_last: reason = "the 4-hour chart has no direction yet"
            continue
        hit = pattern(p2, p1, c, strat_number(p1, p2), strat_number(c, p1), d)
        if not hit:
            continue
        name, goal = hit
        s = Setup("day trade", d, c.high if d == 1 else c.low, goal, c.low if d == 1 else c.high, done, pattern=name)
        if s.gain <= 0 or s.risk <= 0 or s.risk > s.gain:
            if is_last:
                reason = "15-minute pattern found, but the risk is larger than the gain"
                cand = s
            continue
        s.against = [n for n, o in opens.items() if (c.close - o[c.Index]) * d <= 0]
        s.grade = "4-hour setup" if s.against else "Strong"
        if is_last:
            if now.date() == c.Index.date() and now - done < pd.Timedelta(minutes=30) and now.hour < 16:
                s.why = (f"The 4-hour points {'up' if d == 1 else 'down'} and the 15-minute candles show a {name}. "
                         + ("Month, week and day agree too." if not s.against else "These point the other way: " + ", ".join(s.against) + ".")
                         + " It only counts if price crosses the entry on the next candle.")
                live = s
            else:
                reason = "the market is closed, and a 15-minute pattern does not carry over to the next day"
            continue
        if busy_until is not None and done < busy_until:
            continue
        nx = rows[i+1]
        if nx.Index.date() != c.Index.date():
            continue
        crossed = nx.high > s.entry if d == 1 else nx.low < s.entry
        if not crossed:
            continue
        s.entry = max(nx.open, s.entry) if d == 1 else min(nx.open, s.entry)   # a gap means a worse price
        rest = [r for r in rows[i+1:i+28] if r.Index.date() == c.Index.date()]
        held = reg.loc[rest[0].Index:rest[-1].Index]
        _, r = walk(held, s)
        busy_until = (r.Index if r is not None else rest[-1].Index) + M15
        grade = s.grade if mo[c.Index] != first_month else "unknown"
        past.append((outcome(held, s), grade, done))
    return past, live, reason, cand


def tally(results):
    return sum(x > 0 for x in results), sum(x <= 0 for x in results)


# ───── Potentials: setups that are forming but not confirmed yet. Levels are estimates. ─────

def weekly_potential(m15, daily, now):
    """A swing sweep of the true open that has not been confirmed yet. Returns a dict or None."""
    facts, h4 = daily_facts(daily), four_hour(m15)
    monday = week_key(pd.DatetimeIndex([now]))[0]
    in_week = h4[week_key(h4.index) == monday]
    if in_week.empty:
        return None
    true_open = float(in_week.open.iloc[0])
    old = facts[facts.index < monday]
    last_week = old[old.index >= monday - pd.Timedelta(days=7)]
    if last_week.empty:
        return None
    hi, lo = float(last_week.high.max()), float(last_week.low.min())
    extreme = {1: None, -1: None}
    confirmed = {1: False, -1: False}
    for t, c in in_week.iterrows():
        f = before(facts, t.tz_localize(None).normalize())
        if f is None or pd.isna(f.atr):
            return None
        finished = t + pd.Timedelta(hours=4) <= now
        fresh = {1: False, -1: False}
        for side in (1, -1):
            far = c.low if side == 1 else c.high
            if extreme[side] is None:
                if (true_open - far) * side >= SWEEP * f.atr:
                    extreme[side], fresh[side] = float(far), True
            else:
                extreme[side] = min(extreme[side], far) if side == 1 else max(extreme[side], far)
            if extreme[side] is not None and not fresh[side] and finished and (c.close - true_open) * side > 0:
                confirmed[side] = True
    best = None
    for side in (1, -1):
        if extreme[side] is None or confirmed[side]:
            continue
        target = hi if side == 1 else lo
        if (target - true_open) * side <= 0:
            continue
        depth = (true_open - extreme[side]) * side
        if best is None or depth > best[1]:
            best = (side, depth, target)
    if best is None:
        return None
    side, _, target = best
    return {"dir": side, "true_open": round(true_open, 2), "sweep": round(extreme[side], 2),
            "target": round(target, 2)}


def day_potential(m15, now):
    """A 4-hour direction with no 15-minute Strat pattern yet. Levels are estimates from the latest candles."""
    track = direction_track(four_hour(m15))
    k = track.index.searchsorted(now, side="right") - 1
    d = int(track.iloc[k]) if k >= 0 else 0
    if d == 0:
        return None
    reg = m15[(m15.index.date == now.date()) & (m15.index <= now)]
    if reg.empty:
        return None
    last = reg.iloc[-1]
    entry = float(last.high) if d == 1 else float(last.low)
    exit_ = float(last.low) if d == 1 else float(last.high)
    target = float(reg.high.max()) if d == 1 else float(reg.low.min())
    return {"dir": d, "entry": round(entry, 2), "target": round(target, 2), "exit": round(exit_, 2)}
