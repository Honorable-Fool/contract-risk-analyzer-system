import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import api, { downloadContract, errorMessage, fmtDate } from "../api";
import UploadZone, { validateFile } from "../components/UploadZone";
import { useLang } from "../i18n";

const BAND_COLORS = {
  "LOW RISK":      { color: "#2A7A2A", bg: "#F0FAF0", border: "#A8D8A8" },
  "MODERATE RISK": { color: "#B06010", bg: "#FFF8F0", border: "#F5DFB0" },
  "HIGH RISK":     { color: "#C84040", bg: "#FFF0F0", border: "#F5C0C0" },
  "CRITICAL RISK": { color: "#8B0000", bg: "#FFF0F0", border: "#C84040" },
};

function ContractRow({ c, onDelete, onError }) {
  const { t } = useLang();
  const a = c.latest_analysis;
  const band = a && BAND_COLORS[a.cri_band];

  const download = async () => {
    try { await downloadContract(c); } catch (e) { onError(errorMessage(e, t("dash.errDownload"))); }
  };

  return (
    <li className="contract-row">
      <div className="contract-main">
        <Link to={`/contract/${c.id}`} className="contract-name">{c.original_filename}</Link>
        <span className="contract-meta">
          {c.format?.toUpperCase()} · {(c.file_size / 1024).toFixed(0)} KB · {fmtDate(c.uploaded_at)}
        </span>
        {c.status === "failed" && <span className="contract-fail">{t("dash.failed")}{c.error_message ? `: ${c.error_message}` : ""}</span>}
        {c.status === "processing" && <span className="contract-meta">{t("dash.notFinished")}</span>}
      </div>

      <div className="contract-score">
        {a ? (
          <>
            <span className="clause-badge" style={{ color: band?.color, background: band?.bg, borderColor: band?.border }}>
              {band ? t(`res.band.${a.cri_band}`) : a.cri_band} · {a.cri_score}
            </span>
            <span className="contract-meta">{t("dash.flaggedCount", { a: a.flagged_count, b: a.total_clauses })}</span>
          </>
        ) : <span className="contract-meta">{t("dash.noAnalysis")}</span>}
      </div>

      <div className="contract-actions">
        <Link to={`/contract/${c.id}`} className="btn-secondary">{t("dash.open")}</Link>
        <button className="btn-secondary" onClick={download}>{t("dash.download")}</button>
        <button className="btn-danger-ghost" onClick={() => onDelete(c)}>{t("dash.delete")}</button>
      </div>
    </li>
  );
}

export default function Dashboard() {
  const { t } = useLang();
  const navigate = useNavigate();
  const [contracts, setContracts] = useState(null);   // null = still loading
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      const r = await api.get("/contracts");
      setContracts(r.data);
    } catch (e) {
      setContracts([]);
      setError(errorMessage(e, t("dash.errLoad")));
    }
  }, [t]);

  useEffect(() => { load(); }, [load]);

  const handleFile = async (file) => {
    const problem = validateFile(file, t);
    if (problem) return setError(problem);

    setError(null);
    setUploading(true);
    const form = new FormData();
    form.append("file", file);
    try {
      const res = await api.post("/contracts/analyze", form, { timeout: 180000 });
      navigate(`/contract/${res.data.contract_id}`);
    } catch (e) {
      setError(errorMessage(e, t("dash.errAnalyze")));
      setUploading(false);
      load();   // a failed upload is still recorded in history
    }
  };

  const handleDelete = async (c) => {
    if (!window.confirm(t("dash.confirmDelete", { name: c.original_filename }))) return;
    try {
      await api.delete(`/contracts/${c.id}`);
      setContracts((list) => list.filter((x) => x.id !== c.id));
    } catch (e) {
      setError(errorMessage(e, t("dash.errDelete")));
    }
  };

  return (
    <div className="upload-section">
      <div className="upload-intro">
        <h2 className="upload-heading">{t("dash.title")}</h2>
        <p className="upload-desc">{t("dash.desc")}</p>
      </div>

      <UploadZone onFile={handleFile} loading={uploading} />

      {error && (
        <div className="error-box" role="alert"><p>{error}</p></div>
      )}

      <section>
        <p className="section-label">{t("dash.yours")}</p>
        {contracts === null ? (
          <div className="empty-state"><div className="spinner" /></div>
        ) : contracts.length === 0 ? (
          <div className="empty-state"><p>{t("dash.empty")}</p></div>
        ) : (
          <ul className="contract-list">
            {contracts.map((c) => (
              <ContractRow key={c.id} c={c} onDelete={handleDelete} onError={setError} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}