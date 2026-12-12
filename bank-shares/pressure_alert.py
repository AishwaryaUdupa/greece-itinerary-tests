"""Currency pressure -> estimated share-price fall -> alert. Standard library only.
Usage: python pressure_alert.py [calm|watch|stress] [fall_threshold]   (default: label from pressure.json, threshold 10%)
Chain: pressure level -> profit haircut (assumed sensitivity) -> ROE falls -> justified P/B falls -> price falls.
Price move uses only the P/B branch of the workbook model: price ~ max(floor, (ROE - g) / (r - g)).
ASSUMPTIONS, not measurements: profit sensitivity 15% at stress, r = 15%, g = 5%, P/B floor 0.5.
This does not forecast a fall: no price history exists to measure how pressure moved shares. Not financial advice."""
import csv, json, sys, datetime

LEVEL = {"calm": 0.0, "watch": 0.5, "stress": 1.0}
PROFIT_SENSITIVITY, R, G, FLOOR = 0.15, 0.15, 0.05, 0.5

def justified_pb(roe):
    return max(FLOOR, (roe - G) / (R - G))

def impact(roe, level):
    haircut = PROFIT_SENSITIVITY * level
    new_roe = roe * (1 - haircut)
    return justified_pb(new_roe) / justified_pb(roe) - 1, new_roe

def run(label, threshold=0.10, banks="banks.csv"):
    level = LEVEL[label]
    rows, alerts = [], []
    for r in csv.DictReader(open(banks, newline="")):
        if not r["roe"]:
            rows.append((r["bank"], None, None)); continue
        chg, new_roe = impact(float(r["roe"]), level)
        rows.append((r["bank"], chg, new_roe))
        if -chg >= threshold:
            alerts.append({"bank": r["bank"], "estimated_change": round(chg, 4)})
    return rows, alerts

if __name__ == "__main__":
    a = sys.argv[1:]
    label = a[0] if a else json.load(open("pressure.json"))["label"]
    threshold = float(a[1]) if len(a) > 1 else 0.10
    rows, alerts = run(label, threshold)
    print(f"pressure: {label}, alert when estimated fall >= {threshold:.0%}")
    for b, chg, _ in rows:
        print(f"  {b:<22}" + ("no ROE, not estimated" if chg is None else f"{chg:+.1%}"))
    if alerts:
        msg = f"ALERT: currency {label}. Estimated share-price fall of {threshold:.0%} or more for: " + ", ".join(f"{x['bank']} ({x['estimated_change']:+.1%})" for x in alerts) + ". Review open positions."
        print(msg)
        json.dump({"time": datetime.datetime.now(datetime.timezone.utc).isoformat(), "label": label, "alerts": alerts, "message": msg}, open("alerts.json", "w"), indent=2)
    else:
        print("no alert")
