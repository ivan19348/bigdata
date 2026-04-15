import os
import json
import uuid
import time
import pika
from io import BytesIO
from datetime import datetime, timezone
from minio import Minio
from database import get_connection

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "reports")

REQUEST_QUEUE = "report_request"
RESPONSE_QUEUE = "report_response"

minio_client = Minio(MINIO_ENDPOINT, access_key=MINIO_ACCESS_KEY, secret_key=MINIO_SECRET_KEY, secure=False)


def ensure_bucket():
    if not minio_client.bucket_exists(MINIO_BUCKET):
        minio_client.make_bucket(MINIO_BUCKET)


def build_report() -> str:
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
    return file_id


def on_request(ch, method, properties, body):
    msg = json.loads(body)
    correlation_id = msg.get("correlation_id", "")
    file_id = build_report()

    ch.basic_publish(
        exchange="",
        routing_key=RESPONSE_QUEUE,
        body=json.dumps({"correlation_id": correlation_id, "file_id": file_id}),
        properties=pika.BasicProperties(delivery_mode=2),
    )
    ch.basic_ack(delivery_tag=method.delivery_tag)
    print(f"Report generated: {file_id} for {correlation_id}")


def main():
    # Ожидаем доступность RabbitMQ
    for attempt in range(30):
        try:
            connection = pika.BlockingConnection(pika.ConnectionParameters(host=RABBITMQ_HOST))
            break
        except pika.exceptions.AMQPConnectionError:
            print(f"Waiting for RabbitMQ... attempt {attempt + 1}")
            time.sleep(2)
    else:
        raise RuntimeError("Cannot connect to RabbitMQ")

    channel = connection.channel()
    channel.queue_declare(queue=REQUEST_QUEUE, durable=True)
    channel.queue_declare(queue=RESPONSE_QUEUE, durable=True)
    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue=REQUEST_QUEUE, on_message_callback=on_request)

    print("Report service is waiting for messages...")
    channel.start_consuming()


if __name__ == "__main__":
    main()
