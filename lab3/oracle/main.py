from fastapi import FastAPI
from datetime import datetime, timezone
from database import get_connection

app = FastAPI(title="Report Service", version="1.0.0")


@app.get("/report")
def get_report():
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM suppliers")
            total = cur.fetchone()["total"]

            cur.execute("SELECT COUNT(*) AS cnt FROM suppliers WHERE status = 'active'")
            active = cur.fetchone()["cnt"]

            cur.execute("SELECT COUNT(*) AS cnt FROM suppliers WHERE status = 'terminated'")
            terminated = cur.fetchone()["cnt"]
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "signed_contracts": total,
                "active_contracts": active,
                "terminated_contracts": terminated,
            },
        }
    finally:
        conn.close()
