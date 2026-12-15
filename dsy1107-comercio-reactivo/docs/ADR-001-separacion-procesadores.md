# ADR-001: Separacion de MS Validador y MS Procesador de Negocio

## Contexto
El pipeline recibe eventos de compra en `ventas-raw` desde el Outbox del MS CRUD. Se requiere validar estructura y aplicar reglas de negocio/agregacion sin acoplar responsabilidades.

## Decision
Separar el procesamiento en dos microservicios desplegables independientes:
1. **MS Procesador 1 (Validador)**: Consume `ventas-raw`, valida schema JSON, campos obligatorios, `eventTime` y reglas basicas (`quantity > 0`, `unitPrice >= 0`). Desvia errores a `ventas-raw-dlq` + `ventas-rechazadas` sin detener el flujo.
2. **MS Procesador 2 (Negocio)**: Consume `ventas-validadas`, aplica deduplicacion por `eventId`, calcula descuentos/totales y agrega por ventana usando `eventTime` + periodo de gracia, publicando en `ventas-procesadas` y `ventas-agregadas`.

## Consecuencias y Trade-offs
- **Ventajas**: Escalado independiente en Swarm, aislamiento de fallos (datos malformados nunca llegan al estado de negocio) y posibilidad de reprocesar `ventas-validadas` sin revalidar sintaxis.
- **Costos**: Mayor cantidad de topics en Kafka (`RF=2`), latencia adicional por salto intermedio y necesidad de mantener contratos versionados entre etapas.
