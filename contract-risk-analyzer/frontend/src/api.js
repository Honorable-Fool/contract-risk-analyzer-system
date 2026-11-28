import axios from "axios";

// Same-origin in dev (Vite proxy), so the HttpOnly session cookie is sent automatically.
const api = axios.create({ baseURL: "", withCredentials: true });

// If the session expires mid-use, tell AuthContext so it can send the user to /login.
api.interceptors.response.use(
  (r) => r,
  (err) => {
    const url = err.config?.url || "";
    if (err.response?.status === 401 && !url.startsWith("/auth/")) {
      window.dispatchEvent(new Event("auth-expired"));
    }
    return Promise.reject(err);
  }
);

// Turns any axios error into one readable sentence (handles FastAPI's 422 list format too).
export function errorMessage(err, fallback = "Something went wrong. Please try again.") {
  if (err?.code === "ECONNABORTED") {
    return "Analysis timed out — the file may be too large or the server is busy. Try again.";
  }
  if (!err?.response) {
    return "Could not reach the server. Make sure the backend is running on port 8000.";
  }
  const d = err.response.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    const msg = d.map((x) => String(x.msg || "").replace(/^Value error, /, "")).filter(Boolean).join(" ");
    if (msg) return msg;
  }
  return fallback;
}

// SQLite returns naive timestamps; treat them as UTC so dates show in local time.
export function fmtDate(iso) {
  if (!iso) return "—";
  const s = /[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : iso + "Z";
  const d = new Date(s);
  return isNaN(d) ? "—" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export async function downloadContract(contract) {
  const res = await api.get(`/contracts/${contract.id}/file`, { responseType: "blob" });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = contract.original_filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export default api;
