import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import api, { downloadContract, errorMessage } from "../api";
import ResultsView from "../components/ResultsView";
import { useLang } from "../i18n";

const NOT_FOUND = "__not_found__";   // shown through t("cp.notFound") so it follows the language toggle

export default function ContractPage() {
  const { t } = useLang();
  const { id } = useParams();
  const navigate = useNavigate();
  const [contract, setContract] = useState(null);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await api.get(`/contracts/${id}`);
      setContract(r.data.contract);
      setReport(r.data.report);
    } catch (e) {
      setContract(null);
      setError(e.response?.status === 404 ? NOT_FOUND : errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { load(); }, [load]);

  const errorText = error === NOT_FOUND ? t("cp.notFound") : error;

  const download = async () => {
    try { await downloadContract(contract); } catch (e) { setError(errorMessage(e, t("dash.errDownload"))); }
  };

  const reanalyze = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post(`/contracts/${id}/reanalyze`, null, { timeout: 180000 });
      setReport(r.data);
      await load();
    } catch (e) {
      setError(errorMessage(e, t("cp.errReanalyze")));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(t("dash.confirmDelete", { name: contract.original_filename }))) return;
    try {
      await api.delete(`/contracts/${id}`);
      navigate("/dashboard", { replace: true });
    } catch (e) {
      setError(errorMessage(e, t("dash.errDelete")));
    }
  };

  if (loading) return <div className="center-splash"><div className="spinner" aria-label={t("cp.loading")} /></div>;

  if (!contract) {
    return (
      <div className="upload-section">
        <div className="error-box" role="alert"><p>{errorText}</p></div>
        <Link to="/dashboard" className="btn-secondary" style={{ alignSelf: "center" }}>{t("cp.back")}</Link>
      </div>
    );
  }

  return (
    <div className="results">
      <div className="page-actions">
        <Link to="/dashboard" className="btn-secondary">{t("cp.dashboard")}</Link>
        <div className="page-actions-right">
          <button className="btn-secondary" onClick={download}>{t("cp.download")}</button>
          <button className="btn-secondary" onClick={reanalyze} disabled={busy}>
            {busy ? t("cp.reanalyzing") : t("cp.reanalyze")}
          </button>
          <button className="btn-danger-ghost" onClick={remove}>{t("cp.delete")}</button>
        </div>
      </div>

      {errorText && <div className="error-box" role="alert"><p>{errorText}</p></div>}

      {report ? (
        <ResultsView report={report} filename={contract.original_filename} />
      ) : (
        <div className="empty-state">
          <p>
            {contract.status === "failed"
              ? (contract.error_message ? t("cp.failedWith", { msg: contract.error_message }) : t("cp.failed"))
              : t("cp.noAnalysis")}
          </p>
          <button className="btn-primary" onClick={reanalyze} disabled={busy}>
            {busy ? t("cp.analyzing") : t("cp.run")}
          </button>
        </div>
      )}
    </div>
  );
}