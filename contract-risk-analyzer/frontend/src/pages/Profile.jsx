import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../AuthContext";
import api, { errorMessage, fmtDate } from "../api";
import { useLang } from "../i18n";
import PasswordInput from "../components/PasswordInput";

function Notice({ state }) {
  if (!state) return null;
  return state.ok
    ? <div className="ok-box" role="status"><p>{state.text}</p></div>
    : <div className="error-box" role="alert"><p>{state.text}</p></div>;
}

export default function Profile() {
  const { t } = useLang();
  const { user, setUser } = useAuth();
  const navigate = useNavigate();

  // --- display name ---
  const [name, setName] = useState(user.display_name);
  const [nameMsg, setNameMsg] = useState(null);

  const saveName = async (e) => {
    e.preventDefault();
    setNameMsg(null);
    try {
      const r = await api.patch("/me", { display_name: name });
      setUser(r.data);
      setNameMsg({ ok: true, text: t("prof.nameUpdated") });
    } catch (err) {
      setNameMsg({ ok: false, text: errorMessage(err) });
    }
  };

  // --- password ---
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [pwMsg, setPwMsg] = useState(null);

  const savePassword = async (e) => {
    e.preventDefault();
    setPwMsg(null);
    try {
      await api.post("/me/password", { current_password: cur, new_password: next });
      setCur(""); setNext("");
      setPwMsg({ ok: true, text: t("prof.pwChanged") });
    } catch (err) {
      setPwMsg({ ok: false, text: errorMessage(err) });
    }
  };

  // --- delete account ---
  const [delPw, setDelPw] = useState("");
  const [delConfirm, setDelConfirm] = useState("");
  const [delMsg, setDelMsg] = useState(null);

  const deleteAccount = async (e) => {
    e.preventDefault();
    setDelMsg(null);
    try {
      await api.delete("/me", { data: { password: delPw } });
      setUser(null);
      navigate("/register", { replace: true });
    } catch (err) {
      setDelMsg({ ok: false, text: errorMessage(err) });
    }
  };

  return (
    <div className="profile-wrap">
      <h2 className="upload-heading" style={{ textAlign: "left" }}>{t("prof.title")}</h2>

      <section className="panel">
        <p className="section-label">{t("prof.account")}</p>
        <p className="contract-meta">{user.email} · {t("prof.joined", { date: fmtDate(user.created_at) })}</p>
        <form onSubmit={saveName} className="form-stack">
          <label className="field">
            <span>{t("auth.displayName")}</span>
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
          </label>
          <Notice state={nameMsg} />
          <button className="btn-primary" type="submit">{t("prof.saveName")}</button>
        </form>
      </section>

      <section className="panel">
        <p className="section-label">{t("prof.changePw")}</p>
        <form onSubmit={savePassword} className="form-stack">
          <label className="field">
            <span>{t("prof.currentPw")}</span>
            <PasswordInput value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" required />
          </label>
          <label className="field">
            <span>{t("prof.newPw")}</span>
            <PasswordInput value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required />
            <small>{t("auth.pwHint")}</small>
          </label>
          <Notice state={pwMsg} />
          <button className="btn-primary" type="submit">{t("prof.changePw")}</button>
        </form>
      </section>

      <section className="panel panel-danger">
        <p className="section-label">{t("prof.deleteAccount")}</p>
        <p className="contract-meta">{t("prof.deleteWarn")}</p>
        <form onSubmit={deleteAccount} className="form-stack">
          <label className="field">
            <span>{t("auth.password")}</span>
            <PasswordInput value={delPw} onChange={(e) => setDelPw(e.target.value)} autoComplete="current-password" required />
          </label>
          <label className="field">
            <span>{t("prof.typeDelete")}</span>
            <input value={delConfirm} onChange={(e) => setDelConfirm(e.target.value)} />
          </label>
          <Notice state={delMsg} />
          <button className="btn-danger" type="submit" disabled={delConfirm !== "DELETE" || !delPw}>
            {t("prof.deleteBtn")}
          </button>
        </form>
      </section>
    </div>
  );
}