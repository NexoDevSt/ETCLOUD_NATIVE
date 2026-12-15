# Contratos de Eventos y Transicion de Estados

## Transicion de Estados en PostgreSQL
| Estado Inicial | Evento / Causa | Estado Final | Visible en Panel |
| :--- | :--- | :--- | :--- |
| *(nuevo)* | `POST /sales` (CRUD + Outbox) | `PENDING` | No |
| `PENDING` | Evento en `ventas-procesadas` | `PROCESSED` | **Si** |
| `PENDING` | Evento en `ventas-rechazadas` (DLQ) | `REJECTED` | No |

## Contrato `ventas-validadas` (v1.0)
```json
{
  "schemaVersion": "1.0",
  "eventId": "uuid",
  "correlationId": "uuid",
  "saleId": "uuid",
  "storeId": "TIENDA-01",
  "eventTime": "2026-12-15T10:00:00Z",
  "items": [{ "sku": "PROD-01", "quantity": 5, "unitPrice": 1000 }]
}
```
