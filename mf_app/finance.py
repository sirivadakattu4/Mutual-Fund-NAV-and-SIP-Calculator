"""
finance.py - all the maths for the app, with no Streamlit code in here.
Keeping the maths separate makes it easy to test and easy to explain.
"""
import pandas as pd


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def inr(x):
    """Format a number the Indian way: 1234567 -> ₹12,34,567."""
    neg = x < 0
    s = str(int(round(abs(x))))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if neg else "") + "₹" + s


def nav_on_or_before(df, ts):
    """NAV on the given date, or the closest earlier trading day."""
    idx = df["date"].searchsorted(pd.Timestamp(ts), side="right") - 1
    return None if idx < 0 else float(df["nav"].iloc[idx])


# ----------------------------------------------------------------------------
# XIRR
# ----------------------------------------------------------------------------
def xirr(cashflows):
    """
    XIRR = the single yearly rate r that makes the present value of all
    cash flows equal to zero:   sum( amount / (1+r)^(days/365) ) = 0
    cashflows: list of (date, amount). Money you put in is negative,
    money you get back is positive.
    Solved with the bisection method (no scipy needed).
    """
    if len(cashflows) < 2:
        return None
    t0 = pd.Timestamp(cashflows[0][0])

    def npv(rate):
        return sum(a / (1 + rate) ** ((pd.Timestamp(d) - t0).days / 365.0)
                   for d, a in cashflows)

    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None  # no sensible answer in the search range
    mid = (lo + hi) / 2
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-7:
            break
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return mid


# ----------------------------------------------------------------------------
# SIP simulation
# ----------------------------------------------------------------------------
def simulate_sip(df, monthly, start, end, sip_day=5, step_pct=0.0):
    """
    Pretend we invested `monthly` rupees on `sip_day` of every month between
    `start` and `end`, using the real historical NAVs.
    - If the SIP day is a holiday/weekend we use the next day that has a NAV.
    - step_pct > 0 means the instalment grows by that % every 12 instalments
      (the "step-up SIP").
    Returns (table, summary). table is None if no instalment was possible.
    """
    dates = pd.DatetimeIndex(df["date"])
    navs = df["nav"].to_numpy()
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)

    rows, n = [], 0
    cum_inv = cum_units = 0.0
    for p in pd.period_range(start_ts.to_period("M"), end_ts.to_period("M"), freq="M"):
        day = min(sip_day, p.days_in_month)
        target = pd.Timestamp(year=p.year, month=p.month, day=day)
        if target < start_ts or target > end_ts or target < dates[0]:
            continue
        idx = dates.searchsorted(target)
        if idx >= len(dates) or dates[idx] > end_ts:
            break
        amount = monthly * (1 + step_pct / 100.0) ** (n // 12)
        units = amount / navs[idx]
        cum_inv += amount
        cum_units += units
        rows.append({
            "date": dates[idx], "amount": amount, "nav": float(navs[idx]),
            "units": units, "invested": cum_inv, "total_units": cum_units,
            "value": cum_units * navs[idx],
        })
        n += 1

    if not rows:
        return None, None

    table = pd.DataFrame(rows)
    end_idx = dates.searchsorted(end_ts, side="right") - 1
    end_nav, end_date = float(navs[end_idx]), dates[end_idx]
    value_today = cum_units * end_nav

    flows = [(r.date, -r.amount) for r in table.itertuples()]
    flows.append((end_date, value_today))
    summary = {
        "installments": len(table),
        "invested": cum_inv,
        "units": cum_units,
        "value": value_today,
        "gain": value_today - cum_inv,
        "abs_return": value_today / cum_inv - 1,
        "xirr": xirr(flows),
        "end_nav": end_nav,
        "end_date": end_date,
    }
    return table, summary


# ----------------------------------------------------------------------------
# Returns on a fund
# ----------------------------------------------------------------------------
PERIODS = [("1 Month", 30), ("3 Months", 91), ("6 Months", 182),
           ("1 Year", 365), ("3 Years", 365 * 3), ("5 Years", 365 * 5)]


def returns_table(df):
    """Point-to-point return for several periods (+ yearly CAGR for >= 1 year)."""
    last_date, last_nav = df["date"].iloc[-1], float(df["nav"].iloc[-1])
    rows = []
    for label, days in PERIODS:
        target = last_date - pd.Timedelta(days=days)
        if target < df["date"].iloc[0]:
            rows.append({"Period": label, "Return": "—", "Per year (CAGR)": "—"})
            continue
        base = nav_on_or_before(df, target)
        ret = last_nav / base - 1
        cagr = f"{((1 + ret) ** (365 / days) - 1) * 100:.2f}%" if days >= 365 else "—"
        rows.append({"Period": label, "Return": f"{ret * 100:.2f}%", "Per year (CAGR)": cagr})
    return pd.DataFrame(rows)


def slice_range(df, days):
    """Keep only the last `days` days of data (None = everything)."""
    if days is None:
        return df
    return df[df["date"] >= df["date"].max() - pd.Timedelta(days=days)]
