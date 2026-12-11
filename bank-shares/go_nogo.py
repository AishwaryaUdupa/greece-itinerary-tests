"""GO / NO GO trade agent. Standard library only: nothing to install.
Usage: python go_nogo.py "BNB" 9.50 [fee_bs] [expected_rise] [min_margin] [max_position_bs]
Decision support only, not financial advice. Needs a REAL market price."""
import csv, sys, math, json, os

def load(path="banks.csv"):
    with open(path, newline="") as f:
        return {r["bank"].lower(): r for r in csv.DictReader(f)}

def agent(bank, price, fee=50.0, rise=0.05, min_margin=0.15, cap=50000.0):
    steps, bad = [], []
    try:                                           # step 0: currency pressure (from fx_pressure_graph.py)
        p = json.load(open("pressure.json"))
        steps.append(f"currency pressure: {p['label']} (as of {p['date']}, premium {p['latest_premium']:.2%})")
        if p["label"] == "stress":
            bad.append("currency stress")
        elif p["label"] == "watch":
            steps.append("WARNING: currency on watch, review before trading")
    except (OSError, ValueError, KeyError):
        steps.append("WARNING: pressure.json missing, currency check NOT run")
    row = load().get(bank.lower())
    if not row:                                    # step 1: data check
        return "NO GO", [f"no fair value on file for {bank}"]
    fv, n = float(row["fair_value"]), int(row["min_shares"])
    steps.append(f"fair value Bs {fv:.2f}, min shares {n}")
    if not row["roe"]:
        bad.append("ROE missing, valuation relies on a P/E fallback")
    if price <= 0 or math.isnan(price):
        return "NO GO", ["invalid price"]
    mos = (fv - price) / fv                        # step 2: valuation
    steps.append(f"margin of safety {mos:.1%} (need {min_margin:.0%})")
    if mos < min_margin:
        bad.append("discount to fair value too small")
    need = math.ceil(2 * fee / (price * rise))     # step 3: costs
    cost = need * price
    steps.append(f"shares needed to cover fees at +{rise:.0%}: {need} (cost Bs {cost:,.2f}, cap Bs {cap:,.0f})")
    if cost > cap:
        bad.append("position needed to cover fees exceeds your cap")
    return ("GO" if not bad else "NO GO"), steps + ["BLOCKED: " + b for b in bad if b]

if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    d, why = agent(a[0], float(a[1]), *(float(x) for x in a[2:6]))
    print(d); [print(" -", w) for w in why]
