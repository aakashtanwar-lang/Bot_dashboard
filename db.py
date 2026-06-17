# ──────────────────────────────────────────────────────────────────
#  db.py  –  All Trino query functions
#  Every function returns a pandas DataFrame and is cached.
# ──────────────────────────────────────────────────────────────────

import trino
from trino.auth import BasicAuthentication
import pandas as pd
import streamlit as st
from config import (
    TRINO_HOST, TRINO_PORT, TRINO_USER, TRINO_SCHEME,
    TRINO_CATALOG, BOT_SESSIONS, MCA_FUNNEL, MARKETPLACE, CACHE_TTL
)


# ── Connection ────────────────────────────────────────────────────

def _get_password() -> str:
    """Read Trino password from Streamlit secrets."""
    try:
        return st.secrets["TRINO_PASS"]
    except Exception:
        raise ValueError(
            "Trino password not found. "
            "Please create .streamlit/secrets.toml with TRINO_PASS = '...' "
            "(see secrets.toml.template)."
        )


def _connect():
    """Open a fresh Trino connection for each query (avoids stale connections)."""
    pwd = _get_password()
    return trino.dbapi.connect(
        host=TRINO_HOST,
        port=TRINO_PORT,
        user=TRINO_USER,
        auth=BasicAuthentication(TRINO_USER, pwd),
        http_scheme=TRINO_SCHEME,
        catalog=TRINO_CATALOG,
        verify=True,
    )


def _run(sql: str) -> pd.DataFrame:
    """Execute SQL, return DataFrame. Shows error in UI on failure."""
    try:
        conn = _connect()
        cursor = conn.cursor()
        cursor.execute(sql)
        cols = [d[0] for d in cursor.description]
        rows = cursor.fetchall()
        return pd.DataFrame(rows, columns=cols)
    except Exception as exc:
        st.error(f"Query error: {exc}")
        return pd.DataFrame()


# ── Helpers ───────────────────────────────────────────────────────

def _session_type_where(session_filter: str, alias: str = "") -> str:
    """Build optional session_type WHERE fragment."""
    col = f"{alias}.session_type" if alias else "session_type"
    if session_filter == "ALL":
        return ""
    return f"AND {col} = '{session_filter}'"


def _esc(s: str) -> str:
    """Escape single quotes for SQL string literals."""
    return s.replace("'", "''")


# ══════════════════════════════════════════════════════════════════
#  1.  KPI CARDS
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_kpis(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
             session_filter: str = "ALL") -> pd.DataFrame:
    """
    Returns one row with 12 KPI columns:
      p1_total_sessions, p1_chat_sessions, p1_ivr_sessions,
      p1_tickets, p1_chat_tickets, p1_ivr_tickets   (+ P2 equivalents)
    """
    sf = _session_type_where(session_filter)

    sql = f"""
    SELECT
        -- ── Period 1 ─────────────────────────────────────────
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p1_start}'
                    AND session_start_time <  TIMESTAMP '{p1_end}'
               THEN session_id END)                                                  AS p1_total_sessions,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p1_start}'
                    AND session_start_time <  TIMESTAMP '{p1_end}'
                    AND session_type = 'Chat Bot Session'
               THEN session_id END)                                                  AS p1_chat_sessions,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p1_start}'
                    AND session_start_time <  TIMESTAMP '{p1_end}'
                    AND session_type = 'AI IVR Session'
               THEN session_id END)                                                  AS p1_ivr_sessions,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p1_start}'
                    AND session_start_time <  TIMESTAMP '{p1_end}'
               THEN ticket_id END)                                                   AS p1_tickets,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p1_start}'
                    AND session_start_time <  TIMESTAMP '{p1_end}'
                    AND session_type = 'Chat Bot Session'
               THEN ticket_id END)                                                   AS p1_chat_tickets,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p1_start}'
                    AND session_start_time <  TIMESTAMP '{p1_end}'
                    AND session_type = 'AI IVR Session'
               THEN ticket_id END)                                                   AS p1_ivr_tickets,
        -- ── Period 2 ─────────────────────────────────────────
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p2_start}'
                    AND session_start_time <  TIMESTAMP '{p2_end}'
               THEN session_id END)                                                  AS p2_total_sessions,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p2_start}'
                    AND session_start_time <  TIMESTAMP '{p2_end}'
                    AND session_type = 'Chat Bot Session'
               THEN session_id END)                                                  AS p2_chat_sessions,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p2_start}'
                    AND session_start_time <  TIMESTAMP '{p2_end}'
                    AND session_type = 'AI IVR Session'
               THEN session_id END)                                                  AS p2_ivr_sessions,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p2_start}'
                    AND session_start_time <  TIMESTAMP '{p2_end}'
               THEN ticket_id END)                                                   AS p2_tickets,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p2_start}'
                    AND session_start_time <  TIMESTAMP '{p2_end}'
                    AND session_type = 'Chat Bot Session'
               THEN ticket_id END)                                                   AS p2_chat_tickets,
        COUNT(CASE WHEN session_start_time >= TIMESTAMP '{p2_start}'
                    AND session_start_time <  TIMESTAMP '{p2_end}'
                    AND session_type = 'AI IVR Session'
               THEN ticket_id END)                                                   AS p2_ivr_tickets
    FROM {BOT_SESSIONS}
    WHERE (
        (session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}')
        OR
        (session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}')
    )
    {sf}
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  2.  LLM CATEGORY  (level 1 drill-down)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_llm_categories(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                       session_filter: str = "ALL") -> pd.DataFrame:
    """
    Period-over-period breakdown by llm_summary_11.
    Returns one row per category with p1_*, p2_*, delta_* columns.
    """
    sql = f"""
    WITH params AS (
        SELECT
            '{session_filter}'              AS session_filter,
            TIMESTAMP '{p1_start}'          AS p1_start,
            TIMESTAMP '{p1_end}'            AS p1_end,
            TIMESTAMP '{p2_start}'          AS p2_start,
            TIMESTAMP '{p2_end}'            AS p2_end
    ),
    base AS (
        SELECT s.*, p.p1_start, p.p1_end, p.p2_start, p.p2_end
        FROM {BOT_SESSIONS} s
        CROSS JOIN params p
        WHERE ('{session_filter}' = 'ALL' OR s.session_type = '{session_filter}')
          AND (
            (s.session_start_time >= p.p1_start AND s.session_start_time < p.p1_end)
            OR
            (s.session_start_time >= p.p2_start AND s.session_start_time < p.p2_end)
          )
    ),
    period_1 AS (
        SELECT
            COALESCE(NULLIF(TRIM(llm_summary_11),''),'(Uncategorised)') AS llm_category,
            COUNT(session_id)                                                         AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END)     AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END)      AS chat_sessions,
            COUNT(ticket_id)                                                          AS total_tickets,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN ticket_id END)      AS ivr_tickets,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)       AS chat_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2)           AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct
        FROM base
        WHERE session_start_time >= p1_start AND session_start_time < p1_end
        GROUP BY 1
    ),
    period_2 AS (
        SELECT
            COALESCE(NULLIF(TRIM(llm_summary_11),''),'(Uncategorised)') AS llm_category,
            COUNT(session_id)                                                         AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END)     AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END)      AS chat_sessions,
            COUNT(ticket_id)                                                          AS total_tickets,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN ticket_id END)      AS ivr_tickets,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)       AS chat_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2)           AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct
        FROM base
        WHERE session_start_time >= p2_start AND session_start_time < p2_end
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.llm_category, p2.llm_category)                                  AS llm_category,
        COALESCE(p1.total_sessions,  0)                                              AS p1_sessions,
        COALESCE(p1.ivr_sessions,    0)                                              AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,   0)                                              AS p1_chat_sessions,
        COALESCE(p1.total_tickets,   0)                                              AS p1_tickets,
        COALESCE(p1.handover_pct,    0)                                              AS p1_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0)                                            AS p1_ivr_handover_pct,
        COALESCE(p1.chat_handover_pct, 0)                                            AS p1_chat_handover_pct,
        COALESCE(p2.total_sessions,  0)                                              AS p2_sessions,
        COALESCE(p2.ivr_sessions,    0)                                              AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,   0)                                              AS p2_chat_sessions,
        COALESCE(p2.total_tickets,   0)                                              AS p2_tickets,
        COALESCE(p2.handover_pct,    0)                                              AS p2_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0)                                            AS p2_ivr_handover_pct,
        COALESCE(p2.chat_handover_pct, 0)                                            AS p2_chat_handover_pct,
        COALESCE(p2.total_sessions,0)  - COALESCE(p1.total_sessions,0)              AS delta_sessions,
        COALESCE(p2.handover_pct,  0)  - COALESCE(p1.handover_pct,  0)              AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.llm_category = p2.llm_category
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  3.  SUB-STAGE  (level 2 drill-down)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_sub_stages(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                   session_filter: str, llm_category: str) -> pd.DataFrame:
    """
    For a selected llm_category: joins session data with loan funnel tables
    to find what sub_stage each merchant was at before they contacted the bot.
    Groups by (sub_stage, major_stage) with P1 / P2 comparison.

    Joins both funnel tables via merchant_id — covers all sessions.
    """
    cat = _esc(llm_category)
    sf  = _session_type_where(session_filter, alias="s")

    sql = f"""
    WITH sessions AS (
        SELECT
            s.session_id, s.merchant_id,
            s.session_start_time, s.session_type, s.ticket_id
        FROM {BOT_SESSIONS} s
        WHERE COALESCE(NULLIF(TRIM(s.llm_summary_11),''),'(Uncategorised)') = '{cat}'
          AND (
            (s.session_start_time >= TIMESTAMP '{p1_start}' AND s.session_start_time < TIMESTAMP '{p1_end}')
            OR
            (s.session_start_time >= TIMESTAMP '{p2_start}' AND s.session_start_time < TIMESTAMP '{p2_end}')
          )
          {sf}
    ),
    mca_pre AS (
        SELECT s.session_id, f.sub_stage, f.major_stage, f.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY f.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MCA_FUNNEL} f
            ON s.merchant_id = f.merchant_id AND f.stage_timestamp < s.session_start_time
    ),
    mp_pre AS (
        SELECT s.session_id, m.sub_stage, m.major_stage, m.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY m.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MARKETPLACE} m
            ON s.merchant_id = m.merchant_id AND m.stage_timestamp < s.session_start_time
    ),
    enriched AS (
        SELECT
            s.session_id, s.session_start_time, s.session_type, s.ticket_id,
            COALESCE(mc.sub_stage,   mp.sub_stage,   '(No Stage Data)') AS sub_stage,
            COALESCE(mc.major_stage, mp.major_stage, '(Unknown)')        AS major_stage,
            COALESCE(mc.lender,      mp.lender,      '(Unknown)')        AS lender
        FROM sessions s
        LEFT JOIN mca_pre mc ON s.session_id = mc.session_id AND mc.rn = 1
        LEFT JOIN mp_pre  mp
            ON s.session_id = mp.session_id AND mp.rn = 1
    ),
    period_1 AS (
        SELECT sub_stage,
            COUNT(session_id)                                                         AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END)     AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END)      AS chat_sessions,
            COUNT(ticket_id)                                                          AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2)           AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}'
        GROUP BY 1
    ),
    period_2 AS (
        SELECT sub_stage,
            COUNT(session_id)                                                         AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END)     AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END)      AS chat_sessions,
            COUNT(ticket_id)                                                          AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2)           AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}'
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.sub_stage, p2.sub_stage) AS sub_stage,
        COALESCE(p1.total_sessions, 0)            AS p1_sessions,
        COALESCE(p1.ivr_sessions,   0)            AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,  0)            AS p1_chat_sessions,
        COALESCE(p1.total_tickets,  0)            AS p1_tickets,
        COALESCE(p1.handover_pct,   0)            AS p1_handover_pct,
        COALESCE(p1.chat_handover_pct, 0)         AS p1_chat_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0)         AS p1_ivr_handover_pct,
        COALESCE(p2.total_sessions, 0)            AS p2_sessions,
        COALESCE(p2.ivr_sessions,   0)            AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,  0)            AS p2_chat_sessions,
        COALESCE(p2.total_tickets,  0)            AS p2_tickets,
        COALESCE(p2.handover_pct,   0)            AS p2_handover_pct,
        COALESCE(p2.chat_handover_pct, 0)         AS p2_chat_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0)         AS p2_ivr_handover_pct,
        COALESCE(p2.total_sessions,0) - COALESCE(p1.total_sessions,0) AS delta_sessions,
        COALESCE(p2.handover_pct,  0) - COALESCE(p1.handover_pct,  0) AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.sub_stage = p2.sub_stage
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  4.  LENDER  (level 3 drill-down)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_lenders(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                session_filter: str, llm_category: str, sub_stage: str) -> pd.DataFrame:
    """
    For a selected llm_category + sub_stage: groups by lender.
    Same funnel join as sub-stage query; adds sub_stage filter in enriched CTE.
    """
    cat  = _esc(llm_category)
    subs = _esc(sub_stage)
    sf   = _session_type_where(session_filter, alias="s")

    sql = f"""
    WITH sessions AS (
        SELECT
            s.session_id, s.merchant_id,
            s.session_start_time, s.session_type, s.ticket_id
        FROM {BOT_SESSIONS} s
        WHERE COALESCE(NULLIF(TRIM(s.llm_summary_11),''),'(Uncategorised)') = '{cat}'
          AND (
            (s.session_start_time >= TIMESTAMP '{p1_start}' AND s.session_start_time < TIMESTAMP '{p1_end}')
            OR
            (s.session_start_time >= TIMESTAMP '{p2_start}' AND s.session_start_time < TIMESTAMP '{p2_end}')
          )
          {sf}
    ),
    mca_pre AS (
        SELECT s.session_id, f.sub_stage, f.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY f.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MCA_FUNNEL} f
            ON s.merchant_id = f.merchant_id AND f.stage_timestamp < s.session_start_time
    ),
    mp_pre AS (
        SELECT s.session_id, m.sub_stage, m.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY m.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MARKETPLACE} m
            ON s.merchant_id = m.merchant_id AND m.stage_timestamp < s.session_start_time
    ),
    enriched AS (
        SELECT
            s.session_id, s.session_start_time, s.session_type, s.ticket_id,
            COALESCE(mc.sub_stage, mp.sub_stage, '(No Stage Data)') AS sub_stage,
            COALESCE(mc.lender,    mp.lender,    '(Unknown)')        AS lender
        FROM sessions s
        LEFT JOIN mca_pre mc ON s.session_id = mc.session_id AND mc.rn = 1
        LEFT JOIN mp_pre  mp
            ON s.session_id = mp.session_id AND mp.rn = 1
        WHERE COALESCE(mc.sub_stage, mp.sub_stage, '(No Stage Data)') = '{subs}'
    ),
    period_1 AS (
        SELECT lender,
            COUNT(session_id)                                                         AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END)     AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END)      AS chat_sessions,
            COUNT(ticket_id)                                                          AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2)           AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}'
        GROUP BY 1
    ),
    period_2 AS (
        SELECT lender,
            COUNT(session_id)                                                         AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END)     AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END)      AS chat_sessions,
            COUNT(ticket_id)                                                          AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2)           AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}'
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.lender, p2.lender)             AS lender,
        COALESCE(p1.total_sessions, 0)              AS p1_sessions,
        COALESCE(p1.ivr_sessions,   0)              AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,  0)              AS p1_chat_sessions,
        COALESCE(p1.total_tickets,  0)              AS p1_tickets,
        COALESCE(p1.handover_pct,   0)              AS p1_handover_pct,
        COALESCE(p1.chat_handover_pct, 0)           AS p1_chat_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0)           AS p1_ivr_handover_pct,
        COALESCE(p2.total_sessions, 0)              AS p2_sessions,
        COALESCE(p2.ivr_sessions,   0)              AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,  0)              AS p2_chat_sessions,
        COALESCE(p2.total_tickets,  0)              AS p2_tickets,
        COALESCE(p2.handover_pct,   0)              AS p2_handover_pct,
        COALESCE(p2.chat_handover_pct, 0)           AS p2_chat_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0)           AS p2_ivr_handover_pct,
        COALESCE(p2.total_sessions,0) - COALESCE(p1.total_sessions,0) AS delta_sessions,
        COALESCE(p2.handover_pct,  0) - COALESCE(p1.handover_pct,  0) AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.lender = p2.lender
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  5.  DAILY TREND
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_daily_trend(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                    session_filter: str = "ALL") -> pd.DataFrame:
    """
    Daily sessions + handover rate, labelled P1 / P2.
    Used for the trend line chart.
    """
    sf = _session_type_where(session_filter)

    sql = f"""
    SELECT
        DATE(session_start_time)                                                AS date,
        CASE
            WHEN session_start_time >= TIMESTAMP '{p1_start}'
             AND session_start_time <  TIMESTAMP '{p1_end}' THEN 'P1'
            ELSE 'P2'
        END                                                                     AS period,
        COUNT(session_id)                                                       AS sessions,
        COUNT(ticket_id)                                                        AS tickets,
        ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2)        AS handover_pct,
        COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END)   AS chat_sessions,
        COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END)   AS ivr_sessions
    FROM {BOT_SESSIONS}
    WHERE (
        (session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}')
        OR
        (session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}')
    )
    {sf}
    GROUP BY 1, 2
    ORDER BY 1
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  6.  ALL SUB-STAGES  (Sub-stage Explorer — top level)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_all_sub_stages(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                       session_filter: str = "ALL") -> pd.DataFrame:
    """
    Top-level sub-stage breakdown across ALL llm categories.
    Joins with funnel tables via merchant_id — covers all sessions.
    """
    sf = _session_type_where(session_filter, alias="s")

    sql = f"""
    WITH sessions AS (
        SELECT
            s.session_id, s.merchant_id,
            s.session_start_time, s.session_type, s.ticket_id
        FROM {BOT_SESSIONS} s
        WHERE (
            (s.session_start_time >= TIMESTAMP '{p1_start}' AND s.session_start_time < TIMESTAMP '{p1_end}')
            OR
            (s.session_start_time >= TIMESTAMP '{p2_start}' AND s.session_start_time < TIMESTAMP '{p2_end}')
          )
          {sf}
    ),
    mca_pre AS (
        SELECT s.session_id, f.sub_stage, f.major_stage,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY f.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MCA_FUNNEL} f ON s.merchant_id = f.merchant_id AND f.stage_timestamp < s.session_start_time
    ),
    mp_pre AS (
        SELECT s.session_id, m.sub_stage, m.major_stage,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY m.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MARKETPLACE} m ON s.merchant_id = m.merchant_id AND m.stage_timestamp < s.session_start_time
    ),
    enriched AS (
        SELECT
            s.session_id, s.session_start_time, s.session_type, s.ticket_id,
            COALESCE(mc.sub_stage,   mp.sub_stage,   '(No Stage Data)') AS sub_stage,
            COALESCE(mc.major_stage, mp.major_stage, '(Unknown)')        AS major_stage
        FROM sessions s
        LEFT JOIN mca_pre mc ON s.session_id = mc.session_id AND mc.rn = 1
        LEFT JOIN mp_pre  mp
            ON s.session_id = mp.session_id AND mp.rn = 1
    ),
    period_1 AS (
        SELECT sub_stage,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}'
        GROUP BY 1
    ),
    period_2 AS (
        SELECT sub_stage,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}'
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.sub_stage, p2.sub_stage) AS sub_stage,
        COALESCE(p1.total_sessions, 0) AS p1_sessions,
        COALESCE(p1.ivr_sessions,   0) AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,  0) AS p1_chat_sessions,
        COALESCE(p1.total_tickets,  0) AS p1_tickets,
        COALESCE(p1.handover_pct,   0) AS p1_handover_pct,
        COALESCE(p1.chat_handover_pct, 0) AS p1_chat_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0) AS p1_ivr_handover_pct,
        COALESCE(p2.total_sessions, 0) AS p2_sessions,
        COALESCE(p2.ivr_sessions,   0) AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,  0) AS p2_chat_sessions,
        COALESCE(p2.total_tickets,  0) AS p2_tickets,
        COALESCE(p2.handover_pct,   0) AS p2_handover_pct,
        COALESCE(p2.chat_handover_pct, 0) AS p2_chat_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0) AS p2_ivr_handover_pct,
        COALESCE(p2.total_sessions,0) - COALESCE(p1.total_sessions,0) AS delta_sessions,
        COALESCE(p2.handover_pct,  0) - COALESCE(p1.handover_pct,  0) AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.sub_stage = p2.sub_stage
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  7.  LLM CATEGORIES BY SUB-STAGE  (Sub-stage Explorer — level 2)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_llm_by_sub_stage(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                         session_filter: str, sub_stage: str) -> pd.DataFrame:
    """
    LLM category breakdown for a selected sub-stage.
    Joins sessions with funnel data, filters to sub_stage, groups by llm_category.
    """
    subs = _esc(sub_stage)
    sf   = _session_type_where(session_filter, alias="s")

    sql = f"""
    WITH sessions AS (
        SELECT
            s.session_id, s.merchant_id,
            s.session_start_time, s.session_type, s.ticket_id,
            COALESCE(NULLIF(TRIM(s.llm_summary_11),''),'(Uncategorised)') AS llm_category
        FROM {BOT_SESSIONS} s
        WHERE (
            (s.session_start_time >= TIMESTAMP '{p1_start}' AND s.session_start_time < TIMESTAMP '{p1_end}')
            OR
            (s.session_start_time >= TIMESTAMP '{p2_start}' AND s.session_start_time < TIMESTAMP '{p2_end}')
          )
          {sf}
    ),
    mca_pre AS (
        SELECT s.session_id, f.sub_stage,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY f.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MCA_FUNNEL} f ON s.merchant_id = f.merchant_id AND f.stage_timestamp < s.session_start_time
    ),
    mp_pre AS (
        SELECT s.session_id, m.sub_stage,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY m.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MARKETPLACE} m ON s.merchant_id = m.merchant_id AND m.stage_timestamp < s.session_start_time
    ),
    enriched AS (
        SELECT
            s.session_id, s.session_start_time, s.session_type, s.ticket_id, s.llm_category,
            COALESCE(mc.sub_stage, mp.sub_stage, '(No Stage Data)') AS sub_stage
        FROM sessions s
        LEFT JOIN mca_pre mc ON s.session_id = mc.session_id AND mc.rn = 1
        LEFT JOIN mp_pre  mp
            ON s.session_id = mp.session_id AND mp.rn = 1
        WHERE COALESCE(mc.sub_stage, mp.sub_stage, '(No Stage Data)') = '{subs}'
    ),
    period_1 AS (
        SELECT llm_category,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}'
        GROUP BY 1
    ),
    period_2 AS (
        SELECT llm_category,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}'
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.llm_category, p2.llm_category) AS llm_category,
        COALESCE(p1.total_sessions, 0) AS p1_sessions,
        COALESCE(p1.ivr_sessions,   0) AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,  0) AS p1_chat_sessions,
        COALESCE(p1.total_tickets,  0) AS p1_tickets,
        COALESCE(p1.handover_pct,   0) AS p1_handover_pct,
        COALESCE(p1.chat_handover_pct, 0) AS p1_chat_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0) AS p1_ivr_handover_pct,
        COALESCE(p2.total_sessions, 0) AS p2_sessions,
        COALESCE(p2.ivr_sessions,   0) AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,  0) AS p2_chat_sessions,
        COALESCE(p2.total_tickets,  0) AS p2_tickets,
        COALESCE(p2.handover_pct,   0) AS p2_handover_pct,
        COALESCE(p2.chat_handover_pct, 0) AS p2_chat_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0) AS p2_ivr_handover_pct,
        COALESCE(p2.total_sessions,0) - COALESCE(p1.total_sessions,0) AS delta_sessions,
        COALESCE(p2.handover_pct,  0) - COALESCE(p1.handover_pct,  0) AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.llm_category = p2.llm_category
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  8.  ALL LENDERS  (Lender Explorer — top level)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_all_lenders(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                    session_filter: str = "ALL") -> pd.DataFrame:
    """
    Top-level lender view with P1/P2 comparison.
    Joins with funnel tables via merchant_id — covers all sessions.
    """
    sf = _session_type_where(session_filter, alias="s")

    sql = f"""
    WITH sessions AS (
        SELECT
            s.session_id, s.merchant_id,
            s.session_start_time, s.session_type, s.ticket_id
        FROM {BOT_SESSIONS} s
        WHERE (
            (s.session_start_time >= TIMESTAMP '{p1_start}' AND s.session_start_time < TIMESTAMP '{p1_end}')
            OR
            (s.session_start_time >= TIMESTAMP '{p2_start}' AND s.session_start_time < TIMESTAMP '{p2_end}')
          )
          {sf}
    ),
    mca_pre AS (
        SELECT s.session_id, f.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY f.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MCA_FUNNEL} f ON s.merchant_id = f.merchant_id AND f.stage_timestamp < s.session_start_time
    ),
    mp_pre AS (
        SELECT s.session_id, m.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY m.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MARKETPLACE} m ON s.merchant_id = m.merchant_id AND m.stage_timestamp < s.session_start_time
    ),
    enriched AS (
        SELECT
            s.session_id, s.session_start_time, s.session_type, s.ticket_id,
            COALESCE(mc.lender, mp.lender, '(Unknown)') AS lender
        FROM sessions s
        LEFT JOIN mca_pre mc ON s.session_id = mc.session_id AND mc.rn = 1
        LEFT JOIN mp_pre  mp
            ON s.session_id = mp.session_id AND mp.rn = 1
    ),
    period_1 AS (
        SELECT lender,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}'
        GROUP BY 1
    ),
    period_2 AS (
        SELECT lender,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}'
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.lender, p2.lender) AS lender,
        COALESCE(p1.total_sessions, 0) AS p1_sessions,
        COALESCE(p1.ivr_sessions,   0) AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,  0) AS p1_chat_sessions,
        COALESCE(p1.total_tickets,  0) AS p1_tickets,
        COALESCE(p1.handover_pct,   0) AS p1_handover_pct,
        COALESCE(p1.chat_handover_pct, 0) AS p1_chat_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0) AS p1_ivr_handover_pct,
        COALESCE(p2.total_sessions, 0) AS p2_sessions,
        COALESCE(p2.ivr_sessions,   0) AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,  0) AS p2_chat_sessions,
        COALESCE(p2.total_tickets,  0) AS p2_tickets,
        COALESCE(p2.handover_pct,   0) AS p2_handover_pct,
        COALESCE(p2.chat_handover_pct, 0) AS p2_chat_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0) AS p2_ivr_handover_pct,
        COALESCE(p2.total_sessions,0) - COALESCE(p1.total_sessions,0) AS delta_sessions,
        COALESCE(p2.handover_pct,  0) - COALESCE(p1.handover_pct,  0) AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.lender = p2.lender
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  9.  SUB-STAGES BY LENDER  (Lender Explorer — level 2)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_sub_stages_by_lender(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                              session_filter: str, lender: str) -> pd.DataFrame:
    """Sub-stage breakdown filtered to a specific lender."""
    ldr = _esc(lender)
    sf  = _session_type_where(session_filter, alias="s")

    sql = f"""
    WITH sessions AS (
        SELECT
            s.session_id, s.merchant_id,
            s.session_start_time, s.session_type, s.ticket_id
        FROM {BOT_SESSIONS} s
        WHERE (
            (s.session_start_time >= TIMESTAMP '{p1_start}' AND s.session_start_time < TIMESTAMP '{p1_end}')
            OR
            (s.session_start_time >= TIMESTAMP '{p2_start}' AND s.session_start_time < TIMESTAMP '{p2_end}')
          )
          {sf}
    ),
    mca_pre AS (
        SELECT s.session_id, f.sub_stage, f.major_stage, f.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY f.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MCA_FUNNEL} f ON s.merchant_id = f.merchant_id AND f.stage_timestamp < s.session_start_time
    ),
    mp_pre AS (
        SELECT s.session_id, m.sub_stage, m.major_stage, m.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY m.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MARKETPLACE} m ON s.merchant_id = m.merchant_id AND m.stage_timestamp < s.session_start_time
    ),
    enriched AS (
        SELECT
            s.session_id, s.session_start_time, s.session_type, s.ticket_id,
            COALESCE(mc.sub_stage,   mp.sub_stage,   '(No Stage Data)') AS sub_stage,
            COALESCE(mc.major_stage, mp.major_stage, '(Unknown)')        AS major_stage,
            COALESCE(mc.lender,      mp.lender,      '(Unknown)')        AS lender
        FROM sessions s
        LEFT JOIN mca_pre mc ON s.session_id = mc.session_id AND mc.rn = 1
        LEFT JOIN mp_pre  mp
            ON s.session_id = mp.session_id AND mp.rn = 1
        WHERE COALESCE(mc.lender, mp.lender, '(Unknown)') = '{ldr}'
    ),
    period_1 AS (
        SELECT sub_stage,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}'
        GROUP BY 1
    ),
    period_2 AS (
        SELECT sub_stage,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}'
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.sub_stage, p2.sub_stage) AS sub_stage,
        COALESCE(p1.total_sessions, 0) AS p1_sessions,
        COALESCE(p1.ivr_sessions,   0) AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,  0) AS p1_chat_sessions,
        COALESCE(p1.total_tickets,  0) AS p1_tickets,
        COALESCE(p1.handover_pct,   0) AS p1_handover_pct,
        COALESCE(p1.chat_handover_pct, 0) AS p1_chat_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0) AS p1_ivr_handover_pct,
        COALESCE(p2.total_sessions, 0) AS p2_sessions,
        COALESCE(p2.ivr_sessions,   0) AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,  0) AS p2_chat_sessions,
        COALESCE(p2.total_tickets,  0) AS p2_tickets,
        COALESCE(p2.handover_pct,   0) AS p2_handover_pct,
        COALESCE(p2.chat_handover_pct, 0) AS p2_chat_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0) AS p2_ivr_handover_pct,
        COALESCE(p2.total_sessions,0) - COALESCE(p1.total_sessions,0) AS delta_sessions,
        COALESCE(p2.handover_pct,  0) - COALESCE(p1.handover_pct,  0) AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.sub_stage = p2.sub_stage
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)


# ══════════════════════════════════════════════════════════════════
#  10.  LLM CATEGORIES BY LENDER + SUB-STAGE  (Lender Explorer — level 3)
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=CACHE_TTL)
def get_llm_by_lender_substage(p1_start: str, p1_end: str, p2_start: str, p2_end: str,
                                session_filter: str, lender: str, sub_stage: str) -> pd.DataFrame:
    """LLM category breakdown filtered to a specific lender + sub-stage."""
    ldr  = _esc(lender)
    subs = _esc(sub_stage)
    sf   = _session_type_where(session_filter, alias="s")

    sql = f"""
    WITH sessions AS (
        SELECT
            s.session_id, s.merchant_id,
            s.session_start_time, s.session_type, s.ticket_id,
            COALESCE(NULLIF(TRIM(s.llm_summary_11),''),'(Uncategorised)') AS llm_category
        FROM {BOT_SESSIONS} s
        WHERE (
            (s.session_start_time >= TIMESTAMP '{p1_start}' AND s.session_start_time < TIMESTAMP '{p1_end}')
            OR
            (s.session_start_time >= TIMESTAMP '{p2_start}' AND s.session_start_time < TIMESTAMP '{p2_end}')
          )
          {sf}
    ),
    mca_pre AS (
        SELECT s.session_id, f.sub_stage, f.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY f.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MCA_FUNNEL} f ON s.merchant_id = f.merchant_id AND f.stage_timestamp < s.session_start_time
    ),
    mp_pre AS (
        SELECT s.session_id, m.sub_stage, m.lender,
               ROW_NUMBER() OVER (PARTITION BY s.session_id ORDER BY m.stage_timestamp DESC) AS rn
        FROM sessions s
        JOIN {MARKETPLACE} m ON s.merchant_id = m.merchant_id AND m.stage_timestamp < s.session_start_time
    ),
    enriched AS (
        SELECT
            s.session_id, s.session_start_time, s.session_type, s.ticket_id, s.llm_category,
            COALESCE(mc.sub_stage, mp.sub_stage, '(No Stage Data)') AS sub_stage,
            COALESCE(mc.lender,    mp.lender,    '(Unknown)')        AS lender
        FROM sessions s
        LEFT JOIN mca_pre mc ON s.session_id = mc.session_id AND mc.rn = 1
        LEFT JOIN mp_pre  mp
            ON s.session_id = mp.session_id AND mp.rn = 1
        WHERE COALESCE(mc.lender,    mp.lender,    '(Unknown)')        = '{ldr}'
          AND COALESCE(mc.sub_stage, mp.sub_stage, '(No Stage Data)') = '{subs}'
    ),
    period_1 AS (
        SELECT llm_category,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p1_start}' AND session_start_time < TIMESTAMP '{p1_end}'
        GROUP BY 1
    ),
    period_2 AS (
        SELECT llm_category,
            COUNT(session_id) AS total_sessions,
            COUNT(CASE WHEN session_type='AI IVR Session'   THEN session_id END) AS ivr_sessions,
            COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END) AS chat_sessions,
            COUNT(ticket_id) AS total_tickets,
            ROUND(COUNT(ticket_id)*100.0 / NULLIF(COUNT(session_id),0), 2) AS handover_pct,
            ROUND(COUNT(CASE WHEN session_type='Chat Bot Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='Chat Bot Session' THEN session_id END),0),2) AS chat_handover_pct,
            ROUND(COUNT(CASE WHEN session_type='AI IVR Session' THEN ticket_id END)*100.0
                  / NULLIF(COUNT(CASE WHEN session_type='AI IVR Session' THEN session_id END),0),2) AS ivr_handover_pct
        FROM enriched
        WHERE session_start_time >= TIMESTAMP '{p2_start}' AND session_start_time < TIMESTAMP '{p2_end}'
        GROUP BY 1
    )
    SELECT
        COALESCE(p1.llm_category, p2.llm_category) AS llm_category,
        COALESCE(p1.total_sessions, 0) AS p1_sessions,
        COALESCE(p1.ivr_sessions,   0) AS p1_ivr_sessions,
        COALESCE(p1.chat_sessions,  0) AS p1_chat_sessions,
        COALESCE(p1.total_tickets,  0) AS p1_tickets,
        COALESCE(p1.handover_pct,   0) AS p1_handover_pct,
        COALESCE(p1.chat_handover_pct, 0) AS p1_chat_handover_pct,
        COALESCE(p1.ivr_handover_pct,  0) AS p1_ivr_handover_pct,
        COALESCE(p2.total_sessions, 0) AS p2_sessions,
        COALESCE(p2.ivr_sessions,   0) AS p2_ivr_sessions,
        COALESCE(p2.chat_sessions,  0) AS p2_chat_sessions,
        COALESCE(p2.total_tickets,  0) AS p2_tickets,
        COALESCE(p2.handover_pct,   0) AS p2_handover_pct,
        COALESCE(p2.chat_handover_pct, 0) AS p2_chat_handover_pct,
        COALESCE(p2.ivr_handover_pct,  0) AS p2_ivr_handover_pct,
        COALESCE(p2.total_sessions,0) - COALESCE(p1.total_sessions,0) AS delta_sessions,
        COALESCE(p2.handover_pct,  0) - COALESCE(p1.handover_pct,  0) AS delta_handover_pp
    FROM period_1 p1
    FULL OUTER JOIN period_2 p2 ON p1.llm_category = p2.llm_category
    ORDER BY COALESCE(p2.total_sessions, p1.total_sessions) DESC
    """
    return _run(sql)
