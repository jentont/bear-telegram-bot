import {useEffect, useRef, type ReactNode} from "react";
import {tg} from "./api";

export function WheelSheet({label, close, children}: {label: string; close: () => void; children: ReactNode}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => { node?.close(); };
  }, []);
  return (
    <dialog ref={dialog} className="bears-sheet" aria-label={label}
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
  return <a className="bears-primary" href={url} target="_blank" rel="noreferrer" onClick={event => {
    if (tg?.openTelegramLink) {
      event.preventDefault();
      tg.openTelegramLink(url);
    }
  }}>Пригласить друга</a>;
}
