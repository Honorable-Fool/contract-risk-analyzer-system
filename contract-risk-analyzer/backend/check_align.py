
import csv, sys
sys.path.insert(0, ".")
from modules.parser import parse_contract
from modules.segmenter import segment_contract
from export_clauses import light_anonymize

cid = sys.argv[1] if len(sys.argv) > 1 else "C012"
key = {r["contract_id"]: r["filename"]
       for r in csv.DictReader(open("labeling/contracts_key.csv", encoding="utf-8-sig"))}
old = {r["clause_id"]: r["clause_text"]
       for r in csv.DictReader(open("labeling/all_clauses_v3_crosschecked.csv", encoding="utf-8-sig"))
       if r["contract_id"] == cid}
name = key[cid]
data = open(f"labeling/contracts_in/{name}", "rb").read()
clauses = segment_contract(parse_contract(data, name))
bad = [c["clause_id"] for c in clauses
       if light_anonymize(c["clause_text"]) != old.get(c["clause_id"], "").strip()]
print(cid, len(clauses), "clauses;", len(bad), "differ after cleaning", bad[:10])