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

![Whole stock model](../docs/stock-model-diagram.png)

One-page picture of the whole model: inputs, front door, GO / NO GO, queue and pipeline, recommendations, investor matrix and DP, alerts. Source: `scripts/make_stock_model_diagram.py` (writes `docs/stock-model-diagram.svg`).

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

## Front door, recommendations, tokens, roles (gateway layer)

| Item | Where | What it does |
|---|---|---|
| Blank, null, invalid input stopped before the queue | `gateway/gateway.py` `Gateway.clean/submit`, `validation.py` | Blank and null count as missing. Nothing invalid reaches Kafka. |
| Duplicate requests | `Gateway.seen` (hash set of a SHA-256 fingerprint, with expiry) | Same tenant and same cleaned payload is answered `DUPLICATE`. Only queued requests are stored, so a failed one can be fixed and re-sent. |
| NO GO is not sent | `Gateway.submit` + `recommend.py` | Returns failed gates, one fix per gate, GO alternatives, suggested prices, and a path whose expected net price only rises. |
| Pattern-aware messages | `messages.py` | Reads `9,50`, `1.200,50`, `Bs 9`, `1h`, `31/12/2026`; says how it read them; never raises. |
| Messages as their own service | `messages.MessageService` (versioned catalogue) | Small, no calls to other services, cacheable by the UI. Latency gain is not measured. |
| Currency pressure service | `currency_service.py` | After 3 failed checks marks the feed down, emails once through the notifier, serves the last label marked stale, emails once on recovery. |
| Nearest endpoint | `router.py` | Closest region, then lowest moving-average latency; unhealthy endpoints rest for a cooldown. A CDN only suits static files. |
| Tenant isolation | `auth.py` | HMAC-signed token (tenant, role, banks, expiry). A bank cannot submit for another bank or read another tenant's request status. |
| Failed-pattern hash map | `auth.FailurePatterns` | (tenant, error pattern) counts. 2nd repeat reroutes to another endpoint, 4th waits with a growing delay. |
| Admin roles | `admin.py` | Only a token with role `admin` can add or change roles; fields validated; changes logged; decisions read the new settings. |
| Same-price buyers | `queue_pricing.py` | Slow and fast pointers over price tiers; arrival order; waiting period; a buyer's limit stays resting; price never goes above a limit. |
| Exceptions | `errors.py` | `TraderError` with `code` and `retryable`; the gateway turns every failure into a status dict. |
| NO GO dashboard | `web/nogo.html` | Scenario bands for share price and market cap, rising-path table, EXPIRED / PRICE_LEVEL_TAKEN quotes. Scenarios, not forecasts. |

Does this raise margin? Not by itself. These changes stop wasted and duplicate work, give clearer errors, and keep traders away from NO GO trades. Margin only moves if the strategy chosen sells at a higher net price, and that depends on assumed volatility and demand. Nothing here has been measured on real trades.

### Trader desk page: workflow per role (web/index.html)

Each role gets a step-by-step workflow strip that updates as you work, plus the new front-door and NO GO behaviour.

| Role | Workflow |
|---|---|
| Retail trader | Enter inputs, front door, GO / NO GO on retail limits, confirm (or follow a recommendation), approvals and emails |
| Desk trader | Same, with compliance as a second approver above Bs 100,000; approves analysts' recommendations |
| Analyst | Same until the decision, then sends a recommendation to a desk trader |
| Compliance | Sees only items waiting for compliance; approves, or rejects with a reason; desk and trader are emailed |
| Admin | Edits role limits and strategies (validated, logged); can create roles; the next decision uses them |

- Front door: numeric fields are text boxes that read `9,50`, `1.200,50`, `Bs 9`, `1h`; blank or invalid input shows "Not sent" with a fix per field; a repeat of an already-sent request is blocked as a duplicate.
- NO GO: nothing is sent; a card lists a fix per failed gate (each with an Apply button), strategies that are GO, a rising-price path and prices within typical reach.
- Approvals can be tested as EXPIRED or PRICE_LEVEL_TAKEN, with a retry.
- "Simulate: the currency feed is down" shows the stale-label banner and queues the down email.
- The decision rules (`// BEGIN DECIDE` block) are unchanged and still match the Python `decision.py`.

## Recommendation service with investor matrix and dynamic programming

Separate from the gateway. `recommender_service.py` reads quotes and investor limits and emails users through the notification service.

| Step | Where | What it does |
|---|---|---|
| Exit pointers | `queue_pricing.py`, `investors.exit_pointers` | The price tier the slow pointer trades at in each tick, in order. |
| Investor matrix | `investors.py` | Rows are exit pointers, columns are investors. Each cell is COST (expected to buy), REVENUE (expected to sell), REFINANCE (sells and reinvests the entire proceeds, so the same cash comes in and goes out and adds buying demand at that tier) or BOTH (two-sided, price between bid and ask, or crossed limits). A cell where no limit is reached has no category and no cash. A rule on stated limits, not a forecast. |
| Buy better | `investors.buy_recommendations` | Investors willing to sell below the final exit pointer, cheapest first, with the saving per share. |
| Best sale split | `profit_dp.max_sell_profit` | DP over tiers and shares: price, tier capacity, a fixed fee per tier used and a rate fee. Checked against brute force on 60 random cases. |
| Best buy/sell sequence | `profit_dp.max_trade_profit` | DP with hold and cash states and a fee per sale over the exit-pointer prices. Checked against brute force on 80 random cases. |
| Alerts | `RecommenderService.on_quote` | `price_surge` (rise of 3% or more from the baseline, then only after a further 1%), `better_value` (DP split beats selling at the first tier by 2% of the price), `better_buy` (an investor asks at least 2% below the buyer's target). Each is deduplicated, and a mail failure is recorded, not raised. |

Limits: investor costs, bids and asks must be supplied (the demo uses examples); tier capacity counts each investor once, at the highest tier not above their bid, which is conservative; thresholds (3%, 2%, 1%) are settings; the first-tier baseline is a simple comparison, not what every trader does. No margin effect has been measured on real trades.

## Custom strategy and new investors (`custom_strategy.py`)
The user picks one of the recommended sale plans, may change the quantity at any tier, and the pick is tested against the baselines.
- `new_entrants(price, shares_outstanding, ...)`: synthetic new investors sized from the market cap (entrants hold a share of the free float): buyers, sellers, two-sided, and REFINANCE candidates (ask + `reinvest=True`). Shares outstanding are an example value, `banks.csv` has none.
- `options(...)`: three recommended plans: first tier (baseline), best split across all tiers (DP), best split using only tiers the price reaches at least half the time.
- `pick(...)`: the user's choice, checked against tier demand and the holding.
- `compare(...)` / `run_comparison(...)`: every plan runs on the same seeded price paths (mean change 0, 1.5% a day), in a market without and with the new investors. Reports mean profit, mean uplift against the baseline with its standard error, win rate and the 5th-percentile profit.
Not wired into the gateway, decision gates or the Trader desk page yet. Simulated data only: it shows how the plans behave, it does not measure a margin.
