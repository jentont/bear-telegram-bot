import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import "./bear.css";
import {Artwork} from "./PrizeDial";
import {InviteFriend, WheelSheet} from "./WheelSheet";
import {GiftRoom} from "./GiftRoom";
import {odds,wheelFaces} from "./giftArt";
import "./room.css";
import "./winter.css";
import { Controls } from "./Controls";
import { PayoutPrivacy } from "./PayoutPrivacy";
import { GiftCatalog } from "./GiftCatalog";
import { Traffic } from "./Traffic";
import { LogPanel as Admin } from "./LogPanel";
import { api, login, tg, type Profile, type Sector } from "./api";
import "./style.css";
import "./admin.css";
import "./bears-wheel.css";
import { useReducedMotion } from "framer-motion";
const section = new URLSearchParams(location.search).get("section");
const adminPage = location.pathname === "/admin" || section === "admin";
function App() {
  const reduced = useReducedMotion();
  const [u, set] = useState<Profile>(),
    [note, say] = useState(""),
    [busy, lock] = useState(false),
    [angle, rotate] = useState(0),
    [sectors, wheel] = useState<Sector[]>([]);
  const [inviting, setInviting] = useState(section === "invite");
  const [won, result] = useState<Sector & {status:string; probability:string}>();
  const serverOffset = useRef(0);
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  async function refresh() {
    const profile = await api<Profile>("me");
    serverOffset.current = Date.parse(profile.server_time) - Date.now();
    set(profile);
    wheel(profile.wheel.sectors);
  }
  async function boot() {
    try {
      say("");
      await login();
      await refresh();
    } catch (e) {
      say(String(e instanceof Error ? e.message : e));
    }
  }
  useEffect(() => {
    void boot();
  }, []);
  const active = useRef(false);
  async function act(fn: () => Promise<void>) {
    if (active.current) return;
    active.current = true;
    lock(true);
    say("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      say(String(e));
    } finally {
      lock(false);
      active.current = false;
    }
  }
  async function buySpin() {
    const open = tg?.openInvoice?.bind(tg);
    if (!open) throw Error("Откройте оплату в Telegram.");
    const {url} = await api<{url: string}>("paid-spin", "POST");
    const status = await new Promise<string>((resolve) => open(url, resolve));
    if (status === "failed") throw Error("Платёж не прошёл.");
    if (status === "paid" || status === "pending") {
      for (let i = 0; i < 4; i++) {
        await new Promise((resolve) => window.setTimeout(resolve, 700));
        const profile = await api<Profile>("me");
        if (profile.balance > (u?.balance ?? 0)) return;
      }
      say("Прокрут появится после подтверждения оплаты Telegram.");
    }
  }
  async function roll() {
    const key = sessionStorage.getItem("pending-spin") ?? crypto.randomUUID();
    sessionStorage.setItem("pending-spin", key);
    const s = await api<{
      sector: number;
      sectors: Sector[];
      prize: Sector;
      status: string;
    }>("spin/" + key + "?version=" + u!.wheel.id, "POST");
    wheel(s.sectors);
    const face = wheelFaces(s.sectors).find(item => item.sector === s.sector);
    if (!face) throw new Error("Сектор результата отсутствует на колесе");
    const target = (450 - face.mid) % 360;
    rotate(angle - (angle % 360) + 1440 + target);
    tg?.HapticFeedback?.impactOccurred("medium");
    await new Promise((r) => setTimeout(r, reduced?30:3750));
    sessionStorage.removeItem("pending-spin");
    result({ ...s.prize, status: s.status, probability: odds(s.sectors[s.sector], s.sectors) });
  }
  if (!u) {
    return <main className="wheel-entry">
      <p role="status">{note || "Загрузка колеса…"}</p>
      {note && <button onClick={boot}>Повторить</button>}
    </main>;
  }

  if (adminPage) {
    return <main><section className="admin-page">
      <h1>Администрирование</h1>
      {u.admin ? <><GiftCatalog sectors={u.wheel.sectors} onAdded={refresh}/><Admin/><Traffic/><Controls sectors={u.wheel.sectors}/></> : <p>Раздел доступен администраторам.</p>}
      <a href="/">Вернуться к колесу</a>
    </section></main>;
  }

  const left = u.next_bonus
    ? Math.max(0, Math.ceil((Date.parse(u.next_bonus) - now - serverOffset.current) / 1000))
    : 0;
  return (
    <main className="roulette-page">
      <header><span className="bear-brand">Rose Spin</span></header>
      <div className="ui-content">
        <GiftRoom u={u} sectors={sectors} angle={angle} busy={busy || !!won} reduced={!!reduced}
          spinning={busy && !!sessionStorage.getItem("pending-spin")} left={left}
          roll={() => { void act(roll); }}
          buy={() => { void act(buySpin); }}
          claim={() => { void act(async () => { await api("daily", "POST"); }); }}/>
        <PayoutPrivacy isPrivate={u.private} onChange={(isPrivate) => set(current => current && {...current, private: isPrivate})}/>
      </div>
      {note && <aside role="status">{note}</aside>}
      {inviting && <WheelSheet label="Приглашение в Rose Spin" close={() => setInviting(false)}>
        <h2>Пригласи друга в Rose Spin</h2>
        <p>Подтверждено друзей: {u.friends}. В ожидании: {u.friends_pending}.</p>
        <p>За каждые {u.referral_target} подтверждённых приглашений +{u.referral_reward} к балансу.</p>
        <InviteFriend reference={u.ref}/>
      </WheelSheet>}
      {won && (
        <WheelSheet label="Результат вращения" close={() => result(undefined)}>
          <div className="showpiece"><Artwork prize={won} animated={!reduced}/></div>
          {won.kind === "empty" ? <>
            <h2 className="bears-result-title">Упс..</h2>
            <strong>Не повезло</strong>
            <p>Пригласи друга, чтобы приблизиться к бонусному прокруту.</p>
            <InviteFriend reference={u.ref}/>
          </> : <>
            <h2 className="bears-result-title">{won.title}</h2>
            <small>Вероятность · {won.probability}</small>
            {won.kind === "demo" && <p>Пробный результат. Подарок в Telegram не отправляется.</p>}
            {won.kind === "gift" && <p>{won.status === "delivered" ? "Подарок выдан." : "Выдача ожидает подтверждения."}</p>}
            {won.kind === "bonus" && <p>Попытка начислена.</p>}
          </>}
          <button className="bears-secondary" onClick={()=>result(undefined)}>Продолжить</button>
        </WheelSheet>
      )}
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
