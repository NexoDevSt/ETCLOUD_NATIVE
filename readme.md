# Comercio Reactivo con Kafka y Docker Swarm — DSY1107

Plataforma **Cloud Native** de comercio reactivo desplegada en **AWS** con procesamiento asíncrono basado en eventos (**Apache Kafka**), orquestación de contenedores (**Docker Swarm + Auto Scaling Group**), persistencia transaccional (**Amazon RDS PostgreSQL + patrón Outbox**), identidad federada (**Microsoft Entra ID · OIDC + OAuth 2.0 PKCE**) y observabilidad (**Prometheus, Kafka Exporter y Grafana**).

---

## Arquitectura General

La infraestructura está segmentada en una VPC (`10.0.0.0/16`) distribuida en **2 Zonas de Disponibilidad (`us-east-1a` y `us-east-1b`)** con separación estricta de rutas y Security Groups:

* **Capa Edge y Seguridad:**
  * **Public ALB** en subredes públicas (`rt-public` → Internet Gateway) exponiendo el Frontend SPA.
  * **Microsoft Entra ID** mediante OpenID Connect + Authorization Code con **PKCE** (el cliente solicita un **Access Token** con scope `ventas.access`, distinto del ID Token).
  * **Amazon API Gateway (HTTP API)** con **JWT Authorizer** validando `issuer`, `audience` y `scope`, conectado vía **VPC Link** a un **Internal ALB** en subredes privadas hacia el BFF.
* **Capa de Aplicación (Docker Swarm):**
  * `swarm-manager-1` (nodo manager fijo fuera del ASG en `us-east-1a`) + workers gestionados por **Auto Scaling Group** (`min=1, desired=1, max=2`), con bootstrap automático y seguro leyendo la IP y el `join-token` desde **AWS Systems Manager Parameter Store**.
  * Servicios: `frontend` (Nginx), `bff` (FastAPI), `ms-crud` (FastAPI + PostgreSQL + Outbox), `ms-validador` (FastAPI + Kafka) y `ms-negocio` (FastAPI + Kafka).
* **Capa de Mensajería (Apache Kafka):**
  * 2 instancias EC2 dedicadas en subredes privadas (`kafka-01` con ZooKeeper + Broker 1; `kafka-02` con Broker 2) con factor de replicación **`RF=2`** y 2 particiones por tópico.
* **Capa de Persistencia (Amazon RDS PostgreSQL 16):**
  * Desplegado en subredes de base de datos **aisladas** (`rt-private-db-isolated`, solo ruta `local`, sin IGW ni NAT Gateway) fuera del almacenamiento efímero de Swarm.
* **Administración y Monitoreo:**
  * Cero puerto `22` (SSH) abierto. Administración 100% vía **AWS Systems Manager Session Manager** y tráfico saliente de instancias privadas mediante NAT Gateway.
  * **Observabilidad:** `kafka-exporter`, `prometheus` y `grafana` desplegados en el stack `obs` sobre la red overlay `examen-backend`.

---

## Separación de Procesadores (ADR-001)

Se separó el procesamiento en **dos microservicios desplegables independientes**:

| Microservicio | Responsabilidad Principal | Tópicos de Entrada | Tópicos de Salida |
| :--- | :--- | :--- | :--- |
| **`ms-validador`** | Valida esquema JSON, tipos de datos, `eventTime` y reglas básicas (cantidad/precio > 0). No calcula totales finales ni reglas comerciales. | `ventas-raw` | `ventas-validadas` (válidos) · `ventas-raw-dlq` + `ventas-rechazadas` (inválidos) |
| **`ms-negocio`** | Garantiza idempotencia mediante deduplicación por `eventId`, aplica reglas de negocio (descuento por volumen `>= 5` unidades), evalúa ventanas temporales `eventTime` + período de gracia y calcula el total final. | `ventas-validadas` | `ventas-procesadas` (por venta) · `ventas-agregadas` (agregados de ventana) |

**Justificación y Trade-offs:** Permite escalar de forma independiente la etapa de validación sintáctica frente a la etapa con estado de negocio, aislar fallos de esquema en `ventas-raw-dlq` sin detener el flujo principal y facilitar el reprocesamiento selectivo. El costo operacional asumido es gestionar dos tópicos intermedios adicionales y mantener la trazabilidad mediante `correlationId` y `eventId`.

---

## Contratos de Eventos y Estados de Venta

### Transición de Estados en PostgreSQL (`ventas`)

1. **`PENDING`**: `ms-crud` recibe la orden desde el BFF y guarda en una única transacción la fila en `ventas` (`status = 'PENDING'`) y el registro en `outbox` (`published = false`).
2. **`PROCESSED`**: El publicador Outbox emite a `ventas-raw`; tras superar `ms-validador` y `ms-negocio`, `ms-crud` consume `ventas-procesadas` y actualiza el estado a `PROCESSED` con el total final calculado.
3. **`REJECTED`**: Si `ms-validador` detecta un payload inválido (ej. cantidad o precio `<= 0`), envía el original a `ventas-raw-dlq` y emite un evento correlacionable a `ventas-rechazadas`; `ms-crud` actualiza la venta a `REJECTED`.

> **Regla del Panel de Consulta:** `GET /api/ventas-procesadas` consulta explícitamente `WHERE status = 'PROCESSED'`, garantizando que ventas `PENDING` o `REJECTED` nunca figuren en el historial procesado.

---

## Despliegue Reproducible

> **Nota de Seguridad:** Nunca subas archivos `.env`, llaves `.pem`, `*.tfstate` ni credenciales reales al repositorio. Las contraseñas de base de datos se inyectan mediante **Docker Secrets** (`db_password`) y variables de entorno en tiempo de despliegue.

### 1. Infraestructura con Terraform

```bash
cd infra/terraform
terraform init
terraform plan
terraform apply
```

### 2. Creación de Tópicos Kafka (`RF=2`)

En `kafka-01` (vía SSM Session Manager):

```bash
for t in ventas-raw ventas-validadas ventas-raw-dlq ventas-rechazadas ventas-procesadas ventas-agregadas; do
  sudo docker exec kafka-1 kafka-topics --create --if-not-exists \
    --bootstrap-server 10.0.10.84:9092 \
    --topic "$t" --partitions 2 --replication-factor 2
done
```

### 3. Construcción y Publicación de Imágenes (ECR)

```bash
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <ACCOUNT_ID>.dkr.ecr.us-east-1.amazonaws.com
# Construir y subir frontend, bff, ms-crud, ms-validador y ms-negocio hacia ECR
```

### 4. Despliegue en Docker Swarm y Observabilidad

En `swarm-manager-1` (vía SSM Session Manager):

```bash
sudo docker network create --driver overlay --attachable examen-backend
printf "<DB_PASSWORD>" | sudo docker secret create db_password -
sudo -E docker stack deploy --with-registry-auth -c ~/stack.yml examen
sudo docker stack deploy -c /opt/obs/observability-stack.yml obs
```

---

## Pruebas y Evidencias Verificadas

* **Pruebas unitarias (`tests/test_pipeline.py`)**: Validación de esquema, DLQ, idempotencia por `eventId`, reglas de negocio y manejo temporal `eventTime`.
* **Autenticación y API Gateway**: Rechazo `HTTP 401` sin Bearer token y aceptación `HTTP 202` con Access Token válido de Entra ID (PKCE).
* **Resiliencia Kafka (`RF=2`)**: Detención de `kafka-2`, degradación controlada de `Isr: 1,2` → `Isr: 1` sin pérdida de disponibilidad y recuperación automática al reiniciar el broker.
* **Scale-out Swarm**: Incremento del ASG a 2 workers (3 nodos `Ready` en 2 AZs) y distribución de réplicas (`docker service scale examen_ms-validador=3`).
* **Observabilidad**: Monitoreo en Grafana de `kafka_brokers`, `kafka_topic_partition_current_offset` y `kafka_consumergroup_lag`.