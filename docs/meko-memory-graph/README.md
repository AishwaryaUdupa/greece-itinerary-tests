# Memory graph design for Meko (derivative of the Bank shares work)

A design proposal, not a Meko feature: shared memories become nodes, nearby contexts become typed edges, and a search returns a node plus its neighbours.

- `arch.png` / `arch.mmd`: architecture (write path, read path with neighbour expansion, memory nodes, typed edges, governance, metering)
- `example.png` / `example.mmd`: an example graph built from this project's memories (pricing model, Santorini cruise price, voucher cap, pressure feedback, share-fall alert, GO / NO GO gates, calculator v1 superseded by v2)

Edge types: derived-from, supersedes, contradicts, uses, same-topic (weight = how often co-retrieved).

Design principles aimed at profit: retrieve neighbourhoods, own the edge weights, store trust (assumption or verified) and date on every node, supersede and dedupe at write time, sell verified subgraphs, share at subgraph level, meter value as well as volume, prune cold nodes.

Cautions: edges can be wrong, so keep them reviewable; graph search costs more than flat search, so check the token savings exceed the extra compute. Meko's real internals and pricing are unknown to the author.

Derived from: the Bank shares datapack (valuation, currency pressure, share-fall alert, GO / NO GO gates).

## Pruning
Archive cold nodes (never retrieved, no strong edges), drop weak edges, retire superseded nodes and merge duplicates. Keep a record of what was pruned so it can be restored, and never prune the only record of a decision or assumption because it is old. Savings are unmeasured.
