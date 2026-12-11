"""Hashmap graph: key = parallel buy rate, value = list of parallel sell rates (adjacent list).
Edge: buy -> sell. Cycle detection by DFS (white/grey/black)."""
import openpyxl, collections, sys
sys.setrecursionlimit(10000)
ws = openpyxl.load_workbook('bank-rates-with-share-columns.xlsx', data_only=True)['FX analysis']
rows = [r for r in ws.iter_rows(min_row=12, values_only=True) if hasattr(r[0], 'year') and r[4] is not None]
g = collections.defaultdict(list)
for d, off, sell, buy, prem, chg in rows:
    g[buy].append(sell)
nodes = set(g) | {s for v in g.values() for s in v}
color = {n: 0 for n in nodes}
def dfs(u, stack):
    color[u] = 1
    for v in g.get(u, []):
        if color[v] == 1: return stack + [u, v]
        if color[v] == 0:
            c = dfs(v, stack + [u])
            if c: return c
    color[u] = 2
cycle = None
for n in sorted(nodes):
    if color[n] == 0:
        cycle = dfs(n, [])
        if cycle: break
print("keys (distinct buy rates):", len(g), "| nodes:", len(nodes), "| edges:", sum(len(v) for v in g.values()))
print("edges with sell <= buy:", sum(1 for b, v in g.items() for s in v if s <= b))
print("cycle found:", cycle)
for b in sorted(g)[:3]: print(b, '->', g[b])
