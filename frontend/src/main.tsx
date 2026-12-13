import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { useReducedMotion } from "framer-motion";
import { AdminPanel } from "./AdminPanel";
import { GiftRoom } from "./GiftRoom";
import { Artwork, Plane } from "./PrizeDial";
import { InviteFriend, WheelSheet } from "./WheelSheet";
import { ApiError, api, login, tg, type WheelProfile as Profile, type Sector } from "./api";
import { odds, wheelFaces } from "./giftArt";
import { WinResult } from "./WinResult";
import telegramRose from "./assets/gifts/standard_rose.webp";
import "./style.css";
import "./bears-wheel.css";

import "./rose.css";
import "./tidy.css";
import "./rose-studio.css";
import "./studio.css";

const section = new URLSearchParams(location.search).get("section");
const adminPage = location.pathname === "/admin" || section === "admin";
const message = (error: unknown) => error instanceof Error ? error.message : String(error);
const wait = (ms: number) => new Promise<void>(resolve => window.setTimeout(resolve, ms));
type Outcome = { id: string; sector: number; sectors: Sector[]; prize: Sector & {amount?: number}; status: string; card?: string };
type PendingSpin = { key: string; version: number };

function pendingKey(profile: Profile) {
  return "rose-spin:pending:" + profile.ref;
}

function exchangeKey(profile: Profile) {
  return "rose-spin:exchange:" + profile.ref;
}

function readPending(profile: Profile): PendingSpin | null {
  try {
    const data = JSON.parse(sessionStorage.getItem(pendingKey(profile)) || "null");
    return data && typeof data.key === "string" && Number.isInteger(data.version) ? data : null;
  } catch {
    return null;
  }
}

function App() {
  const reduced = useReducedMotion();
  const [profile, setProfile] = useState<Profile>();
  const [sectors, setSectors] = useState<Sector[]>([]);
  const [notice, setNotice] = useState("");
  const [requiresRegistration, setRequiresRegistration] = useState(false);
  const [busy, setBusy] = useState(false);
  const [spinning, setSpinning] = useState(false);
  const [pending, setPending] = useState<PendingSpin | null>(null);
  const [exchange, setExchange] = useState<string | null>(null);
  const [angle, setAngle] = useState(0);
  const [invite, setInvite] = useState(section === "invite");
  const [outcome, setOutcome] = useState<Outcome>();
  const [now, setNow] = useState(Date.now);
  const active = useRef(false);
  const serverOffset = useRef(0);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  async function refresh() {
    const next = await api<Profile>(adminPage ? "me?view=admin" : "me?view=wheel");
    setProfile(next);
    setSectors(next.wheel.sectors);
    serverOffset.current = Date.parse(next.server_time) - Date.now();
    return next;
  }

  async function boot() {
    setNotice("");
    setRequiresRegistration(false);
    try {
      await login();
      const next = await refresh();
      const savedSpin = readPending(next);
      setPending(savedSpin);
      setExchange(sessionStorage.getItem(exchangeKey(next)));
      if (!adminPage && !savedSpin && next.award_choice) {
        setOutcome({...next.award_choice, sector: -1, sectors: next.wheel.sectors});
      }
    } catch (error) {
      setRequiresRegistration(error instanceof ApiError && error.status === 403);
      setNotice(message(error));
    }
  }
  useEffect(() => { void boot(); }, []);

  async function act(fn: () => Promise<void>) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setNotice("");
    try {
      await fn();
      await refresh();
    } catch (error) {
      setNotice(message(error));
    } finally {
      setBusy(false);
      setSpinning(false);
      active.current = false;
    }
  }

  async function buy() {
    if (!tg) throw Error("Открой мини‑апп в Telegram, чтобы купить прокрут.");
    const {url} = await api<{url: string}>("paid-spin", "POST");
    const open = tg.openInvoice?.bind(tg);
    if (!open || tg.isVersionAtLeast?.("6.1") === false) {
      tg.openTelegramLink(url);
      return;
    }
    const status = await new Promise<string>(resolve => open(url, resolve));
    if (status === "failed") throw Error("Telegram не подтвердил оплату.");
    if (status === "paid" || status === "pending") {
      for (let i = 0; i < 4; i++) {
        await wait(700);
        if ((await refresh()).balance > (profile?.balance ?? 0)) return;
      }
      setNotice("Прокрут появится после подтверждения оплаты.");
    }
  }

  async function roll() {
    if (!profile) return;
    const storageKey = pendingKey(profile);
    const request = pending ?? {key: crypto.randomUUID(), version: profile.wheel.id};
    sessionStorage.setItem(storageKey, JSON.stringify(request));
    setPending(request);
    let result: Outcome;
    try {
      result = await api<Outcome>("spin/" + request.key + "?version=" + request.version, "POST");
    } catch (error) {
      if (error instanceof ApiError && [403, 409, 422].includes(error.status)) {
        sessionStorage.removeItem(storageKey);
        setPending(null);
        await refresh();
        throw error;
      }
      if (error instanceof ApiError) throw error;
      throw Error("Связь прервалась. Нажми «Проверить прокрут», чтобы получить результат этой попытки.");
    }
    const face = wheelFaces(result.sectors).find(item => item.sector === result.sector);
    setSectors(result.sectors);
    if (face) {
      setSpinning(true);
      const target = (450 - face.mid) % 360;
      setAngle(previous => previous - previous % 360 + 1440 + target);
      if (!reduced) tg?.HapticFeedback?.impactOccurred("medium");
      await wait(reduced ? 0 : 3750);
    }
    setOutcome(result);
    sessionStorage.removeItem(storageKey);
    setPending(null);
  }

  async function redeem() {
    if (!profile) return;
    const storageKey = exchangeKey(profile);
    const key = exchange ?? crypto.randomUUID();
    sessionStorage.setItem(storageKey, key);
    setExchange(key);
    let response: {status: string};
    try {
      response = await api("petals/redeem/" + key, "POST");
    } catch (error) {
      if (error instanceof ApiError && [403, 409, 422].includes(error.status)) {
        sessionStorage.removeItem(storageKey);
        setExchange(null);
      }
      throw error;
    }
    sessionStorage.removeItem(storageKey);
    setExchange(null);
    setNotice(response.status === "delivered" ? "Роза отправлена в Telegram."
      : response.status === "review" ? "Обмен принят. Статус выдачи уточняется."
      : "Обмен принят. Роза поставлена в очередь на отправку.");
  }

  async function chooseAward(action: "receive" | "exchange") {
    if (!outcome) return;
    try {
      const reply = await api<{status: string; spins?: number}>(`gift-decision/${outcome.id}/${action}`, "POST");
      setOutcome(undefined);
      if (reply.status === "exchanged") setNotice(`+${reply.spins} к балансу`);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setOutcome(undefined);
        await refresh();
      }
      throw error;
    }
  }

  if (!profile) {
    const botLink = "https://t.me/RoseDropBot?start=wheel";
    return <main className="rose-entry wheel-loading">
      <img src={telegramRose} width="64" height="64" alt=""/>
      <p role="status">{requiresRegistration ? "Пройди проверку в боте, чтобы открыть колесо." : notice || "Открываем колесо…"}</p>
      {requiresRegistration ? <a className="entry-action" href={botLink} onClick={event => {
        if (tg) { event.preventDefault(); tg.openTelegramLink(botLink); }
      }}>Перейти в бот</a> : notice && <button className="entry-action" onClick={boot}>Попробовать ещё раз</button>}
    </main>;
  }
  if (adminPage) {
    return <AdminPanel profile={profile} refresh={refresh} />;
  }
  if (profile.missing_subscriptions?.length || profile.subscription_error) {
    const verify = profile.ref.split("?")[0] + "?start=news";
    return <main className="rose-entry">
      <img src={telegramRose} width="70" height="70" alt="" />
      <h1>Подписка для доступа</h1>
      {profile.subscription_error ? <p role="status">{profile.subscription_error}</p> : <>
        <p>Подпишись на каналы ниже, чтобы открыть Rose Spin.</p>
        {profile.missing_subscriptions?.map(({ title, url }, index) => <p key={url + index}>
          <a className="rose-link" href={url} onClick={event => {
            if (tg) { event.preventDefault(); tg.openTelegramLink(url); }
          }}>Подписаться · {title}</a>
        </p>)}
      </>}
      <button onClick={boot}>Проверить подписку</button>
      <p><a className="rose-link" href={verify} onClick={event => {
        if (tg) { event.preventDefault(); tg.openTelegramLink(verify); }
      }}>Перейти в бот</a></p>
    </main>;
  }
  const left = profile.next_bonus
    ? Math.max(0, Math.ceil((Date.parse(profile.next_bonus) - now - serverOffset.current) / 1000))
    : 0;
  const streakExpired = !!profile.next_bonus &&
    now + serverOffset.current >= Date.parse(profile.next_bonus) + 86_400_000;
  const prize = outcome?.prize;
  const wonGift = prize?.kind === "gift" || prize?.kind === "demo";
  return <main className="roulette-page">
    <div className="ui-content">
      <GiftRoom u={profile} sectors={sectors} angle={angle} busy={busy || !!outcome} reduced={!!reduced}
        spinning={spinning} recovering={!!pending} left={left} streakExpired={streakExpired}
        roll={() => void act(roll)} buy={() => void act(buy)}
        claim={() => void act(async () => { await api("daily", "POST"); })}
        exchangePending={!!exchange} redeem={() => void act(redeem)}/>
      {notice && <p className="wheel-notice" role="status">{notice}</p>}
    </div>
    {invite && <WheelSheet label="Приглашение в Rose Spin" close={() => setInvite(false)}>
      <h2>Пригласи друга</h2><p>Подтверждено друзей — {profile.friends}. Ожидают подтверждения — {profile.friends_pending}.</p>
      <p>За каждых {profile.referral_target} подтверждённых друзей начислим ещё {profile.referral_reward} к балансу прокрутов.</p>
      <InviteFriend reference={profile.ref}/>
    </WheelSheet>}
    {outcome && prize && <WheelSheet label="Результат прокрута" close={() => setOutcome(undefined)} className={wonGift ? "win-sheet" : prize.kind === "empty" ? "empty-spin-sheet" : undefined}>
      {wonGift ? <WinResult prize={prize} status={outcome.status} card={outcome.card}
        reference={profile.ref} reduced={!!reduced} close={() => setOutcome(undefined)}
        busy={busy} notice={notice} choose={action => void act(() => chooseAward(action))}/> : prize.kind === "empty" ? <>
      <div className="flight" aria-hidden="true">
        <svg viewBox="0 0 300 100">
          <path d="M4 81C92 106 124 4 77 30S90 108 151 50" fill="none" stroke="#9edfff" strokeWidth="2" strokeDasharray="4 6" strokeLinecap="round"/>
        </svg>
        <div><Plane size={56}/></div>
      </div>
      <h2>Без приза</h2>
      <p>{busy ? "Обновляем баланс…" : `Осталось прокрутов · ${profile.balance}`}</p>
      <button className="bears-primary" onClick={() => setOutcome(undefined)}>К колесу</button>
    </> : <>
      <div className={"showpiece result-art result-" + prize.kind}>
        <Artwork prize={prize} animated={!reduced}/>
      </div>
      <h2>{prize.title}</h2>
      <small>Шанс выпадения {odds(prize, outcome.sectors)}</small>
      {prize.kind === "bonus" && <p>На баланс начислено прокрутов: {prize.amount ?? 1}.</p>}
      {prize.kind === "petal" && <p>Лепесток добавлен. Собери {profile.petal_target ?? 25}, чтобы обменять их на розу.</p>}
      <button className="bears-primary" onClick={() => setOutcome(undefined)}>Продолжить</button></>}
    </WheelSheet>}
  </main>;
}

createRoot(document.getElementById("root")!).render(<App/>);
