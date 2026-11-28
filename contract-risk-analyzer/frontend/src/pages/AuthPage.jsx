import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../AuthContext";
import { errorMessage } from "../api";
import { useLang } from "../i18n";
import PasswordInput from "../components/PasswordInput";

// Mirrors the backend rules in schemas.py so users get instant feedback.
function passwordProblem(pw, t) {
  if (pw.length < 8) return t("auth.pwMin");
  if (pw.length > 128) return t("auth.pwMax");
  if (/^\d+$/.test(pw) || /^[A-Za-z]+$/.test(pw)) return t("auth.pwMix");
  return null;
}

export default function AuthPage({ mode }) {
  const isRegister = mode === "register";
  const { login, register } = useAuth();
  const { t } = useLang();
  const navigate = useNavigate();
  const location = useLocation();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError(null);

    if (isRegister) {
      if (!name.trim()) return setError(t("auth.nameRequired"));
      const pw = passwordProblem(password, t);
      if (pw) return setError(pw);
      if (password !== confirm) return setError(t("auth.mismatch"));
    }

    setBusy(true);
    try {
      if (isRegister) await register(email.trim(), password, name.trim());
      else await login(email.trim(), password);
      navigate(location.state?.from || "/dashboard", { replace: true });
    } catch (err) {
      setError(errorMessage(err, isRegister ? t("auth.registerFail") : t("auth.loginFail")));
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit} noValidate>
        <h2 className="upload-heading auth-title">{isRegister ? t("auth.createTitle") : t("auth.loginTitle")}</h2>
        <p className="upload-desc auth-sub">
          {isRegister ? t("auth.createSub") : t("auth.loginSub")}
        </p>

        {isRegister && (
          <label className="field">
            <span>{t("auth.displayName")}</span>
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} autoComplete="name" required />
          </label>
        )}
        <label className="field">
          <span>{t("auth.email")}</span>
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />
        </label>
        <label className="field">
          <span>{t("auth.password")}</span>
          <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)}
               autoComplete={isRegister ? "new-password" : "current-password"} required />
          {isRegister && <small>{t("auth.pwHint")}</small>}
        </label>
        {!isRegister && (
          <Link to="/forgot-password" className="auth-forgot">{t("auth.forgotLink")}</Link>
        )}
        {isRegister && (
          <label className="field">
            <span>{t("auth.confirm")}</span>
            <PasswordInput value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" required />
          </label>
        )}

        {error && <div className="error-box" role="alert"><p>{error}</p></div>}

        <button className="btn-primary" type="submit" disabled={busy}>
          {busy ? t("auth.wait") : isRegister ? t("auth.createBtn") : t("auth.loginBtn")}
        </button>

        <p className="auth-switch">
          {isRegister ? <>{t("auth.haveAccount")}<Link to="/login">{t("auth.loginLink")}</Link></>
                      : <>{t("auth.newHere")}<Link to="/register">{t("auth.createLink")}</Link></>}
        </p>
      </form>
    </div>
  );
}