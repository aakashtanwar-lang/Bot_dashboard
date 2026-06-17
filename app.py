# ──────────────────────────────────────────────────────────────────
#  app.py  –  Bot Analytics Dashboard
#  Run with:  streamlit run app.py
# ──────────────────────────────────────────────────────────────────

import streamlit as st
import plotly.graph_objects as go
import pandas as pd
from datetime import date, datetime
from db import (
    get_kpis, get_llm_categories, get_sub_stages, get_lenders, get_daily_trend,
    get_all_sub_stages, get_llm_by_sub_stage,
    get_all_lenders, get_sub_stages_by_lender, get_llm_by_lender_substage,
)

# ── Page setup ────────────────────────────────────────────────────
st.set_page_config(
    page_title="Bot Analytics",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── CSS ───────────────────────────────────────────────────────────
st.markdown("""
<style>
/* General */
.block-container { padding-top: 1.2rem; padding-bottom: 1rem; }
[data-testid="stSidebar"] { background: #0f0f1a; }
[data-testid="stSidebar"] * { color: #e0e0f0 !important; }
[data-testid="stSidebar"] .stButton > button {
    background: #4f46e5; color: #fff; border: none; border-radius: 6px;
}

/* Period labels */
.period-badge {
    display: inline-block; padding: 2px 10px; border-radius: 12px;
    font-size: 11px; font-weight: 700; margin-right: 4px;
}
.p1-badge { background: #dbeafe; color: #1d4ed8; }
.p2-badge { background: #eef2ff; color: #4f46e5; }

/* KPI Card */
.kpi-card {
    background: #ffffff;
    border: 1.5px solid #e8eaf6;
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 4px;
}
.kpi-label {
    font-size: 10px; font-weight: 700;
    text-transform: uppercase; letter-spacing: 0.07em;
    color: #999; margin-bottom: 10px;
}
.kpi-values { display: flex; align-items: center; gap: 0; }
.kpi-p { flex: 1; text-align: center; }
.kpi-p-label { font-size: 9px; color: #bbb; margin-bottom: 2px; }
.kpi-p-val   { font-size: 19px; font-weight: 800; }
.kpi-arrow   { flex: 0 0 20px; text-align: center; font-size: 14px; color: #ddd; }
.kpi-delta   { flex: 1; text-align: center; }
.kpi-delta-val { font-size: 12px; font-weight: 700; }
.red   { color: #dc2626; }
.green { color: #059669; }
.grey  { color: #aaa; }
.kpi-p1-val { color: #999; }
.kpi-p2-val { color: #1a1a2e; }

/* Breadcrumb */
.bc {
    display: flex; align-items: center; gap: 6px;
    padding: 8px 14px; background: #eef2ff;
    border: 1.5px solid #c7d2fe; border-radius: 8px;
    margin-bottom: 12px; font-size: 12px; color: #4f46e5; font-weight: 600;
}
.bc-sep { color: #a5b4fc; font-weight: 400; }
.bc-active { color: #1a1a2e; }
.bc-clickable { cursor: pointer; text-decoration: underline dotted; }

/* Section title */
.stitle {
    font-size: 14px; font-weight: 700; color: #1a1a2e;
    margin: 4px 0 10px 0; display: flex; align-items: center; gap: 8px;
}
.hint { font-size: 11px; color: #999; font-style: italic; margin-bottom: 6px; }

/* Divider */
hr { border: none; border-top: 1px solid #eee; margin: 14px 0; }
</style>
""", unsafe_allow_html=True)


# ── Session state ─────────────────────────────────────────────────
def _init_state():
    defaults = {
        # ── LLM Category Explorer (existing) ──────────────────
        "drill_level":       "category",   # category | substage | lender
        "selected_category": None,
        "selected_substage": None,
        # ── Sub-stage Explorer ─────────────────────────────────
        "sub_level":         "substage",   # substage | llm
        "sub_selected_stage": None,
        # ── Lender Explorer ───────────────────────────────────
        "ldr_level":         "lender",     # lender | substage | llm
        "ldr_selected_lender":  None,
        "ldr_selected_substage": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

_init_state()


# ── Sidebar ───────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🤖 Bot Analytics")
    st.markdown("---")

    st.markdown("#### Period 1")
    p1_start = st.date_input("Start", value=date(2026, 4, 1), key="p1s")
    p1_end   = st.date_input("End",   value=date(2026, 5, 1), key="p1e")

    st.markdown("#### Period 2")
    p2_start = st.date_input("Start", value=date(2026, 5, 1), key="p2s")
    p2_end   = st.date_input("End",   value=date(2026, 6, 1), key="p2e")

    session_filter = st.selectbox(
        "Session Type",
        options=["ALL", "Chat Bot Session", "AI IVR Session"],
        index=0
    )

    st.markdown("---")
    if st.button("🔄  Refresh data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.markdown("---")
    p1_lbl = f"{p1_start:%b %d} – {p1_end:%b %d, %Y}"
    p2_lbl = f"{p2_start:%b %d} – {p2_end:%b %d, %Y}"
    st.markdown(
        f'<div style="font-size:10px;line-height:1.8">'
        f'<span class="period-badge p1-badge">P1</span>{p1_lbl}<br>'
        f'<span class="period-badge p2-badge">P2</span>{p2_lbl}</div>',
        unsafe_allow_html=True
    )


# ── Date → SQL timestamp strings ──────────────────────────────────
def _ts(d: date, end: bool = False) -> str:
    # end=True: add 1 day so the selected date is fully included
    from datetime import timedelta
    if end:
        d = d + timedelta(days=1)
    return datetime.combine(d, datetime.min.time()).strftime("%Y-%m-%d %H:%M:%S")

p1s = _ts(p1_start)
p1e = _ts(p1_end, end=True)   # inclusive: "May 04" → query uses < May 05
p2s = _ts(p2_start)
p2e = _ts(p2_end, end=True)   # inclusive: "Jun 04" → query uses < Jun 05


# ══════════════════════════════════════════════════════════════════
#  KPI CARD RENDERER
# ══════════════════════════════════════════════════════════════════

def _kpi_card(label: str, p1_val, p2_val, is_pct: bool = False, higher_is_bad: bool = False):
    """Render a single comparison KPI card."""
    delta = round(p2_val - p1_val, 2) if p2_val is not None and p1_val is not None else 0

    p1_fmt = f"{p1_val:.1f}%" if is_pct else f"{int(p1_val):,}"
    p2_fmt = f"{p2_val:.1f}%" if is_pct else f"{int(p2_val):,}"

    if delta == 0:
        delta_html = '<span class="grey">— 0</span>'
    elif higher_is_bad:
        cls   = "red" if delta > 0 else "green"
        arrow = "↑" if delta > 0 else "↓"
        if is_pct:
            suffix = "pp"
            mag = f"{abs(delta):.1f}"
        else:
            suffix = f" ({abs(delta / p1_val * 100):.1f}%)" if p1_val else ""
            mag = f"{abs(int(delta)):,}"
        delta_html = f'<span class="{cls}">{arrow} {mag}{suffix}</span>'
    else:
        cls   = "green" if delta > 0 else "red"
        arrow = "↑" if delta > 0 else "↓"
        suffix = f" ({abs(delta / p1_val * 100):.1f}%)" if p1_val else ""
        delta_html = f'<span class="{cls}">{arrow} {abs(int(delta)):,}{suffix}</span>'

    st.markdown(f"""
    <div class="kpi-card">
        <div class="kpi-label">{label}</div>
        <div class="kpi-values">
            <div class="kpi-p">
                <div class="kpi-p-label">P1</div>
                <div class="kpi-p-val kpi-p1-val">{p1_fmt}</div>
            </div>
            <div class="kpi-arrow">→</div>
            <div class="kpi-p">
                <div class="kpi-p-label">P2</div>
                <div class="kpi-p-val kpi-p2-val">{p2_fmt}</div>
            </div>
            <div class="kpi-delta">
                <div class="kpi-p-label">Δ</div>
                <div class="kpi-delta-val">{delta_html}</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)


def _safe(df, col, default=0):
    try:
        return df.iloc[0][col] or default
    except Exception:
        return default


def _pct(tickets, sessions):
    return round(tickets / sessions * 100, 1) if sessions else 0.0


def render_kpis(kdf: pd.DataFrame):
    if kdf.empty:
        st.warning("Could not load KPI data.")
        return

    p1_ts = _safe(kdf, "p1_total_sessions")
    p1_cs = _safe(kdf, "p1_chat_sessions")
    p1_is = _safe(kdf, "p1_ivr_sessions")
    p1_tk = _safe(kdf, "p1_tickets")
    p1_ctk= _safe(kdf, "p1_chat_tickets")
    p1_itk= _safe(kdf, "p1_ivr_tickets")

    p2_ts = _safe(kdf, "p2_total_sessions")
    p2_cs = _safe(kdf, "p2_chat_sessions")
    p2_is = _safe(kdf, "p2_ivr_sessions")
    p2_tk = _safe(kdf, "p2_tickets")
    p2_ctk= _safe(kdf, "p2_chat_tickets")
    p2_itk= _safe(kdf, "p2_ivr_tickets")

    c1, c2, c3 = st.columns(3)
    with c1: _kpi_card("Total Sessions",    p1_ts, p2_ts)
    with c2: _kpi_card("Chat Sessions",     p1_cs, p2_cs)
    with c3: _kpi_card("IVR Sessions",      p1_is, p2_is)

    c4, c5, c6 = st.columns(3)
    with c4: _kpi_card("Overall Handover %", _pct(p1_tk,  p1_ts), _pct(p2_tk,  p2_ts), is_pct=True, higher_is_bad=True)
    with c5: _kpi_card("Chat Handover %",    _pct(p1_ctk, p1_cs), _pct(p2_ctk, p2_cs), is_pct=True, higher_is_bad=True)
    with c6: _kpi_card("IVR Handover %",     _pct(p1_itk, p1_is), _pct(p2_itk, p2_is), is_pct=True, higher_is_bad=True)

    c7, c8, c9 = st.columns(3)
    with c7: _kpi_card("Total Tickets", p1_tk,  p2_tk,  higher_is_bad=True)
    with c8: _kpi_card("Chat Tickets",  p1_ctk, p2_ctk, higher_is_bad=True)
    with c9: _kpi_card("IVR Tickets",   p1_itk, p2_itk, higher_is_bad=True)


# ══════════════════════════════════════════════════════════════════
#  COMPARISON TABLE  (clickable rows → drill-down)
# ══════════════════════════════════════════════════════════════════

def render_comparison_table(df: pd.DataFrame, name_col: str, name_label: str,
                             table_key: str):
    """
    Shows a styled comparison table.
    Returns the name-column value of the selected row, or None.
    """
    if df.empty:
        st.info("No data for this selection.")
        return None

    display = df[[
        name_col,
        "p1_sessions", "p1_tickets", "p1_handover_pct",
        "p2_sessions", "p2_tickets", "p2_handover_pct",
        "delta_sessions", "delta_handover_pp",
    ]].copy()

    display.columns = [
        name_label,
        f"Sessions  (P1)",  f"Tickets  (P1)",  f"Handover%  (P1)",
        f"Sessions  (P2)",  f"Tickets  (P2)",  f"Handover%  (P2)",
        "Δ Sessions", "Δ Handover (pp)",
    ]

    st.markdown('<p class="hint">👆 Click a row to drill down</p>', unsafe_allow_html=True)

    event = st.dataframe(
        display,
        use_container_width=True,
        selection_mode="single-row",
        on_select="rerun",
        key=table_key,
        height=min(420, (len(df) + 1) * 35 + 38),
        hide_index=True,
    )

    if event.selection.rows:
        return df.iloc[event.selection.rows[0]][name_col]
    return None


# ══════════════════════════════════════════════════════════════════
#  PLOTLY CHART HELPERS
# ══════════════════════════════════════════════════════════════════

_COLORS = {"p1_bar": "#c7d2fe", "p2_bar": "#4f46e5",
           "p1_handover": "#fde68a", "p2_handover": "#f59e0b",
           "p1_line": "#93c5fd", "p2_line": "#1d4ed8"}


def _grouped_bar(df, name_col, y_col_p1, y_col_p2, title, label_fmt="%{y:,}"):
    top = df.head(15)
    fig = go.Figure()
    fig.add_trace(go.Bar(
        name=f"P1: {p1_lbl}", x=top[name_col], y=top[y_col_p1],
        marker_color=_COLORS["p1_bar"],
        texttemplate=label_fmt, textposition="outside", textfont_size=9
    ))
    fig.add_trace(go.Bar(
        name=f"P2: {p2_lbl}", x=top[name_col], y=top[y_col_p2],
        marker_color=_COLORS["p2_bar"],
        texttemplate=label_fmt, textposition="outside", textfont_size=9
    ))
    fig.update_layout(
        title=dict(text=title, font_size=13),
        barmode="group", height=280,
        margin=dict(l=0, r=0, t=36, b=70),
        legend=dict(orientation="h", y=-0.25, font_size=10),
        plot_bgcolor="white", paper_bgcolor="white",
        font=dict(size=10),
        yaxis=dict(showgrid=True, gridcolor="#f0f0f0"),
    )
    fig.update_xaxes(tickangle=-30, tickfont_size=9)
    return fig


def _chart_key(title: str) -> str:
    """Derive a stable unique key from the chart title."""
    return "chart_" + title.lower().replace(" ", "_").replace("%", "pct").replace("(", "").replace(")", "").replace("/", "_")[:60]


def render_session_bar(df, name_col, title, key_suffix=""):
    st.plotly_chart(
        _grouped_bar(df, name_col, "p1_sessions", "p2_sessions", title),
        use_container_width=True,
        key=_chart_key(title) + key_suffix,
    )


def render_handover_bar(df, name_col, title, key_suffix=""):
    fig = _grouped_bar(df, name_col, "p1_handover_pct", "p2_handover_pct",
                       title, label_fmt="%{y:.1f}%")
    fig.update_traces(marker_color=_COLORS["p1_handover"], selector=dict(name=f"P1: {p1_lbl}"))
    fig.update_traces(marker_color=_COLORS["p2_handover"], selector=dict(name=f"P2: {p2_lbl}"))
    st.plotly_chart(fig, use_container_width=True, key=_chart_key(title) + key_suffix)


def render_trend(trend_df: pd.DataFrame):
    if trend_df.empty:
        st.info("No trend data.")
        return

    fig = go.Figure()
    for period, color, lbl in [
        ("P1", _COLORS["p1_line"], p1_lbl),
        ("P2", _COLORS["p2_line"], p2_lbl),
    ]:
        d = trend_df[trend_df["period"] == period].sort_values("date")
        if d.empty:
            continue
        fig.add_trace(go.Scatter(
            x=d["date"], y=d["handover_pct"],
            name=f"{period}: {lbl}", mode="lines+markers",
            line=dict(color=color, width=2),
            marker=dict(size=5),
            hovertemplate="%{x|%b %d}: <b>%{y:.1f}%</b><extra></extra>"
        ))

    fig.update_layout(
        title="Daily Handover Rate  (P1 vs P2)",
        yaxis_title="Handover %",
        yaxis=dict(ticksuffix="%", showgrid=True, gridcolor="#f0f0f0"),
        xaxis_title="Date",
        height=300,
        margin=dict(l=0, r=0, t=40, b=0),
        plot_bgcolor="white", paper_bgcolor="white",
        legend=dict(orientation="h", y=-0.2, font_size=10),
        font=dict(size=11),
    )
    st.plotly_chart(fig, use_container_width=True, key="trend_handover_rate")


def render_volume_trend(trend_df: pd.DataFrame):
    if trend_df.empty:
        return

    fig = go.Figure()
    for period, color, lbl in [
        ("P1", _COLORS["p1_line"], p1_lbl),
        ("P2", _COLORS["p2_line"], p2_lbl),
    ]:
        d = trend_df[trend_df["period"] == period].sort_values("date")
        if d.empty:
            continue
        fig.add_trace(go.Bar(
            x=d["date"], y=d["sessions"],
            name=f"{period}: {lbl}",
            marker_color=color,
            opacity=0.8,
            hovertemplate="%{x|%b %d}: <b>%{y:,}</b> sessions<extra></extra>"
        ))

    fig.update_layout(
        title="Daily Session Volume  (P1 vs P2)",
        barmode="group",
        yaxis_title="Sessions",
        height=280,
        margin=dict(l=0, r=0, t=40, b=0),
        plot_bgcolor="white", paper_bgcolor="white",
        legend=dict(orientation="h", y=-0.2, font_size=10),
        font=dict(size=11),
    )
    st.plotly_chart(fig, use_container_width=True, key="trend_volume_bar")


# ══════════════════════════════════════════════════════════════════
#  BREADCRUMB + BACK NAV
# ══════════════════════════════════════════════════════════════════

def render_breadcrumb():
    parts = ["All Categories"]
    if st.session_state.drill_level in ("substage", "lender"):
        parts.append(st.session_state.selected_category)
    if st.session_state.drill_level == "lender":
        parts.append(st.session_state.selected_substage)

    bc_html = ' <span class="bc-sep">›</span> '.join(
        f'<span class="bc-active">{p}</span>' if i == len(parts) - 1
        else f'<span>{p}</span>'
        for i, p in enumerate(parts)
    )
    st.markdown(f'<div class="bc">📍 {bc_html}</div>', unsafe_allow_html=True)


def render_back():
    level = st.session_state.drill_level
    if level == "substage":
        if st.button("← All Categories"):
            st.session_state.drill_level       = "category"
            st.session_state.selected_category = None
            st.session_state.selected_substage = None
            st.rerun()
    elif level == "lender":
        if st.button(f"← Sub-stages of '{st.session_state.selected_category}'"):
            st.session_state.drill_level       = "substage"
            st.session_state.selected_substage = None
            st.rerun()


# ══════════════════════════════════════════════════════════════════
#  MAIN LAYOUT
# ══════════════════════════════════════════════════════════════════

# ─ Header ─────────────────────────────────────────────────────────
st.markdown("## 🤖 Bot Analytics Dashboard")
st.markdown(
    f'<span class="period-badge p1-badge">P1</span>{p1_lbl} &nbsp;·&nbsp; '
    f'<span class="period-badge p2-badge">P2</span>{p2_lbl} &nbsp;·&nbsp; '
    f'Filter: **{session_filter}**',
    unsafe_allow_html=True
)
st.markdown("<hr/>", unsafe_allow_html=True)

# ─ KPI Cards ──────────────────────────────────────────────────────
with st.spinner("Loading KPIs…"):
    kdf = get_kpis(p1s, p1e, p2s, p2e, session_filter)
render_kpis(kdf)

st.markdown("<hr/>", unsafe_allow_html=True)

# ─ Tabs ───────────────────────────────────────────────────────────
tab_drill, tab_substage, tab_lender, tab_trend = st.tabs([
    "📊 LLM Category Explorer",
    "📍 Sub-stage Explorer",
    "🏦 Lender Explorer",
    "📈 Trends",
])


# ══════════════════════════════════════════════════════════════════
#  TAB 1 — DRILL-DOWN EXPLORER
# ══════════════════════════════════════════════════════════════════
with tab_drill:
    render_breadcrumb()
    render_back()

    # ── LEVEL 1: LLM Category ─────────────────────────────────────
    if st.session_state.drill_level == "category":
        st.markdown('<div class="stitle">🏷️ LLM Category Breakdown</div>', unsafe_allow_html=True)

        with st.spinner("Loading categories…"):
            cat_df = get_llm_categories(p1s, p1e, p2s, p2e, session_filter)

        if not cat_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                selected = render_comparison_table(cat_df, "llm_category", "Category", "cat_tbl")
                if selected:
                    st.session_state.selected_category = selected
                    st.session_state.drill_level       = "substage"
                    st.rerun()
            with chart_col:
                render_handover_bar(cat_df, "llm_category", "Handover % by Category (P1 vs P2)", "_t1l1")

            st.markdown("---")
            render_session_bar(cat_df, "llm_category", "Session Volume by Category (P1 vs P2)", "_t1l1")

    # ── LEVEL 2: Sub-stage ────────────────────────────────────────
    elif st.session_state.drill_level == "substage":
        cat = st.session_state.selected_category
        st.markdown(f'<div class="stitle">📍 Sub-stage Breakdown &nbsp;·&nbsp; <em>{cat}</em></div>',
                    unsafe_allow_html=True)
        st.markdown(
            '<p class="hint">ℹ️ Only sessions with an active loan application are included here '
            '(sessions with leadid + matching solutiontype).</p>',
            unsafe_allow_html=True
        )

        with st.spinner(f"Loading sub-stages for '{cat}'..."):
            sub_df = get_sub_stages(p1s, p1e, p2s, p2e, session_filter, cat)

        if not sub_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                selected = render_comparison_table(sub_df, "sub_stage", "Sub-stage", "sub_tbl")
                if selected:
                    st.session_state.selected_substage = selected
                    st.session_state.drill_level       = "lender"
                    st.rerun()
            with chart_col:
                render_handover_bar(sub_df, "sub_stage", "Handover % by Sub-stage (P1 vs P2)", "_t1l2")

            st.markdown("---")
            render_session_bar(sub_df, "sub_stage", "Session Volume by Sub-stage (P1 vs P2)", "_t1l2")
        else:
            st.info("No loan stage data found for this category.")

    # ── LEVEL 3: Lender ───────────────────────────────────────────
    elif st.session_state.drill_level == "lender":
        cat  = st.session_state.selected_category
        subs = st.session_state.selected_substage
        st.markdown(
            f'<div class="stitle">🏦 Lender Breakdown &nbsp;·&nbsp; '
            f'<em>{cat}</em> &nbsp;›&nbsp; <em>{subs}</em></div>',
            unsafe_allow_html=True
        )

        with st.spinner("Loading lender breakdown…"):
            ldr_df = get_lenders(p1s, p1e, p2s, p2e, session_filter, cat, subs)

        if not ldr_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                render_comparison_table(ldr_df, "lender", "Lender", "ldr_tbl")
            with chart_col:
                render_handover_bar(ldr_df, "lender", "Handover % by Lender (P1 vs P2)", "_t1l3")

            st.markdown("---")
            render_session_bar(ldr_df, "lender", "Session Volume by Lender (P1 vs P2)", "_t1l3")
        else:
            st.info("No lender data found for this selection.")


# ══════════════════════════════════════════════════════════════════
#  TAB 2 — SUB-STAGE EXPLORER   Sub-stage → LLM Categories
# ══════════════════════════════════════════════════════════════════
with tab_substage:

    # ── Breadcrumb ────────────────────────────────────────────────
    if st.session_state.sub_level == "substage":
        st.markdown('<div class="bc">📍 All Sub-stages</div>', unsafe_allow_html=True)
    else:
        stage_name = st.session_state.sub_selected_stage
        st.markdown(
            f'<div class="bc">📍 All Sub-stages <span class="bc-sep">›</span> '
            f'<span class="bc-active">{stage_name}</span></div>',
            unsafe_allow_html=True
        )
        if st.button("← All Sub-stages", key="sub_back"):
            st.session_state.sub_level         = "substage"
            st.session_state.sub_selected_stage = None
            st.rerun()

    # ── LEVEL 1: All Sub-stages ───────────────────────────────────
    if st.session_state.sub_level == "substage":
        st.markdown('<div class="stitle">📍 Sub-stage Breakdown</div>', unsafe_allow_html=True)
        st.markdown(
            '<p class="hint">ℹ️ Includes only sessions with an active loan (leadid present).</p>',
            unsafe_allow_html=True
        )

        with st.spinner("Loading sub-stages..."):
            all_sub_df = get_all_sub_stages(p1s, p1e, p2s, p2e, session_filter)

        if not all_sub_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                sub_event = st.dataframe(
                    all_sub_df[[
                        "sub_stage",
                        "p1_sessions", "p1_tickets", "p1_handover_pct",
                        "p2_sessions", "p2_tickets", "p2_handover_pct",
                        "delta_sessions", "delta_handover_pp",
                    ]].rename(columns={
                        "sub_stage": "Sub-stage",
                        "p1_sessions": "Sessions (P1)", "p1_tickets": "Tickets (P1)", "p1_handover_pct": "Handover% (P1)",
                        "p2_sessions": "Sessions (P2)", "p2_tickets": "Tickets (P2)", "p2_handover_pct": "Handover% (P2)",
                        "delta_sessions": "Δ Sessions", "delta_handover_pp": "Δ Handover (pp)",
                    }),
                    use_container_width=True,
                    selection_mode="single-row",
                    on_select="rerun",
                    key="all_sub_tbl",
                    height=min(420, (len(all_sub_df) + 1) * 35 + 38),
                    hide_index=True,
                )
                st.markdown('<p class="hint">👆 Click a row to see LLM category breakdown</p>', unsafe_allow_html=True)
                if sub_event.selection.rows:
                    st.session_state.sub_selected_stage = all_sub_df.iloc[sub_event.selection.rows[0]]["sub_stage"]
                    st.session_state.sub_level          = "llm"
                    st.rerun()
            with chart_col:
                render_handover_bar(all_sub_df, "sub_stage", "Handover % by Sub-stage (P1 vs P2)", "_t2l1")

            st.markdown("---")
            render_session_bar(all_sub_df, "sub_stage", "Session Volume by Sub-stage (P1 vs P2)", "_t2l1")

        else:
            st.info("No sub-stage data found for this period.")

    # ── LEVEL 2: LLM Categories for selected Sub-stage ────────────
    elif st.session_state.sub_level == "llm":
        stage = st.session_state.sub_selected_stage
        st.markdown(
            f'<div class="stitle">🏷️ LLM Category Breakdown &nbsp;·&nbsp; <em>{stage}</em></div>',
            unsafe_allow_html=True
        )

        with st.spinner(f"Loading LLM categories for '{stage}'..."):
            llm_by_sub_df = get_llm_by_sub_stage(p1s, p1e, p2s, p2e, session_filter, stage)

        if not llm_by_sub_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                render_comparison_table(llm_by_sub_df, "llm_category", "LLM Category", "llm_by_sub_tbl")
            with chart_col:
                render_handover_bar(llm_by_sub_df, "llm_category", "Handover % by Category (P1 vs P2)", "_t2l2")

            st.markdown("---")
            render_session_bar(llm_by_sub_df, "llm_category", "Session Volume by Category (P1 vs P2)", "_t2l2")
        else:
            st.info("No LLM category data found for this sub-stage.")


# ══════════════════════════════════════════════════════════════════
#  TAB 3 — LENDER EXPLORER   Lender → Sub-stage → LLM Categories
# ══════════════════════════════════════════════════════════════════
with tab_lender:

    # ── Breadcrumb ────────────────────────────────────────────────
    ldr_parts = ["All Lenders"]
    if st.session_state.ldr_level in ("substage", "llm"):
        ldr_parts.append(st.session_state.ldr_selected_lender)
    if st.session_state.ldr_level == "llm":
        ldr_parts.append(st.session_state.ldr_selected_substage)

    ldr_bc = ' <span class="bc-sep">›</span> '.join(
        f'<span class="bc-active">{p}</span>' if i == len(ldr_parts) - 1
        else f'<span>{p}</span>'
        for i, p in enumerate(ldr_parts)
    )
    st.markdown(f'<div class="bc">🏦 {ldr_bc}</div>', unsafe_allow_html=True)

    # Back buttons
    if st.session_state.ldr_level == "substage":
        if st.button("← All Lenders", key="ldr_back1"):
            st.session_state.ldr_level            = "lender"
            st.session_state.ldr_selected_lender  = None
            st.session_state.ldr_selected_substage = None
            st.rerun()
    elif st.session_state.ldr_level == "llm":
        if st.button(f"← Sub-stages of '{st.session_state.ldr_selected_lender}'", key="ldr_back2"):
            st.session_state.ldr_level             = "substage"
            st.session_state.ldr_selected_substage = None
            st.rerun()

    # ── LEVEL 1: All Lenders ──────────────────────────────────────
    if st.session_state.ldr_level == "lender":
        st.markdown('<div class="stitle">🏦 Lender Breakdown</div>', unsafe_allow_html=True)
        st.markdown(
            '<p class="hint">ℹ️ Includes only sessions with an active loan (leadid present).</p>',
            unsafe_allow_html=True
        )

        with st.spinner("Loading lenders..."):
            all_ldr_df = get_all_lenders(p1s, p1e, p2s, p2e, session_filter)

        if not all_ldr_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                ldr_event = st.dataframe(
                    all_ldr_df[[
                        "lender",
                        "p1_sessions", "p1_tickets", "p1_handover_pct",
                        "p2_sessions", "p2_tickets", "p2_handover_pct",
                        "delta_sessions", "delta_handover_pp",
                    ]].rename(columns={
                        "lender": "Lender",
                        "p1_sessions": "Sessions (P1)", "p1_tickets": "Tickets (P1)", "p1_handover_pct": "Handover% (P1)",
                        "p2_sessions": "Sessions (P2)", "p2_tickets": "Tickets (P2)", "p2_handover_pct": "Handover% (P2)",
                        "delta_sessions": "Δ Sessions", "delta_handover_pp": "Δ Handover (pp)",
                    }),
                    use_container_width=True,
                    selection_mode="single-row",
                    on_select="rerun",
                    key="all_ldr_tbl",
                    height=min(420, (len(all_ldr_df) + 1) * 35 + 38),
                    hide_index=True,
                )
                st.markdown('<p class="hint">👆 Click a row to see sub-stage breakdown</p>', unsafe_allow_html=True)
                if ldr_event.selection.rows:
                    st.session_state.ldr_selected_lender = all_ldr_df.iloc[ldr_event.selection.rows[0]]["lender"]
                    st.session_state.ldr_level           = "substage"
                    st.rerun()
            with chart_col:
                render_handover_bar(all_ldr_df, "lender", "Handover % by Lender (P1 vs P2)", "_t3l1")

            st.markdown("---")
            render_session_bar(all_ldr_df, "lender", "Session Volume by Lender (P1 vs P2)", "_t3l1")
        else:
            st.info("No lender data found for this period.")

    # ── LEVEL 2: Sub-stages for selected Lender ───────────────────
    elif st.session_state.ldr_level == "substage":
        lender = st.session_state.ldr_selected_lender
        st.markdown(
            f'<div class="stitle">📍 Sub-stage Breakdown &nbsp;·&nbsp; <em>{lender}</em></div>',
            unsafe_allow_html=True
        )

        with st.spinner(f"Loading sub-stages for '{lender}'..."):
            ldr_sub_df = get_sub_stages_by_lender(p1s, p1e, p2s, p2e, session_filter, lender)

        if not ldr_sub_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                ldr_sub_event = st.dataframe(
                    ldr_sub_df[[
                        "sub_stage",
                        "p1_sessions", "p1_tickets", "p1_handover_pct",
                        "p2_sessions", "p2_tickets", "p2_handover_pct",
                        "delta_sessions", "delta_handover_pp",
                    ]].rename(columns={
                        "sub_stage": "Sub-stage",
                        "p1_sessions": "Sessions (P1)", "p1_tickets": "Tickets (P1)", "p1_handover_pct": "Handover% (P1)",
                        "p2_sessions": "Sessions (P2)", "p2_tickets": "Tickets (P2)", "p2_handover_pct": "Handover% (P2)",
                        "delta_sessions": "Δ Sessions", "delta_handover_pp": "Δ Handover (pp)",
                    }),
                    use_container_width=True,
                    selection_mode="single-row",
                    on_select="rerun",
                    key="ldr_sub_tbl",
                    height=min(420, (len(ldr_sub_df) + 1) * 35 + 38),
                    hide_index=True,
                )
                st.markdown('<p class="hint">👆 Click a row to see LLM category breakdown</p>', unsafe_allow_html=True)
                if ldr_sub_event.selection.rows:
                    st.session_state.ldr_selected_substage = ldr_sub_df.iloc[ldr_sub_event.selection.rows[0]]["sub_stage"]
                    st.session_state.ldr_level             = "llm"
                    st.rerun()
            with chart_col:
                render_handover_bar(ldr_sub_df, "sub_stage", "Handover % by Sub-stage (P1 vs P2)", "_t3l2")

            st.markdown("---")
            render_session_bar(ldr_sub_df, "sub_stage", "Session Volume by Sub-stage (P1 vs P2)", "_t3l2")
        else:
            st.info("No sub-stage data found for this lender.")

    # ── LEVEL 3: LLM Categories for Lender + Sub-stage ────────────
    elif st.session_state.ldr_level == "llm":
        lender  = st.session_state.ldr_selected_lender
        substage = st.session_state.ldr_selected_substage
        st.markdown(
            f'<div class="stitle">🏷️ LLM Category Breakdown &nbsp;·&nbsp; '
            f'<em>{lender}</em> &nbsp;›&nbsp; <em>{substage}</em></div>',
            unsafe_allow_html=True
        )

        with st.spinner("Loading LLM categories..."):
            llm_ldr_df = get_llm_by_lender_substage(p1s, p1e, p2s, p2e, session_filter, lender, substage)

        if not llm_ldr_df.empty:
            tbl_col, chart_col = st.columns([3, 2])
            with tbl_col:
                render_comparison_table(llm_ldr_df, "llm_category", "LLM Category", "llm_ldr_tbl")
            with chart_col:
                render_handover_bar(llm_ldr_df, "llm_category", "Handover % by Category (P1 vs P2)", "_t3l3")

            st.markdown("---")
            render_session_bar(llm_ldr_df, "llm_category", "Session Volume by Category (P1 vs P2)", "_t3l3")
        else:
            st.info("No LLM category data found for this selection.")


# ══════════════════════════════════════════════════════════════════
#  TAB 4 — TRENDS
# ══════════════════════════════════════════════════════════════════
with tab_trend:
    with st.spinner("Loading trend data…"):
        trend_df = get_daily_trend(p1s, p1e, p2s, p2e, session_filter)

    render_trend(trend_df)
    st.markdown("---")
    render_volume_trend(trend_df)

    if not trend_df.empty:
        st.markdown("### Chat vs IVR split over time")
        c1, c2 = st.columns(2)

        for period, lbl, col in [("P1", p1_lbl, c1), ("P2", p2_lbl, c2)]:
            d = trend_df[trend_df["period"] == period].sort_values("date")
            if d.empty:
                continue
            fig = go.Figure()
            fig.add_trace(go.Bar(x=d["date"], y=d["chat_sessions"],
                                 name="Chat", marker_color="#6366f1"))
            fig.add_trace(go.Bar(x=d["date"], y=d["ivr_sessions"],
                                 name="IVR", marker_color="#a5b4fc"))
            fig.update_layout(
                title=f"{period}: {lbl}", barmode="stack",
                height=240, margin=dict(l=0, r=0, t=36, b=0),
                legend=dict(orientation="h", y=-0.25, font_size=10),
                plot_bgcolor="white", paper_bgcolor="white", font_size=10
            )
            with col:
                st.plotly_chart(fig, use_container_width=True, key=f"trend_chat_ivr_{period}")
