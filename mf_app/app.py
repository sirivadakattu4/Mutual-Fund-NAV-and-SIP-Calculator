"""
GOTHAM FUNDS - Mutual Fund NAV & SIP Calculator
Python Hackathon A.Y. 2026-27  |  Streamlit + pandas  |  Data: mfapi.in (free, no key)

Run:  streamlit run app.py
"""
import json
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

from finance import inr, returns_table, simulate_sip, slice_range

API = "https://api.mfapi.in/mf"
WATCHLIST_FILE = Path(__file__).parent / "watchlist.json"
RANGES = {"1M": 30, "1Y": 365, "5Y": 365 * 5, "Max": None}

# ---- Dark Knight palette ---------------------------------------------------
BG, PANEL, GRID = "#0b0c0e", "#15181c", "#23272d"
YELLOW, STEEL, ICE = "#f5c518", "#2c3e50", "#6fa8d6"
TEXT, MUTED, RED, GREEN = "#e8e8e8", "#8a94a0", "#d64545", "#4caf7d"

st.set_page_config(page_title="Gotham Funds | NAV & SIP", page_icon="🦇", layout="wide")

st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Inter:wght@400;500;600&display=swap');
html, body, [class*="css"] {{ font-family: 'Inter', sans-serif; }}
.stApp {{ background: radial-gradient(ellipse at 50% -10%, #1d2127 0%, {BG} 55%); color: {TEXT}; }}
[data-testid="stSidebar"] {{ background: #08090a; border-right: 1px solid {GRID}; }}
h1, h2, h3 {{ font-family: 'Bebas Neue', Impact, sans-serif !important; letter-spacing: 2px; font-weight: 400 !important; }}
h2, h3 {{ color: {YELLOW}; }}
.hero {{ padding: 22px 28px; border-radius: 14px; margin-bottom: 14px;
        background: linear-gradient(135deg, #14171b 0%, #0b0c0e 60%, #1b1708 100%);
        border: 1px solid {GRID}; border-left: 5px solid {YELLOW}; }}
.hero .title {{ font-family: 'Bebas Neue', Impact, sans-serif; font-size: 3.2rem; letter-spacing: 6px; color: {YELLOW}; line-height: 1; }}
.hero .sub {{ color: {MUTED}; letter-spacing: 3px; text-transform: uppercase; font-size: .8rem; margin-top: 6px; }}
.disclaimer {{ border: 1px solid {YELLOW}55; background: {YELLOW}12; color: #e9dca6; padding: 10px 16px;
              border-radius: 10px; font-size: .88rem; margin-bottom: 14px; }}
[data-testid="stMetric"] {{ background: {PANEL}; border: 1px solid {GRID}; border-left: 3px solid {YELLOW};
                           padding: 14px 16px; border-radius: 10px; }}
[data-testid="stMetricLabel"] {{ color: {MUTED}; text-transform: uppercase; letter-spacing: 1px; font-size: .72rem; }}
[data-testid="stMetricValue"] {{ font-weight: 600; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 6px; border-bottom: 1px solid {GRID}; }}
.stTabs [data-baseweb="tab"] {{ background: transparent; color: {MUTED}; font-weight: 500; padding: 10px 18px; }}
.stTabs [aria-selected="true"] {{ color: {YELLOW} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {YELLOW}; }}
.stButton > button {{ background: {YELLOW}; color: #0b0c0e; border: none; font-weight: 600; border-radius: 8px; }}
.stButton > button:hover {{ background: #ffd84a; color: #000; }}
.footer {{ color: {MUTED}; font-size: .78rem; text-align: center; margin-top: 30px; padding-top: 14px; border-top: 1px solid {GRID}; }}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------
@st.cache_data(ttl=600, show_spinner=False)
def search_funds(query):
    r = requests.get(f"{API}/search", params={"q": query}, timeout=15)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=3600, show_spinner=False)
def load_nav(code):
    r = requests.get(f"{API}/{code}", timeout=30)
    r.raise_for_status()
    js = r.json()
    df = pd.DataFrame(js["data"])
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    df = df.dropna().sort_values("date").reset_index(drop=True)
    return js.get("meta", {}), df


def get_data(code):
    try:
        with st.spinner("Fetching NAV history from the Gotham archives..."):
            return load_nav(code)
    except Exception as e:  # network down, bad code, etc.
        st.error(f"Could not load data for scheme {code}: {e}")
        return None


# ---- Watchlist (saved in watchlist.json) ----------------------------------
def load_watchlist():
    if "watchlist" not in st.session_state:
        try:
            st.session_state.watchlist = json.loads(WATCHLIST_FILE.read_text())
        except Exception:
            st.session_state.watchlist = {}
    return st.session_state.watchlist


def save_watchlist():
    try:
        WATCHLIST_FILE.write_text(json.dumps(st.session_state.watchlist, indent=2))
    except Exception:
        st.warning("Could not write watchlist.json (read-only folder?). Kept for this session only.")


# ---- Fund picker ----------------------------------------------------------
def pick_fund(label, key, default_query, box=st):
    """Search box + dropdown. Watchlist funds (★) are always listed first."""
    wl = load_watchlist()
    query = box.text_input(f"Search {label}", value=default_query, key=f"q_{key}",
                           help="Tip: add 'Direct Growth' to the name to narrow the list.")
    names = {code: f"★ {name}" for code, name in wl.items()}
    if len(query.strip()) >= 2:
        try:
            for item in search_funds(query.strip())[:60]:
                names.setdefault(str(item["schemeCode"]), item["schemeName"])
        except Exception as e:
            box.error(f"Search failed: {e}")
    if not names:
        box.info("No funds found. Try another search.")
        return None
    code = box.selectbox(label, list(names), format_func=lambda c: names[c], key=f"s_{key}",
                         label_visibility="collapsed")
    return code, names[code].replace("★ ", "")


# ---- Chart styling ----------------------------------------------------------
def style(fig, title=None, height=430):
    fig.update_layout(
        title=dict(text=title, font=dict(family="Bebas Neue", size=22, color=YELLOW)) if title else None,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor=PANEL, height=height,
        font=dict(color=TEXT), hovermode="x unified",
        margin=dict(l=10, r=10, t=50 if title else 20, b=10),
        legend=dict(orientation="h", y=1.1, x=0),
        xaxis=dict(gridcolor=GRID, zeroline=False),
        yaxis=dict(gridcolor=GRID, zeroline=False),
    )
    return fig


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.markdown("""
<div class="hero">
  <div class="title">🦇 GOTHAM FUNDS</div>
  <div class="sub">Mutual Fund NAV Explorer &nbsp;•&nbsp; SIP Calculator &nbsp;•&nbsp; Fund Comparison</div>
</div>
<div class="disclaimer">
  📚 <b>Learning project - NOT investment advice.</b> Numbers here are historical and for education only.
  Past performance does not guarantee future returns. Mutual fund investments are subject to market risks;
  talk to a SEBI-registered advisor before investing.
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Sidebar - main fund picker
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 🦇 Pick a fund")
    picked = pick_fund("fund", "main", "Parag Parikh Flexi Cap Direct Growth", box=st.sidebar)
    if picked:
        code, name = picked
        wl = load_watchlist()
        if code in wl:
            st.caption("★ This fund is in your watchlist")
        elif st.button("⭐ Add to watchlist"):
            wl[code] = name
            save_watchlist()
            st.rerun()
    st.divider()
    st.caption("Data: mfapi.in (free Indian mutual fund API, no key needed). NAVs are end-of-day.")

tab_nav, tab_sip, tab_cmp, tab_wl = st.tabs(
    ["📈 NAV Explorer", "💰 SIP Calculator", "⚔️ Compare Funds", "⭐ Watchlist"])

main = get_data(picked[0]) if picked else None

# ---------------------------------------------------------------------------
# Tab 1 - NAV explorer
# ---------------------------------------------------------------------------
with tab_nav:
    if main is None:
        st.info("Search and pick a fund from the sidebar to begin.")
    else:
        meta, df = main
        st.subheader(picked[1])
        latest = float(df["nav"].iloc[-1])
        prev = float(df["nav"].iloc[-2]) if len(df) > 1 else latest
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Latest NAV", f"₹{latest:,.4f}", f"{(latest / prev - 1) * 100:+.2f}% vs previous day")
        c2.metric("NAV date", df["date"].iloc[-1].strftime("%d %b %Y"))
        c3.metric("Fund house", str(meta.get("fund_house", "-")).replace(" Mutual Fund", ""))
        c4.metric("Category", str(meta.get("scheme_category", "-")).split("-")[-1].strip())

        rng = st.radio("View", list(RANGES), index=1, horizontal=True, key="rng_nav")
        view = slice_range(df, RANGES[rng])
        if RANGES[rng] and df["date"].iloc[0] > df["date"].max() - pd.Timedelta(days=RANGES[rng]):
            st.caption(f"This fund is younger than {rng} - showing all available history.")
        fig = go.Figure(go.Scatter(x=view["date"], y=view["nav"], mode="lines", name="NAV",
                                   line=dict(color=YELLOW, width=2.2),
                                   hovertemplate="₹%{y:,.4f}<extra></extra>"))
        st.plotly_chart(style(fig, f"NAV - {rng}"))

        st.markdown("### Returns")
        st.dataframe(returns_table(df), hide_index=True)
        st.caption("CAGR = compound annual growth rate (the 'per year' return). Shown for periods of 1 year or more.")

# ---------------------------------------------------------------------------
# Tab 2 - SIP calculator
# ---------------------------------------------------------------------------
with tab_sip:
    if main is None:
        st.info("Pick a fund in the sidebar first.")
    else:
        meta, df = main
        first, last = df["date"].iloc[0].date(), df["date"].iloc[-1].date()
        st.subheader(f"SIP in {picked[1]}")
        a, b, c = st.columns(3)
        monthly = a.number_input("Monthly SIP amount (₹)", min_value=100, value=5000, step=500)
        sip_day = b.selectbox("SIP day of month", list(range(1, 29)), index=4)
        default_start = max(first, date(last.year - 5, last.month, min(last.day, 28)))
        start = c.date_input("Start date", value=default_start, min_value=first, max_value=last)
        d, e, f = st.columns(3)
        end = d.date_input("Value as on", value=last, min_value=first, max_value=last)
        use_step = e.checkbox("📈 Step-up SIP", help="Raise the instalment every year, like your salary.")
        step = f.slider("Increase every year by (%)", 1, 25, 10, disabled=not use_step)

        if start >= end:
            st.warning("Start date must be before the 'value as on' date.")
        else:
            table, s = simulate_sip(df, monthly, start, end, sip_day, step if use_step else 0.0)
            if table is None:
                st.warning("No instalments fall in this period. Widen the dates.")
            else:
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Amount invested", inr(s["invested"]), f"{s['installments']} instalments")
                m2.metric("Value today", inr(s["value"]), f"{s['abs_return'] * 100:+.1f}% total")
                m3.metric("Profit / loss", inr(s["gain"]))
                m4.metric("XIRR (yearly return)", "n/a" if s["xirr"] is None else f"{s['xirr'] * 100:.2f}%")

                fig = go.Figure()
                fig.add_trace(go.Scatter(x=table["date"], y=table["invested"], name="Invested",
                                         line=dict(color=ICE, width=2, shape="hv"),
                                         fill="tozeroy", fillcolor="rgba(111,168,214,0.15)"))
                fig.add_trace(go.Scatter(x=table["date"], y=table["value"], name="Value of units",
                                         line=dict(color=YELLOW, width=2.4)))
                fig.update_yaxes(tickprefix="₹")
                st.plotly_chart(style(fig, "Money in vs. what it grew to"))

                if use_step:
                    _, flat = simulate_sip(df, monthly, start, end, sip_day, 0.0)
                    st.info(
                        f"**Step-up effect:** without step-up you'd invest {inr(flat['invested'])} and reach "
                        f"{inr(flat['value'])}. With {step}% yearly step-up you invest {inr(s['invested'])} "
                        f"and reach {inr(s['value'])}.")
                st.caption("XIRR is a yearly return that respects the exact date of every instalment. "
                           "Each SIP is bought at the NAV of the SIP day (or the next day with a NAV).")
                with st.expander("See every instalment"):
                    show = table.copy()
                    show["date"] = show["date"].dt.strftime("%d %b %Y")
                    show = show.rename(columns={"date": "Date", "amount": "Amount (₹)", "nav": "NAV",
                                                "units": "Units bought", "invested": "Total invested",
                                                "total_units": "Total units", "value": "Value"})
                    st.dataframe(show.round(2), hide_index=True)

# ---------------------------------------------------------------------------
# Tab 3 - compare two funds
# ---------------------------------------------------------------------------
with tab_cmp:
    st.subheader("Two funds, one chart")
    left, right = st.columns(2)
    with left:
        pa = pick_fund("Fund A", "A", "Parag Parikh Flexi Cap Direct Growth", box=left)
    with right:
        pb = pick_fund("Fund B", "B", "UTI Nifty 50 Index Direct Growth", box=right)
    crng = st.radio("Period", list(RANGES), index=1, horizontal=True, key="rng_cmp")

    if pa and pb:
        if pa[0] == pb[0]:
            st.warning("Pick two different funds to compare.")
        else:
            da, db = get_data(pa[0]), get_data(pb[0])
            if da and db:
                va, vb = slice_range(da[1], RANGES[crng]), slice_range(db[1], RANGES[crng])
                common = max(va["date"].iloc[0], vb["date"].iloc[0])
                va, vb = va[va["date"] >= common], vb[vb["date"] >= common]
                if va.empty or vb.empty:
                    st.warning("These two funds have no overlapping dates.")
                else:
                    na, nb = va["nav"] / va["nav"].iloc[0] * 100, vb["nav"] / vb["nav"].iloc[0] * 100
                    fig = go.Figure()
                    fig.add_trace(go.Scatter(x=va["date"], y=na, name=pa[1][:45], line=dict(color=YELLOW, width=2.3)))
                    fig.add_trace(go.Scatter(x=vb["date"], y=nb, name=pb[1][:45], line=dict(color=ICE, width=2.3)))
                    fig.update_yaxes(title="Growth of ₹100")
                    st.plotly_chart(style(fig, f"Growth of ₹100 since {common:%d %b %Y}"))
                    k1, k2 = st.columns(2)
                    k1.metric(pa[1][:40], f"{na.iloc[-1] - 100:+.2f}%", f"₹100 became ₹{na.iloc[-1]:.0f}")
                    k2.metric(pb[1][:40], f"{nb.iloc[-1] - 100:+.2f}%", f"₹100 became ₹{nb.iloc[-1]:.0f}")
                    st.caption("Both lines start at 100 on the first date where both funds have data, "
                               "so you compare growth, not the raw NAV price.")

# ---------------------------------------------------------------------------
# Tab 4 - watchlist
# ---------------------------------------------------------------------------
with tab_wl:
    st.subheader("Your watchlist")
    wl = load_watchlist()
    if not wl:
        st.info("Nothing here yet. Pick a fund in the sidebar and press ⭐ Add to watchlist.")
    else:
        rows = []
        for code, name in wl.items():
            data = get_data(code)
            if not data:
                continue
            _, d = data
            r = returns_table(d).set_index("Period")["Return"]
            rows.append({"Fund": name, "Latest NAV": round(float(d["nav"].iloc[-1]), 4),
                         "As on": d["date"].iloc[-1].strftime("%d %b %Y"),
                         "1 Month": r["1 Month"], "1 Year": r["1 Year"], "5 Years": r["5 Years"]})
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        remove = st.multiselect("Remove funds", list(wl), format_func=lambda c: wl[c])
        if remove and st.button("🗑️ Remove selected"):
            for c in remove:
                wl.pop(c, None)
            save_watchlist()
            st.rerun()
        st.caption("Saved in watchlist.json next to app.py, so it is still here next time you run the app.")

st.markdown('<div class="footer">🦇 Learning project for the Python Hackathon A.Y. 2026-27. '
            'Not investment advice. Data from mfapi.in.</div>', unsafe_allow_html=True)
