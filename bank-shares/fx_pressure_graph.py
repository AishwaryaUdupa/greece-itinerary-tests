"""Day-node graph. Node = day. Edge t -> t+1 if the parallel premium rises (premium edge)
or the spread (sell - buy) widens (spread edge). Pressure = a long run of consecutive
rising edges AND a premium above a level. Thresholds are untested rules of thumb."""
import openpyxl, json
RUN_DAYS, PREM_LEVEL = 5, 0.03
ws = openpyxl.load_workbook('bank-rates-with-share-columns.xlsx', data_only=True)['FX analysis']
rows = [r for r in ws.iter_rows(min_row=12, values_only=True) if hasattr(r[0], 'year') and r[4] is not None]
days = [r[0].date() for r in rows]; prem = [r[4] for r in rows]; spr = [r[2]-r[3] for r in rows]
adj = {d: [] for d in days}                       # adjacency list: day -> [(next_day, kind)]
for i in range(len(days)-1):
    if prem[i+1] > prem[i]: adj[days[i]].append((days[i+1], 'premium'))
    if spr[i+1] > spr[i] + 1e-9: adj[days[i]].append((days[i+1], 'spread'))
def longest_run(kind):
    best = cur = 0; end = 0
    for i in range(len(days)-1):
        if any(k == kind for _, k in adj[days[i]]): cur += 1
        else: cur = 0
        if cur > best: best, end = cur, i+1
    return best, days[end-best] if best else None, days[end] if best else None
def run_now(kind):
    n = 0
    for i in range(len(days)-2, -1, -1):
        if any(k == kind for _, k in adj[days[i]]): n += 1
        else: break
    return n
for kind in ('premium', 'spread'):
    b, s, e = longest_run(kind)
    print(f"{kind}: edges {sum(1 for v in adj.values() for _, k in v if k==kind)} of {len(days)-1}; longest rising run {b} days ({s} to {e}); current run {run_now(kind)}")
print(f"max premium {max(prem):.2%} on {days[prem.index(max(prem))]}; latest premium {prem[-1]:.2%}; days premium >= {PREM_LEVEL:.0%}: {sum(p>=PREM_LEVEL for p in prem)}")
rp = longest_run('premium')[0]
alert = rp >= RUN_DAYS and max(prem) >= PREM_LEVEL
print("PRESSURE ALERT:", "YES" if alert else "NO", f"(needs a run >= {RUN_DAYS} days AND premium >= {PREM_LEVEL:.0%})")

# Current state label (what the trade agent reads). Thresholds are untested rules of thumb.
now_run = run_now('premium')
if prem[-1] >= PREM_LEVEL and now_run >= RUN_DAYS: label = "stress"
elif prem[-1] >= 0.02 or now_run >= 3: label = "watch"
else: label = "calm"
json.dump({"label": label, "date": str(days[-1]), "latest_premium": round(prem[-1], 4), "rising_run_days": now_run},
          open("pressure.json", "w"))
print("current label:", label, "-> pressure.json")
