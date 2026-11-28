"""
explainer.py — Plain-Language Explanation Module
Contract Risk Analyzer System
backend/modules/explainer.py

Improvements over v1:
  1. Jargon glossary — terms are highlighted AND explained inline, not destroyed
  2. Context-aware explanations — pulls key signals (amounts, deadlines, names)
     from actual clause text to personalize the explanation
  3. negotiation_tips — per-category, per-severity tips for freelancers / SME owners
  4. what_to_look_for — specific signal phrases the user should focus on in the clause
  5. Cluster warning explanations — explains risk clusters from scorer output
  6. plain_category_label — human-readable category name for non-legal users
  7. severity_badge — short display string ("High Risk", "Moderate Risk", etc.)
"""

import re
import logging
from modules.plainlang import describe_clause, NO_RISK_NOTE
from modules.tagalog import attach_tagalog
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Human-readable category labels
# Used by the frontend instead of raw enum strings like "UNILATERAL_AMENDMENT"
# ---------------------------------------------------------------------------

PLAIN_CATEGORY_LABELS = {
    "PENALTY":              "Financial Penalty Clause",
    "AUTO_RENEWAL":         "Automatic Renewal Trap",
    "LIABILITY_WAIVER":     "Liability Waiver",
    "ARBITRATION":          "Forced Arbitration Clause",
    "UNILATERAL_AMENDMENT": "One-Sided Change Rights",
    "NO_RISK":              "Standard Clause",
}


# ---------------------------------------------------------------------------
# Severity badge text and display colors
# Provides consistent UI tokens for the React frontend (Step 09)
# ---------------------------------------------------------------------------

SEVERITY_BADGES = {
    "HIGH":        "High Risk",
    "MEDIUM":      "Moderate Risk",
    "LOW":         "Low Risk",
    "NOT_FLAGGED": "No Risk Detected",
}

SEVERITY_COLORS = {
    "HIGH":        "#E05C5C",
    "MEDIUM":      "#E08C3A",
    "LOW":         "#C8A930",
    "NOT_FLAGGED": "#888888",
}


# ---------------------------------------------------------------------------
# Jargon Glossary
# Each entry: "legal term" -> plain-language definition shown inline to the user.
# The term is NOT removed from the clause text — it is annotated so the user
# learns what it means in context.
# ---------------------------------------------------------------------------

JARGON_GLOSSARY = {
    "indemnification":   "a requirement that one party cover the other's losses or legal costs",
    "notwithstanding":   "despite what was said before; this overrides earlier terms",
    "pursuant to":       "in accordance with; following the rules of",
    "hereinafter":       "from this point in the document onward",
    "thereof":           "of that thing just mentioned",
    "heretofore":        "before this point in time or document",
    "wherefore":         "for which reason",
    "subrogation":       "the right of an insurer to pursue a claim on your behalf after paying you",
    "tortfeasor":        "a person or party who has committed a wrongful act",
    "inter alia":        "among other things",
    "mutatis mutandis":  "with the necessary changes applied",
    "prima facie":       "based on first impression; accepted as correct until proved otherwise",
    "ipso facto":        "by that very fact or act alone",
    "ab initio":         "from the very beginning",
    "force majeure":     "unforeseeable events (like natural disasters) that excuse a party from obligations",
    "liquidated damages":"a pre-agreed fixed sum to be paid if a specific term is breached",
    "severability":      "if one part of the contract is invalid, the rest still stands",
    "waiver":            "voluntarily giving up a legal right",
    "arbitration":       "a private dispute resolution process outside of court",
    "indemnify":         "to compensate someone for harm or loss",
    "lien":              "a legal right to keep possession of property until a debt is paid",
    "escrow":            "money held by a neutral third party until conditions are met",
    # Health contract jargon
    "co-payment":        "a fixed amount you pay out of pocket each time you use a covered service",
    "co-pay":            "a fixed amount you pay out of pocket each time you use a covered service",
    "deductible":        "the amount you must pay yourself before your insurance starts covering costs",
    "formulary":         "the list of drugs your insurance plan will cover — anything not on it is not covered",
    "pre-existing condition": "a health condition you had before the insurance policy started — often excluded from coverage",
    "waiting period":    "a period of time after signing when certain benefits are not yet available to you",
    "network provider":  "a doctor or hospital that has a contract with your insurer — going outside the network often means higher costs or no coverage",
    "out-of-network":    "a provider not contracted with your insurer — costs are usually much higher or entirely uncovered",
    "subrogation":       "the insurer's right to recover money from a third party after paying your claim",
    "portability":       "your right to keep your insurance coverage when changing employers or plans",
    "maximum benefit":   "the highest total amount your insurer will pay — anything above this is your responsibility",
    "benefit cap":       "a ceiling on how much the insurer will pay for a specific condition or service",
    "premium":           "the regular amount you pay to keep your insurance active, regardless of whether you make claims",
    "schedule of benefits": "the official list of what is covered and how much the insurer will pay for each item",
}


# ---------------------------------------------------------------------------
# Explanation Templates
# Each category has:
#   summary     — one-sentence plain-language description of what the clause type means
#   HIGH        — explanation for high-severity instances
#   MEDIUM      — explanation for medium-severity instances
#   LOW         — explanation for low-severity instances
# ---------------------------------------------------------------------------

TEMPLATES = {
    "PENALTY": {
        "summary": (
            "This clause requires you to pay a financial penalty if you break "
            "a specific condition of this contract."
        ),
        "HIGH": (
            "This is a serious financial risk. If you violate the condition described, "
            "you could be charged a fixed sum regardless of the actual damage caused. "
            "Penalty clauses like this are fully enforceable under contract law, meaning "
            "a court can order you to pay even if the amount seems disproportionate."
        ),
        "MEDIUM": (
            "A financial penalty applies if you breach specific conditions. "
            "Before signing, confirm exactly which actions trigger the penalty and "
            "whether the amount is proportionate to the risk you are taking on."
        ),
        "LOW": (
            "A penalty may apply under limited conditions. "
            "Review what specific actions could trigger it and whether the charge is reasonable."
        ),
    },

    "AUTO_RENEWAL": {
        "summary": (
            "This contract will automatically extend itself for another full period "
            "unless you cancel it before a specific deadline."
        ),
        "HIGH": (
            "This is a high-risk renewal clause. If you miss the cancellation window — "
            "which is often a narrow period weeks or months before the renewal date — "
            "you will be locked into another full term and billed automatically. "
            "These clauses are a leading cause of unexpected charges for freelancers and small businesses."
        ),
        "MEDIUM": (
            "This contract renews automatically. Set a calendar reminder well before the "
            "renewal date and make sure you know exactly how to cancel and how much notice is required."
        ),
        "LOW": (
            "This contract includes an automatic renewal provision. "
            "Note the renewal date and confirm the cancellation notice period."
        ),
    },

    "LIABILITY_WAIVER": {
        "summary": (
            "This clause limits or completely removes the other party's legal responsibility "
            "if something goes wrong."
        ),
        "HIGH": (
            "This is one of the most dangerous clause types in any contract. "
            "The other party is eliminating nearly all of their accountability for harm, "
            "loss, or damage caused to you — even if the fault is entirely theirs. "
            "In the worst cases, you may have no legal recourse at all if things go wrong."
        ),
        "MEDIUM": (
            "The other party is limiting what they can be held responsible for. "
            "Understand exactly what protections you are giving up and whether "
            "you can negotiate a cap on liability rather than a full waiver."
        ),
        "LOW": (
            "Some limitations on the other party's liability are included. "
            "Review what recourse you still have if something goes wrong."
        ),
    },

    "ARBITRATION": {
        "summary": (
            "This clause means you give up your right to take the other party to court "
            "if there is a dispute."
        ),
        "HIGH": (
            "Any dispute must go through private arbitration instead of a public court. "
            "Arbitration is typically more expensive, conducted in private, "
            "and statistically tends to favour the party that drafted the contract. "
            "You also give up your right to appeal the decision, and may be barred from "
            "joining a class action lawsuit with others in the same situation."
        ),
        "MEDIUM": (
            "You are agreeing to resolve disputes through private arbitration. "
            "Consider whether this is acceptable given what is at stake in this contract. "
            "Ask whether the arbitration clause can be made optional or mutual."
        ),
        "LOW": (
            "Disputes under this contract will be handled through arbitration "
            "rather than the regular court system. Understand the process before signing."
        ),
    },

    "UNILATERAL_AMENDMENT": {
        "summary": (
            "This clause lets the other party change the terms of this contract "
            "at any time without requiring your agreement."
        ),
        "HIGH": (
            "The other party can rewrite the rules of this agreement whenever they choose, "
            "without your consent and potentially without advance notice. "
            "Terms you agreed to today may be changed tomorrow, and you may still be "
            "legally bound by the new version simply by continuing to use a service or fulfil an obligation."
        ),
        "MEDIUM": (
            "The other party has the right to update contract terms. "
            "Find out how much notice they must give before changes take effect "
            "and whether you can exit the agreement if you disagree with the changes."
        ),
        "LOW": (
            "Contract terms may be updated by the other party. "
            "Make sure you understand how you will be notified of any changes."
        ),
    },
}


# ---------------------------------------------------------------------------
# Negotiation Tips
# Per-category, per-severity advice targeted at non-legal users.
# Helps justify high Perceived Usefulness (PU) scores in the TAM evaluation.
# ---------------------------------------------------------------------------

NEGOTIATION_TIPS = {
    "PENALTY": {
        "HIGH":   (
            "Ask the other party to cap the penalty at a specific reasonable amount, "
            "or to limit it to actual damages proven rather than a fixed sum. "
            "Request a cure period — a window of time to fix the breach before the penalty applies."
        ),
        "MEDIUM": (
            "Request that the penalty only applies after a written warning and a grace period. "
            "Ask for the penalty to be proportionate to the actual loss caused."
        ),
        "LOW":    (
            "Confirm the exact conditions that trigger the penalty "
            "and ask for them to be listed explicitly in the contract."
        ),
    },

    "AUTO_RENEWAL": {
        "HIGH":   (
            "Ask for the renewal clause to be removed entirely, or replaced with a manual renewal. "
            "If they refuse, negotiate a longer cancellation notice window — at least 60 days — "
            "and ask for a written reminder to be sent before the renewal date."
        ),
        "MEDIUM": (
            "Request that the auto-renewal term be shortened, or that they are required "
            "to send you a reminder notice before the cancellation deadline passes."
        ),
        "LOW":    (
            "Make sure the cancellation procedure is clearly stated in writing "
            "and add the renewal date to your calendar immediately."
        ),
    },

    "LIABILITY_WAIVER": {
        "HIGH":   (
            "Do not sign a full liability waiver without legal advice. "
            "At minimum, negotiate a mutual waiver so both parties share the limitation, "
            "and carve out exceptions for gross negligence, fraud, and personal injury."
        ),
        "MEDIUM": (
            "Ask for a liability cap — a maximum amount they can be held responsible for — "
            "rather than a full waiver. Request that fraud and wilful misconduct are excluded."
        ),
        "LOW":    (
            "Confirm what specific types of liability are being limited "
            "and make sure the limitations are mutual, not just in their favour."
        ),
    },

    "ARBITRATION": {
        "HIGH":   (
            "Ask to remove the forced arbitration clause entirely or make it optional. "
            "If they insist on arbitration, negotiate for the arbitrator to be mutually agreed upon, "
            "for costs to be shared equally, and for the right to small claims court for minor disputes."
        ),
        "MEDIUM": (
            "Request that arbitration be mutual — meaning either party can choose it, "
            "not just the other side. Ask where the arbitration takes place, "
            "as requiring travel to another city can effectively block you from making a claim."
        ),
        "LOW":    (
            "Confirm that the arbitration process is accessible, affordable, "
            "and located in a jurisdiction that is convenient for you."
        ),
    },

    "UNILATERAL_AMENDMENT": {
        "HIGH":   (
            "Ask for this clause to be removed or replaced with a mutual amendment clause "
            "requiring written consent from both parties for any changes. "
            "At minimum, negotiate a mandatory notice period and a right to exit if you disagree."
        ),
        "MEDIUM": (
            "Request a minimum notice period of 30 days before any changes take effect, "
            "and the right to terminate without penalty if the changes are unacceptable to you."
        ),
        "LOW":    (
            "Ask how changes will be communicated and ensure you are required "
            "to actively accept significant changes rather than being bound by continued use."
        ),
    },
}


# ---------------------------------------------------------------------------
# What To Look For
# Specific signal phrases the user should locate in the actual clause text.
# Helps non-legal users understand WHERE the risk lives in the clause.
# ---------------------------------------------------------------------------

WHAT_TO_LOOK_FOR = {
    "PENALTY": [
        "fixed sum", "liquidated damages", "penalty fee", "breach",
        "liable for", "shall pay", "damages of", "per day", "per occurrence",
        # Health contract penalty signals
        "missed contribution", "late payment", "surcharge", "co-payment",
        "deductible", "forfeiture", "co-pay", "out-of-pocket maximum",
    ],
    "AUTO_RENEWAL": [
        "automatically renew", "unless cancelled", "notice period",
        "prior written notice", "renewal term", "termination window",
        "rolling basis", "evergreen",
        # Health contract auto-renewal signals
        "waiting period", "auto-enrollment", "premium increase",
        "coverage period", "membership renewal", "open enrollment",
        "automatic continuation",
    ],
    "LIABILITY_WAIVER": [
        "no liability", "not liable", "waive", "disclaim", "in no event",
        "consequential damages", "limitation of liability", "exclude",
        "to the fullest extent permitted",
        # Health contract liability signals
        "not covered", "excluded condition", "pre-existing condition",
        "benefit limit", "maximum benefit", "benefit cap", "network only",
        "out-of-network", "subject to availability", "at our discretion",
        "schedule of benefits", "room and board limit",
    ],
    "ARBITRATION": [
        "binding arbitration", "waive right to jury", "class action waiver",
        "dispute resolution", "arbitrator", "AAA", "JAMS",
        "sole and exclusive remedy",
        # Health contract arbitration signals
        "claims dispute", "grievance procedure", "appeal process",
        "internal review only", "final and binding", "mediation required",
        "insurance commission", "HMO arbitration",
    ],
    "UNILATERAL_AMENDMENT": [
        "sole discretion", "may amend", "right to modify", "reserves the right",
        "may change", "without notice", "at any time", "as updated",
        "continued use constitutes acceptance",
        # Health contract amendment signals
        "rate adjustment", "formulary changes", "plan modifications",
        "schedule of benefits may change", "benefits subject to change",
        "provider network may change", "premium adjustment",
    ],
}


# ---------------------------------------------------------------------------
# Recommended Actions
# Short, direct instruction per severity level.
# ---------------------------------------------------------------------------

ACTIONS = {
    "HIGH":   "Do not sign this contract without consulting a lawyer about this clause.",
    "MEDIUM": "Ask the other party to clarify or negotiate this clause before signing.",
    "LOW":    "Be aware of this clause and ensure you understand its implications before signing.",
}


# ---------------------------------------------------------------------------
# Context Signal Extraction
# Pulls key data points from the actual clause text (amounts, dates, percentages,
# company names, deadlines) so the explanation can reference them directly.
# This makes the explanation feel personalised rather than generic.
# ---------------------------------------------------------------------------

# Regex patterns for common signal types
_SIGNAL_PATTERNS = {
    "monetary_amounts": re.compile(
        r"\$[\d,]+(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d{1,2})?\s*(?:USD|EUR|GBP|PHP|dollars?|euros?|pounds?|pesos?)\b",
        re.IGNORECASE
    ),
    "percentages": re.compile(
        r"\b\d{1,3}(?:\.\d{1,2})?%"
    ),
    "time_periods": re.compile(
        r"\b\d+\s*(?:calendar\s+)?(?:days?|weeks?|months?|years?)\b",
        re.IGNORECASE
    ),
    "deadlines": re.compile(
        r"\b(?:by|before|no later than|prior to|within)\s+\d+\s*(?:days?|weeks?|months?)\b",
        re.IGNORECASE
    ),
    "notice_periods": re.compile(
        r"\b(?:written\s+)?notice\s+(?:of\s+)?\d+\s*(?:days?|weeks?|months?)\b",
        re.IGNORECASE
    ),
    # Health contract specific signals
    "benefit_limits": re.compile(
        r"\b(?:maximum|max\.?|up to|not (?:to )?exceed)\s+(?:PHP\s*)?[\d,]+(?:\.\d{1,2})?\b",
        re.IGNORECASE
    ),
    "waiting_periods": re.compile(
        r"\b(?:waiting period|elimination period)\s+(?:of\s+)?\d+\s*(?:days?|months?)\b",
        re.IGNORECASE
    ),
    "coverage_limits": re.compile(
        r"\b(?:room and board|per (?:illness|day|confinement|year)|annual limit|lifetime (?:maximum|limit))\b",
        re.IGNORECASE
    ),
}


def _extract_context_signals(clause_text: str) -> dict:
    """
    Extracts key data signals from the raw clause text.
    Returns a dict of signal_type -> list of matched strings.

    These signals are used to personalise the explanation.
    For example: if the clause mentions "$5,000", the explanation
    can say "you could be charged $5,000" instead of a generic amount.
    """
    signals = {}
    for signal_type, pattern in _SIGNAL_PATTERNS.items():
        matches = pattern.findall(clause_text)
        if matches:
            # Deduplicate while preserving order
            seen = set()
            unique = []
            for m in matches:
                m_stripped = m.strip()
                if m_stripped not in seen:
                    seen.add(m_stripped)
                    unique.append(m_stripped)
            signals[signal_type] = unique
    return signals


def _build_context_note(category: str, signals: dict) -> str:
    """
    Builds a short, personalised sentence appended to the explanation
    when specific data signals are found in the clause text.

    Examples:
        PENALTY with $5,000 found -> "The amount specified in this clause is $5,000."
        AUTO_RENEWAL with 30 days found -> "The cancellation notice period appears to be 30 days."
    """
    parts = []

    if category == "PENALTY":
        if signals.get("monetary_amounts"):
            amounts = ", ".join(signals["monetary_amounts"][:2])
            parts.append(f"The amount specified in this clause is {amounts}.")
        if signals.get("time_periods"):
            period = signals["time_periods"][0]
            parts.append(f"A time reference of {period} appears in this clause.")

    elif category == "AUTO_RENEWAL":
        if signals.get("notice_periods"):
            notice = signals["notice_periods"][0]
            parts.append(f"The cancellation notice period appears to be {notice}.")
        elif signals.get("time_periods"):
            period = signals["time_periods"][0]
            parts.append(f"A time period of {period} is referenced in this clause.")

    elif category == "LIABILITY_WAIVER":
        if signals.get("monetary_amounts"):
            amounts = ", ".join(signals["monetary_amounts"][:2])
            parts.append(f"A liability cap of {amounts} appears to be specified.")
        if signals.get("percentages"):
            pct = signals["percentages"][0]
            parts.append(f"A percentage of {pct} is referenced in the limitation.")

    elif category == "ARBITRATION":
        if signals.get("time_periods"):
            period = signals["time_periods"][0]
            parts.append(f"A time limit of {period} is mentioned for raising a dispute.")

    elif category == "UNILATERAL_AMENDMENT":
        if signals.get("notice_periods"):
            notice = signals["notice_periods"][0]
            parts.append(f"The required notice before changes take effect appears to be {notice}.")
        elif signals.get("time_periods"):
            period = signals["time_periods"][0]
            parts.append(f"A notice period of {period} is mentioned.")

    return " ".join(parts)


# Structural markers added by parser.py. They help the segmenter but must never
# be shown to the user.
_DISPLAY_MARKER = re.compile(r"\[(?:PAGE|HEADING):\d+\]\s*")


def _clean_display_text(text: str) -> str:
    """Remove [PAGE:N] / [HEADING:N] markers and tidy spacing, for display only."""
    if not text:
        return text
    text = _DISPLAY_MARKER.sub(" ", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()

# ---------------------------------------------------------------------------
# Jargon annotation
# Instead of destroying jargon by replacing it with "[legal term]",
# we annotate it: "notwithstanding [meaning: despite what was said before]"
# This preserves the clause text while educating the user.
# ---------------------------------------------------------------------------

def _annotate_jargon(text: str) -> str:
    """
    Scans text for known legal jargon and appends inline definitions.
    The original term is preserved; the definition is added in brackets.

    Example:
        "notwithstanding the above" ->
        "notwithstanding [meaning: despite what was said before] the above"
    """
    for term, definition in JARGON_GLOSSARY.items():
        # Case-insensitive whole-word match
        pattern = re.compile(r'\b' + re.escape(term) + r'\b', re.IGNORECASE)
        replacement = f'{term} [meaning: {definition}]'
        text = pattern.sub(replacement, text, count=1)  # annotate first occurrence only
    return text


# ---------------------------------------------------------------------------
# Compound risk note
# Called when a clause has multiple active labels from the classifier.
# Explains the combined danger in plain language.
# ---------------------------------------------------------------------------

# Specific explanations for the most dangerous pairings
_COMPOUND_PAIR_NOTES = {
    frozenset(["LIABILITY_WAIVER", "ARBITRATION"]): (
        "This clause combines a liability waiver with a forced arbitration requirement. "
        "This means you may be unable to claim damages AND unable to take the matter to court — "
        "one of the most restrictive combinations found in consumer and freelance contracts."
    ),
    frozenset(["PENALTY", "UNILATERAL_AMENDMENT"]): (
        "This clause combines a financial penalty with a unilateral amendment right. "
        "The other party can change the penalty terms at any time without your consent, "
        "making your financial exposure unpredictable."
    ),
    frozenset(["AUTO_RENEWAL", "PENALTY"]): (
        "This clause combines an automatic renewal with a penalty provision. "
        "You could be locked into a renewed contract AND charged a penalty if you try to exit."
    ),
    frozenset(["LIABILITY_WAIVER", "UNILATERAL_AMENDMENT"]): (
        "The other party has waived their liability AND reserved the right to change the terms. "
        "They are protected from consequences while keeping full control over the agreement."
    ),
}


def _build_compound_note(category: str, active_labels: list) -> str:
    """
    Returns a compound risk note if a known dangerous pairing is found
    in active_labels, or a generic note for unlisted combinations.
    """
    if not active_labels or len(active_labels) < 2:
        return ""

    label_set = set(active_labels)

    # Check for a specific known pairing note first
    for pair, note in _COMPOUND_PAIR_NOTES.items():
        if pair.issubset(label_set):
            return note

    # Generic compound note for unlisted combinations
    other_labels = [l for l in active_labels if l != category]
    if other_labels:
        formatted = " and ".join(
            PLAIN_CATEGORY_LABELS.get(l, l.replace("_", " ").title())
            for l in other_labels
        )
        return (
            f"This clause also shows characteristics of a {formatted}. "
            f"The combination of risk types makes this clause more complex "
            f"and potentially more dangerous than it appears in isolation."
        )
    return ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_explanation(clause: dict) -> dict:
    """
    Generate a full plain-language explanation for a single scored clause.

    Accepts a clause dict from scorer.score_clauses()["scored_clauses"].

    Flagged clauses get the full explanation. Clauses found by the rule layer
    (rules.py) carry a "rule_text" dict, and for those the summary, explanation and
    negotiation tip come from the clause's own wording. Clauses that are not flagged
    get a short plain-language description of what they are about (plainlang.py).
    """
    category      = clause.get("predicted_category", "NO_RISK")
    severity      = clause.get("severity", "NOT_FLAGGED")
    active_labels = clause.get("active_labels", [])
    raw_text      = _clean_display_text(clause.get("clause_text", ""))

    # --- Not flagged: plain-language description, no risk wording ---
    if category == "NO_RISK" or severity == "NOT_FLAGGED":
        title, meaning, _topic = describe_clause(clause, _extract_context_signals(raw_text))
        return {
            **clause,
            "clause_title":          title,
            "plain_category_label":  PLAIN_CATEGORY_LABELS.get("NO_RISK", "Standard Clause"),
            "severity_badge":        SEVERITY_BADGES["NOT_FLAGGED"],
            "display_color":         SEVERITY_COLORS["NOT_FLAGGED"],
            "plain_summary":         meaning,
            "no_risk_note":          NO_RISK_NOTE,
            "risk_explanation":      None,
            "context_note":          None,
            "annotated_clause_text": raw_text,
            "compound_risk_note":    None,
            "negotiation_tip":       None,
            "what_to_look_for":      [],
            "recommended_action":    None,
            "context_signals":       {},
        }

    # --- Extract context signals from actual clause text ---
    signals      = _extract_context_signals(raw_text)
    context_note = _build_context_note(category, signals)

    # --- Build explanation from template ---
    template    = TEMPLATES.get(category, {})
    summary     = template.get("summary", "This clause may carry legal risk.")
    explanation = template.get(severity, "Review this clause carefully before signing.")

    # --- Build compound risk note ---
    compound_note = _build_compound_note(category, active_labels)

    # --- Annotate jargon in the raw clause text ---
    annotated_text = _annotate_jargon(raw_text)

    # --- Assemble negotiation tip and what to look for ---
    negotiation_tip  = NEGOTIATION_TIPS.get(category, {}).get(severity, "")
    look_for_phrases = WHAT_TO_LOOK_FOR.get(category, [])

    # --- Rule-layer findings: explanation written from the clause's own wording ---
    rule = clause.get("rule_text") or {}
    if rule:
        summary          = rule["summary"]
        explanation      = rule["explanation"]
        negotiation_tip  = rule["tip"]
        look_for_phrases = []
        compound_note    = ""
        context_note     = ""
    plain_label = rule.get("label") or PLAIN_CATEGORY_LABELS.get(category, category)

    # --- Recommended action ---
    action = ACTIONS.get(severity, ACTIONS["LOW"])

    return {
        **clause,
        "clause_title":          describe_clause(clause, signals)[0],
        "plain_category_label":  plain_label,
        "severity_badge":        SEVERITY_BADGES.get(severity, severity),
        "display_color":         SEVERITY_COLORS.get(severity, "#888888"),
        "plain_summary":         summary,
        "risk_explanation":      explanation,
        "context_note":          context_note if context_note else None,
        "annotated_clause_text": annotated_text,
        "compound_risk_note":    compound_note if compound_note else None,
        "negotiation_tip":       negotiation_tip if negotiation_tip else None,
        "what_to_look_for":      look_for_phrases,
        "recommended_action":    action,
        "context_signals":       signals,
    }


def explain_cluster_warning(cluster: dict, scored_clauses: list) -> dict:
    """
    Generate a plain-language explanation for a risk cluster detected by scorer.py.

    A cluster is a section of the contract where multiple high-risk clauses
    appear in close proximity — a common pattern in predatory contracts where
    dangerous terms are grouped together and buried in the middle of the document.

    Accepts:
        cluster        : a cluster dict from scorer.score_clauses()["cluster_warnings"]
        scored_clauses : the full scored clause list (to look up clause details)

    Returns a dict with:
        cluster_id      : str
        clause_ids      : list of clause IDs in the cluster
        flagged_ids     : list of flagged clause IDs
        page_numbers    : list of pages where the cluster appears
        cluster_summary : plain-language explanation of why this cluster is dangerous
        severity        : "HIGH" (clusters are always treated as high concern)
        display_color   : hex color for UI
    """
    flagged_ids  = cluster.get("flagged_ids", [])
    page_numbers = cluster.get("page_numbers", [])

    # Build a list of unique categories in this cluster
    id_to_clause = {c["clause_id"]: c for c in scored_clauses}
    categories_in_cluster = list({
        id_to_clause[cid].get("predicted_category")
        for cid in flagged_ids
        if cid in id_to_clause and id_to_clause[cid].get("predicted_category") != "NO_RISK"
    })

    plain_categories = [
        PLAIN_CATEGORY_LABELS.get(cat, cat.replace("_", " ").title())
        for cat in categories_in_cluster
    ]

    page_str = (
        f" on page {page_numbers[0]}" if len(page_numbers) == 1
        else f" across pages {', '.join(str(p) for p in sorted(page_numbers))}"
        if page_numbers else ""
    )

    cat_str = (
        ", ".join(plain_categories[:-1]) + f" and {plain_categories[-1]}"
        if len(plain_categories) > 1
        else plain_categories[0] if plain_categories else "multiple risk types"
    )

    summary = (
        f"A concentration of {len(flagged_ids)} high-risk clauses was detected "
        f"in close proximity{page_str}. "
        f"These clauses cover {cat_str}. "
        f"Grouping multiple risk clauses together in one section is a common pattern "
        f"in contracts designed to obscure unfavourable terms. "
        f"Review this section with particular care before signing."
    )

    return {
        "cluster_id":      f"cluster_{cluster.get('start_index', 0):03d}",
        "clause_ids":      cluster.get("clause_ids", []),
        "flagged_ids":     flagged_ids,
        "page_numbers":    page_numbers,
        "cluster_summary": summary,
        "severity":        "HIGH",
        "display_color":   SEVERITY_COLORS["HIGH"],
    }


def explain_all(scored_clauses: list, cluster_warnings: list = None) -> dict:
    """
    Generate plain-language explanations for all scored clauses
    and all cluster warnings.

    Accepts:
        scored_clauses   : output of scorer.score_clauses()["scored_clauses"]
        cluster_warnings : output of scorer.score_clauses()["cluster_warnings"] (optional)

    Returns:
        explained_clauses   : list of clause dicts enriched with explanation fields
        cluster_explanations: list of cluster explanation dicts
        flagged_count       : number of flagged clauses explained
        has_clusters        : bool — whether any risk clusters were detected
    """
    # Generate per-clause explanations
    explained = [attach_tagalog(generate_explanation(c)) for c in scored_clauses]

    # Generate cluster explanations
    cluster_explanations = []
    if cluster_warnings:
        for cluster in cluster_warnings:
            cluster_explanations.append(
                explain_cluster_warning(cluster, scored_clauses)
            )

    flagged_count = sum(
        1 for c in explained
        if c.get("severity") not in ("NOT_FLAGGED", None)
    )

    logger.info(
        f"Explanations generated — "
        f"{flagged_count} flagged clauses | "
        f"{len(cluster_explanations)} cluster warnings"
    )

    return {
        "explained_clauses":    explained,
        "cluster_explanations": cluster_explanations,
        "flagged_count":        flagged_count,
        "has_clusters":         len(cluster_explanations) > 0,
    }