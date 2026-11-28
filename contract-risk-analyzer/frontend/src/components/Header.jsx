import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../AuthContext";
import { LanguageToggle, useLang } from "../i18n";

export default function Header() {
  const { user, logout } = useAuth();
  const { t } = useLang();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <header className="header">
      <div className="header-inner">
        <Link to={user ? "/dashboard" : "/login"} className="header-brand header-link">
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
        </Link>

        <div style={{ display: "flex", alignItems: "center", gap: "0.9rem" }}>
          <LanguageToggle />
          {user && (
            <nav className="header-nav" aria-label="Main">
              <NavLink to="/dashboard" className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>{t("nav.dashboard")}</NavLink>
              <NavLink to="/profile" className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>{user.display_name}</NavLink>
              <button className="btn-secondary" onClick={handleLogout}>{t("nav.logout")}</button>
            </nav>
          )}
        </div>
      </div>
    </header>
  );
}