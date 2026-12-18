#!/usr/bin/env bash
# 3 partitions: requests for different banks run in parallel; one bank's requests stay in order.
# Use --partitions 1 for a single global FIFO (no parallelism).
set -euo pipefail
B="${1:-localhost:9092}"
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server "$B" --create --if-not-exists --topic trader.requests --partitions 3 --replication-factor 1
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server "$B" --create --if-not-exists --topic trader.requests.dlq --partitions 1 --replication-factor 1
