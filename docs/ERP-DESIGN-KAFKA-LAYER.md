# ERP design: Kafka layer (queue and parallel workers)

Copy of the section added to the "GO / NO GO trading ERP design" doc on 2026-12-21.

Requests go onto a Kafka topic keyed by bank id, so each bank is handled first in, first out while different banks run in parallel. It is tested with an in-memory broker; a real Kafka broker has not been run here.

| Part | What it does |
| --- | --- |
| Topic `trader.requests`, 3 partitions, key = bank id | The same bank always lands on the same partition. Kafka orders only inside a partition, so this gives first in, first out per bank. |
| Producer | Validates the request first, then writes with acknowledgement from all replicas and an idempotent producer, so a retry does not add a second copy. |
| Consumer group, one worker per partition | Each partition has its own parallel worker. Workers never share a partition. |
| Bank lock and clash guard | Checks, handles, marks done and commits inside one lock per bank. During a rebalance, an old and a new owner of a partition cannot both run the same bank. |
| Commit after success | Offsets are committed only after the handler succeeds, so a crash replays the request. A request id check makes the replay harmless. |
| Retries and dead-letter topic `trader.requests.dlq` | A request that keeps failing goes to the dead-letter topic with its error, so it does not block the bank behind it. |

The gateway sits in front of the topic. It stops blank, invalid and duplicate requests, returns recommendations on a NO GO, and queues only GO requests. Tokens are signed per bank, so one bank cannot read another's requests.

- Ordering across different banks is not guaranteed and not needed.
- More partitions than banks leaves workers idle; fewer partitions than banks makes banks share a worker.
- A request that needs a human approval waits in the approval queue; the topic holds only the request, not the approval.
- The Kafka adapter (`trader-erp/kafka_queue/kafka_broker.py`) is written but unrun; the in-memory broker passes 15 repeated runs without a clash.
