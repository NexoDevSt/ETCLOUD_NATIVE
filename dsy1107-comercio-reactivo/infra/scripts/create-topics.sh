#!/usr/bin/env bash
set -euo pipefail

BOOTSTRAP="${1:-10.0.10.11:9092}"
RF=2
PARTITIONS=2

TOPICS=(
  "ventas-raw:86400000"
  "ventas-validadas:86400000"
  "ventas-raw-dlq:604800000"
  "ventas-rechazadas:86400000"
  "ventas-procesadas:604800000"
  "ventas-agregadas:604800000"
)

for entry in "${TOPICS[@]}"; do
  IFS=":" read -r topic retention <<< "$entry"
  echo "Creando topic: $topic (RF=$RF, Partitions=$PARTITIONS, Retention=${retention}ms)"
  kafka-topics.sh --bootstrap-server "$BOOTSTRAP"     --create --if-not-exists     --topic "$topic"     --partitions "$PARTITIONS"     --replication-factor "$RF"     --config "retention.ms=$retention"
done

kafka-topics.sh --bootstrap-server "$BOOTSTRAP" --describe
