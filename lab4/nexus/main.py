import os
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from typing import List
from database import get_connection
from models import SupplierCreate, SupplierUpdate, SupplierResponse, TerminateRequest

REPORT_SERVICE_URL = os.getenv("REPORT_SERVICE_URL", "http://oracle:8001")

app = FastAPI(title="Suppliers CRUD Service", version="1.0.0")


def row_to_response(row: dict) -> dict:
    row["id"] = str(row["id"])
    return row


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


@app.api_route("/reports/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def proxy_reports(path: str, request: Request):
    """Проксирование запросов к сервису отчётов через шаблон reports/*"""
    url = f"{REPORT_SERVICE_URL}/{path}"
    async with httpx.AsyncClient() as client:
        resp = await client.request(
            method=request.method,
            url=url,
            headers={k: v for k, v in request.headers.items() if k.lower() != "host"},
            content=await request.body(),
        )
    return JSONResponse(content=resp.json(), status_code=resp.status_code)
