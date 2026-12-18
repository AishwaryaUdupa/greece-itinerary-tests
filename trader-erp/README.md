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
