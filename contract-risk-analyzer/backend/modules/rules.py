"""
rules.py — Rule layer between the classifier and the scorer
Contract Risk Analyzer System
backend/modules/rules.py

1. Keeps a model label only if the clause wording supports it.
2. Adds findings the model has no label for (interest, default remedies, indemnity).
3. Writes explanations from the clause's own wording (rates, quoted scope).
Set RULES_ENABLED=0 in backend/.env to switch it off (before/after numbers for the thesis).
"""

import os
import re

MIN_WORDS = 10
RULE_CONFIDENCE = 0.80         # internal placeholder so the scorer can run; NOT a probability
SUPPRESSED_CONFIDENCE = 0.90   # same idea for clauses the rules cleared

_MARKERS = re.compile(r"\[PAGE:\d+\]|\[HEADING:\d+\]")
_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}


def _clean(text: str) -> str:
    text = _MARKERS.sub(" ", text)
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


def _join(items: list) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# ---------------------------------------------------------------------------
# Rule 1: interest and collection costs
# ---------------------------------------------------------------------------
_RATE = re.compile(r"(\d+(?:\.\d+)?)\s?%\)?\s*(?:per|a|every)\s+(month|annum|year|day|week)")
_PER_YEAR = {"day": 365, "week": 52, "month": 12, "year": 1, "annum": 1}
_INTEREST = re.compile(
    r"interest\s+(?:thereon|thereof|at\b|rate|per\s+(?:annum|month|year))"
    r"|interest\s+of\s+(?:the\s+)?(?:rate|\d|[a-z-]+\s+(?:\(\d|percent))"
    r"|interest\s+(?:shall|will)\s+(?:accrue|be\s+(?:charged|computed|paid|imposed|payable|added))"
    r"|interest\s+on\s+(?:any\s+|all\s+|the\s+)?(?:unpaid|overdue|late|delayed|outstanding|amounts?|sums?|balance|rent|arrear|payments?)"
    r"|(?:charge|bear|accrue)s?\s+interest"
)
_FEES = re.compile(r"attorney\W?s\W? fees|legal fees|collection (?:costs|expenses)|expenses[^.;]{0,80}eviction")


def _find_interest(t: str):
    rate = _RATE.search(t)
    has_interest = bool(_INTEREST.search(t)) or bool(rate and "interest" in t)
    has_fees = bool(_FEES.search(t))
    if not (has_interest or has_fees):
        return None

    parts, severity = [], "LOW"
    if rate:
        pct, unit = float(rate.group(1)), rate.group(2)
        annual = pct * _PER_YEAR[unit]
        severity = "HIGH" if annual >= 24 else "MEDIUM" if annual >= 12 else "LOW"
        parts.append(
            f"Unpaid amounts accrue interest at {pct:g}% per {unit}, which is about "
            f"{annual:g}% a year as simple interest."
        )
        frac = re.search(r"(?:fraction|part|portion) of a (month|year|day)", t)
        if frac:
            parts.append(
                f"Interest is charged for any part of a {frac.group(1)}, so even a short "
                f"delay is billed as a full {frac.group(1)}."
            )
        if "compound" not in t:
            parts.append("The clause does not say whether the interest is compounded.")
    elif has_interest:
        parts.append("Unpaid amounts accrue interest, but this clause does not state the rate.")
    if has_fees:
        parts.append("You may also have to pay collection or eviction costs and attorney's fees.")
        if severity == "LOW":
            severity = "MEDIUM"

    return {
        "category": "INTEREST_CHARGES",
        "label": "Interest and Collection Costs",
        "severity": severity,
        "summary": "This clause adds interest and collection costs on top of what you owe if you pay late.",
        "explanation": " ".join(parts),
        "tip": (
            "Ask for a lower rate or a fixed cap, a grace period before interest starts, "
            "and for costs to be limited to reasonable, documented amounts."
        ),
    }

# ---------------------------------------------------------------------------
# Rule 2: default remedies (repossession, seizure, no-notice action)
# ---------------------------------------------------------------------------
_REMEDIES = [
    ("repossess", re.compile(r"repossess"), "take the property back immediately and re-let it"),
    ("force", re.compile(r"forcible entry|padlock"), "enter by force and padlock the unit"),
    ("belongings",
     re.compile(r"take possession of the propert(?:y|ies) of the|sell the same to third|offset the prevailing value"),
     "take your belongings and sell them to cover what you owe"),
    ("no_notice",
     re.compile(r"without (?:the )?need of any prior notice|without (?:any )?prior notice[, ]+demand|without[^.;]{0,60}judicial action"),
     "act without prior notice, demand or a court order"),
    ("nolia", re.compile(r"without incurring any liability"),
     "do all this without being liable for the consequences"),
]


def _find_remedies(t: str):
    hits = [(k, phrase) for k, rx, phrase in _REMEDIES if rx.search(t)]
    keys = [k for k, _ in hits]
    core = [k for k in keys if k != "nolia"]
    if not core:
        return None
    severity = "HIGH" if set(core) & {"force", "belongings", "no_notice"} else "MEDIUM"
    return {
        "category": "DEFAULT_REMEDIES",
        "label": "Default Remedies",
        "severity": severity,
        "summary": "This clause lists what the other party can do to you if you default.",
        "explanation": "If you default, the other party may " + _join([p for _, p in hits]) + ".",
        "tip": (
            "Ask for written notice and a cure period before any repossession, remove forcible entry "
            "and padlocking (use a court process instead), require any proceeds above what you owe "
            "to be returned, and make the remedies apply to both sides where fair."
        ),
    }


# ---------------------------------------------------------------------------
# Shared helpers for the finders below
# ---------------------------------------------------------------------------
_MUTUAL = re.compile(r"either party|each party|both parties|neither party|either of the parties")
_STOP = {"of", "any", "all", "to", "for", "against", "from", "the", "and", "its", "his", "her",
         "their", "such", "in", "a", "an", "by", "on", "with", "it", "he", "she", "they",
         "which", "who", "that"}


def _party(name):
    return name.title() if name else "The other party"


# ---------------------------------------------------------------------------
# Rule 3: indemnification (replaces the earlier version)
# ---------------------------------------------------------------------------
_INDEM = re.compile(r"indemnif|hold(?:\s+[a-z\"']+){0,3}?\s+(?:free\s+and\s+)?harmless")
_INDEM_WHO = re.compile(r'(?:indemnif\w*(?:\s+and\s+hold\s+harmless)?|hold harmless)\s+(?:the\s+)?"?([a-z]+)"?')
_INDEM_WHO2 = re.compile(r'hold\s+(?:the\s+)?"?([a-z]+)"?\s+(?:free\s+and\s+)?harmless')
_INDEM_SCOPE = re.compile(r"(?:against|from)\s+([^.;]{10,400})")
_CAP = re.compile(r"not (?:to )?exceed|shall be limited|capped|maximum liability")
_CLAIMING = re.compile(r"(?:claim|demand|seek|recover)\s+(?:any\s+)?indemnif")
_GIVING = re.compile(r"(?:shall|will|agrees? to|undertakes? to)\s+(?:indemnify|hold)")

MAX_QUOTE_CHARS = 170   # longer quotes are cut at a word boundary and end with "…"


def _shorten_quote(text: str, limit: int = MAX_QUOTE_CHARS) -> str:
    """Keep a quoted phrase readable: swap inner double quotes for single quotes
    and, only if it is really long, cut at a word boundary and add an ellipsis."""
    text = text.replace('"', "'").strip(" ,")
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "…"


def _find_indemnity(t: str):
    if not _INDEM.search(t):
        return None
    if _CLAIMING.search(t) and not _GIVING.search(t):
        return None                       # someone is claiming indemnity, not giving it
    who_m = _INDEM_WHO.search(t) or _INDEM_WHO2.search(t)
    who = who_m.group(1) if who_m and who_m.group(1) not in _STOP else ""
    scope = ""
    if who_m:
        s = _INDEM_SCOPE.search(t, who_m.end())
        if s:
            scope = _shorten_quote(s.group(1))
    broad = "any and all" in t
    capped = bool(_CAP.search(t))
    severity = "HIGH" if (broad and not capped) else "MEDIUM"

    text = (f"One party agrees to cover {_party(who)}'s losses and claims" if who
            else "One party agrees to cover the other party's losses and claims")
    text += f', including "{scope}".' if scope else "."
    if broad and not capped:
        text += " The wording is broad (\"any and all\") and no cap on the amount is stated."
    return {
        "category": "INDEMNIFICATION",
        "label": "Indemnification Obligation",
        "severity": severity,
        "summary": "This clause makes one party responsible for covering the other's losses and claims.",
        "explanation": text,
        "tip": (
            "Ask for the indemnity to cover only losses you actually cause, to be capped at a fixed "
            "amount, to exclude the other party's own negligence, and to be mutual where fair."
        ),
    }


# ---------------------------------------------------------------------------
# Rule 4: one-sided right to change terms or end the agreement
# ---------------------------------------------------------------------------
_VERB = r"(?:modif\w+|amend\w*|chang\w+|alter(?:s|ed|ing)?\b|revis\w+|discontinu\w+|vary|varies)"
_DISC = r"(?:at any time|from time to time|sole discretion|at its discretion|at his discretion|without (?:prior )?notice)"
_CHANGE_A = re.compile(_VERB + r"[^.;]{0,80}" + _DISC)
_CHANGE_B = re.compile(r"(?:sole discretion|at its discretion|reserves? the right)[^.;]{0,100}" + _VERB)
_CHANGE_C = re.compile(
    r"(?:reserves?|has|have) the (?:right|option) to (?:increase|adjust|revise|modify|amend|change|terminate|cancel)"
    r"|(?:may|can) (?:increase|adjust|revise|modify|amend|change)[^.;]{0,60}"
    r"(?:at any time|without (?:prior )?notice|at (?:its|his|her) (?:sole )?(?:option|discretion))"
)
_TERM_A = re.compile(r"(?:at its|in its|at his|at her|at their)\s+(?:sole\s+|absolute\s+)?(?:discretion|option)[^.;]{0,60}(?:terminate|cancel)")
_TERM_B = re.compile(r"(?:terminate|cancel)[^.;]{0,100}(?:for any reason|for any cause|at any time|without cause|for convenience)")
_NOTICE_DAYS = re.compile(r"\((\d+)\)\s*(?:calendar\s+)?days?")


def _actor(t: str) -> str:
    for rx in (r"by\s+([a-z][a-z-]{2,})\s+(?:from time to time|at any time|in its)",
               r"([a-z][a-z-]{2,})\s+(?:may|reserves?|shall have the right|has the right)"):
        m = re.search(rx, t)
        if m and m.group(1) not in _STOP:
            return _party(m.group(1))
    return "The other party"


def _find_one_sided_rights(t: str):
    if _MUTUAL.search(t):
        return None
    terminate = bool(_TERM_A.search(t) or _TERM_B.search(t))
    change = bool(_CHANGE_A.search(t) or _CHANGE_B.search(t))
    if not (terminate or change):
        return None
    actor = _actor(t)
    no_liab = bool(re.search(r"without (?:incurring )?(?:any )?liability", t))
    strong = no_liab or bool(re.search(
        r"sole discretion|for any reason|for any cause|without cause|without (?:prior )?notice", t))
    days = _NOTICE_DAYS.search(t)

    parts = []
    if terminate:
        s = f"{actor} can end the agreement early"
        if re.search(r"for any reason|for any cause|without cause", t):
            s += " for any reason"
        if days:
            s += f", with {days.group(1)} days' notice"
        if no_liab:
            s += ", and without being liable to the other side"
        parts.append(s + ". This clause gives that right to one side only.")
    if change:
        s = f"{actor} can change or discontinue terms or services"
        s += " at its own discretion" if re.search(r"discretion", t) else " on its own"
        if no_liab:
            s += ", without liability"
        parts.append(s + ".")
        if days:
            parts.append(f"It must give {days.group(1)} days' written notice before changes take effect.")
        elif "commercially reasonable efforts" in t:
            parts.append("It only has to make \"commercially reasonable efforts\" to notify you.")
        elif not terminate:
            parts.append("The clause does not require advance notice.")
    return {
        "category": "UNILATERAL_AMENDMENT",
        "label": "One-Sided Change or Termination Right",
        "severity": "HIGH" if strong else "MEDIUM",
        "summary": "This clause lets one side change the deal or end it early, with no matching right for the other side.",
        "explanation": " ".join(parts),
        "tip": (
            "Ask for the right to be mutual, a longer written notice period (at least 30 to 60 days), "
            "a right to exit without penalty if you disagree with a change, and a refund of unused prepaid amounts."
        ),
    }


# ---------------------------------------------------------------------------
# Rule 5: one-sided exclusion of liability
# ---------------------------------------------------------------------------
_EXCL = re.compile(
    r"(?:under no circumstances|in no event|shall not|will not|shall in no way)[^.;]{0,60}"
    r"(?:be\s+)?(?:held\s+)?(?:liable|responsible)[^.;]{0,200}"
    r"(?:indirect|incidental|consequential|special|punitive|loss of (?:revenue|profit|opportunity|goodwill))"
)


def _find_one_sided_liability(t: str):
    if _MUTUAL.search(t) or not _EXCL.search(t):
        return None
    m = re.search(r"([a-z][a-z-]{2,})\s+(?:shall|will)\s+(?:under no circumstances|in no event|not)", t)
    actor = _party(m.group(1)) if m and m.group(1) not in _STOP else "One party"
    strong = bool(re.search(r"under no circumstances|in no event", t))
    return {
        "category": "LIABILITY_WAIVER",
        "label": "One-Sided Liability Limit",
        "severity": "HIGH" if strong else "MEDIUM",
        "summary": "This clause protects one side from being held responsible for certain losses, but not the other side.",
        "explanation": (
            f"{actor} says it cannot be held liable for indirect or consequential losses such as lost "
            "revenue, profit or opportunity, whatever the legal theory. This protects only one side."
        ),
        "tip": (
            "Ask for the limit to apply to both sides, carve out fraud, gross negligence and wilful "
            "misconduct, and replace the blanket exclusion with a reasonable cap on liability."
        ),
    }


# ---------------------------------------------------------------------------
# Rule 6: waiver of the other side's claims
# ---------------------------------------------------------------------------
_CLAIM_WAIVE = re.compile(
    r"(?:([a-z][a-z-]{2,})\s+)?(?:shall not be entitled to|shall have no right to|has no right to|\bwaives?\b|hereby waives)"
    r"[^.;]{0,60}?(claim|compensation|indemnif\w*|damages|refund)"
)


def _find_claim_waiver(t: str):
    m = _CLAIM_WAIVE.search(t)
    if not m:
        return None
    actor = _party(m.group(1)) if m.group(1) and m.group(1) not in _STOP else "One party"
    tail = t[m.start():m.start() + 100]
    w = re.search(r"indemnif\w*|compensation|damages|refund", tail)
    what = w.group(0) if w else "any claims"
    ctx = " if the agreement is terminated" if re.search(r"as a result of the termination|upon termination", t) else ""
    exc = re.search(r"unless ([^.;]{10,120})", t)
    text = f"{actor} gives up the right to claim {what}{ctx}."
    if exc:
        text += f" The only exception stated: {exc.group(1).strip()}."
    return {
        "category": "LIABILITY_WAIVER",
        "label": "Waiver of Your Claims",
        "severity": "MEDIUM",
        "summary": "This clause makes you give up a right to claim compensation or other remedies.",
        "explanation": text,
        "tip": (
            "Ask to remove or narrow the waiver, make sure it does not apply when the other side is at "
            "fault or breaches the contract, and keep your right to recover amounts already paid."
        ),
    }


# ---------------------------------------------------------------------------
# Rule 7: non-refundable payment or cost
# ---------------------------------------------------------------------------
_NONREF = re.compile(
    r"non-?refundable|not (?:be )?refund(?:able|ed)|no refund|no reimbursement"
    r"|not (?:be )?(?:returned|reimbursed)|(?:shall|will) be forfeited"
    r"|without (?:any )?(?:obligation|duty) to (?:refund|return)"
)
_AMOUNT = re.compile(r"(?:php|\u20b1|\$|usd)\s?([\d,]+(?:\.\d{1,2})?)")


def _find_nonrefundable(t: str):
    if not _NONREF.search(t):
        return None
    amt = _AMOUNT.search(t)
    text = (
        f"A payment of {amt.group(0).upper()} is non-refundable, even if the arrangement ends early."
        if amt else
        "The clause says a payment or cost will not be refunded, even if the arrangement ends."
    )
    return {
        "category": "NON_REFUNDABLE",
        "label": "Non-Refundable Payment or Cost",
        "severity": "MEDIUM",
        "summary": "This clause says money or costs will not be returned to you.",
        "explanation": text,
        "tip": (
            "Ask for a partial refund if the other side ends the arrangement early or fails to deliver, "
            "or for the amount to be paid in stages tied to what you actually receive."
        ),
    }

# ---------------------------------------------------------------------------
# Checking the model's own labels against the wording
# ---------------------------------------------------------------------------
_FORCE_MAJEURE = re.compile(r"fortuitous event|force majeure|act of god")
_SUPPORT = {
    "AUTO_RENEWAL": re.compile(
        r"automatic(?:ally)? (?:renew|extend)|auto-?renew|(?:renew|extend)\w* automatically"
        r"|evergreen|successive (?:term|period)"
    ),
    "PENALTY": re.compile(
    r"penalt|liquidated damages|forfeit|surcharge|late (?:fee|charge|payment)|\bfines?\b"
    r"|(?:pre-?termination|early termination|cancellation) (?:fee|charge)"
    r"|shall pay[^.;]{0,80}(?:per|for each|every)\s+(?:day|week|month)"
    ),
    "LIABILITY_WAIVER": re.compile(
        r"waive[sd]?\b[^.;]{0,80}(?:liabilit|claim|damages|right to (?:sue|recover|claim))"
        r"|disclaim|no liability|not (?:be )?liable|not (?:be )?(?:held )?responsible"
        r"|assumes? no (?:liability|responsibility)"
        r"|shall not hold[^.;]{0,60}(?:liable|responsible)"
        r"|release[sd]? and relieve|no right of any kind"
        r"|free(?:s|d)? [^.;]{0,30}from (?:any|all) liabilit"
        r"|not (?:be )?subject to any liability"
        r"|without (?:any )?liability|without incurring any liability"
        r"|in no event[^.;]{0,80}(?:liab|responsib|damages)|limitations? (?:of|on) (?:the )?liabilit|exempt"
    ),
    "ARBITRATION": re.compile(r"arbitrat|jury|class action|mediat|dispute resolution"),
    "UNILATERAL_AMENDMENT": re.compile(
        r"reserves? the right to (?:amend|modify|change|revise|update|vary)"
        r"|(?:amend|modify|change|revise|update)[^.]{0,40}(?:at any time|sole discretion|without (?:prior )?notice)"
        r"|sole discretion to (?:amend|modify|change)|unilateral(?:ly)? (?:amend|modify|change)"
    ),
}


def _model_label_ok(label: str, t: str) -> bool:
    rx = _SUPPORT.get(label)
    return True if rx is None else bool(rx.search(t))

_BOILERPLATE = re.compile(
    r"entire agreement|no implied waiver|no waiver of any|severab"
)

def _suppress(clause: dict, note: str) -> dict:
    return {
        **clause,
        "original_prediction": clause.get("predicted_category"),
        "predicted_category":  "NO_RISK",
        "confidence_score":    SUPPRESSED_CONFIDENCE,
        "active_labels":       [],
        "is_high_risk":        False,
        "detection":           "rules_cleared",
        "verifier_note":       note,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def apply_rules(clause: dict) -> dict:
    if os.environ.get("RULES_ENABLED", "1") == "0":
        return clause

    text = _clean(clause.get("clause_text", ""))
    parent = _clean(clause.get("parent_heading") or "")
    primary = clause.get("predicted_category", "NO_RISK")
    labels = list(clause.get("active_labels") or [])
    if primary != "NO_RISK" and primary not in labels:
        labels.insert(0, primary)

    if len(text.split()) < MIN_WORDS:
        return _suppress(clause, "Too short to judge on its own (list item or heading fragment).")

    # 1. Findings the rules can prove from the wording
    finders = (
        _find_interest, _find_remedies, _find_claim_waiver, _find_one_sided_liability,
        _find_indemnity, _find_one_sided_rights, _find_nonrefundable,
    )
    findings = [f for f in (fn(text) for fn in finders) if f]
    if findings:
        top = max(findings, key=lambda f: _RANK[f["severity"]])
        check_text = (text + " " + parent).strip()
        kept_model = [l for l in labels if _model_label_ok(l, check_text)]
        rule_cats = [f["category"] for f in findings]
        return {
            **clause,
            "original_prediction": primary,
            "predicted_category":  top["category"],
            "confidence_score":    RULE_CONFIDENCE,
            "active_labels":       list(dict.fromkeys(rule_cats + kept_model)),
            "is_high_risk":        True,
            "rule_severity":       top["severity"],
            "rule_text":           top,
            "rule_findings":       rule_cats,
            "detection":           "rule",
        }

    # 2. Informational clauses
    if _FORCE_MAJEURE.search(text):
        return _suppress(clause, "Fortuitous-event clause: informational, not flagged as a risk.")

    if _BOILERPLATE.search(text):
        return _suppress(clause, "Standard boilerplate (entire agreement, no waiver, severability): informational, not flagged as a risk.")

    # 3. Model labels that survive the wording check
    #    (the parent heading counts, so list items under e.g. "9.1 LIMITATIONS ON LIABILITY" keep their label)
    if not labels:
        return {**clause, "detection": "model"}

    check_text = (text + " " + parent).strip()
    kept = [l for l in labels if _model_label_ok(l, check_text)]
    dropped = [l for l in labels if l not in kept]
    if not kept:
        return _suppress(clause, "The model suggested " + ", ".join(dropped) + ", but the clause wording does not support it.")

    scores = clause.get("all_scores", {})
    best = max(kept, key=lambda l: scores.get(l, 0.0))
    out = {
        **clause,
        "predicted_category": best,
        "confidence_score":   scores.get(best, clause.get("confidence_score", 0.0)),
        "active_labels":      kept,
        "is_high_risk":       True,
        "detection":          "model",
    }
    if dropped:
        out["verifier_note"] = "Removed unsupported label(s): " + ", ".join(dropped) + "."
    return out