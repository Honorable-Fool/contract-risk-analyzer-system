import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../AuthContext";
import api, { errorMessage } from "../api";
import { useLang } from "../i18n";

export default function VerifyEmail() {
  const { t } = useLang();
  const { user, setUser } = useAuth();
  const [params] = useSearchParams();
  const token = params.get("token");

  const [state, setState] = useState(token ? "working" : "fail");   // working | ok | fail
  const [message, setMessage] = useState(token ? null : t("ve.fail"));
  const started = useRef(false);   // the link works once, so never send it twice (React dev mode runs effects twice)

  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    (async () => {
      try {
        await api.post("/auth/verify-email", { token });
        setState("ok");
        try {                                   // if this browser is logged in, refresh the banner
          const r = await api.get("/auth/me");
          setUser(r.data);
        } catch { /* not logged in here: fine */ }
      } catch (e) {
        setMessage(errorMessage(e, t("ve.fail")));
        setState("fail");
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <h2 className="upload-heading auth-title">{t("ve.title")}</h2>

        {state === "working" && (
          <div className="center-splash"><div className="spinner" aria-label={t("ve.checking")} /></div>
        )}
        {state === "ok" && <div className="ok-box" role="status"><p>{t("ve.ok")}</p></div>}
        {state === "fail" && <div className="error-box" role="alert"><p>{message}</p></div>}

        {state !== "working" && (
          <Link to={user ? "/dashboard" : "/login"} className="btn-primary"
                style={{ textDecoration: "none", textAlign: "center" }}>
            {user ? t("ve.toDashboard") : t("ve.toLogin")}
          </Link>
        )}
      </div>
    </div>
  );
}