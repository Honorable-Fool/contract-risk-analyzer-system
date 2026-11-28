from modules import rules
from modules.tagalog import tagalog_for_clause

text = ('(iii) To demand and receive from the “LESSEE”, payment for any and all unpaid rentals, '
        'and charge interest thereon at the rate of three percent (3%) per month or a fraction '
        'of a month to be computed from the due date for payment up to the date of receipt by the “LESSOR” of actual payment;')

f = rules._find_interest(rules._clean(text))
clause = {
    "detection": "rule",
    "plain_category_label": f["label"],
    "plain_summary": f["summary"],
    "negotiation_tip": f["tip"],
    "recommended_action": "Do not sign this contract without consulting a lawyer about this clause.",
    "risk_explanation": f["explanation"],
}
for key, value in tagalog_for_clause(clause).items():
    print(key.upper(), "->", value)
    print()