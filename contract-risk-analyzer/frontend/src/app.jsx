import { useState, useCallback, memo } from "react";
import axios from "axios";
import "./App.css";

// ─── API base: empty string so Vite proxy handles /analyze, /health, etc. ───
const API_BASE = "";

const MAX_FILE_SIZE_MB = 10;
const ALLOWED_TYPES = ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"];
const ALLOWED_EXTS  = [".pdf", ".docx"];

const SEVERITY_META = {
  HIGH:        { color: "#C84040", bg: "#FFF0F0", border: "#F5C0C0", label: "High Risk" },
  MEDIUM:      { color: "#B06010", bg: "#FFF8F0", border: "#F5DFB0", label: "Moderate Risk" },
  LOW:         { color: "#907010", bg: "#FFFDF0", border: "#EDE8B0", label: "Low Risk" },
  NOT_FLAGGED: { color: "#777",    bg: "#F8F8F8", border: "#E0E0E0", label: "No Risk" },
};

const CRI_META = {
  "LOW RISK":      { color: "#2A7A2A", bg: "#F0FAF0", border: "#A8D8A8" },
  "MODERATE RISK": { color: "#B06010", bg: "#FFF8F0", border: "#F5DFB0" },
  "HIGH RISK":     { color: "#C84040", bg: "#FFF0F0", border: "#F5C0C0" },
  "CRITICAL RISK": { color: "#8B0000", bg: "#FFF0F0", border: "#C84040" },
};

// ─── Error Boundary ──────────────────────────────────────────────────────────
import { Component } from "react";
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
            <circle cx="8" cy="8" r="7" stroke="#C84040" strokeWidth="1.5"/>
            <path d="M8 5v4M8 10.5v.5" stroke="#C84040" strokeWidth="1.5" strokeLinecap="round"/>
          </svg>
          <p>Something went wrong rendering the results: {this.state.message}</p>
        </div>
      );
    }
    return this.props.children;
  }
}

// ─── File validation ─────────────────────────────────────────────────────────
function validateFile(file) {
  if (!file) return "No file selected.";
  const ext = "." + file.name.split(".").pop().toLowerCase();
  if (!ALLOWED_EXTS.includes(ext) && !ALLOWED_TYPES.includes(file.type)) {
    return `Unsupported file type "${ext}". Please upload a PDF or DOCX.`;
  }
  if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
    return `File is too large (${(file.size / 1024 / 1024).toFixed(1)} MB). Maximum is ${MAX_FILE_SIZE_MB} MB.`;
  }
  return null;
}

// ─── Upload Zone ─────────────────────────────────────────────────────────────
function UploadZone({ onFile, loading }) {
  const [dragging, setDragging] = useState(false);

  const handleDrop = useCallback((e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) onFile(file);
  }, [onFile]);

  const handleKeyDown = useCallback((e) => {
    if (!loading && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      document.getElementById("file-input").click();
    }
  }, [loading]);

  return (
    <div
      className={`upload-zone${dragging ? " dragging" : ""}${loading ? " loading" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      onClick={() => !loading && document.getElementById("file-input").click()}
      onKeyDown={handleKeyDown}
      tabIndex={loading ? -1 : 0}
      role="button"
      aria-label="Upload contract file"
      aria-busy={loading}
    >
      <input
        id="file-input"
        type="file"
        accept=".pdf,.docx"
        style={{ display: "none" }}
        onChange={(e) => e.target.files[0] && onFile(e.target.files[0])}
        disabled={loading}
      />
      {loading ? (
        <div className="upload-loading">
          <div className="spinner" aria-hidden="true" />
          <p className="upload-label">Analyzing contract…</p>
          <p className="upload-sub">This may take 30–90 seconds on first run</p>
        </div>
      ) : (
        <>
          <div className="upload-icon" aria-hidden="true">
            <svg width="44" height="44" viewBox="0 0 44 44" fill="none">
              <rect width="44" height="44" rx="11" fill="#EEF2FF"/>
              <path d="M22 12v14M15 19l7-7 7 7" stroke="#3B5BDB" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/>
              <path d="M12 32h20" stroke="#3B5BDB" strokeWidth="2.2" strokeLinecap="round"/>
            </svg>
          </div>
          <p className="upload-label">Drop your contract here, or <span className="upload-link">browse</span></p>
          <p className="upload-sub">PDF and DOCX · Max 10 MB · Scanned PDFs supported via OCR</p>
        </>
      )}
    </div>
  );
}

// ─── CRI Gauge ───────────────────────────────────────────────────────────────
const CRIGauge = memo(function CRIGauge({ score, band }) {
  const meta = CRI_META[band] || CRI_META["LOW RISK"];
  const pct  = Math.min(100, Math.max(0, score || 0));
  const barColor = pct >= 71 ? "#8B0000" : pct >= 46 ? "#C84040" : pct >= 21 ? "#B06010" : "#2A7A2A";

  return (
    <div className="cri-gauge" style={{ borderColor: meta.border, background: meta.bg }}>
      <div className="cri-header">
        <span className="cri-band" style={{ color: meta.color }}>{band}</span>
        <span className="cri-score" style={{ color: meta.color }}>{score}</span>
      </div>
      <div className="cri-bar-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={`Risk score ${pct} out of 100`}>
        <div className="cri-bar-fill" style={{ width: `${pct}%`, background: barColor }} />
        {[21, 46, 71].map(m => <div key={m} className="cri-marker" style={{ left: `${m}%` }} />)}
      </div>
      <div className="cri-ticks" aria-hidden="true">
        <span>Low</span><span>Moderate</span><span>High</span><span>Critical</span>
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
  const [open, setOpen] = useState(false);
  const sev  = clause.severity || "NOT_FLAGGED";
  const meta = SEVERITY_META[sev] || SEVERITY_META.NOT_FLAGGED;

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
            {meta.label}
          </span>
          <span className="clause-category">{clause.plain_category_label || clause.predicted_category}</span>
        </div>
        <div className="clause-header-right">
          {clause.page_number && <span className="clause-page">Page {clause.page_number}</span>}
          <span className="clause-confidence">{Math.round((clause.confidence_score || 0) * 100)}% conf.</span>
          <svg
            className={`clause-chevron${open ? " open" : ""}`}
            width="16" height="16" viewBox="0 0 16 16" fill="none"
            aria-hidden="true"
          >
            <path d="M4 6l4 4 4-4" stroke="#888" strokeWidth="1.5" strokeLinecap="round"/>
          </svg>
        </div>
      </div>

      {open && (
        <div id={`clause-body-${index}`} className="clause-body">
          {clause.plain_summary && (
            <div className="clause-section">
              <p className="clause-section-title">What this clause means</p>
              <p className="clause-text">{clause.plain_summary}</p>
            </div>
          )}
          {clause.risk_explanation && (
            <div className="clause-section">
              <p className="clause-section-title">Why this is risky</p>
              <p className="clause-text">{clause.risk_explanation}</p>
            </div>
          )}
          {clause.context_note && (
            <div className="clause-context-note">
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
                <circle cx="7" cy="7" r="6" stroke="#3B5BDB" strokeWidth="1.5"/>
                <path d="M7 6v4M7 4.5v.5" stroke="#3B5BDB" strokeWidth="1.5" strokeLinecap="round"/>
              </svg>
              <p>{clause.context_note}</p>
            </div>
          )}
          {clause.compound_risk_note && (
            <div className="clause-compound-note">
              <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
                <path d="M7 2L12 11H2L7 2z" stroke="#C84040" strokeWidth="1.5" strokeLinejoin="round"/>
                <path d="M7 6v3M7 10.5v.5" stroke="#C84040" strokeWidth="1.5" strokeLinecap="round"/>
              </svg>
              <p>{clause.compound_risk_note}</p>
            </div>
          )}
          {clause.negotiation_tip && (
            <div className="clause-section">
              <p className="clause-section-title">How to negotiate this</p>
              <p className="clause-text">{clause.negotiation_tip}</p>
            </div>
          )}
          {clause.what_to_look_for?.length > 0 && (
            <div className="clause-section">
              <p className="clause-section-title">Key phrases to look for</p>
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
                <circle cx="7" cy="7" r="6" stroke={meta.color} strokeWidth="1.5"/>
                <path d="M7 4v4M7 9.5v.5" stroke={meta.color} strokeWidth="1.5" strokeLinecap="round"/>
              </svg>
              <p style={{ color: meta.color }}>{clause.recommended_action}</p>
            </div>
          )}
          <div className="clause-raw">
            <p className="clause-section-title">Clause text</p>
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
  if (!escalation?.escalation) return null;
  const colors = {
    CRITICAL: { bg: "#FFF0F0", border: "#C84040", color: "#8B0000", icon: "🚨" },
    WARNING:  { bg: "#FFF8F0", border: "#E08C3A", color: "#B06010", icon: "⚠️" },
    ADVISORY: { bg: "#FFFFF0", border: "#C8A020", color: "#806010", icon: "📋" },
  };
  const c = colors[escalation.escalation_level] || colors.WARNING;
  return (
    <div className="escalation-banner" style={{ background: c.bg, borderColor: c.border }} role="alert">
      <div className="escalation-header">
        <span className="escalation-icon" aria-hidden="true">{c.icon}</span>
        <div>
          <p className="escalation-level" style={{ color: c.color }}>{escalation.escalation_level} ESCALATION</p>
          <p className="escalation-summary" style={{ color: c.color }}>{escalation.escalation_summary}</p>
        </div>
      </div>
      {escalation.referral && (
        <p className="escalation-referral"><strong>Recommended resource:</strong> {escalation.referral}</p>
      )}
    </div>
  );
});

// ─── Main App ────────────────────────────────────────────────────────────────
export default function App() {
  const [loading,   setLoading]   = useState(false);
  const [error,     setError]     = useState(null);
  const [report,    setReport]    = useState(null);
  const [filename,  setFilename]  = useState(null);
  const [activeTab, setActiveTab] = useState("flagged");

  const handleFile = useCallback((file) => {
    // Client-side validation before hitting the API
    const validationError = validateFile(file);
    if (validationError) {
      setError(validationError);
      return;
    }
    analyze(file);
  }, []);

  const analyze = async (file) => {
    setLoading(true);
    setError(null);
    setReport(null);
    setFilename(file.name);

    const form = new FormData();
    form.append("file", file);

    try {
      const res = await axios.post(`${API_BASE}/analyze`, form, {
        headers: { "Content-Type": "multipart/form-data" },
        timeout: 180000,
      });
      setReport(res.data);
      setActiveTab("flagged");
    } catch (err) {
      if (err.code === "ECONNABORTED") {
        setError("Analysis timed out — the file may be too large or the server is busy. Try again or use a smaller file.");
      } else if (!err.response) {
        setError("Could not reach the server. Make sure the backend is running on port 8000.");
      } else {
        setError(err.response?.data?.detail || err.message || "Analysis failed.");
      }
    } finally {
      setLoading(false);
    }
  };

  const reset = () => {
    setReport(null);
    setError(null);
    setFilename(null);
    // Clear file input so the same file can be re-uploaded
    const input = document.getElementById("file-input");
    if (input) input.value = "";
  };

  // Safe destructuring with fallbacks to prevent runtime errors on partial responses
  const flagged   = report?.flagged_clauses                          || [];
  const stats     = report?.document_stats                           || {};
  const riskIndex = report?.risk_index                               || {};
  const severityD = report?.severity_distribution                    || {};
  const clusters  = report?.cluster_explanations                     || [];
  const timings   = report?.analysis_metadata?.pipeline_timings      || {};
  const totalTime = typeof timings.total === "number" ? timings.total : null;

  return (
    <div className="app">
      <header className="header">
        <div className="header-inner">
          <div className="header-brand">
            <div className="header-logo" aria-hidden="true">
              <svg width="30" height="30" viewBox="0 0 30 30" fill="none">
                <rect width="30" height="30" rx="8" fill="#1E3A8A"/>
                <path d="M8 8h14M8 14h9M8 20h11" stroke="white" strokeWidth="2" strokeLinecap="round"/>
                <circle cx="22" cy="20" r="5" fill="#EF4444"/>
                <path d="M20 20h4M22 18v4" stroke="white" strokeWidth="1.5" strokeLinecap="round"/>
              </svg>
            </div>
            <div>
              <h1 className="header-title">Contract Risk Analyzer</h1>
              <p className="header-sub">Automated legal clause detection · DLSU–D CICS Thesis 2026</p>
            </div>
          </div>
          {report && (
            <button className="btn-secondary" onClick={reset} aria-label="Analyze another contract">
              ← Analyze Another
            </button>
          )}
        </div>
      </header>

      <main className="main">
        {!report && (
          <div className="upload-section">
            <div className="upload-intro">
              <h2 className="upload-heading">Upload a Contract to Analyze</h2>
              <p className="upload-desc">
                Automatically detects high-risk clauses — penalty provisions, auto-renewal traps,
                liability waivers, arbitration clauses, and unilateral amendments — using a
                fine-tuned Legal-BERT model. Results are presented in plain, non-technical language
                with negotiation tips.
              </p>
            </div>
            <UploadZone onFile={handleFile} loading={loading} />
            {error && (
              <div className="error-box" role="alert">
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                  <circle cx="8" cy="8" r="7" stroke="#C84040" strokeWidth="1.5"/>
                  <path d="M8 5v4M8 10.5v.5" stroke="#C84040" strokeWidth="1.5" strokeLinecap="round"/>
                </svg>
                <p>{error}</p>
              </div>
            )}
            <div className="feature-grid">
              {[
                { icon: "🔍", title: "Clause Detection",   desc: "Identifies 5 high-risk clause types using fine-tuned Legal-BERT trained on LEDGAR" },
                { icon: "📊", title: "Risk Scoring",        desc: "Computes a Contract Risk Index (CRI) 0–100 with severity bands and density analysis" },
                { icon: "💬", title: "Plain Language",      desc: "Explains every flagged clause in simple, non-legal language accessible to everyone" },
                { icon: "🤝", title: "Negotiation Tips",    desc: "Specific actionable advice on what to ask for or change before signing" },
              ].map((f, i) => (
                <div key={i} className="feature-card">
                  <span className="feature-icon" aria-hidden="true">{f.icon}</span>
                  <p className="feature-title">{f.title}</p>
                  <p className="feature-desc">{f.desc}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {report && (
          <ErrorBoundary>
            <div className="results">
              {/* File bar */}
              <div className="file-bar">
                <div className="file-bar-left">
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                    <path d="M3 2h7l3 3v9a1 1 0 01-1 1H3a1 1 0 01-1-1V3a1 1 0 011-1z" stroke="#3B5BDB" strokeWidth="1.5"/>
                    <path d="M10 2v3h3" stroke="#3B5BDB" strokeWidth="1.5"/>
                  </svg>
                  <span className="file-name">{filename}</span>
                  <span className="file-meta">
                    {stats.word_count?.toLocaleString()} words ·&nbsp;
                    {stats.total_clauses} clauses ·&nbsp;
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
                  <p className="section-label">Contract Risk Index</p>
                  <CRIGauge score={riskIndex.cri_score} band={riskIndex.cri_band} />
                  <p className="cri-interp">{riskIndex.cri_interpretation}</p>
                </div>
                <div className="stats-grid">
                  <StatCard label="Total Clauses" value={stats.total_clauses}                               color="#333" />
                  <StatCard label="Flagged"        value={stats.total_flagged}                              color="#C84040" />
                  <StatCard label="High Risk"      value={severityD.HIGH   ?? 0}                            color="#C84040" />
                  <StatCard label="Moderate"       value={severityD.MEDIUM ?? 0}                            color="#B06010" />
                  <StatCard label="Flagged %"      value={`${Math.round((stats.flagged_ratio ?? 0) * 100)}%`} color="#555" />
                  <StatCard label="Time"           value={totalTime !== null ? `${totalTime.toFixed(1)}s` : "—"} color="#555" />
                </div>
              </div>

              <EscalationBanner escalation={report.escalation} />

              {clusters.length > 0 && (
                <div className="clusters-section">
                  <p className="section-label">Risk Cluster Warning</p>
                  {clusters.map((c, i) => (
                    <div key={i} className="cluster-warning" role="alert">
                      <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                        <path d="M8 2L14 13H2L8 2z" stroke="#C84040" strokeWidth="1.5" strokeLinejoin="round"/>
                        <path d="M8 7v3M8 11.5v.5" stroke="#C84040" strokeWidth="1.5" strokeLinecap="round"/>
                      </svg>
                      <p>{c.cluster_summary}</p>
                    </div>
                  ))}
                </div>
              )}

              {report.risk_highlights?.length > 0 && (
                <div className="highlights-section">
                  <p className="section-label">Top Risk Highlights</p>
                  <div className="highlights-row">
                    {report.risk_highlights.map((h, i) => {
                      const meta = SEVERITY_META[h.severity] || SEVERITY_META.NOT_FLAGGED;
                      return (
                        <div key={i} className="highlight-card" style={{ borderColor: meta.border, background: meta.bg }}>
                          <span className="highlight-badge" style={{ color: meta.color }}>{meta.label}</span>
                          <p className="highlight-category">{h.plain_category_label}</p>
                          <p className="highlight-summary">{h.plain_summary}</p>
                          {h.page_number && <span className="highlight-page">Page {h.page_number}</span>}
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
                    Flagged Clauses <span className="tab-count">{flagged.length}</span>
                  </button>
                  <button
                    className={`tab${activeTab === "clean" ? " active" : ""}`}
                    onClick={() => setActiveTab("clean")}
                    role="tab"
                    aria-selected={activeTab === "clean"}
                  >
                    Not Flagged <span className="tab-count">{report.not_flagged_summary?.count || 0}</span>
                  </button>
                </div>

                {activeTab === "flagged" && (
                  <div className="clauses-list" role="tabpanel">
                    {flagged.length === 0 ? (
                      <div className="empty-state">
                        <span style={{ fontSize: 36 }} aria-hidden="true">✅</span>
                        <p>No high-risk clauses detected in this contract.</p>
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
                        <circle cx="8" cy="8" r="7" stroke="#2A7A2A" strokeWidth="1.5"/>
                        <path d="M5 8l2 2 4-4" stroke="#2A7A2A" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
                      </svg>
                      <p>
                        <strong>{report.not_flagged_summary?.count}</strong> clauses were analyzed and
                        found to contain no high-risk indicators above the detection threshold.
                      </p>
                    </div>
                    <div className="not-flagged-ids">
                      {(report.not_flagged_summary?.clause_ids || []).map(id => (
                        <span key={id} className="not-flagged-chip">{id}</span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Thesis benchmark data */}
              <details className="timings-details">
                <summary>Pipeline Timings — Thesis Benchmark Data</summary>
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
        )}
      </main>

      <footer className="footer">
        <p>Contract Risk Analyzer · De La Salle University – Dasmariñas · CICS · 2026</p>
        <p className="footer-sub">
          Powered by Legal-BERT fine-tuned on LEDGAR · Results are informational only and do not constitute legal advice
        </p>
      </footer>
    </div>
  );
}