# DSY1107 - Examen Transversal: Comercio Reactivo con Kafka y Docker Swarm

Solucion distribuida de comercio reactivo desplegada en AWS con **Docker Swarm** (1 manager fijo + worker(s) en Auto Scaling Group), **Kafka en 2 EC2** (`RF=2`), **Amazon RDS PostgreSQL privado**, **Microsoft Entra ID (OIDC + PKCE)** y **API Gateway HTTP API con VPC Link**.

## Estructura del Repositorio
- `services/frontend`: SPA con vista de carrito/checkout y panel filtrado solo para ventas `PROCESSED`.
- `services/bff`: Orquestador detras de API Gateway + VPC Link + ALB interno.
- `services/ms-crud`: Persistencia en RDS PostgreSQL, patron Outbox transaccional y actualizacion de estados.
- `services/ms-validador`: Procesador Kafka 1 (validacion de schema/reglas basicas, DLQ y rechazo).
- `services/ms-negocio`: Procesador Kafka 2 (idempotencia por `eventId`, reglas de negocio y ventanas `eventTime`).
- `infra/terraform`: Definicion base de VPC (2 AZ), subredes publicas/privadas/datos y route tables.
- `infra/scripts`: Creacion de topics (`RF=2`) y bootstrap seguro de workers ASG con Lifecycle Hook.
- `infra/observability`: Configuracion de scraping Prometheus.
- `docs/`: ADR de separacion de procesadores y contratos de eventos.
- `tests/`: Pruebas unitarias automatizadas de reglas, DLQ, idempotencia, `eventTime` y Outbox.

## Ejecucion de Pruebas Automatizadas
```bash
python3 -m unittest discover -s tests -v
```
