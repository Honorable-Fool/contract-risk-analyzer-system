import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import "./App.css";
import "./extra.css";
import Header from "./components/Header";
import VerifyBanner from "./components/VerifyBanner";
import { ProtectedRoute, PublicOnlyRoute } from "./components/ProtectedRoute";
import AuthPage from "./pages/AuthPage";
import Dashboard from "./pages/Dashboard";
import ContractPage from "./pages/ContractPage";
import Profile from "./pages/Profile";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import VerifyEmail from "./pages/VerifyEmail";

function Layout() {
  return (
    <div className="app">
      <Header />
      <VerifyBanner />
      <main className="main"><Outlet /></main>
      <footer className="footer">
        <p>Contract Risk Analyzer · De La Salle University – Dasmariñas · CICS · 2026</p>
        <p className="footer-sub">
          Powered by Legal-BERT fine-tuned on LEDGAR · Results are informational only and do not constitute legal advice
        </p>
      </footer>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route element={<PublicOnlyRoute />}>
          <Route path="/login"    element={<AuthPage mode="login" />} />
          <Route path="/register" element={<AuthPage mode="register" />} />
        </Route>

        {/* Open to everyone: these links are opened from an email, logged in or not */}
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password"  element={<ResetPassword />} />
        <Route path="/verify-email"    element={<VerifyEmail />} />

        <Route element={<ProtectedRoute />}>
          <Route path="/dashboard"    element={<Dashboard />} />
          <Route path="/contract/:id" element={<ContractPage />} />
          <Route path="/profile"      element={<Profile />} />
        </Route>
        <Route path="/"  element={<Navigate to="/dashboard" replace />} />
        <Route path="*"  element={<Navigate to="/dashboard" replace />} />
      </Route>
    </Routes>
  );
}