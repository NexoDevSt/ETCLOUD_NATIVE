from typing import Any, Dict, List, Optional


class InMemoryOutboxStore:
    def __init__(self):
        self.sales: Dict[str, Dict[str, Any]] = {}
        self.outbox: List[Dict[str, Any]] = []

    def create_pending_sale_with_outbox(self, sale_id: str, event_id: str, correlation_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        record = {
            "saleId": sale_id,
            "correlationId": correlation_id,
            "status": "PENDING",
            "total": None,
            "reason": None,
        }
        self.sales[sale_id] = record
        self.outbox.append({
            "eventId": event_id,
            "saleId": sale_id,
            "payload": payload,
            "published": False,
        })
        return record

    def update_sale_result(self, sale_id: str, status: str, total: Optional[float] = None, reason: Optional[str] = None):
        if sale_id in self.sales:
            self.sales[sale_id]["status"] = status
            self.sales[sale_id]["total"] = total
            self.sales[sale_id]["reason"] = reason

    def list_processed_sales(self) -> List[Dict[str, Any]]:
        return [s for s in self.sales.values() if s["status"] == "PROCESSED"]
