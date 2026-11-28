import csv, sys
sys.path.insert(0, ".")
from modules.parser import parse_contract
from modules.segmenter import segment_contract

cid = sys.argv[1] if len(sys.argv) > 1 else "C012"
key = {r["contract_id"]: r["filename"]
       for r in csv.DictReader(open("labeling/contracts_key.csv", encoding="utf-8-sig"))}
name = key[cid]
print("File:", name)
data = open(f"labeling/contracts_in/{name}", "rb").read()
clauses = segment_contract(parse_contract(data, name))

shown = 0
for c in clauses:
    t = c["clause_text"].replace("\n", " ")
    if t.lstrip().startswith("("):
        print(c["clause_id"], "| parent:", repr((c.get("parent_heading") or "")[:120]), "| text:", t[:60])
        shown += 1
        if shown >= 15:
            break
print(len(clauses), "clauses;", sum(1 for c in clauses if c.get("parent_heading")), "have a parent_heading")