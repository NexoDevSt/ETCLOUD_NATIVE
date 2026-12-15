import json
from datetime import datetime
from typing import Any, Dict, Tuple


REQUIRED_FIELDS = ("eventId", "correlationId", "saleId", "storeId", "eventTime", "items")


def validate_raw_sale(raw_payload: bytes | str) -> Tuple[bool, Dict[str, Any], str]:
    try:
        raw_text = raw_payload.decode("utf-8") if isinstance(raw_payload, bytes) else raw_payload
        data = json.loads(raw_text)
    except Exception as exc:
        return False, {"raw": str(raw_payload)}, f"JSON_INVALIDO: {exc}"

    if not isinstance(data, dict):
        return False, {"raw": data}, "PAYLOAD_NO_ES_OBJETO_JSON"

    for field in REQUIRED_FIELDS:
        if field not in data or data[field] in (None, "", []):
            return False, data, f"CAMPO_REQUERIDO_FALTANTE: {field}"

    try:
        ts_str = str(data["eventTime"]).replace("Z", "+00:00")
        datetime.fromisoformat(ts_str)
    except ValueError:
        return False, data, "EVENT_TIME_INVALIDO"

    items = data.get("items")
    if not isinstance(items, list) or len(items) == 0:
        return False, data, "ITEMS_VACIO_O_INVALIDO"

    normalized_items = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            return False, data, f"ITEM_{idx}_NO_ES_OBJETO"
        sku = item.get("sku")
        qty = item.get("quantity")
        price = item.get("unitPrice")
        if not sku:
            return False, data, f"ITEM_{idx}_SIN_SKU"
        if not isinstance(qty, (int, float)) or qty <= 0:
            return False, data, f"ITEM_{idx}_CANTIDAD_INVALIDA"
        if not isinstance(price, (int, float)) or price < 0:
            return False, data, f"ITEM_{idx}_PRECIO_INVALIDO"
        normalized_items.append({
            "sku": str(sku).strip().upper(),
            "quantity": int(qty),
            "unitPrice": float(price),
        })

    normalized = {
        "schemaVersion": "1.0",
        "eventId": str(data["eventId"]),
        "correlationId": str(data["correlationId"]),
        "saleId": str(data["saleId"]),
        "storeId": str(data["storeId"]).strip().upper(),
        "customerId": str(data.get("customerId", "anon")),
        "eventTime": str(data["eventTime"]),
        "items": normalized_items,
    }
    return True, normalized, ""
