import csv
from collections import defaultdict

rows = list(csv.DictReader(open("labeling/clauses_all.csv", encoding="utf-8-sig")))
by = defaultdict(list)
for r in rows:
    by[r["contract_id"]].append(len(r["clause_text"].split()))

print(f"{'ID':6}{'clauses':>8}{'avg words':>10}{'over300':>9}{'%over':>7}  verdict")
for cid in sorted(by):
    w = by[cid]
    n = len(w)
    big = sum(1 for x in w if x > 300)
    pct = big / n * 100
    ok = 20 <= n <= 150 and pct <= 5
    print(f"{cid:6}{n:>8}{sum(w)/n:>10.0f}{big:>9}{pct:>6.0f}%  {'OK' if ok else 'SKIP'}")

