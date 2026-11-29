import { useState } from "react";
import { api } from "./api";

export function PayoutPrivacy({ isPrivate, onChange }: {
  isPrivate: boolean;
  onChange: (isPrivate: boolean) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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

  return <details className="payout-privacy">
    <summary>Имя в канале результатов</summary>
    <label>
      <input type="checkbox" checked={!isPrivate} disabled={busy}
        onChange={(event) => void toggle(event.target.checked)}/>
      Показывать мой @username или имя в будущих публикациях
    </label>
    {error && <p role="status">{error}</p>}
  </details>;
}
