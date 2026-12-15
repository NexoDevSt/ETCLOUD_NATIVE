import json
import logging
import os
import threading
import time
from fastapi import FastAPI, Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from confluent_kafka import Consumer, Producer
from app.processor import BusinessProcessor

logging.basicConfig(level=logging.INFO, format='{"ts":"%(asctime)s","level":"%(levelname)s","service":"ms-negocio","msg":%(message)s}')
logger = logging.getLogger("ms-negocio")

PROCESSED_COUNT = Counter("sales_processed_total", "Total de ventas procesadas")
DUPLICATE_COUNT = Counter("sales_duplicated_total", "Total de eventos duplicados omitidos")
LATE_COUNT = Counter("sales_late_beyond_grace_total", "Eventos tardios fuera de periodo de gracia")
PROC_LATENCY = Histogram("business_processing_seconds", "Latencia de procesamiento de negocio")

app = FastAPI(title="MS Procesador 2 - Negocio")
processor = BusinessProcessor(
    window_seconds=int(os.getenv("WINDOW_SECONDS", "60")),
    grace_seconds=int(os.getenv("GRACE_SECONDS", "120")),
)


def kafka_worker():
    bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
    input_topic = os.getenv("INPUT_TOPIC", "ventas-validadas")
    output_topic = os.getenv("OUTPUT_TOPIC", "ventas-procesadas")
    agg_topic = os.getenv("AGG_TOPIC", "ventas-agregadas")

    consumer = Consumer({
        "bootstrap.servers": bootstrap,
        "group.id": "ms-negocio-group",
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
        event = json.loads(msg.value().decode("utf-8"))
        result = processor.process_event(event)

        if result["outcome"] == "DUPLICATE":
            DUPLICATE_COUNT.inc()
            logger.info(json.dumps({"event": "DUPLICATE_SKIPPED", "eventId": result["eventId"]}))
        else:
            proc_ev = result["processed_event"]
            producer.produce(
                output_topic,
                key=proc_ev["saleId"].encode("utf-8"),
                value=json.dumps(proc_ev).encode("utf-8"),
            )
            PROCESSED_COUNT.inc()

            if result["aggregate_event"] is not None:
                agg_ev = result["aggregate_event"]
                producer.produce(
                    agg_topic,
                    key=agg_ev["storeId"].encode("utf-8"),
                    value=json.dumps(agg_ev).encode("utf-8"),
                )
            else:
                LATE_COUNT.inc()
                logger.warning(json.dumps({"event": "LATE_BEYOND_GRACE", "eventId": proc_ev["eventId"]}))

        producer.flush()
        consumer.commit(msg)
        PROC_LATENCY.observe(time.time() - start)


@app.on_event("startup")
def startup():
    if os.getenv("DISABLE_KAFKA_WORKER") != "1":
        threading.Thread(target=kafka_worker, daemon=True).start()


@app.get("/health")
def health():
    return {"status": "ok", "service": "ms-negocio"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
