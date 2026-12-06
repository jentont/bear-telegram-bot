import { useState, type FormEvent } from "react";
import { api, type Sector } from "./api";
import { Artwork } from "./PrizeDial";

type Gift = { id: string; price: number; emoji: string };
type Limits = { daily: number; monthly: number; per_user: number };
type Catalog = { gifts: Gift[]; balance: number | null; limits: Limits };

const knownTitles: Record<string, string> = {
  "5168103777563050263": "Роза",
  "5168043875654172773": "Кубок",
  "5170144170496491616": "Торт",
  "5170145012310081615": "Сердце",
  "5170233102089322756": "Мишка",
  "5170250947678437525": "Подарочная коробка",
  "5170314324215857265": "Букет",
  "5170521118301225164": "Бриллиант",
  "5170564780938756245": "Ракета",
  "5170690322832818290": "Кольцо",
  "6028601630662853006": "Шампанское",
};
const headings = {
  daily: "Лимит в день, Stars",
  monthly: "Лимит в месяц, Stars",
  per_user: "Лимит на участника, Stars",
} as const;

export function GiftCatalog({ sectors, onAdded }: {
  sectors: Sector[];
  onAdded: () => Promise<void>;
}) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [selected, select] = useState("");
  const [title, setTitle] = useState("");
  const [weight, setWeight] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const gift = catalog?.gifts.find((item) => item.id === selected);
  const existing = !!gift && sectors.some((s) => s.kind === "gift" && s.gift === gift.id);
  const weightSum = sectors.reduce((sum, s) => sum + s.weight, 0);
  const chance = Number(weight) > 0
    ? (100 * Number(weight) / (weightSum + Number(weight))).toLocaleString("ru", { maximumSignificantDigits: 4 })
    : "";

  function choose(id: string) {
    select(id);
    setTitle(knownTitles[id] ?? "");
  }

  async function load() {
    setBusy(true);
    setNote("");
    try {
      const result = await api<Catalog>("admin/gift-catalog");
      setCatalog(result);
      choose(result.gifts.find((item) => item.id === "5168103777563050263")?.id ?? result.gifts[0]?.id ?? "");
    } catch (error) {
      setNote(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!gift) return;
    const fields = new FormData(event.currentTarget);
    const numbers = Object.fromEntries(
      ["quantity", ...Object.keys(headings)].map((key) => [key, Number(fields.get(key))]),
    );
    setBusy(true);
    setNote("");
    try {
      await api("admin/gift-catalog", "POST", {
        ...numbers, gift: gift.id, title: title.trim(), weight: Number(weight), price: gift.price,
      });
      setNote(catalog?.balance === null ? "Подарок добавлен. Выдача с аккаунта вручную." : "Подарок добавлен на колесо. Telegram спишет Stars с баланса бота при выдаче.");
      try {
        await onAdded();
      } catch {
        setNote("Подарок сохранён. Открой админку заново, чтобы увидеть обновлённое колесо.");
      }
    } catch (error) {
      setNote(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  return <section>
    <h2>Подарки Telegram</h2>
    <button type="button" disabled={busy} onClick={() => void load()}>
      {catalog ? "Обновить каталог" : "Открыть каталог"}
    </button>
    {catalog && catalog.balance !== null && <p>Баланс бота · {catalog.balance} ⭐</p>}
    {catalog && <label>Подарок
      <select value={selected} onChange={(e) => choose(e.target.value)}>
        {catalog.gifts.map((item) => <option key={item.id} value={item.id}>
          {item.emoji} {knownTitles[item.id] ?? item.id} · {item.price} ⭐
        </option>)}
      </select>
    </label>}
    {catalog && gift && <form onSubmit={(event) => void save(event)}>
      <div className="admin-gift-preview">
        <Artwork prize={{ kind: "gift", title: title || gift.emoji, weight: 1, gift: gift.id, emoji: gift.emoji }} />
      </div>
      {existing ? <p>Подарок уже есть на колесе.</p> : <>
        <label>Название приза<input value={title} maxLength={60} onChange={(e) => setTitle(e.target.value)} required /></label>
        <label>Запас подарков<input type="number" name="quantity" min={1} max={100000} step={1} required /></label>
        <label>Вес нового сектора<input type="number" value={weight} min={1} max={100000000} step={1}
          onChange={(e) => setWeight(e.target.value)} required /></label>
        <p>Сумма весов текущих секторов · {weightSum}. {chance && `Шанс нового сектора · ${chance}%.`}</p>
        {(Object.keys(headings) as (keyof Limits)[]).map((key) =>
          <label key={key}>{headings[key]}
            <input key={gift.id} type="number" name={key} min={gift.price} step={1}
              defaultValue={catalog.limits[key] || undefined} required />
          </label>)}
        {catalog.balance !== null && catalog.balance < gift.price && <p>Для этого подарка на балансе нужно минимум {gift.price} ⭐.</p>}
        <button disabled={busy || catalog.balance !== null && catalog.balance < gift.price}>Добавить подарок на колесо</button>
      </>}
    </form>}
    {note && <p role="status">{note}</p>}
  </section>;
}
