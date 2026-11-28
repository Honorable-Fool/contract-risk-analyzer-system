import { useState, useCallback } from "react";
import { translate, useLang } from "../i18n";

const MAX_FILE_SIZE_MB = 50;
const ALLOWED_TYPES = ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"];
const ALLOWED_EXTS  = [".pdf", ".docx"];

// ─── File validation ─────────────────────────────────────────────────────────
// `t` is optional: other pages that call validateFile(file) keep getting English.
export function validateFile(file, t = (key, vars) => translate("en", key, vars)) {
  if (!file) return t("err.noFile");
  const ext = "." + file.name.split(".").pop().toLowerCase();
  if (!ALLOWED_EXTS.includes(ext) && !ALLOWED_TYPES.includes(file.type)) {
    return t("err.type", { ext });
  }
  if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
    return t("err.size", { size: (file.size / 1024 / 1024).toFixed(1), max: MAX_FILE_SIZE_MB });
  }
  return null;
}

// ─── Upload Zone ─────────────────────────────────────────────────────────────
export default function UploadZone({ onFile, loading }) {
  const { t } = useLang();
  const [dragging, setDragging] = useState(false);

  const handleDrop = useCallback((e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) onFile(file);
  }, [onFile]);

  const handleKeyDown = useCallback((e) => {
    if (!loading && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      document.getElementById("file-input").click();
    }
  }, [loading]);

  return (
    <div
      className={`upload-zone${dragging ? " dragging" : ""}${loading ? " loading" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      onClick={() => !loading && document.getElementById("file-input").click()}
      onKeyDown={handleKeyDown}
      tabIndex={loading ? -1 : 0}
      role="button"
      aria-label={t("upload.aria")}
      aria-busy={loading}
    >
      <input
        id="file-input"
        type="file"
        accept=".pdf,.docx"
        style={{ display: "none" }}
        onChange={(e) => { const f = e.target.files[0]; e.target.value = ""; if (f) onFile(f); }}
        disabled={loading}
      />
      {loading ? (
        <div className="upload-loading">
          <div className="spinner" aria-hidden="true" />
          <p className="upload-label">{t("upload.analyzing")}</p>
          <p className="upload-sub">{t("upload.wait")}</p>
        </div>
      ) : (
        <>
          <div className="upload-icon" aria-hidden="true">
            <svg width="44" height="44" viewBox="0 0 44 44" fill="none">
              <rect width="44" height="44" rx="11" fill="#EEF2FF"/>
              <path d="M22 12v14M15 19l7-7 7 7" stroke="#3B5BDB" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/>
              <path d="M12 32h20" stroke="#3B5BDB" strokeWidth="2.2" strokeLinecap="round"/>
            </svg>
          </div>
          <p className="upload-label">{t("upload.drop")}<span className="upload-link">{t("upload.browse")}</span></p>
          <p className="upload-sub">{t("upload.hint", { max: MAX_FILE_SIZE_MB })}</p>
        </>
      )}
    </div>
  );
}