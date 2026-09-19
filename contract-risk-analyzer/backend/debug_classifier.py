"""
debug_classifier.py
Run this in your backend folder with venv active to see raw classifier output.

Usage:
    python debug_classifier.py
"""

import sys
sys.path.insert(0, ".")

from modules.classifier import classify_clause, get_classifier_status

# Check model status
status = get_classifier_status()
print("=" * 60)
print("CLASSIFIER STATUS")
print("=" * 60)
for k, v in status.items():
    print(f"  {k}: {v}")
print()

# Test clauses that SHOULD be flagged
test_clauses = [
    {
        "id": "penalty_test",
        "text": "In the event of late payment, Client shall be charged a late fee of five percent (5%) of the outstanding balance per month. Upon early termination by Client for any reason, Client shall pay a termination penalty equal to the remaining subscription fees for the full term of the Agreement."
    },
    {
        "id": "auto_renewal_test",
        "text": "The subscription shall automatically renew for successive one year periods unless the Client provides written cancellation notice no less than ninety days prior to the expiration of the then-current term."
    },
    {
        "id": "liability_test",
        "text": "TO THE FULLEST EXTENT PERMITTED BY APPLICABLE LAW, THE COMPANY SHALL NOT BE LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, PUNITIVE, OR EXEMPLARY DAMAGES. THE COMPANY'S TOTAL CUMULATIVE LIABILITY SHALL NOT EXCEED PHP 500.00, REGARDLESS OF THE FORM OF ACTION."
    },
    {
        "id": "arbitration_test",
        "text": "ANY DISPUTE ARISING OUT OF OR RELATING TO THIS AGREEMENT SHALL BE RESOLVED EXCLUSIVELY BY BINDING ARBITRATION. CLIENT HEREBY IRREVOCABLY WAIVES ANY RIGHT TO A TRIAL BY JURY OR TO PARTICIPATE IN A CLASS ACTION LAWSUIT AGAINST THE COMPANY."
    },
    {
        "id": "amendment_test",
        "text": "The Company reserves the right to modify, amend, or update this Agreement at any time and at its sole discretion, without prior notice to the Client. Such modifications shall become effective immediately. Client's continued use constitutes acceptance."
    },
    # LEDGAR-style short clause test
    {
        "id": "ledgar_style_penalty",
        "text": "liquidated damages shall be paid by the breaching party in the amount of fifty thousand dollars per occurrence"
    },
    {
        "id": "ledgar_style_arbitration",
        "text": "any dispute shall be submitted to binding arbitration and the parties waive their right to jury trial"
    },
    {
        "id": "ledgar_style_liability",
        "text": "in no event shall the company be liable for consequential or indirect damages arising from breach of this agreement"
    },
]

print("=" * 60)
print("RAW CLASSIFIER OUTPUT")
print("=" * 60)

for clause in test_clauses:
    result = classify_clause(clause["text"])
    print(f"\n[{clause['id']}]")
    print(f"  Text preview: {clause['text'][:80]}...")
    print(f"  Predicted:    {result['predicted_category']}")
    print(f"  Confidence:   {result['confidence_score']}")
    print(f"  Is high risk: {result['is_high_risk']}")
    print(f"  Source:       {result['classifier_source']}")
    print(f"  Top 3 scores:")
    for item in result['top_k_labels'][:3]:
        print(f"    {item['category']}: {item['score']}")