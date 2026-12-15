from datetime import datetime, timezone
from typing import Any, Dict, Set, Tuple


class BusinessProcessor:
    def __init__(self, window_seconds: int = 60, grace_seconds: int = 120):
        self.window_seconds = window_seconds
        self.grace_seconds = grace_seconds
        self.seen_event_ids: Set[str] = set()
        self.watermark_epoch: float = 0.0
        self.window_aggregates: Dict[Tuple[str, int], float] = {}

    @staticmethod
    def _parse_epoch(iso_ts: str) -> float:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()

    def process_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        event_id = str(event["eventId"])
        if event_id in self.seen_event_ids:
            return {"outcome": "DUPLICATE", "eventId": event_id}

        self.seen_event_ids.add(event_id)

        total_qty = sum(i["quantity"] for i in event["items"])
        subtotal = sum(i["quantity"] * i["unitPrice"] for i in event["items"])
        discount = round(subtotal * 0.10, 2) if total_qty >= 5 else 0.0
        final_total = round(subtotal - discount, 2)

        event_epoch = self._parse_epoch(event["eventTime"])
        if event_epoch > self.watermark_epoch:
            self.watermark_epoch = event_epoch

        window_start = int(event_epoch // self.window_seconds) * self.window_seconds
        window_end = window_start + self.window_seconds
        is_late_beyond_grace = (self.watermark_epoch - event_epoch) > self.grace_seconds

        aggregate_event = None
        if not is_late_beyond_grace:
            key = (event["storeId"], window_start)
            self.window_aggregates[key] = round(self.window_aggregates.get(key, 0.0) + final_total, 2)
            aggregate_event = {
                "storeId": event["storeId"],
                "windowStart": window_start,
                "windowEnd": window_end,
                "accumulatedTotal": self.window_aggregates[key],
            }

        processed_event = {
            "schemaVersion": "1.0",
            "eventId": event_id,
            "correlationId": event["correlationId"],
            "saleId": event["saleId"],
            "storeId": event["storeId"],
            "status": "PROCESSED",
            "subtotal": round(subtotal, 2),
            "discount": discount,
            "total": final_total,
            "lateBeyondGrace": is_late_beyond_grace,
            "eventTime": event["eventTime"],
        }

        return {
            "outcome": "LATE_DROPPED_FROM_WINDOW" if is_late_beyond_grace else "PROCESSED",
            "processed_event": processed_event,
            "aggregate_event": aggregate_event,
        }
