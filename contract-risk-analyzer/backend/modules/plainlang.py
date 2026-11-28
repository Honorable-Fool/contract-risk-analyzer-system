"""
plainlang.py — Plain-language description for every clause (flagged or not)
Contract Risk Analyzer System
backend/modules/plainlang.py

Works offline: the clause topic is detected from its heading/wording, and each
topic has a fixed everyday-language sentence. Real amounts and time periods found
in the clause are appended. If no topic matches, it says so instead of guessing.
"""

import re

_MARKERS = re.compile(r"\[PAGE:\d+\]|\[HEADING:\d+\]")
_NUMERAL = re.compile(r"^\s*(?:[IVXivxl1|]{1,7}\.|\d+(?:\.\d+)*\.?|\([a-z0-9]{1,4}\))\s+")
_LEAD_CAPS = re.compile(r"^([A-Z][A-Z0-9 ,&/'\"\-]{2,60}?)(?=\s+[A-Z]?[a-z]|\s*$)")

FALLBACK = (
    "No risk pattern was detected in this clause. Its topic could not be summarized "
    "automatically, so please read the original text below."
)

NO_RISK_NOTE = (
    "No risk pattern was detected in this clause. That is not the same as saying it is "
    "safe: read the original text, and ask a lawyer if anything is unclear."
)

# (topic, regex, meaning) — checked in order, first match wins
_TOPICS = [
    ("default", r"breach or default|events? of default|\bdefault\b",
     "This lists situations that count as a default, meaning a breach of the contract, and what can follow."),
    ("signing", r"acknowledg|notary|in witness whereof|signed in the presence",
     "This part covers the signing and notarization of the contract."),
    ("background", r"whereas|witnesseth|by and between|know all men|legal age|hereinafter referred|government agency",
     "This is background: who the parties are and what the contract is about."),
    ("severability", r"severab",
     "If one part of the contract is found invalid, the rest of it still applies."),
    ("entire", r"entire agreement|supersede",
     "This says the written contract is the full agreement between the parties and replaces earlier discussions."),
    ("waiver", r"no implied waiver|no waiver",
     "This says that letting something slide once does not mean a right has been given up."),
    ("law", r"applicable law|governing law|construed and interpreted",
     "This says which country's laws apply to the contract."),
    ("disputes", r"dispute|litigation|jurisdiction|venue",
     "This says where and how disagreements must be taken, for example which courts."),
    ("notices", r"\bnotices?\b",
     "This says how official notices between the parties must be sent."),
    ("assignment", r"assign|sublease|subcontract",
     "This says whether the contract or the property can be handed over or sublet to someone else."),
    ("sale", r"sale, transfer|mortgage",
     "This says what happens if the owner sells, transfers or mortgages the property."),
    ("lien", r"\blien\b",
     "This says the property must be kept free from liens (legal claims over it) and from seizure by creditors."),
    ("inspection", r"inspection|entry to",
     "This says when and how the other party may enter or check the property."),
    ("improvements", r"improvements|alterations",
     "This sets the rules for making changes or additions to the property."),
    ("maintenance", r"maintenance|repairs|upkeep",
     "This says who looks after the property and who pays for repairs."),
    ("utilities", r"utilit|association dues|real property tax|insurance|taxes",
     "This says who pays for utilities, taxes and insurance."),
    ("use", r"use of the|permitted use|purpose of",
     "This limits what the property or service may be used for."),
    ("payment", r"\brental?\b|payment|fees?\b|price|compensation|salary|wage|invoice|premium|contribution",
     "This covers how much is paid and when."),
    ("term", r"lease period|term of|renewal|duration|expir",
     "This sets how long the contract runs and what happens when that period ends."),
    ("termination", r"termination|surrender|cancellation",
     "This explains what each side must do when the contract ends."),
    ("force_majeure", r"fortuitous|force majeure",
     "This says what happens if something no one can control, such as a fire or a storm, damages the property or prevents its use."),
    ("confidentiality", r"confidential|non-disclosure",
     "This is about keeping information private."),
    ("scope", r"scope of work|deliverable|services",
     "This describes the work or services to be provided."),
    ("coverage", r"coverage|benefit|exclusion|deductible",
     "This explains what the plan covers, what it does not, and any limits."),
    ("definitions", r"definition|interpretation",
     "This explains how certain words in the contract are defined."),
]
_TOPICS = [(k, re.compile(rx), m) for k, rx, m in _TOPICS]

_SHOW_AMOUNTS = {"payment", "utilities", "improvements"}
_SHOW_PERIODS = {"term", "termination", "notices", "inspection", "payment"}


def _clean(text: str) -> str:
    text = _MARKERS.sub(" ", text or "")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    return re.sub(r"\s+", " ", text).strip()


def _title_from(text: str) -> str:
    had_numeral = bool(_NUMERAL.match(text))
    rest = _NUMERAL.sub("", text, count=1)
    m = _LEAD_CAPS.match(rest)
    if not m:
        return ""
    cand = m.group(1).strip(" ,.-")
    if len(cand.split()) < 2 and not had_numeral:
        return ""
    return cand.title()


def describe_clause(clause: dict, signals: dict = None):
    """Returns (title, plain_meaning, topic_key)."""
    signals = signals or {}
    text = _clean(clause.get("clause_text", ""))

    parent = _clean(clause.get("parent_heading") or "")
    title = _title_from(parent) if parent else ""
    title = title or _title_from(text)

    # Very short fragments with no heading are not summarized (avoids wrong guesses)
    if not title and len(text.split()) < 10:
        return title, FALLBACK, "unknown"

    # Pass 1: the heading decides the topic. Pass 2: only if the heading matches
    # nothing, the first words of the clause.
    for haystack in (title.lower(), text[:150].lower()):
        if not haystack:
            continue
        for key, rx, meaning in _TOPICS:
            if rx.search(haystack):
                extra = ""
                if key in _SHOW_AMOUNTS and signals.get("monetary_amounts"):
                    extra += " Amounts mentioned: " + ", ".join(signals["monetary_amounts"][:3]) + "."
                if key in _SHOW_PERIODS and signals.get("time_periods"):
                    extra += " Time periods mentioned: " + ", ".join(signals["time_periods"][:3]) + "."
                return title, meaning + extra, key
    return title, FALLBACK, "unknown"