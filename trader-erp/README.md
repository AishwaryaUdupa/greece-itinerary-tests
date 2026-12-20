# Trader ERP (LangGraph design, runnable without LangGraph)

Advises a trader on how to sell inside a window. It compares strategies by simulation and proposes; a person approves. It places no orders. Prices, volatility (1.5% a day), fee (0.5%) and the position cap are **assumptions**. Not financial advice.

| Node | System-design role | File |
|---|---|---|
| load_context | load balancer: validates the request, reads memory | `pipeline.py`, `validation.py` |
| refresh_market | cache: quote store, falls back to the stored rate | `quotes.py` |
| value | database: fair-value range | `pipeline.py` (`FairValueRepo`) |
| propose_strategies | strategy service | `pipeline.py` |
| simulate | feeds the frontend: expected net, 10th percentile, fill chance, fees | `pipeline.py` |
| critique | race and rule guard: stale quote, cap, thin market; two traders at one price | `orders.py` |
| rank_and_explain | sharded by strategy type | `shards.py` |
| human_approval | frontend step, quote re-checked | `pipeline.py` (`approve`) |
| log | append-only decision record | `pipeline.py` |

Rules: blank, null and empty inputs are "missing" and come back as issues, never exceptions. A quote is marked stale only when no step holds a lease on it (deferred until release). Two traders at the same price are served in arrival order under one lock, so a level is never oversold.

Run the tests: `python3 -m pytest trader-erp/tests`. `build_graph()` needs `pip install langgraph`; it was not run here.

## Web app, roles and notifications
- `web/index.html`: the Trader desk page. Pick a role, bank and strategy, enter a real market price; it runs that strategy's workflow and answers GO or NO GO with every gate, compares strategies by simulation, routes approvals between roles and shows a notification outbox. Open the file in a browser; no server needed.
- `roles.py`: retail trader, desk trader, analyst (recommends only), compliance (approves only). Caps, quote age, strategies, currency-watch handling and second approval differ by role. All limits are assumptions.
- `decision.py`: the GO / NO GO rules in Python. The page's JavaScript was checked against it on 600 random cases with no differences.
- `notifications.py`: one Notifier with SMTP, webhook and file adapters. Bad or empty recipients are skipped, repeated keys are sent once, failures are retried with backoff. Nothing is sent unless you configure an adapter; the page's outbox only queues.

## Kafka request queue (`kafka_queue/`)
Requests enter through `RequestQueue.submit()` and are processed first in, first out per holding.
- **Order:** Kafka orders only inside a partition, so each request is keyed by `bank_id`; one bank's requests share a partition and are read in write order. Different banks run in parallel. For one global FIFO use a single partition (`create-topics.sh`).
- **Validation first:** blank, null and empty requests are rejected with issues and never enter the queue.
- **At-least-once, handled once:** the worker commits only after the handler succeeds; a redelivery after a crash is skipped by request id.
- **Poison requests:** after retries a failing request moves to `trader.requests.dlq`, so it cannot block its partition (that one request leaves the order).
- `broker.py` has the interface and an in-memory broker with Kafka's rules (partitions, offsets, consumer groups, commit); `kafka_broker.py` is the real adapter (`confluent-kafka`, idempotent producer, `acks=all`, manual commit) and was **not run**: there is no Kafka broker or package here. `docker-compose.yml` starts a local single-node broker.

### Parallel workers, one per partition (`kafka_queue/sharded.py`)
`ShardedRunner` starts one worker thread per partition. A bank maps to one partition and a partition to one worker, so workers never share a bank. Three layers keep them from clashing: partition ownership by the consumer group; one lock per bank, so even if a rebalance briefly gives a partition to a new worker while the old one is still busy, the new one waits and the already-handled check runs inside the lock (no double run); and a `ClashGuard` that raises if two workers are ever inside the same bank. The handled-request set is shared and thread-safe. Tests (run 15 times, no flakes) cover per-bank order with 4 parallel workers, two partitions running at the same moment, no request handled twice under load, the rebalance overlap, and a bad request in one shard not stopping the others. This is thread-level parallelism in one process on the in-memory broker; with real Kafka each worker would be a separate consumer process in the same group.
