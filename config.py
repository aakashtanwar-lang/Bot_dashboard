# ──────────────────────────────────────────────────────────────────
#  config.py  –  Bot Analytics Dashboard
#  Connection settings and table references
# ──────────────────────────────────────────────────────────────────

# Trino connection (matches the MCP server config)
TRINO_HOST     = "cdp-trino-query.platform.mypaytm.com"
TRINO_PORT     = 443
TRINO_USER     = "aakash.tanwar@paytm.com"
TRINO_SCHEME   = "https"
TRINO_CATALOG  = "hive"
TRINO_SCHEMA   = "team_servicesone"

# Trino password — set via .streamlit/secrets.toml  (key: TRINO_PASS)
# See secrets.toml.template in this folder for setup instructions.

# ── Table references ──────────────────────────────────────────────
BOT_SESSIONS   = '"hive"."team_servicesone"."ML_ai_bot_session_data_test1"'
MCA_FUNNEL     = '"hive"."lending_olaps"."mca_funnel_4month"'
MARKETPLACE    = '"hive"."team_ml_product_analytics"."marketplace_data"'

# ── Cache TTL ─────────────────────────────────────────────────────
CACHE_TTL = 300   # seconds  (5 minutes)
