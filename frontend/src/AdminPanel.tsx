import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api } from "./api";
import { ChannelSetup } from "./ChannelSetup";
import { GiftCatalog } from "./GiftCatalog";
import { LogPanel } from "./LogPanel";
import type { WheelProfile } from "./api";
import "./management.css";

type Account = { telegram_id: number; username: string | null };
type AccountResponse = { account?: Account | null; step?: "code" | "password" };

function DeliveryAccount() {
  const [account, setAccount] = useState<Account | null>();
  const [step, setStep] = useState<"start" | "code" | "password" | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const path = "admin/delivery-account";

  useEffect(() => {
    api<AccountResponse>(path).then(result => setAccount(result.account ?? null))
      .catch(error => { setAccount(null); setNotice(error.message); });
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const form = event.currentTarget;
    const starting = step === "start";
    const input = starting ? {
      api_id: Number(fields.get("api_id")),
      api_hash: String(fields.get("api_hash")).trim(),
      phone: String(fields.get("phone")).replace(/\s/g, ""),
    } : { step, value: String(fields.get("value")) };
    setBusy(true);
    setNotice("");
    try {
      const result = await api<AccountResponse>(path + (starting ? "/start" : "/finish"), "POST", input);
      form.reset();
      setStep(result.step ?? null);
      if (result.account) setAccount(result.account);
    } catch (error) {
      if (!starting) form.reset();
      if (error instanceof ApiError && error.status === 409) setStep("start");
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  async function unlink() {
    if (!window.confirm("Убрать подключение этого аккаунта из Rose Spin?")) return;
    setBusy(true);
    try {
      await api(path, "DELETE");
      setAccount(null);
      setNotice("Аккаунт отключён от Rose Spin. Сессию можно завершить в разделе «Устройства» Telegram.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  return <section>
    <h2>Аккаунт для выдачи</h2>
    <p>Выигранные подарки выдаются вручную с личного аккаунта Telegram.</p>
    {account === undefined ? <p role="status">Загружаем подключение…</p> : <>
      <p className="account-state">{account ? `Подключён · ${account.username ? "@" + account.username : "ID " + account.telegram_id}` : "Аккаунт не подключён"}</p>
      {!step && (account
        ? <button disabled={busy} onClick={() => void unlink()}>Отключить аккаунт</button>
        : <button onClick={() => setStep("start")}>Подключить аккаунт</button>)}
    </>}
    {step && <form key={step} onSubmit={submit}>
      {step === "start" ? <>
        <p>Возьмите API ID и API Hash в разделе API development tools на <a href="https://my.telegram.org/apps" target="_blank" rel="noreferrer">my.telegram.org</a>.</p>
        <label>API ID<input name="api_id" inputMode="numeric" pattern="[0-9]+" required /></label>
        <label>API Hash<input name="api_hash" type="password" autoComplete="off" pattern="[0-9a-fA-F]{32}" required /></label>
        <label>Номер Telegram<input name="phone" type="tel" placeholder="+79991234567" autoComplete="off" required /></label>
      </> : <label>
        {step === "code" ? "Код из Telegram" : "Пароль двухэтапной защиты"}
        <input name="value" type={step === "password" ? "password" : "text"}
          inputMode={step === "code" ? "numeric" : undefined}
          autoComplete={step === "code" ? "one-time-code" : "off"} required />
      </label>}
      <div className="management-actions">
        <button disabled={busy}>{step === "start" ? "Получить код" : "Подключить аккаунт"}</button>
        <button type="button" disabled={busy} onClick={() => { setStep(null); setNotice(""); }}>Отмена</button>
      </div>
    </form>}
    {!!notice && <p role="status">{notice}</p>}
  </section>;
}

type Award = { id: string; uid: number; username: string | null; title: string; gift: string; can_confirm: boolean };

function AccountAwards() {
  const [awards, setAwards] = useState<Award[]>([]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    setAwards(await api<Award[]>("admin/delivery-account/awards"));
  }

  useEffect(() => { load().catch(error => setNote(error.message)); }, []);

  async function confirm(event: FormEvent<HTMLFormElement>, award: Award) {
    event.preventDefault();
    const evidence = String(new FormData(event.currentTarget).get("evidence")).trim();
    setBusy(true);
    setNote("");
    try {
      await api(`admin/reconcile/${award.id}/gift`, "POST", { delivered: true, evidence });
      await load();
      setNote("Выдача подтверждена.");
    } catch (error) {
      setNote(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  return <section className="management-awards">
    <h2>Подарки на выдачу</h2>
    <button disabled={busy} onClick={() => void load().catch(error => setNote(error.message))}>Обновить список</button>
    {!awards.length && <p>Нет заявок на ручную выдачу.</p>}
    {awards.map(award => <details key={award.id}>
      <summary>{award.title} · {award.username ? "@" + award.username : award.uid}</summary>
      <p>Получатель · Telegram ID {award.uid}<br/>Подарок · ID {award.gift}</p>
      {award.username && <a href={`https://t.me/${encodeURIComponent(award.username)}`} target="_blank" rel="noreferrer">Открыть профиль получателя</a>}
      {award.can_confirm ? <form onSubmit={event => void confirm(event, award)}>
        <label>Подтверждение отправки<input name="evidence" minLength={5} maxLength={400} placeholder="Ссылка или описание отправки" required /></label>
        <button disabled={busy}>Отметить как выданный</button>
      </form> : <p>Подтверждение откроется через 10 минут после постановки в очередь.</p>}
    </details>)}
    {!!note && <p role="status">{note}</p>}
  </section>;
}

const tabs = { channel: "Канал побед", channels: "Подписки", gifts: "Подарки", account: "Аккаунт выдачи" } as const;

export function AdminPanel({profile, refresh}: {profile: WheelProfile; refresh: () => Promise<unknown>}) {
  const [tab, setTab] = useState<keyof typeof tabs>(() => new URLSearchParams(location.search).get("tab") === "channels" ? "channels" : "channel");
  if (profile.role !== "Owner" && profile.role !== "Administrator") {
    return <main className="management-panel"><p>Раздел доступен администраторам.</p></main>;
  }
  return <main className="management-panel">
    <header>
      <a href="/">← К колесу</a>
      <h1>Управление Rose Spin</h1>
    </header>
    <nav aria-label="Разделы управления">
      {(Object.entries(tabs) as [keyof typeof tabs, string][])
        .filter(([key]) => key !== "account" || profile.role === "Owner")
        .map(([key, name]) => <button key={key} onClick={() => setTab(key)} aria-pressed={key === tab}>{name}</button>)}
    </nav>
    {tab === "channel" && <LogPanel />}
    {tab === "channels" && <ChannelSetup />}
    {tab === "gifts" && <GiftCatalog sectors={profile.wheel.sectors} onAdded={async () => { await refresh(); }} />}
    {tab === "account" && <><DeliveryAccount /><AccountAwards /></>}
  </main>;
}
