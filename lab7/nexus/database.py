import os
import psycopg2
from psycopg2.extras import RealDictCursor

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://supplier_user:supplier_pass@db:5432/suppliers_db")


def get_connection():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
