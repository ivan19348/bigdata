import os
import json
import uuid
import time
import pika
import threading
from io import BytesIO
from minio import Minio
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from typing import List
from database import get_connection
from models import SupplierCreate, SupplierUpdate, SupplierResponse, TerminateRequest

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "reports")

REQUEST_QUEUE = "report_request"
RESPONSE_QUEUE = "report_response"

app = FastAPI(title="Suppliers CRUD Service", version="1.0.0")

minio_client = Minio(MINIO_ENDPOINT, access_key=MINIO_ACCESS_KEY, secret_key=MINIO_SECRET_KEY, secure=False)

# Хранилище для ожидания ответов через RabbitMQ
pending_responses: dict = {}
response_events: dict = {}


def row_to_response(row: dict) -> dict:
    row["id"] = str(row["id"])
    return row


def start_response_consumer():
    """Фоновый поток для прослушивания ответов от сервиса отчётов."""
    def callback(ch, method, properties, body):
        data = json.loads(body)
        correlation_id = data.get("correlation_id")
        if correlation_id and correlation_id in response_events:
            pending_responses[correlation_id] = data
            response_events[correlation_id].set()
        ch.basic_ack(delivery_tag=method.delivery_tag)

    def run():
        for attempt in range(30):
            try:
                connection = pika.BlockingConnection(pika.ConnectionParameters(host=RABBITMQ_HOST))
                break
            except pika.exceptions.AMQPConnectionError:
                print(f"CRUD: waiting for RabbitMQ... attempt {attempt + 1}")
                time.sleep(2)
        else:
            print("CRUD: cannot connect to RabbitMQ for response consumer")
            return
        channel = connection.channel()
        channel.queue_declare(queue=RESPONSE_QUEUE, durable=True)
        channel.basic_consume(queue=RESPONSE_QUEUE, on_message_callback=callback)
        print("CRUD: response consumer started")
        channel.start_consuming()

    t = threading.Thread(target=run, daemon=True)
    t.start()


@app.on_event("startup")
def startup():
    start_response_consumer()


@app.get("/suppliers", response_model=List[SupplierResponse])
def list_suppliers():
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM suppliers ORDER BY created_at DESC")
            rows = cur.fetchall()
        return [row_to_response(r) for r in rows]
    finally:
        conn.close()


@app.get("/suppliers/{supplier_id}", response_model=SupplierResponse)
def get_supplier(supplier_id: str):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM suppliers WHERE id = %s", (supplier_id,))
            row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Supplier not found")
        return row_to_response(row)
    finally:
        conn.close()


@app.post("/suppliers", response_model=SupplierResponse, status_code=201)
def create_supplier(data: SupplierCreate):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO suppliers (name, inn, contact_person, phone, email, address, contract_number)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                (data.name, data.inn, data.contact_person, data.phone, data.email, data.address, data.contract_number),
            )
            row = cur.fetchone()
            conn.commit()
        return row_to_response(row)
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        conn.close()


@app.put("/suppliers/{supplier_id}", response_model=SupplierResponse)
def update_supplier(supplier_id: str, data: SupplierUpdate):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM suppliers WHERE id = %s", (supplier_id,))
            existing = cur.fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Supplier not found")

            fields = []
            values = []
            for field, value in data.model_dump(exclude_unset=True).items():
                fields.append(f"{field} = %s")
                values.append(value)

            if not fields:
                return row_to_response(existing)

            values.append(supplier_id)
            cur.execute(
                f"UPDATE suppliers SET {', '.join(fields)} WHERE id = %s RETURNING *",
                values,
            )
            row = cur.fetchone()
            conn.commit()
        return row_to_response(row)
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        conn.close()


@app.delete("/suppliers/{supplier_id}", status_code=200)
def delete_supplier(supplier_id: str):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM suppliers WHERE id = %s RETURNING id", (supplier_id,))
            row = cur.fetchone()
            conn.commit()
        if not row:
            raise HTTPException(status_code=404, detail="Supplier not found")
        return {"detail": "Deleted"}
    finally:
        conn.close()


@app.post("/suppliers/{supplier_id}/terminate_contract", response_model=SupplierResponse)
def terminate_contract(supplier_id: str, data: TerminateRequest):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM suppliers WHERE id = %s", (supplier_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Supplier not found")
            if row["status"] == "terminated":
                raise HTTPException(status_code=409, detail="Contract already terminated")
            cur.execute(
                """UPDATE suppliers SET status = 'terminated', contract_ended_at = NOW(),
                   termination_reason = %s WHERE id = %s RETURNING *""",
                (data.termination_reason, supplier_id),
            )
            row = cur.fetchone()
            conn.commit()
        return row_to_response(row)
    except HTTPException:
        raise
    finally:
        conn.close()


@app.post("/reports/generate")
def generate_report():
    """Отправляет запрос на построение отчёта через RabbitMQ,
    асинхронно ожидает ответ, скачивает файл из MinIO."""
    correlation_id = uuid.uuid4().hex
    event = threading.Event()
    response_events[correlation_id] = event

    connection = pika.BlockingConnection(pika.ConnectionParameters(host=RABBITMQ_HOST))
    channel = connection.channel()
    channel.queue_declare(queue=REQUEST_QUEUE, durable=True)
    channel.basic_publish(
        exchange="",
        routing_key=REQUEST_QUEUE,
        body=json.dumps({"correlation_id": correlation_id}),
        properties=pika.BasicProperties(delivery_mode=2),
    )
    connection.close()

    if not event.wait(timeout=30):
        response_events.pop(correlation_id, None)
        raise HTTPException(status_code=504, detail="Report generation timed out")

    data = pending_responses.pop(correlation_id)
    response_events.pop(correlation_id, None)

    file_id = data["file_id"]
    response = minio_client.get_object(MINIO_BUCKET, file_id)
    content = response.read()
    response.close()
    response.release_conn()

    return StreamingResponse(
        BytesIO(content),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={file_id}"},
    )
