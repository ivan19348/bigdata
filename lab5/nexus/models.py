from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class SupplierCreate(BaseModel):
    name: str
    inn: str
    contact_person: str
    phone: str
    email: str
    address: str
    contract_number: str


class SupplierUpdate(BaseModel):
    name: Optional[str] = None
    inn: Optional[str] = None
    contact_person: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    contract_number: Optional[str] = None


class SupplierResponse(BaseModel):
    id: str
    name: str
    inn: str
    contact_person: str
    phone: str
    email: str
    address: str
    contract_number: str
    status: str
    contract_started_at: Optional[datetime] = None
    contract_ended_at: Optional[datetime] = None
    termination_reason: Optional[str] = None
    created_at: Optional[datetime] = None


class TerminateRequest(BaseModel):
    termination_reason: str
