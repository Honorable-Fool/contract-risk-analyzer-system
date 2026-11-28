import csv, sys
sys.path.insert(0, ".")
from modules.parser import parse_contract
from modules.segmenter import segment_contract

key = list(csv.DictReader(open("labeling/contracts_key.csv", encoding="utf-8-sig")))
rows = []
for k in key:
    cid, name = k["contract_id"], k["filename"]
    try:
        data = open(f"labeling/contracts_in/{name}", "rb").read()
        clauses = segment_contract(parse_contract(data, name))
    except Exception as e:
        print("SKIPPED", cid, e)
        continue
    for c in clauses:
        rows.append([cid, c["clause_id"], c.get("parent_heading") or "", c.get("normalized_text") or ""])
    print(cid, len(clauses), "clauses")

with open("labeling/parent_headings.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["contract_id", "clause_id", "parent_heading", "normalized_text"])
    w.writerows(rows)
print("Done.", len(rows), "rows")