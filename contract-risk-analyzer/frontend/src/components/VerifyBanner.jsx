import { useState } from "react";
import { useAuth } from "../AuthContext";
import api, { errorMessage } from "../api";
import { useLang } from "../i18n";

// Shown to logged-in users whose email is not verified yet.
export default function VerifyBanner() {
  const { user } = useAuth();
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);   // { ok, text }

  if (!user || user.email_verified) return null;

  const resend = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await api.post("/auth/resend-verification");
      setMsg({ ok: true, text: t("vb.sent") });
    } catch (e) {
      setMsg({ ok: false, text: errorMessage(e, t("vb.fail")) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="verify-banner" role="status">
      <p>{t("vb.text", { email: user.email })}</p>
      <div className="verify-banner-actions">
        <button className="btn-secondary" onClick={resend} disabled={busy}>
          {busy ? t("vb.sending") : t("vb.resend")}
        </button>
        {msg && <span className={msg.ok ? "verify-ok" : "verify-err"}>{msg.text}</span>}
      </div>
    </div>
  );
}