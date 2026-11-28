"""
tagalog.py — Tagalog versions of the explanation text (draft, needs native review)
Contract Risk Analyzer System
backend/modules/tagalog.py

Only the parts a non-lawyer needs to understand are translated: the category
label, the plain meaning, the "why this is risky" sentence, the negotiation tip
and the recommended action. The contract's own wording is never translated.

If any sentence cannot be matched, that field is left out and the frontend
shows the English text instead (no half-translated sentences).
"""

import re
import logging

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Fixed strings: English -> Tagalog (exact match)
# ---------------------------------------------------------------------------

LABELS = {
    # rule layer
    "Interest and Collection Costs":           "Interes at Gastos sa Paniningil",
    "Default Remedies":                        "Mga Gagawin Nila Kapag Nagkulang Ka",
    "Waiver of Your Claims":                   "Pagsuko ng Karapatan Mong Maghabol",
    "One-Sided Liability Limit":               "Limitasyon ng Pananagutan na Pabor sa Isang Panig",
    "Indemnification Obligation":              "Obligasyong Sagutin ang Pagkalugi ng Iba",
    "One-Sided Change or Termination Right":   "Karapatang Magbago o Magtapos ng Kontrata (Isang Panig Lang)",
    "Non-Refundable Payment or Cost":          "Bayad na Hindi na Maibabalik",
    # model categories
    "Financial Penalty Clause":                "Multa o Parusang Pinansyal",
    "Automatic Renewal Trap":                  "Awtomatikong Pag-renew (Patibong)",
    "Liability Waiver":                        "Pagtanggi sa Pananagutan",
    "Forced Arbitration Clause":               "Sapilitang Arbitration (Hindi sa Korte)",
    "One-Sided Change Rights":                 "Karapatang Magbago ng Termino (Isang Panig Lang)",
}

SUMMARIES = {
    "This clause adds interest and collection costs on top of what you owe if you pay late.":
        "Dinadagdagan ng clause na ito ang utang mo ng interes at gastos sa paniningil kapag nahuli ka sa pagbabayad.",
    "This clause lists what the other party can do to you if you default.":
        "Nakalista rito ang mga puwedeng gawin ng kabilang panig sa iyo kapag nagkulang ka sa kontrata.",
    "This clause lets one side change the deal or end it early, with no matching right for the other side.":
        "Pinapayagan ng clause na ito ang isang panig na baguhin ang kasunduan o tapusin ito nang maaga, pero walang ganitong karapatan ang kabila.",
    "This clause protects one side from being held responsible for certain losses, but not the other side.":
        "Pinoprotektahan ng clause na ito ang isang panig laban sa pananagutan sa ilang pagkalugi, pero hindi ang kabila.",
    "This clause makes you give up a right to claim compensation or other remedies.":
        "Sinusuko mo sa clause na ito ang karapatan mong maghabol ng kabayaran o iba pang remedyo.",
    "This clause makes one party responsible for covering the other's losses and claims.":
        "Pinapasagot ng clause na ito ang isang panig sa mga pagkalugi at reklamo ng kabila.",
    "This clause says money or costs will not be returned to you.":
        "Sinasabi ng clause na ito na hindi na ibabalik sa iyo ang pera o gastusin.",
}

TIPS = {
    "Ask for a lower rate or a fixed cap, a grace period before interest starts, and for costs to be limited to reasonable, documented amounts.":
        "Humingi ng mas mababang rate o takdang limitasyon, palugit bago magsimula ang interes, at na ang mga gastos ay limitado sa makatwiran at may patunay.",
    "Ask for written notice and a cure period before any repossession, remove forcible entry and padlocking (use a court process instead), require any proceeds above what you owe to be returned, and make the remedies apply to both sides where fair.":
        "Humingi ng nakasulat na abiso at palugit para makabawi bago kunin ang ari-arian. Ipatanggal ang sapilitang pagpasok at pag-padlock (dapat sa korte dumaan). Hingin na ibalik sa iyo ang sobra sa utang mo, at gawing pantay para sa dalawang panig ang mga karapatang ito.",
    "Ask for the right to be mutual, a longer written notice period (at least 30 to 60 days), a right to exit without penalty if you disagree with a change, and a refund of unused prepaid amounts.":
        "Humingi na pareho ang karapatan ng dalawang panig, mas mahabang nakasulat na abiso (hindi bababa sa 30 hanggang 60 araw), karapatang umalis nang walang multa kung hindi ka sang-ayon sa pagbabago, at refund ng hindi nagamit na bayad.",
    "Ask for the limit to apply to both sides, carve out fraud, gross negligence and wilful misconduct, and replace the blanket exclusion with a reasonable cap on liability.":
        "Humingi na pareho ang limitasyon para sa dalawang panig, na hindi sakop nito ang panloloko, matinding kapabayaan at sinadyang paglabag, at palitan ang buong pagtanggi ng makatwirang takdang limitasyon sa pananagutan.",
    "Ask to remove or narrow the waiver, make sure it does not apply when the other side is at fault or breaches the contract, and keep your right to recover amounts already paid.":
        "Hilingin na alisin o paliitin ang pagsuko na ito, siguraduhing hindi ito umiiral kapag may kasalanan o lumabag sa kontrata ang kabila, at panatilihin ang karapatan mong bawiin ang mga nabayad na.",
    "Ask for the indemnity to cover only losses you actually cause, to be capped at a fixed amount, to exclude the other party's own negligence, and to be mutual where fair.":
        "Humingi na ang sasagutin mo lang ay ang pagkalugi na ikaw talaga ang may gawa, na may takdang pinakamataas na halaga, hindi kasama ang sariling kapabayaan ng kabila, at pareho para sa dalawang panig kung makatarungan.",
    "Ask for a partial refund if the other side ends the arrangement early or fails to deliver, or for the amount to be paid in stages tied to what you actually receive.":
        "Humingi ng bahagyang refund kung tapusin ng kabila ang kasunduan nang maaga o hindi tumupad, o hatiin ang bayad sa yugto-yugto ayon sa talagang natatanggap mo.",
}

ACTIONS = {
    "Do not sign this contract without consulting a lawyer about this clause.":
        "Huwag pumirma sa kontratang ito nang hindi muna kumokonsulta sa abogado tungkol sa clause na ito.",
    "Ask the other party to clarify or negotiate this clause before signing.":
        "Hilingin sa kabilang panig na linawin o pag-usapan ang clause na ito bago pumirma.",
    "Be aware of this clause and ensure you understand its implications before signing.":
        "Alamin ang clause na ito at siguraduhing naiintindihan mo ang epekto nito bago pumirma.",
}

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

_UNIT = {"month": "buwan", "year": "taon", "annum": "taon", "day": "araw", "week": "linggo"}
_PARTY = {"lessor": "Lessor (nagpapaupa)", "lessee": "Lessee (umuupa)"}


def _who(name: str) -> str:
    """'The other party' / 'One party' / 'Lessor' -> Tagalog, without the leading 'ang'."""
    n = name.strip()
    low = n.lower()
    if low == "the other party":
        return "kabilang panig"
    if low == "one party":
        return "isang panig"
    return _PARTY.get(low, n)


def _ang(name: str) -> str:
    return "Ang " + _who(name)


def _owner(name: str) -> str:
    """Possessive: 'ng kabilang panig' / 'ng Lessor (nagpapaupa)'."""
    return "ng " + _who(name)


def _split_sentences(text: str) -> list:
    return [s for s in re.split(r"(?<=\.)\s+(?=[A-Z\"])", text.strip()) if s]


# ---------------------------------------------------------------------------
# Sentence translators for the rule layer's "Why this is risky" text
# Each one returns the Tagalog sentence, or None if the sentence is not its own.
# ---------------------------------------------------------------------------

def _s_interest_rate(s):
    m = re.fullmatch(
        r"Unpaid amounts accrue interest at ([\d.]+)% per (\w+), which is about ([\d.]+)% a year as simple interest\.", s)
    if not m or m.group(2) not in _UNIT:
        return None
    return (f"Tumataas ang interes sa hindi nabayarang halaga ng {m.group(1)}% kada {_UNIT[m.group(2)]}, "
            f"o humigit-kumulang {m.group(3)}% kada taon (simple interest).")


def _s_interest_fraction(s):
    m = re.fullmatch(
        r"Interest is charged for any part of a (\w+), so even a short delay is billed as a full (\w+)\.", s)
    if not m or m.group(1) not in _UNIT:
        return None
    u = _UNIT[m.group(1)]
    return f"Sinisingil ang interes kahit sa bahagi lang ng isang {u}, kaya kahit maikling pagkaantala ay sisingilin bilang buong {u}."


def _s_fixed(english, tagalog):
    def fn(s):
        return tagalog if s == english else None
    return fn


_REMEDY_PHRASES = [
    ("take the property back immediately and re-let it", "bawiin agad ang property at paupahan ito sa iba"),
    ("enter by force and padlock the unit",              "pumasok nang sapilitan at i-padlock ang unit"),
    ("take your belongings and sell them to cover what you owe", "kunin ang mga gamit mo at ibenta ang mga ito para mabayaran ang utang mo"),
    ("act without prior notice, demand or a court order", "kumilos nang walang paunang abiso, singil o utos ng korte"),
    ("do all this without being liable for the consequences", "gawin ang lahat ng ito nang hindi mananagot sa mga mangyayari"),
]


def _s_remedies(s):
    if not s.startswith("If you default, the other party may "):
        return None
    body = s[len("If you default, the other party may "):].rstrip(".")
    found = []
    for en, tl in _REMEDY_PHRASES:
        pos = body.find(en)
        if pos != -1:
            found.append((pos, tl))
    if not found:
        return None
    found.sort()
    items = [tl for _, tl in found]
    joined = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " at " + items[-1]
    return "Kapag nagkulang ka sa kontrata, maaaring ang kabilang panig ay " + joined + "."


def _s_indemnity(s):
    m = re.fullmatch(r"One party agrees to cover (?:(.+?)'s|the other party's) losses and claims(?:, including \"(.*)\")?\.", s)
    if not m:
        return None
    who, scope = m.group(1), m.group(2)
    target = _who(who) if who else "kabilang panig"
    out = f"Pumapayag ang isang panig na sagutin ang mga pagkalugi at reklamo ng {target}"
    if scope:
        out += f', kasama ang (orihinal na teksto sa Ingles): "{scope}"'
    return out + "."


def _s_indemnity_broad(s):
    if s == 'The wording is broad ("any and all") and no cap on the amount is stated.':
        return 'Malawak ang pagkakasulat ("any and all" o lahat-lahat) at walang nakasaad na limitasyon sa halaga.'
    return None


def _s_rights_terminate(s):
    m = re.fullmatch(
        r"(.+?) can end the agreement early( for any reason)?(?:, with (\d+) days' notice)?"
        r"(, and without being liable to the other side)?\.", s)
    if not m:
        return None
    out = f"{_ang(m.group(1))} ay maaaring tapusin nang maaga ang kasunduan"
    if m.group(2):
        out += " sa anumang dahilan"
    if m.group(3):
        out += f", na may abiso na {m.group(3)} araw"
    if m.group(4):
        out += ", at hindi mananagot sa kabilang panig"
    return out + "."


def _s_rights_change(s):
    m = re.fullmatch(
        r"(.+?) can change or discontinue terms or services (at its own discretion|on its own)(, without liability)?\.", s)
    if not m:
        return None
    how = "ayon sa sarili nitong pasya" if m.group(2).startswith("at") else "nang mag-isa"
    out = f"{_ang(m.group(1))} ay maaaring baguhin o itigil ang mga termino o serbisyo {how}"
    if m.group(3):
        out += ", nang walang pananagutan"
    return out + "."


def _s_rights_notice(s):
    m = re.fullmatch(r"It must give (\d+) days' written notice before changes take effect\.", s)
    if m:
        return f"Kailangan itong magbigay ng nakasulat na abiso na {m.group(1)} araw bago ipatupad ang pagbabago."
    return None


def _s_liability(s):
    m = re.fullmatch(
        r"(.+?) says it cannot be held liable for indirect or consequential losses such as lost revenue, "
        r"profit or opportunity, whatever the legal theory\.", s)
    if not m:
        return None
    return (f"Sinasabi {_owner(m.group(1))} na hindi ito mananagot sa hindi direktang pagkalugi, gaya ng "
            "nawalang kita, tubo o oportunidad, anuman ang legal na batayan.")


_WAIVE_WHAT = {
    "compensation": "kabayaran", "damages": "danyos", "refund": "refund",
    "any claims": "anumang paghahabol",
}


def _s_claim_waiver(s):
    m = re.fullmatch(r"(.+?) gives up the right to claim (.+?)( if the agreement is terminated)?\.", s)
    if not m:
        return None
    what = m.group(2)
    what_tl = _WAIVE_WHAT.get(what) or ("bayad-pinsala (indemnification)" if what.startswith("indemnif") else None)
    if what_tl is None:
        return None
    ctx = " kapag natapos ang kasunduan" if m.group(3) else ""
    return f"Isinusuko {_owner(m.group(1))} ang karapatang maghabol ng {what_tl}{ctx}."


def _s_claim_exception(s):
    m = re.fullmatch(r"The only exception stated: (.+)\.", s)
    if m:
        return f'Ang tanging eksepsyon na nakasaad (orihinal na teksto sa Ingles): "{m.group(1)}".'
    return None


def _s_nonref(s):
    m = re.fullmatch(r"A payment of (.+?) is non-refundable, even if the arrangement ends early\.", s)
    if m:
        return f"Ang bayad na {m.group(1)} ay hindi na maibabalik, kahit matapos nang maaga ang kasunduan."
    return None


_SENTENCE_TRANSLATORS = [
    _s_interest_rate,
    _s_interest_fraction,
    _s_fixed("The clause does not say whether the interest is compounded.",
             "Hindi nakasaad sa clause kung compound ang interes (interes sa interes)."),
    _s_fixed("Unpaid amounts accrue interest, but this clause does not state the rate.",
             "Tumataas ang interes sa hindi nabayarang halaga, pero hindi nakasaad sa clause kung magkano ang rate."),
    _s_fixed("You may also have to pay collection or eviction costs and attorney's fees.",
             "Maaari ka ring pagbayarin ng gastos sa paniningil o pagpapalayas at bayad sa abogado."),
    _s_remedies,
    _s_indemnity,
    _s_indemnity_broad,
    _s_rights_terminate,
    _s_rights_change,
    _s_rights_notice,
    _s_fixed("It only has to make \"commercially reasonable efforts\" to notify you.",
             "Kailangan lang nitong gumawa ng \"commercially reasonable efforts\" para ipaalam sa iyo."),
    _s_fixed("The clause does not require advance notice.",
             "Walang nakasaad na kailangang magbigay ng paunang abiso."),
    _s_fixed("This clause gives that right to one side only.",
             "Isang panig lang ang may ganitong karapatan sa clause na ito."),
    _s_fixed("This protects only one side.",
             "Isang panig lang ang protektado nito."),
    _s_liability,
    _s_claim_waiver,
    _s_claim_exception,
    _s_nonref,
    _s_fixed("The clause says a payment or cost will not be refunded, even if the arrangement ends.",
             "Sinasabi ng clause na ang isang bayad o gastos ay hindi ibabalik, kahit matapos ang kasunduan."),
]


def translate_explanation(text):
    """Translate a rule-layer 'Why this is risky' text. Returns None if any sentence is unknown."""
    if not text:
        return None
    out = []
    for sentence in _split_sentences(text):
        for fn in _SENTENCE_TRANSLATORS:
            result = fn(sentence)
            if result:
                out.append(result)
                break
        else:
            logger.info("Tagalog: no translation for sentence: %s", sentence[:80])
            return None
    return " ".join(out)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def tagalog_for_clause(clause: dict) -> dict:
    """
    Build the Tagalog fields for one explained clause.
    Returns a dict with any of: label, summary, explanation, tip, action.
    Missing keys mean "no Tagalog yet": the frontend shows English for them.
    """
    tl = {}

    label = LABELS.get(clause.get("plain_category_label"))
    if label:
        tl["label"] = label

    summary = SUMMARIES.get(clause.get("plain_summary"))
    if summary:
        tl["summary"] = summary

    tip = TIPS.get(clause.get("negotiation_tip"))
    if tip:
        tl["tip"] = tip

    action = ACTIONS.get(clause.get("recommended_action"))
    if action:
        tl["action"] = action

    # The explanation sentence only has a Tagalog version for rule-layer findings
    if clause.get("detection") == "rule":
        explanation = translate_explanation(clause.get("risk_explanation"))
        if explanation:
            tl["explanation"] = explanation

    return tl


def attach_tagalog(clause: dict) -> dict:
    """Return the clause with a 'tl' dict added (only for flagged clauses)."""
    if clause.get("severity") in (None, "NOT_FLAGGED"):
        return clause
    try:
        tl = tagalog_for_clause(clause)
    except Exception as e:                      # translation must never break an analysis
        logger.warning("Tagalog translation skipped: %s", e)
        return clause
    return {**clause, "tl": tl} if tl else clause