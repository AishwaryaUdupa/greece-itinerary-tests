# Bank shares: GO / NO GO agent

Files from the "Bank rates and share value" datapack. All share prices are assumption-driven estimates, not market quotes. Not financial advice.

- go_nogo.py + banks.csv + pressure.json: stdlib GO / NO GO agent (currency gate, fair value, margin of safety, share cap)
- fx_pressure_graph.py: day-node graph that writes pressure.json; fx_graph.py: buy/sell cycle test
- arch.mmd, trading-agent-architecture.png: human-in-the-loop LangGraph architecture
- context-graph.json: topic graph of the project
