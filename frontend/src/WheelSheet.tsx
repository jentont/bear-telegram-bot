import {useEffect, useRef, type ReactNode} from "react";
import {api, tg} from "./api";

export function WheelSheet({label, close, children, className = ""}: {
  label: string; close: () => void; children: ReactNode; className?: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => { node?.close(); };
  }, []);
  return (
    <dialog ref={dialog} className={`bears-sheet ${className}`} aria-label={label}
      onCancel={close}
      onClick={event => { if (event.target === event.currentTarget) close(); }}>
      <div className="bears-sheet-content">
        <button type="button" className="sheet-handle" aria-label="Закрыть" onClick={close}><span/></button>
        {children}
      </div>
    </dialog>
  );
}

export function InviteFriend({reference}: {reference: string}) {
  const url = "https://t.me/share/url?url=" + encodeURIComponent(reference);
  const preparing = useRef(false);
  async function share() {
    if (!tg || preparing.current) return;
    preparing.current = true;
    try {
      if (tg.shareMessage && tg.isVersionAtLeast?.("8.0")) {
        const prepared = await api<{ id: string }>("invitation", "POST");
        tg.shareMessage(prepared.id);
      } else {
        tg.openTelegramLink(url);
      }
    } catch {
      tg.openTelegramLink(url);
    } finally {
      preparing.current = false;
    }
  }
  return <a className="bears-primary" href={url} target="_blank" rel="noreferrer" onClick={event => {
    if (tg?.openTelegramLink) {
      event.preventDefault();
      void share();
    }
  }}>Пригласить друга</a>;
}
