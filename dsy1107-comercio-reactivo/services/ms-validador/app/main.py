import json
import logging
import os
import threading
import time
from fastapi import FastAPI, Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from confluent_kafka import Consumer, Producer
from app.validator import validate_raw_sale

logging.basicConfig(level=logging.INFO, format='{"ts":"%(asctime)s","level":"%(levelname)s","service":"ms-validador","msg":%(message)s}')
logger = logging.getLogger("ms-validador")

VALID_COUNT = Counter("sales_validated_total", "Total de ventas validadas")
REJECTED_COUNT = Counter("sales_rejected_dlq_total", "Total de ventas enviadas a DLQ")
PROC_LATENCY = Histogram("validator_processing_seconds", "Latencia de validacion")

app = FastAPI(title="MS Procesador 1 - Validador")


def kafka_worker():
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    input_topic = os.getenv("INPUT_TOPIC", "ventas-raw")
    valid_topic = os.getenv("VALID_TOPIC", "ventas-validadas")
    dlq_topic = os.getenv("DLQ_TOPIC", "ventas-raw-dlq")
    rejected_topic = os.getenv("REJECTED_TOPIC", "ventas-rechazadas")

    consumer = Consumer({
        "bootstrap.servers": bootstrap,
        "group.id": "ms-validador-group",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    })
    producer = Producer({"bootstrap.servers": bootstrap, "acks": "all"})
    consumer.subscribe([input_topic])

    while True:
        msg = consumer.poll(1.0)
        if msg is None:
            continue
        if msg.error():
            logger.error(json.dumps({"error": str(msg.error())}))
            continue

        start = time.time()
        is_valid, payload, reason = validate_raw_sale(msg.value())

        if is_valid:
            producer.produce(
                valid_topic,
                key=payload["saleId"].encode("utf-8"),
                value=json.dumps(payload).encode("utf-8"),
            )
            VALID_COUNT.inc()
            logger.info(json.dumps({"event": "VALIDATED", "eventId": payload["eventId"], "correlationId": payload["correlationId"]}))
        else:
            dlq_event = {
                "originalPayload": payload,
                "reason": reason,
                "failedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            producer.produce(dlq_topic, value=json.dumps(dlq_event).encode("utf-8"))
            if isinstance(payload, dict) and payload.get("saleId"):
                rejected_event = {
                    "eventId": payload.get("eventId"),
                    "correlationId": payload.get("correlationId"),
                    "saleId": payload.get("saleId"),
                    "status": "REJECTED",
                    "reason": reason,
                }
                producer.produce(
                    rejected_topic,
                    key=str(payload["saleId"]).encode("utf-8"),
                    value=json.dumps(rejected_event).encode("utf-8"),
                )
            REJECTED_COUNT.inc()
            logger.warning(json.dumps({"event": "REJECTED_DLQ", "reason": reason}))

        producer.flush()
        consumer.commit(msg)
        PROC_LATENCY.observe(time.time() - start)


@app.on_event("startup")
def startup():
    if os.getenv("DISABLE_KAFKA_WORKER") != "1":
        threading.Thread(target=kafka_worker, daemon=True).start()


@app.get("/health")
def health():
    return {"status": "ok", "service": "ms-validador"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
