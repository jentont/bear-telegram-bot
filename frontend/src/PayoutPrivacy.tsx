import { useState } from "react";
import { Shield } from "lucide-react";
import { api } from "./api";
import { WheelSheet } from "./WheelSheet";

export function PayoutPrivacy({ isPrivate, onChange }: {
  isPrivate: boolean;
  onChange: (isPrivate: boolean) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);

  async function toggle(enabled: boolean) {
    setBusy(true);
    setError("");
    try {
      const result = await api<{ private: boolean }>("privacy/" + !enabled, "POST");
      onChange(result.private);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  return <footer className="privacy-footer">
    <button className="privacy-trigger" onClick={() => setOpen(true)}>
      <Shield size={14} aria-hidden="true"/> Приватность
    </button>
    {open && <WheelSheet label="Приватность результатов" close={() => setOpen(false)}>
      <h2>Приватность</h2>
      <p>По умолчанию результаты публикуются анонимно.</p>
      <label className="privacy-option">
        <input type="checkbox" checked={!isPrivate} disabled={busy}
          onChange={(event) => void toggle(event.target.checked)}/>
        Показывать моё имя в будущих публикациях
      </label>
      {error && <p role="status">{error}</p>}
    </WheelSheet>}
  </footer>;
}
