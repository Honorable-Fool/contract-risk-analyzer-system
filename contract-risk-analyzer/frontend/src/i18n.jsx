import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { RESULTS_EN, RESULTS_TL } from "./i18nResults";
import { PAGES_EN, PAGES_TL } from "./i18nPages";
import { EMAIL_EN, EMAIL_TL } from "./i18nEmail";
const STORAGE_KEY = "cra_lang";

// ─── English ────────────────────────────────────────────────────────────────
const EN = {
  // Upload
  "upload.aria":      "Upload contract file",
  "upload.analyzing": "Analyzing contract…",
  "upload.wait":      "This may take 30–90 seconds on first run",
  "upload.drop":      "Drop your contract here, or ",
  "upload.browse":    "browse",
  "upload.hint":      "PDF and DOCX · Max {max} MB · Scanned PDFs supported via OCR",
  "err.noFile":       "No file selected.",
  "err.type":         'Unsupported file type "{ext}". Please upload a PDF or DOCX.',
  "err.size":         "File is too large ({size} MB). Maximum is {max} MB.",

  // Login / Register
  "auth.createTitle":  "Create your account",
  "auth.loginTitle":   "Welcome back",
  "auth.createSub":    "Your contracts are private to your account.",
  "auth.loginSub":     "Log in to see your contracts and analysis history.",
  "auth.displayName":  "Display name",
  "auth.email":        "Email",
  "auth.password":     "Password",
  "auth.pwHint":       "At least 8 characters, mixing letters with numbers or symbols.",
  "auth.confirm":      "Confirm password",
  "auth.wait":         "Please wait…",
  "auth.createBtn":    "Create account",
  "auth.loginBtn":     "Log in",
  "auth.haveAccount":  "Already have an account? ",
  "auth.loginLink":    "Log in",
  "auth.newHere":      "New here? ",
  "auth.createLink":   "Create an account",
  "auth.pwMin":        "Password must be at least 8 characters.",
  "auth.pwMax":        "Password must be at most 128 characters.",
  "auth.pwMix":        "Password must mix letters with numbers or symbols.",
  "auth.nameRequired": "Please enter a display name.",
  "auth.mismatch":     "Passwords do not match.",
  "auth.registerFail": "Registration failed.",
  "auth.loginFail":    "Login failed.",
};

// ─── Tagalog (draft: please have a native speaker review) ──────────────────
const TL = {
  // Upload
  "upload.aria":      "I-upload ang kontrata",
  "upload.analyzing": "Sinusuri ang kontrata…",
  "upload.wait":      "Maaaring abutin ng 30–90 segundo sa unang beses",
  "upload.drop":      "I-drop dito ang kontrata mo, o ",
  "upload.browse":    "mag-browse",
  "upload.hint":      "PDF at DOCX · Hanggang {max} MB · Tinatanggap din ang na-scan na PDF (OCR)",
  "err.noFile":       "Walang napiling file.",
  "err.type":         'Hindi tinatanggap ang uri ng file na "{ext}". Mag-upload ng PDF o DOCX.',
  "err.size":         "Masyadong malaki ang file ({size} MB). Ang pinakamalaki ay {max} MB.",

  // Login / Register
  "auth.createTitle":  "Gumawa ng account",
  "auth.loginTitle":   "Maligayang pagbabalik",
  "auth.createSub":    "Ikaw lang ang may access sa mga kontrata mo.",
  "auth.loginSub":     "Mag-log in para makita ang iyong mga kontrata at kasaysayan ng pagsusuri.",
  "auth.displayName":  "Pangalan na ipapakita",
  "auth.email":        "Email",
  "auth.password":     "Password",
  "auth.pwHint":       "Hindi bababa sa 8 character, may halong letra at numero o simbolo.",
  "auth.confirm":      "Kumpirmahin ang password",
  "auth.wait":         "Sandali lang…",
  "auth.createBtn":    "Gumawa ng account",
  "auth.loginBtn":     "Mag-log in",
  "auth.haveAccount":  "May account ka na? ",
  "auth.loginLink":    "Mag-log in",
  "auth.newHere":      "Bago ka rito? ",
  "auth.createLink":   "Gumawa ng account",
  "auth.pwMin":        "Dapat hindi bababa sa 8 character ang password.",
  "auth.pwMax":        "Hindi dapat lumampas sa 128 character ang password.",
  "auth.pwMix":        "Dapat may halong letra at numero o simbolo ang password.",
  "auth.nameRequired": "Pakilagay ang pangalan na ipapakita.",
  "auth.mismatch":     "Hindi magkapareho ang mga password.",
  "auth.registerFail": "Hindi natuloy ang pagrehistro.",
  "auth.loginFail":    "Hindi natuloy ang pag-log in.",
};

const DICTS = {
  en: { ...EN, ...RESULTS_EN, ...PAGES_EN, ...EMAIL_EN },
  tl: { ...TL, ...RESULTS_TL, ...PAGES_TL, ...EMAIL_TL },
};

function fill(text, vars) {
  return text.replace(/\{(\w+)\}/g, (_, k) =>
    vars && vars[k] !== undefined ? vars[k] : `{${k}}`
  );
}

// Plain function (usable outside components). Falls back to English, then to the key.
export function translate(lang, key, vars) {
  const text = (DICTS[lang] && DICTS[lang][key]) || DICTS.en[key] || key;
  return fill(text, vars);
}

// Default value = English, so components still work if no provider is mounted yet.
const LanguageContext = createContext({
  lang: "en",
  setLang: () => {},
  t: (key, vars) => translate("en", key, vars),
});

function readSavedLang() {
  try {
    return localStorage.getItem(STORAGE_KEY) === "tl" ? "tl" : "en";
  } catch {
    return "en";
  }
}

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(readSavedLang);

  const setLang = useCallback((next) => {
    const value = next === "tl" ? "tl" : "en";
    setLangState(value);
    try { localStorage.setItem(STORAGE_KEY, value); } catch { /* ignore */ }
    document.documentElement.lang = value === "tl" ? "fil" : "en";
  }, []);

  const value = useMemo(
    () => ({ lang, setLang, t: (key, vars) => translate(lang, key, vars) }),
    [lang, setLang]
  );

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLang() {
  return useContext(LanguageContext);
}

// Small EN | TL switch. Step 5 puts this in the header.
export function LanguageToggle() {
  const { lang, setLang } = useLang();
  const btn = (code, label) => (
    <button
      type="button"
      onClick={() => setLang(code)}
      aria-pressed={lang === code}
      style={{
        fontFamily: "inherit",
        fontSize: "0.75rem",
        fontWeight: 600,
        padding: "0.3rem 0.6rem",
        border: "1px solid #c7d2f8",
        background: lang === code ? "#1E3A8A" : "#EEF2FF",
        color: lang === code ? "#fff" : "#1E3A8A",
        cursor: "pointer",
      }}
    >
      {label}
    </button>
  );
  return (
    <div role="group" aria-label="Language" style={{ display: "inline-flex", borderRadius: 6, overflow: "hidden" }}>
      {btn("en", "EN")}
      {btn("tl", "TL")}
    </div>
  );
}