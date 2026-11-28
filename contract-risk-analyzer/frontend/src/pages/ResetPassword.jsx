import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import api, { errorMessage } from "../api";
import { useLang } from "../i18n";
import PasswordInput from "../components/PasswordInput";

// Same rules as the backend (schemas.py).
function passwordProblem(pw, t) {
  if (pw.length < 8) return t("auth.pwMin");
  if (pw.length > 128) return t("auth.pwMax");
  if (/^\d+$/.test(pw) || /^[A-Za-z]+$/.test(pw)) return t("auth.pwMix");
  return null;
}

export default function ResetPassword() {
  const { t } = useLang();
  const [params] = useSearchParams();
  const token = params.get("token");

  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    const problem = passwordProblem(password, t);
    if (problem) return setError(problem);
    if (password !== confirm) return setError(t("auth.mismatch"));

    setBusy(true);
    try {
      await api.post("/auth/reset-password", { token, new_password: password });
      setDone(true);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <div className="auth-wrap">
        <div className="auth-card">
          <h2 className="upload-heading auth-title">{t("rp.title")}</h2>
          <div className="error-box" role="alert"><p>{t("rp.noToken")}</p></div>
          <p className="auth-switch"><Link to="/forgot-password">{t("rp.newLink")}</Link></p>
        </div>
      </div>
    );
  }

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit} noValidate>
        <h2 className="upload-heading auth-title">{t("rp.title")}</h2>
        <p className="upload-desc auth-sub">{t("rp.sub")}</p>

        {done ? (
          <>
            <div className="ok-box" role="status"><p>{t("rp.done")}</p></div>
            <Link to="/login" className="btn-primary" style={{ textDecoration: "none", textAlign: "center" }}>
              {t("rp.goLogin")}
            </Link>
          </>
        ) : (
          <>
            <label className="field">
              <span>{t("prof.newPw")}</span>
              <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)}
                    autoComplete="new-password" required />
              <small>{t("auth.pwHint")}</small>
            </label>
            <label className="field">
              <span>{t("auth.confirm")}</span>
              <PasswordInput value={confirm} onChange={(e) => setConfirm(e.target.value)}
                    autoComplete="new-password" required />
            </label>

            {error && (
              <div className="error-box" role="alert">
                <p>{error}</p>
              </div>
            )}
            <button className="btn-primary" type="submit" disabled={busy}>
              {busy ? t("auth.wait") : t("rp.btn")}
            </button>
            <p className="auth-switch"><Link to="/forgot-password">{t("rp.newLink")}</Link></p>
          </>
        )}
      </form>
    </div>
  );
}