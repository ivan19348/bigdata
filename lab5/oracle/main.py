import os
import json
import uuid
from io import BytesIO
from datetime import datetime, timezone
from minio import Minio
from fastapi import FastAPI
from database import get_connection

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "reports")

app = FastAPI(title="Report Service", version="1.0.0")

minio_client = Minio(MINIO_ENDPOINT, access_key=MINIO_ACCESS_KEY, secret_key=MINIO_SECRET_KEY, secure=False)


def ensure_bucket():
    if not minio_client.bucket_exists(MINIO_BUCKET):
        minio_client.make_bucket(MINIO_BUCKET)


@app.post("/report/generate")
def generate_report():
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM suppliers")
            total = cur.fetchone()["total"]

            cur.execute("SELECT COUNT(*) AS cnt FROM suppliers WHERE status = 'active'")
            active = cur.fetchone()["cnt"]

            cur.execute("SELECT COUNT(*) AS cnt FROM suppliers WHERE status = 'terminated'")
            terminated = cur.fetchone()["cnt"]
    finally:
        conn.close()

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "signed_contracts": total,
            "active_contracts": active,
            "terminated_contracts": terminated,
        },
    }

    ensure_bucket()
    file_id = f"report_{uuid.uuid4().hex}.json"
    data = json.dumps(report, ensure_ascii=False).encode("utf-8")
    minio_client.put_object(MINIO_BUCKET, file_id, BytesIO(data), length=len(data), content_type="application/json")

    return {"file_id": file_id}
