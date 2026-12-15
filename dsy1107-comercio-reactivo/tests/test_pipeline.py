import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, file_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


validator_mod = load_module("validator", ROOT / "services" / "ms-validador" / "app" / "validator.py")
processor_mod = load_module("processor", ROOT / "services" / "ms-negocio" / "app" / "processor.py")
repository_mod = load_module("repository", ROOT / "services" / "ms-crud" / "app" / "repository.py")

validate_raw_sale = validator_mod.validate_raw_sale
BusinessProcessor = processor_mod.BusinessProcessor
InMemoryOutboxStore = repository_mod.InMemoryOutboxStore


class TestComercioReactivo(unittest.TestCase):
    def test_valid_sale_normalization(self):
        payload = json.dumps({
            "eventId": "ev-1",
            "correlationId": "corr-1",
            "saleId": "sale-1",
            "storeId": "tienda-01",
            "eventTime": "2026-12-15T10:00:00Z",
            "items": [{"sku": "abc", "quantity": 2, "unitPrice": 500}],
        })
        ok, data, reason = validate_raw_sale(payload)
        self.assertTrue(ok)
        self.assertEqual(reason, "")
        self.assertEqual(data["storeId"], "TIENDA-01")
        self.assertEqual(data["items"][0]["sku"], "ABC")

    def test_invalid_sale_goes_to_dlq(self):
        payload = json.dumps({
            "eventId": "ev-2",
            "correlationId": "corr-2",
            "saleId": "sale-2",
            "storeId": "TIENDA-01",
            "eventTime": "2026-12-15T10:00:00Z",
            "items": [{"sku": "ABC", "quantity": -3, "unitPrice": 500}],
        })
        ok, _, reason = validate_raw_sale(payload)
        self.assertFalse(ok)
        self.assertIn("CANTIDAD_INVALIDA", reason)

    def test_idempotency_duplicate_event_id(self):
        proc = BusinessProcessor()
        ev = {
            "eventId": "ev-dup-1",
            "correlationId": "corr-3",
            "saleId": "sale-3",
            "storeId": "TIENDA-01",
            "eventTime": "2026-12-15T10:00:00Z",
            "items": [{"sku": "ABC", "quantity": 5, "unitPrice": 100}],
        }
        r1 = proc.process_event(ev)
        r2 = proc.process_event(ev)
        self.assertEqual(r1["outcome"], "PROCESSED")
        self.assertEqual(r1["processed_event"]["total"], 450.0)
        self.assertEqual(r2["outcome"], "DUPLICATE")

    def test_event_time_late_beyond_grace(self):
        proc = BusinessProcessor(window_seconds=60, grace_seconds=120)
        proc.process_event({
            "eventId": "ev-now",
            "correlationId": "c1",
            "saleId": "s1",
            "storeId": "T1",
            "eventTime": "2026-12-15T10:10:00Z",
            "items": [{"sku": "X", "quantity": 1, "unitPrice": 100}],
        })
        late = proc.process_event({
            "eventId": "ev-late",
            "correlationId": "c2",
            "saleId": "s2",
            "storeId": "T1",
            "eventTime": "2026-12-15T10:05:00Z",
            "items": [{"sku": "X", "quantity": 1, "unitPrice": 100}],
        })
        self.assertEqual(late["outcome"], "LATE_DROPPED_FROM_WINDOW")
        self.assertIsNone(late["aggregate_event"])
        self.assertEqual(late["processed_event"]["status"], "PROCESSED")

    def test_outbox_and_processed_filter(self):
        store = InMemoryOutboxStore()
        store.create_pending_sale_with_outbox("s-1", "e-1", "c-1", {"demo": 1})
        store.create_pending_sale_with_outbox("s-2", "e-2", "c-2", {"demo": 2})
        self.assertEqual(len(store.list_processed_sales()), 0)

        store.update_sale_result("s-1", "PROCESSED", total=900.0)
        store.update_sale_result("s-2", "REJECTED", reason="CANTIDAD_INVALIDA")
        processed = store.list_processed_sales()
        self.assertEqual(len(processed), 1)
        self.assertEqual(processed[0]["saleId"], "s-1")


if __name__ == "__main__":
    unittest.main()
