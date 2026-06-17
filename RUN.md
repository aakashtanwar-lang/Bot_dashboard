# Bot Analytics Dashboard — Setup & Run

## 1. One-time setup

```bash
cd bot_dashboard
pip install -r requirements.txt
```

## 2. Add your Trino password

Copy the template and fill in your password:

```bash
cp .streamlit/secrets.toml.template .streamlit/secrets.toml
```

Then edit `.streamlit/secrets.toml`:
```toml
TRINO_PASS = "your_actual_password_here"
```

> The password is the same one you use to log into Trino / CDP portal.

## 3. Run

```bash
streamlit run app.py
```

Opens at: **http://localhost:8501**

---

## How to use

| Action | Result |
|--------|--------|
| Set P1 / P2 date ranges in sidebar | All KPIs and charts refresh |
| Change Session Type filter | Filters all panels |
| Click 🔄 Refresh | Clears cache and fetches fresh data |
| Click a row in the LLM Category table | Drills down to Sub-stage breakdown |
| Click a row in the Sub-stage table | Drills down to Lender breakdown |
| Click ← back buttons | Navigate up the drill-down |

---

## Files

```
bot_dashboard/
├── app.py              # Streamlit UI — all pages and charts
├── db.py               # All Trino query functions (cached)
├── config.py           # Connection settings + table names
├── requirements.txt
└── .streamlit/
    ├── secrets.toml        ← YOU CREATE THIS (from template)
    └── secrets.toml.template
```
