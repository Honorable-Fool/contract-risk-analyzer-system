import csv

KEEP = ["C001", "C002", "C003", "C010", "C012", "C022", "C027"]
MIN_WORDS, MAX_WORDS = 10, 300

rows = list(csv.DictReader(open("labeling/clauses_all.csv", encoding="utf-8-sig")))
header = list(rows[0].keys())

out, dropped_short, dropped_long = [], 0, 0
for r in rows:
    if r["contract_id"] not in KEEP:
        continue
    n = len(r["clause_text"].split())
    if n < MIN_WORDS:
        dropped_short += 1
        continue
    if n > MAX_WORDS:
        dropped_long += 1
        continue
    out.append(r)

with open("labeling/labeling_set.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=header)
    w.writeheader()
    w.writerows(out)

print(f"Kept {len(out)} clauses (dropped {dropped_short} too short, {dropped_long} too long)")
for cid in KEEP:
    print(cid, sum(1 for r in out if r["contract_id"] == cid))