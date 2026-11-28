import csv

cats = ["PENALTY","AUTO_RENEWAL","LIABILITY_WAIVER","ARBITRATION","UNILATERAL_AMENDMENT",
        "INTEREST_CHARGES","DEFAULT_REMEDIES","INDEMNIFICATION","NON_REFUNDABLE"]
rows = list(csv.DictReader(open("labeling/all_clauses_prelabeled_v2.csv", encoding="utf-8-sig")))

last, ctx = {}, {}
for i, r in enumerate(rows):
    ctx[i] = last.get(r["contract_id"], "")[:160]
    last[r["contract_id"]] = r["clause_text"]

use = [i for i, r in enumerate(rows) if r["label_status"] in ("read", "screened_zero")]
CHUNK = 2000
with open("labeling/blind_full_key.csv", "w", newline="", encoding="utf-8-sig") as fk:
    kw = csv.writer(fk)
    kw.writerow(["row_id", "contract_id", "clause_id", "label_status"] + cats)
    for n, start in enumerate(range(0, len(use), CHUNK), 1):
        part = use[start:start + CHUNK]
        with open(f"labeling/blind_full_{n:02d}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["row_id", "contract_id", "previous_clause_start", "clause_text"] + cats + ["label_reasons"])
            for j, i in enumerate(part):
                rid = start + j + 1
                r = rows[i]
                w.writerow([rid, r["contract_id"], ctx[i], r["clause_text"]] + [""] * 9 + [""])
                kw.writerow([rid, r["contract_id"], r["clause_id"], r["label_status"]] + [r[c] for c in cats])
print(len(use), "clauses ->", (len(use) + CHUNK - 1) // CHUNK, "files")