import { ArrowUpRight } from "lucide-react";
import { tg, type Sector } from "./api";
import { giftArt } from "./giftArt";
import { Artwork } from "./PrizeDial";
import hearts from "./assets/utya-hearts.webp";
import heartsStill from "./assets/utya-hearts-still.webp";

const colors = ["#8655ec", "#ffba1c", "#e7f2ff", "#95e7fb", "#ff628d", "#8ce69f"];

export function WinResult({prize, status, card, reference, reduced, close, busy, notice, choose}: {
  prize: Sector; status: string; card?: string; reference: string; reduced: boolean; close: () => void;
  busy: boolean; notice: string; choose: (action: "receive" | "exchange") => void;
}) {
  const demo = prize.kind === "demo";
  const canChoose = status === "choice" && !!prize.exchange_spins;
  const chat = reference.split("?")[0];
  const share = new URL("https://t.me/share/url");
  share.searchParams.set("url", reference);
  share.searchParams.set("text", demo ? "Попробуй колесо Rose Spin!"
    : `Мне выпал приз в Rose Spin — ${prize.title}!`);

  return <>
    {!reduced && <div className="win-confetti" aria-hidden="true">
      {Array.from({length: 32}, (_, i) => <i key={i} style={{
        left: `${(i * 43 + 4) % 98}%`,
        top: `${9 + (i * 31) % 86}%`,
        backgroundColor: colors[i % colors.length],
        rotate: `${(i * 53) % 180}deg`,
        animationDelay: `${(i % 8) * 55}ms`,
      }}/>)}
    </div>}
    <div className="win-art">
      {!!prize.price && <span className="win-stars" aria-label={`Стоимость подарка: ${prize.price} Stars`}>
        {prize.price} <span className="win-star-icon" aria-hidden="true"/>
      </span>}
      {card && !giftArt(prize) ? <img className="win-banner" src={card} alt=""/>
        : <Artwork prize={prize} animated={!reduced}/>}
    </div>
    <h2 className="win-title">Поздравляем!</h2>
    <p className="win-prize">Твой выигрыш — {prize.title}</p>
    <a className="win-share" href={share.href} target="_blank" rel="noreferrer" onClick={event => {
      if (tg?.openTelegramLink) {
        event.preventDefault();
        tg.openTelegramLink(share.href);
      }
    }}>
      <img src={reduced ? heartsStill : hearts} alt=""/>
      <span>Похвастаться друзьям</span>
      <ArrowUpRight size={16} aria-hidden="true"/>
    </a>
    <p className="win-status">{canChoose ? (demo ? "Пробный результат. Выбери, как забрать приз."
      : prize.delivery === "manual" ? "Можно обменять приз на прокруты в течение 10 минут. Подарок отправим с аккаунта."
      : "Выбери подарок или прокруты. Через 10 минут бот отправит подарок автоматически.")
      : demo ? "Пробный прокрут без выдачи подарка."
      : status === "delivered" ? "Подарок уже отправлен в Telegram."
      : prize.delivery === "manual" ? "Приз ожидает отправки с аккаунта."
      : status === "review" ? "Бот сообщит статус после проверки."
      : "Выигрыш сохранён. Бот отправит подарок в Telegram."}</p>
    {notice && <p className="win-status" role="status">{notice}</p>}
    {canChoose ? <div className="win-actions">
      <button className="win-exchange bears-secondary" disabled={busy} onClick={() => choose("exchange")}>
        Обменять на +{prize.exchange_spins} прокрутов
      </button>
      <button className="bears-primary" disabled={busy} onClick={() => choose("receive")}>Получить</button>
    </div> : demo || status === "delivered"
      ? <button className="bears-primary" onClick={close}>Продолжить</button>
      : <a className="bears-primary" href={chat} target="_blank" rel="noreferrer" onClick={event => {
        if (tg?.openTelegramLink) {
          event.preventDefault();
          tg.openTelegramLink(chat);
        }
      }}>Получить</a>}
  </>;
}
