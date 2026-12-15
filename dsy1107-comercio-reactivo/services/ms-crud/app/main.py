import json
import logging
import os
import threading
import time
import uuid
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List
from confluent_kafka import Consumer, Producer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ms-crud")
app = FastAPI(title="MS CRUD - Persistencia y Outbox")


def get_db_password() -> str:
    secret_file = os.getenv("POSTGRES_PASSWORD_FILE")
    if secret_file and os.path.exists(secret_file):
        return open(secret_file, "r", encoding="utf-8").read().strip()
    return os.getenv("POSTGRES_PASSWORD", "postgres")


def get_conn():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "comercio_reactivo"),
        user=os.getenv("POSTGRES_USER", "app_user"),
        password=get_db_password(),
    )


def init_db():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ventas (
                    sale_id VARCHAR(64) PRIMARY KEY,
                    correlation_id VARCHAR(64) NOT NULL,
                    store_id VARCHAR(64) NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
                    total NUMERIC(12,2),
                    reason TEXT,
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                );
                CREATE TABLE IF NOT EXISTS outbox (
                    id SERIAL PRIMARY KEY,
                    event_id VARCHAR(64) UNIQUE NOT NULL,
                    sale_id VARCHAR(64) NOT NULL,
                    payload JSONB NOT NULL,
                    published BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT NOW()
                );
            """)
        conn.commit()


class SaleItem(BaseModel):
    sku: str
    quantity: int
    unitPrice: float


class CreateSaleRequest(BaseModel):
    storeId: str
    customerId: str = "anon"
    eventTime: str
    items: List[SaleItem]


@app.post("/sales", status_code=202)
def create_sale(req: CreateSaleRequest):
    sale_id = str(uuid.uuid4())
    event_id = str(uuid.uuid4())
    correlation_id = str(uuid.uuid4())
    payload = {
        "eventId": event_id,
        "correlationId": correlation_id,
        "saleId": sale_id,
        "storeId": req.storeId,
        "customerId": req.customerId,
        "eventTime": req.eventTime,
        "items": [i.dict() for i in req.items],
    }

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO ventas (sale_id, correlation_id, store_id, status) VALUES (%s, %s, %s, 'PENDING')",
                (sale_id, correlation_id, req.storeId),
            )
            cur.execute(
                "INSERT INTO outbox (event_id, sale_id, payload) VALUES (%s, %s, %s)",
                (event_id, sale_id, json.dumps(payload)),
            )
        conn.commit()

    return {"saleId": sale_id, "correlationId": correlation_id, "status": "PENDING"}


@app.get("/sales/processed")
def list_processed_sales():
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT sale_id, correlation_id, store_id, status, total, updated_at "
                "FROM ventas WHERE status = 'PROCESSED' ORDER BY updated_at DESC"
            )
            return cur.fetchall()


@app.get("/sales/{sale_id}")
def get_sale_status(sale_id: str):
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM ventas WHERE sale_id = %s", (sale_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Venta no encontrada")
            return row


def outbox_relay_worker():
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    producer = Producer({"bootstrap.servers": bootstrap, "acks": "all"})
    while True:
        try:
            with get_conn() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute("SELECT id, sale_id, payload FROM outbox WHERE published = FALSE ORDER BY id ASC LIMIT 20")
                    rows = cur.fetchall()
                    for row in rows:
                        producer.produce(
                            "ventas-raw",
                            key=row["sale_id"].encode("utf-8"),
                            value=json.dumps(row["payload"]).encode("utf-8"),
                        )
                    producer.flush()
                    if rows:
                        ids = tuple(r["id"] for r in rows)
                        cur.execute("UPDATE outbox SET published = TRUE WHERE id IN %s", (ids,))
                conn.commit()
        except Exception as exc:
            logger.error(f"Error en outbox relay: {exc}")
        time.sleep(2)


def results_consumer_worker():
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    consumer = Consumer({
        "bootstrap.servers": bootstrap,
        "group.id": "ms-crud-results-group",
        "auto.offset.reset": "earliest",
    })
    consumer.subscribe(["ventas-procesadas", "ventas-rechazadas"])
    while True:
        msg = consumer.poll(1.0)
        if msg is None or msg.error():
            continue
        data = json.loads(msg.value().decode("utf-8"))
        with get_conn() as conn:
            with conn.cursor() as cur:
                if msg.topic() == "ventas-procesadas":
                    cur.execute(
                        "UPDATE ventas SET status='PROCESSED', total=%s, updated_at=NOW() WHERE sale_id=%s",
                        (data["total"], data["saleId"]),
                    )
                elif msg.topic() == "ventas-rechazadas":
                    cur.execute(
                        "UPDATE ventas SET status='REJECTED', reason=%s, updated_at=NOW() WHERE sale_id=%s",
                        (data.get("reason", "RECHAZADA"), data["saleId"]),
                    )
            conn.commit()


@app.on_event("startup")
def startup():
    if os.getenv("DISABLE_DB_INIT") != "1":
        init_db()
        threading.Thread(target=outbox_relay_worker, daemon=True).start()
        threading.Thread(target=results_consumer_worker, daemon=True).start()


@app.get("/health")
def health():
    return {"status": "ok", "service": "ms-crud"}
