"""Real Kafka adapter (confluent-kafka). Not run in this repo's tests: needs `pip install confluent-kafka`
and a broker (see docker-compose.yml). Settings chosen for FIFO and no loss:
  producer: enable.idempotence=true, acks=all   (no duplicates or reordering on retry)
  consumer: enable.auto.commit=false            (commit only after the handler succeeds)
"""
from __future__ import annotations
import json
from .broker import Broker, Record


class KafkaBroker(Broker):
    def __init__(self, bootstrap="localhost:9092"):
        from confluent_kafka import Producer          # imported here so tests need no Kafka
        self.bootstrap = bootstrap
        self.producer = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": True, "acks": "all"})
        self.consumers = {}

    def produce(self, topic, key, value, headers=None):
        if not key:
            raise ValueError("key is required")
        box = {}
        def cb(err, msg):
            if err: raise RuntimeError(str(err))
            box["p"], box["o"] = msg.partition(), msg.offset()
        self.producer.produce(topic, key=key.encode(), value=json.dumps(value).encode(),
                              headers=[(k, str(v).encode()) for k, v in (headers or {}).items()], on_delivery=cb)
        self.producer.flush(10)
        return box["p"], box["o"]

    def join(self, group, member, topics):
        from confluent_kafka import Consumer
        c = Consumer({"bootstrap.servers": self.bootstrap, "group.id": group, "enable.auto.commit": False,
                      "auto.offset.reset": "earliest", "client.id": member})
        c.subscribe(list(topics)); self.consumers[(group, member)] = c

    def poll(self, group, member, max_records=10):
        msgs = self.consumers[(group, member)].consume(max_records, timeout=1.0)
        return [Record(m.topic(), m.partition(), m.offset(), (m.key() or b"").decode(), json.loads(m.value()),
                       {k: v.decode() for k, v in (m.headers() or [])}) for m in msgs if not m.error()]

    def commit(self, group, record):
        from confluent_kafka import TopicPartition
        self.consumers_for(group).commit(offsets=[TopicPartition(record.topic, record.partition, record.offset + 1)], asynchronous=False)

    def consumers_for(self, group):
        return next(c for (g, _), c in self.consumers.items() if g == group)
