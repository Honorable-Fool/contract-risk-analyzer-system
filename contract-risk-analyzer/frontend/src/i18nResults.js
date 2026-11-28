// i18nResults.js — Tagalog text for the results page (draft: needs native review)
// The contract's own wording is never translated. Anything missing here falls back to English.

export const RESULTS_EN = {
  "res.words": "words",
  "res.clauses": "clauses",
  "res.criTitle": "Contract Risk Index",
  "res.band.LOW RISK": "LOW RISK",
  "res.band.MODERATE RISK": "MODERATE RISK",
  "res.band.HIGH RISK": "HIGH RISK",
  "res.band.CRITICAL RISK": "CRITICAL RISK",
  "res.tick.low": "Low",
  "res.tick.moderate": "Moderate",
  "res.tick.high": "High",
  "res.tick.critical": "Critical",
  "res.riskScore": "Risk score {pct} out of 100",
  "res.stat.total": "Total Clauses",
  "res.stat.flagged": "Flagged",
  "res.stat.high": "High Risk",
  "res.stat.moderate": "Moderate",
  "res.stat.flaggedPct": "Flagged %",
  "res.stat.time": "Time",
  "res.sev.HIGH": "High Risk",
  "res.sev.MEDIUM": "Moderate Risk",
  "res.sev.LOW": "Low Risk",
  "res.sev.NOT_FLAGGED": "No Risk",
  "res.esc.CRITICAL": "CRITICAL ESCALATION",
  "res.esc.WARNING": "WARNING ESCALATION",
  "res.esc.ADVISORY": "ADVISORY ESCALATION",
  "res.esc.resource": "Recommended resource:",
  "res.cluster.title": "Risk Cluster Warning",
  "res.highlights": "Top Risk Highlights",
  "res.tab.flagged": "Flagged Clauses",
  "res.tab.clean": "Not Flagged",
  "res.empty": "No high-risk clauses detected in this contract.",
  "res.cleanInfo": "clauses had no risk pattern detected. Open any clause to see what it means in plain words.",
  "res.page": "Page {n}",
  "res.ruleMatch": "Rule match",
  "res.conf": "{n}% conf.",
  "res.sec.meaning": "What this clause means",
  "res.sec.why": "Why this is risky",
  "res.sec.negotiate": "How to negotiate this",
  "res.sec.phrases": "Key phrases to look for",
  "res.sec.text": "Clause text",
  "res.plainWords": "In plain words",
  "res.noPattern": "No risk pattern",
  "res.clause": "Clause",
  "res.timings": "Pipeline Timings — Thesis Benchmark Data",
};

export const RESULTS_TL = {
  "res.words": "salita",
  "res.clauses": "clause",
  "res.criTitle": "Antas ng Panganib ng Kontrata",
  "res.band.LOW RISK": "MABABANG PANGANIB",
  "res.band.MODERATE RISK": "KATAMTAMANG PANGANIB",
  "res.band.HIGH RISK": "MATAAS NA PANGANIB",
  "res.band.CRITICAL RISK": "KRITIKAL NA PANGANIB",
  "res.tick.low": "Mababa",
  "res.tick.moderate": "Katamtaman",
  "res.tick.high": "Mataas",
  "res.tick.critical": "Kritikal",
  "res.riskScore": "Marka ng panganib: {pct} sa 100",
  "res.stat.total": "Kabuuang Clause",
  "res.stat.flagged": "Na-flag",
  "res.stat.high": "Mataas na Panganib",
  "res.stat.moderate": "Katamtaman",
  "res.stat.flaggedPct": "% Na-flag",
  "res.stat.time": "Oras",
  "res.sev.HIGH": "Mataas na Panganib",
  "res.sev.MEDIUM": "Katamtamang Panganib",
  "res.sev.LOW": "Mababang Panganib",
  "res.sev.NOT_FLAGGED": "Walang Panganib",
  "res.esc.CRITICAL": "KRITIKAL NA BABALA",
  "res.esc.WARNING": "BABALA",
  "res.esc.ADVISORY": "PAALALA",
  "res.esc.resource": "Inirerekomendang puntahan:",
  "res.cluster.title": "Babala: Magkakalapit na Mapanganib na Clause",
  "res.highlights": "Pinakamapanganib na mga Clause",
  "res.tab.flagged": "Mga Na-flag na Clause",
  "res.tab.clean": "Hindi Na-flag",
  "res.empty": "Walang nakitang mapanganib na clause sa kontratang ito.",
  "res.cleanInfo": "clause ang walang nakitang panganib. Buksan ang kahit anong clause para makita ang ibig sabihin nito sa simpleng salita.",
  "res.page": "Pahina {n}",
  "res.ruleMatch": "Tugma sa patakaran",
  "res.conf": "{n}% tiwala",
  "res.sec.meaning": "Ano ang ibig sabihin nito",
  "res.sec.why": "Bakit ito delikado",
  "res.sec.negotiate": "Paano makipagnegosasyon dito",
  "res.sec.phrases": "Mga pariralang dapat hanapin",
  "res.sec.text": "Teksto ng clause (orihinal)",
  "res.plainWords": "Sa simpleng salita",
  "res.noPattern": "Walang nakitang panganib",
  "res.clause": "Clause",
  "res.timings": "Pipeline Timings — Thesis Benchmark Data",
};

// ─── Sentences that come ready-made from the backend (exact English -> Tagalog) ─────
const CRI_TEXT_TL = {
  "LOW RISK":      "Mukhang karaniwan ang kontrata. Basahin pa rin ang mga na-flag na bahagi para makita kung may epekto sa iyo.",
  "MODERATE RISK": "May ilang nakababahalang clause. Inirerekomendang ipasuri ito sa abogado.",
  "HIGH RISK":     "Maraming clause na mataas ang panganib. Huwag pumirma nang hindi muna kumokonsulta sa abogado.",
  "CRITICAL RISK": "May mapang-abuso o hindi pangkaraniwang termino ang kontrata. Mariing pinapayuhang huwag pumirma nang walang abogado.",
};

const ESC_SUMMARY_TL = {
  "Critical risk score detected — do not sign without professional legal review.":
    "Napakataas ng marka ng panganib. Huwag pumirma hangga't hindi ito nasusuri ng abogado.",
  "High-risk clause detected with uncertain model confidence — human review recommended.":
    "May mataas na panganib na clause na hindi tiyak ng sistema. Mas mabuting ipasuri ito sa tao.",
  "Document structure is outside this system's reliable range — results may be incomplete.":
    "Hindi karaniwan ang ayos ng dokumento, kaya maaaring kulang ang resulta.",
  "Multiple high-risk clauses detected in close proximity — professional review required.":
    "Maraming mapanganib na clause ang magkakalapit. Kailangan itong suriin ng propesyonal.",
  "A significant portion of this contract could not be classified reliably — review advised.":
    "Malaking bahagi ng kontrata ang hindi natiyak ng sistema. Mas mabuting ipasuri ito.",
};

const REFERRAL_TL = {
  "a DOLE regional office or a licensed labor lawyer":
    "isang regional office ng DOLE o lisensyadong abogado sa paggawa",
  "a tenant rights organization or the Housing and Land Use Regulatory Board (HLURB)":
    "isang organisasyon para sa karapatan ng mga umuupa o ang Housing and Land Use Regulatory Board (HLURB)",
  "a licensed lawyer or the Integrated Bar of the Philippines (IBP) legal aid office":
    "isang lisensyadong abogado o ang legal aid office ng Integrated Bar of the Philippines (IBP)",
  "the POEA office or a licensed OFW legal assistance center":
    "ang tanggapan ng POEA o isang lisensyadong sentro ng legal na tulong para sa OFW",
  "the Insurance Commission of the Philippines (IC) at www.insurance.gov.ph or your HMO's member services hotline":
    "ang Insurance Commission of the Philippines (IC) sa www.insurance.gov.ph o ang member services hotline ng HMO mo",
  "the PhilHealth member portal at www.philhealth.gov.ph or your nearest PhilHealth branch":
    "ang PhilHealth member portal sa www.philhealth.gov.ph o ang pinakamalapit na sangay ng PhilHealth",
  "the SSS member portal at www.sss.gov.ph or your nearest SSS branch":
    "ang SSS member portal sa www.sss.gov.ph o ang pinakamalapit na sangay ng SSS",
  "the Pag-IBIG Fund portal at www.pagibig.gov.ph or your nearest Pag-IBIG branch":
    "ang Pag-IBIG Fund portal sa www.pagibig.gov.ph o ang pinakamalapit na sangay ng Pag-IBIG",
  "a licensed lawyer or your nearest IBP legal aid chapter":
    "isang lisensyadong abogado o ang pinakamalapit na IBP legal aid chapter",
};

function exact(lang, map, text) {
  if (lang !== "tl" || !text) return text;
  return map[text.trim()] || text;
}

export const trCriText = (lang, band, text) =>
  lang === "tl" && CRI_TEXT_TL[band] ? CRI_TEXT_TL[band] : text;

export const trEscalationSummary = (lang, text) => exact(lang, ESC_SUMMARY_TL, text);
export const trReferral = (lang, text) => exact(lang, REFERRAL_TL, text);

// "A concentration of 5 high-risk clauses was detected in close proximity on page 6. ..."
export function trClusterSummary(lang, text) {
  if (lang !== "tl" || !text) return text;
  const m = text.match(
    /^A concentration of (\d+) high-risk clauses was detected in close proximity(?: on page (\d+)| across pages ([\d, ]+))?\./
  );
  if (!m) return text;
  const where = m[2] ? ` sa pahina ${m[2]}` : m[3] ? ` sa mga pahina ${m[3].trim()}` : "";
  return (
    `May ${m[1]} na mapanganib na clause na magkakalapit${where}. ` +
    "Karaniwang paraan ito sa mga kontratang gustong itago ang mga di-pabor na termino: " +
    "pinagsasama-sama ang mga mapanganib na clause sa iisang bahagi. " +
    "Basahin nang mabuti ang bahaging ito bago pumirma."
  );
}