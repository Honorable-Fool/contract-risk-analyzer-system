import { useState, memo, Component } from "react";
import { useLang } from "../i18n";
import { trCriText, trEscalationSummary, trReferral, trClusterSummary } from "../i18nResults";

const SEVERITY_META = {
  HIGH: { color: "#C84040", bg: "#FFF0F0", border: "#F5C0C0" },
  MEDIUM: { color: "#B06010", bg: "#FFF8F0", border: "#F5DFB0" },
  LOW: { color: "#907010", bg: "#FFFDF0", border: "#EDE8B0" },
  NOT_FLAGGED: { color: "#777", bg: "#F8F8F8", border: "#E0E0E0" },
};

const CRI_META = {
  "LOW RISK": { color: "#2A7A2A", bg: "#F0FAF0", border: "#A8D8A8" },
  "MODERATE RISK": { color: "#B06010", bg: "#FFF8F0", border: "#F5DFB0" },
  "HIGH RISK": { color: "#C84040", bg: "#FFF0F0", border: "#F5C0C0" },
  "CRITICAL RISK": { color: "#8B0000", bg: "#FFF0F0", border: "#C84040" },
};

// Picks the Tagalog text when TL is on and a Tagalog version exists, otherwise the English one.
function pick(lang, english, tagalog) {
  return lang === "tl" && tagalog ? tagalog : english;
}

// ─── Error Boundary ──────────────────────────────────────────────────────────
class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: "" };
  }
  static getDerivedStateFromError(err) {
    return { hasError: true, message: err?.message || "Unknown error" };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="error-box" style={{ margin: "2rem auto", maxWidth: 600 }}>
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
            <circle cx="8" cy="8" r="7" stroke="#C84040" strokeWidth="1.5" />
            <path d="M8 5v4M8 10.5v.5" stroke="#C84040" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
          <p>Something went wrong rendering the results: {this.state.message}</p>
        </div>
      );
    }
    return this.props.children;
  }
}

// ─── CRI Gauge ───────────────────────────────────────────────────────────────
const CRIGauge = memo(function CRIGauge({ score, band }) {
  const { t } = useLang();
  const meta = CRI_META[band] || CRI_META["LOW RISK"];
  const pct = Math.min(100, Math.max(0, score || 0));
  const barColor = pct >= 71 ? "#8B0000" : pct >= 46 ? "#C84040" : pct >= 21 ? "#B06010" : "#2A7A2A";

  return (
    <div className="cri-gauge" style={{ borderColor: meta.border, background: meta.bg }}>
      <div className="cri-header">
        <span className="cri-band" style={{ color: meta.color }}>{CRI_META[band] ? t(`res.band.${band}`) : band}</span>
        <span className="cri-score" style={{ color: meta.color }}>{score}</span>
      </div>
      <div className="cri-bar-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={t("res.riskScore", { pct })}>
        <div className="cri-bar-fill" style={{ width: `${pct}%`, background: barColor }} />
        {[21, 46, 71].map(m => <div key={m} className="cri-marker" style={{ left: `${m}%` }} />)}
      </div>
      <div className="cri-ticks" aria-hidden="true">
        <span>{t("res.tick.low")}</span><span>{t("res.tick.moderate")}</span><span>{t("res.tick.high")}</span><span>{t("res.tick.critical")}</span>
      </div>
    </div>
  );
});

// ─── Stat Card ───────────────────────────────────────────────────────────────
function StatCard({ label, value, color }) {
  return (
    <div className="stat-card">
      <span className="stat-value" style={{ color }}>{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}

// ─── Clause Card ─────────────────────────────────────────────────────────────
function ClauseCard({ clause, index }) {
  const { lang, t } = useLang();
  const [open, setOpen] = useState(false);
  const sev = clause.severity || "NOT_FLAGGED";
  const meta = SEVERITY_META[sev] || SEVERITY_META.NOT_FLAGGED;
  const tl = clause.tl || {};

  return (
    <div className="clause-card" style={{ borderLeftColor: meta.color }}>
      <div
        className="clause-header"
        onClick={() => setOpen(o => !o)}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setOpen(o => !o)}
        tabIndex={0}
        role="button"
        aria-expanded={open}
        aria-controls={`clause-body-${index}`}
      >
        <div className="clause-header-left">
          <span className="clause-num">#{index + 1}</span>
          <span className="clause-badge" style={{ background: meta.bg, color: meta.color, borderColor: meta.border }}>
            {t(`res.sev.${SEVERITY_META[sev] ? sev : "NOT_FLAGGED"}`)}
          </span>
          <span className="clause-category">
            {pick(lang, clause.plain_category_label || clause.predicted_category, tl.label)}
          </span>
          {clause.clause_title && <span className="clause-page">· {clause.clause_title}</span>}
        </div>
        <div className="clause-header-right">
          {clause.page_number && <span className="clause-page">{t("res.page", { n: clause.page_number })}</span>}
          <span className="clause-confidence">
            {clause.detection === "rule"
              ? t("res.ruleMatch")
              : t("res.conf", { n: Math.round((clause.confidence_score || 0) * 100) })}
          </span>
          <svg
            className={`clause-chevron${open ? " open" : ""}`}
            width="16" height="16" viewBox="0 0 16 16" fill="none"
            aria-hidden="true"
          >
            <path d="M4 6l4 4 4-4" stroke="#888" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
        </div>
      </div>

      {open && (
        <div id={`clause-body-${index}`} className="clause-body">
          {clause.plain_summary && (
            <div className="clause-section">
              <p className="clause-section-title">{t("res.sec.meaning")}</p>
              <p className="clause-text">{pick(lang, clause.plain_summary, tl.summary)}</p>
            </div>
          )}
          {clause.risk_explanation && (
            <div className="clause-section">
              <p className="clause-section-title">{t("res.sec.why")}</p>
              <p className="clause-text">{pick(lang, clause.risk_explanation, tl.explanation)}</p>
            </div>
          )}
          {clause.context_note && (
            <div className="clause-context-note">
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
                <circle cx="7" cy="7" r="6" stroke="#3B5BDB" strokeWidth="1.5" />
                <path d="M7 6v4M7 4.5v.5" stroke="#3B5BDB" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
              <p>{clause.context_note}</p>
            </div>
          )}
          {clause.compound_risk_note && (
            <div className="clause-compound-note">
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
                <path d="M7 2L12 11H2L7 2z" stroke="#C84040" strokeWidth="1.5" strokeLinejoin="round" />
                <path d="M7 6v3M7 10.5v.5" stroke="#C84040" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
              <p>{clause.compound_risk_note}</p>
            </div>
          )}
          {clause.negotiation_tip && (
            <div className="clause-section">
              <p className="clause-section-title">{t("res.sec.negotiate")}</p>
              <p className="clause-text">{pick(lang, clause.negotiation_tip, tl.tip)}</p>
            </div>
          )}
          {clause.what_to_look_for?.length > 0 && (
            <div className="clause-section">
              <p className="clause-section-title">{t("res.sec.phrases")}</p>
              <div className="clause-tags">
                {clause.what_to_look_for.slice(0, 8).map((p, i) => (
                  <span key={i} className="clause-tag">{p}</span>
                ))}
              </div>
            </div>
          )}
          {clause.recommended_action && (
            <div className="clause-action" style={{ borderColor: meta.border, background: meta.bg }}>
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
                <circle cx="7" cy="7" r="6" stroke={meta.color} strokeWidth="1.5" />
                <path d="M7 4v4M7 9.5v.5" stroke={meta.color} strokeWidth="1.5" strokeLinecap="round" />
              </svg>
              <p style={{ color: meta.color }}>{pick(lang, clause.recommended_action, tl.action)}</p>
            </div>
          )}
          <div className="clause-raw">
            <p className="clause-section-title">{t("res.sec.text")}</p>
            <blockquote className="clause-quote">
              {clause.annotated_clause_text || clause.clause_text}
            </blockquote>
          </div>
        </div>
      )}
    </div>
  );
}

// ─── Escalation Banner ───────────────────────────────────────────────────────
const EscalationBanner = memo(function EscalationBanner({ escalation }) {
  const { lang, t } = useLang();
  if (!escalation?.escalation) return null;
  const colors = {
    CRITICAL: { bg: "#FFF0F0", border: "#C84040", color: "#8B0000", icon: "🚨" },
    WARNING: { bg: "#FFF8F0", border: "#E08C3A", color: "#B06010", icon: "⚠️" },
    ADVISORY: { bg: "#FFFFF0", border: "#C8A020", color: "#806010", icon: "📋" },
  };
  const level = colors[escalation.escalation_level] ? escalation.escalation_level : "WARNING";
  const c = colors[level];
  return (
    <div className="escalation-banner" style={{ background: c.bg, borderColor: c.border }} role="alert">
      <div className="escalation-header">
        <span className="escalation-icon" aria-hidden="true">{c.icon}</span>
        <div>
          <p className="escalation-level" style={{ color: c.color }}>{t(`res.esc.${level}`)}</p>
          <p className="escalation-summary" style={{ color: c.color }}>
            {trEscalationSummary(lang, escalation.escalation_summary)}
          </p>
        </div>
      </div>
      {escalation.referral && (
        <p className="escalation-referral"><strong>{t("res.esc.resource")}</strong> {trReferral(lang, escalation.referral)}</p>
      )}
    </div>
  );
});

// ─── Not-flagged clause card (plain-language explanation, no risk wording) ───
function NotFlaggedCard({ clause }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);

  return (
    <div className="clause-card" style={{ borderLeftColor: "#BBBBBB" }}>
      <div
        className="clause-header"
        onClick={() => setOpen(o => !o)}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setOpen(o => !o)}
        tabIndex={0}
        role="button"
        aria-expanded={open}
      >
        <div className="clause-header-left">
          <span className="clause-num">{clause.clause_id}</span>
          <span className="clause-badge" style={{ background: "#F8F8F8", color: "#777", borderColor: "#E0E0E0" }}>
            {t("res.noPattern")}
          </span>
          <span className="clause-category">{clause.clause_title || t("res.clause")}</span>
        </div>
        <div className="clause-header-right">
          {clause.page_number && <span className="clause-page">{t("res.page", { n: clause.page_number })}</span>}
          <svg
            className={`clause-chevron${open ? " open" : ""}`}
            width="16" height="16" viewBox="0 0 16 16" fill="none"
            aria-hidden="true"
          >
            <path d="M4 6l4 4 4-4" stroke="#888" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
        </div>
      </div>

      {open && (
        <div className="clause-body">
          {clause.plain_summary && (
            <div className="clause-section">
              <p className="clause-section-title">{t("res.plainWords")}</p>
              <p className="clause-text">{clause.plain_summary}</p>
            </div>
          )}
          {clause.verifier_note && (
            <div className="clause-context-note">
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
                <circle cx="7" cy="7" r="6" stroke="#3B5BDB" strokeWidth="1.5" />
                <path d="M7 6v4M7 4.5v.5" stroke="#3B5BDB" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
              <p>{clause.verifier_note}</p>
            </div>
          )}
          {clause.no_risk_note && (
            <p className="clause-text" style={{ fontStyle: "italic" }}>{clause.no_risk_note}</p>
          )}
          {clause.clause_text && (
            <div className="clause-raw">
              <p className="clause-section-title">{t("res.sec.text")}</p>
              <blockquote className="clause-quote">{clause.clause_text}</blockquote>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ─── Results view (everything shown for one analyzed contract) ───────────────
export default function ResultsView({ report, filename }) {
  const { lang, t } = useLang();
  const [activeTab, setActiveTab] = useState("flagged");

  // Safe destructuring with fallbacks to prevent runtime errors on partial responses
  const flagged = report?.flagged_clauses || [];
  const stats = report?.document_stats || {};
  const riskIndex = report?.risk_index || {};
  const severityD = report?.severity_distribution || {};
  const clusters = report?.cluster_explanations || [];
  const timings = report?.analysis_metadata?.pipeline_timings || {};
  const totalTime = typeof timings.total === "number" ? timings.total : null;

  return (
    <ErrorBoundary>
      <div className="results">
        {/* File bar */}
        <div className="file-bar">
          <div className="file-bar-left">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path d="M3 2h7l3 3v9a1 1 0 01-1 1H3a1 1 0 01-1-1V3a1 1 0 011-1z" stroke="#3B5BDB" strokeWidth="1.5" />
              <path d="M10 2v3h3" stroke="#3B5BDB" strokeWidth="1.5" />
            </svg>
            <span className="file-name">{filename}</span>
            <span className="file-meta">
              {stats.word_count?.toLocaleString()} {t("res.words")} ·&nbsp;
              {stats.total_clauses} {t("res.clauses")} ·&nbsp;
              {report.format?.toUpperCase()}
              {report.document_stats?.source === "ocr" ? " (OCR)" : ""}
            </span>
          </div>
          {totalTime !== null && (
            <span className="file-timing">⏱ {totalTime.toFixed(2)}s</span>
          )}
        </div>

        {/* CRI + Stats */}
        <div className="summary-row">
          <div className="cri-section">
            <p className="section-label">{t("res.criTitle")}</p>
            <CRIGauge score={riskIndex.cri_score} band={riskIndex.cri_band} />
            <p className="cri-interp">{trCriText(lang, riskIndex.cri_band, riskIndex.cri_interpretation)}</p>
          </div>
          <div className="stats-grid">
            <StatCard label={t("res.stat.total")} value={stats.total_clauses} color="#333" />
            <StatCard label={t("res.stat.flagged")} value={stats.total_flagged} color="#C84040" />
            <StatCard label={t("res.stat.high")} value={severityD.HIGH ?? 0} color="#C84040" />
            <StatCard label={t("res.stat.moderate")} value={severityD.MEDIUM ?? 0} color="#B06010" />
            <StatCard label={t("res.stat.flaggedPct")} value={`${Math.round((stats.flagged_ratio ?? 0) * 100)}%`} color="#555" />
            <StatCard label={t("res.stat.time")} value={totalTime !== null ? `${totalTime.toFixed(1)}s` : "—"} color="#555" />
          </div>
        </div>

        <EscalationBanner escalation={report.escalation} />

        {clusters.length > 0 && (
          <div className="clusters-section">
            <p className="section-label">{t("res.cluster.title")}</p>
            {clusters.map((c, i) => (
              <div key={i} className="cluster-warning" role="alert">
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                  <path d="M8 2L14 13H2L8 2z" stroke="#C84040" strokeWidth="1.5" strokeLinejoin="round" />
                  <path d="M8 7v3M8 11.5v.5" stroke="#C84040" strokeWidth="1.5" strokeLinecap="round" />
                </svg>
                <p>{trClusterSummary(lang, c.cluster_summary)}</p>
              </div>
            ))}
          </div>
        )}

        {report.risk_highlights?.length > 0 && (
          <div className="highlights-section">
            <p className="section-label">{t("res.highlights")}</p>
            <div className="highlights-row">
              {report.risk_highlights.map((h, i) => {
                const meta = SEVERITY_META[h.severity] || SEVERITY_META.NOT_FLAGGED;
                // the highlight is a trimmed copy; the full clause carries the Tagalog text
                const full = flagged.find(c => c.clause_id === h.clause_id);
                const tl = full?.tl || {};
                return (
                  <div key={i} className="highlight-card" style={{ borderColor: meta.border, background: meta.bg }}>
                    <span className="highlight-badge" style={{ color: meta.color }}>
                      {t(`res.sev.${SEVERITY_META[h.severity] ? h.severity : "NOT_FLAGGED"}`)}
                    </span>
                    <p className="highlight-category">{pick(lang, h.plain_category_label, tl.label)}</p>
                    <p className="highlight-summary">{pick(lang, h.plain_summary, tl.summary)}</p>
                    {h.page_number && <span className="highlight-page">{t("res.page", { n: h.page_number })}</span>}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Clause list */}
        <div className="clauses-section">
          <div className="clauses-tabs" role="tablist">
            <button
              className={`tab${activeTab === "flagged" ? " active" : ""}`}
              onClick={() => setActiveTab("flagged")}
              role="tab"
              aria-selected={activeTab === "flagged"}
            >
              {t("res.tab.flagged")} <span className="tab-count">{flagged.length}</span>
            </button>
            <button
              className={`tab${activeTab === "clean" ? " active" : ""}`}
              onClick={() => setActiveTab("clean")}
              role="tab"
              aria-selected={activeTab === "clean"}
            >
              {t("res.tab.clean")} <span className="tab-count">{report.not_flagged_summary?.count || 0}</span>
            </button>
          </div>

          {activeTab === "flagged" && (
            <div className="clauses-list" role="tabpanel">
              {flagged.length === 0 ? (
                <div className="empty-state">
                  <span style={{ fontSize: 36 }} aria-hidden="true">✅</span>
                  <p>{t("res.empty")}</p>
                </div>
              ) : (
                flagged.map((c, i) => <ClauseCard key={c.clause_id ?? i} clause={c} index={i} />)
              )}
            </div>
          )}

          {activeTab === "clean" && (
            <div className="not-flagged-list" role="tabpanel">
              <div className="not-flagged-info">
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                  <circle cx="8" cy="8" r="7" stroke="#2A7A2A" strokeWidth="1.5" />
                  <path d="M5 8l2 2 4-4" stroke="#2A7A2A" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
                <p>
                  <strong>{report.not_flagged_summary?.count}</strong> {t("res.cleanInfo")}
                </p>
              </div>
              {(report.not_flagged_summary?.clauses || []).length > 0 ? (
                <div className="clauses-list">
                  {report.not_flagged_summary.clauses.map(c => (
                    <NotFlaggedCard key={c.clause_id} clause={c} />
                  ))}
                </div>
              ) : (
                <div className="not-flagged-ids">
                  {(report.not_flagged_summary?.clause_ids || []).map(id => (
                    <span key={id} className="not-flagged-chip">{id}</span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Thesis benchmark data */}
        <details className="timings-details">
          <summary>{t("res.timings")}</summary>
          <div className="timings-grid">
            {Object.entries(timings).map(([k, v]) => (
              <div key={k} className="timing-row">
                <span className="timing-label">{k}</span>
                <div className="timing-bar-track">
                  <div
                    className="timing-bar-fill"
                    style={{
                      width: `${Math.min(100, ((typeof v === "number" ? v : 0) / (timings.total || 1)) * 100)}%`
                    }}
                  />
                </div>
                <span className="timing-val">{typeof v === "number" ? v.toFixed(4) : "—"}s</span>
              </div>
            ))}
          </div>
        </details>
      </div>
    </ErrorBoundary>
  );
}