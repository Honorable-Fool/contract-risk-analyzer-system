import { useState } from "react";
import { Link } from "react-router-dom";
import api, { errorMessage } from "../api";
import { useLang } from "../i18n";

export default function ForgotPassword() {
  const { t } = useLang();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.post("/auth/forgot-password", { email: email.trim() });
      setDone(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit} noValidate>
        <h2 className="upload-heading auth-title">{t("fp.title")}</h2>
        <p className="upload-desc auth-sub">{t("fp.sub")}</p>

        {done ? (
          <div className="ok-box" role="status"><p>{t("fp.done")}</p></div>
        ) : (
          <>
            <label className="field">
              <span>{t("auth.email")}</span>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                     autoComplete="email" required />
            </label>
            {error && <div className="error-box" role="alert"><p>{error}</p></div>}
            <button className="btn-primary" type="submit" disabled={busy || !email.trim()}>
              {busy ? t("fp.sending") : t("fp.send")}
            </button>
          </>
        )}

        <p className="auth-switch"><Link to="/login">{t("fp.back")}</Link></p>
      </form>
    </div>
  );
}