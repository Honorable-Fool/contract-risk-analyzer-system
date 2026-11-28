import { useState } from "react";
import { useLang } from "../i18n";

// A password box with a Show / Hide button. Takes the same props as a normal <input>.
export default function PasswordInput(props) {
  const { t } = useLang();
  const [visible, setVisible] = useState(false);

  return (
    <div className="pw-wrap">
      <input {...props} type={visible ? "text" : "password"} />
      <button
        type="button"
        className="pw-toggle"
        onClick={() => setVisible((v) => !v)}
        aria-pressed={visible}
        aria-label={visible ? t("pw.hide") : t("pw.show")}
      >
        {visible ? t("pw.hide") : t("pw.show")}
      </button>
    </div>
  );
}