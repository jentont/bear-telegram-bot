import { useState } from "react";
import { api, type Sector } from "./api";
const commands: Record<string, { path: string; example: unknown }> = {
  "Закрепить информацию о канале": { path: "pin", example: {} },
  "Лимиты выдачи в Stars": {
    path: "budget",
    example: { daily: 0, monthly: 0, per_user: 0 },
  },
  "Создать задание канала": {
    path: "campaigns",
    example: {
      title: "",
      chat: "",
      url: "https://t.me/",
      reward: 1,
      mandatory: false,
      sponsor: "",
      hold_hours: 0,
      unit_price: 0,
      capacity: 100000,
    },
  },
  "Сохранить версию колеса": {
    path: "wheel",
    example: {
      sectors: [
        { kind: "empty", title: "Без приза", weight: 75 },
        { kind: "bonus", title: "Ещё попытка", weight: 25 },
      ],
    },
  },
  "Зарезервировать запас подарка": {
    path: "stock/{gift}/{quantity}",
    example: { gift: "", quantity: 0 },
  },
  "Предпросмотр рассылки": {
    path: "broadcast/preview",
    example: { text: "", segment: "active", media_type: "text" },
  },
  "Поставить рассылку в очередь": {
    path: "broadcast/queue",
    example: { text: "", segment: "active", media_type: "text" },
  },
  "Отменить рассылку": { path: "broadcasts/{id}/cancel", example: { id: 0 } },
  "Архивировать кампанию": {
    path: "campaigns/{id}/archive",
    example: { id: 0 },
  },
  "Заблокировать или разблокировать": {
    path: "users/{id}/block/{blocked}",
    example: { id: "", blocked: true },
  },
  "Создать задание": {
    path: "tasks",
    example: {
      title: "",
      description: "",
      method: "friends",
      target: 5,
      period: "once",
      reward: 2,
    },
  },
  "Подтвердить заявку на задание": {
    path: "review-task/{id}/{approved}",
    example: { id: 0, approved: true },
  },
  "Настройки бонусов": {
    path: "game-settings",
    example: {
      welcome: 1,
      daily: [1, 1, 2, 1, 2, 2, 3],
      referral_target: 3,
      referral_reward: 1,
      milestones: { 5: 2, 10: 3, 25: 5 },
    },
  },
  "Очередь ручных проверок": { path: "reviews", example: {} },
  "Проверить приглашение": {
    path: "referral/{id}/{approve}",
    example: { id: "", approve: true },
  },
  "Найти пользователей": { path: "users?q={q}", example: { q: "" } },
  "Назначить роль": {
    path: "roles/{id}?role={role}",
    example: { id: "", role: "Support" },
  },
  "Начислить или списать попытки": {
    path: "users/{id}/credit/{key}",
    example: { id: "", key: "", delta: 1, reason: "" },
  },
  "Статистика рассылок": { path: "broadcasts", example: {} },
  "Добавить акцию": {
    path: "promotions",
    example: {
      title: "",
      description: "",
      url: "https://",
      starts: "",
      ends: "",
    },
  },
  "Финансовая запись": {
    path: "finance-entry",
    example: { category: "fees", amount: 1, reason: "" },
  },
  "Создать промокод": {
    path: "promo",
    example: { code: "", remaining: 10, reward: 1, expires: "" },
  },
  "Рассчитать экономику": {
    path: "forecast",
    example: {
      users: 1000,
      sponsors: 10,
      price: 1.5,
      conversion: 0.7,
      attempts: 2,
      star_cost: 1.5,
      acquisition: 0,
      fees: 0,
    },
  },
  "Вернуть платёж": { path: "refund/{charge}", example: { charge: "" } },
  "Сверить спорную отправку": {
    path: "reconcile/{spin}/{target}",
    example: {
      spin: "",
      target: "public",
      delivered: true,
      message: 0,
      evidence: "",
    },
  },
};
const titles: Record<string, string> = {
  title: "Название",
  chat: "Канал (ID или @username)",
  url: "Ссылка",
  reward: "Награда в попытках",
  mandatory: "Обязательная подписка",
  sectors: "Секторы колеса",
  daily: "Дневной лимит или расписание",
  monthly: "Месячный лимит",
  per_user: "Лимит на участника",
  gift: "ID подарка",
  quantity: "Остаток",
  text: "Сообщение",
  segment: "Сегмент аудитории",
  media_type: "Вид сообщения",
  id: "ID",
  role: "Роль",
  q: "Имя, username или ID",
  key: "Ключ операции",
  delta: "Изменение баланса",
  reason: "Основание",
  code: "Промокод",
  remaining: "Число активаций",
  expires: "Срок в ISO 8601 с часовым поясом",
  approve: "Подтвердить",
  approved: "Подтвердить",
  blocked: "Заблокирован",
  description: "Условия",
  method: "Метод проверки",
  period: "Период",
  target: "Цель",
  unit_price: "Стоимость подписчика, ₽",
  capacity: "Лимит выполнений",
};
const rarePresets = [
  {kind: "gift", gift: "RoseSignedBear", title: "Мишка с росписью от @nudick",
   weight: 10, delivery: "manual", price: 0, art: "standard_bear", rare: true},
  {kind: "gift", gift: "RoseNft", title: "NFT-лот",
   weight: 1, delivery: "manual", price: 0, art: "diamond_ring", rare: true},
  {kind: "gift", gift: "RosePremium3", title: "Telegram Premium · 3 месяца",
   weight: 1, delivery: "premium", months: 3, price: 1000, emoji: "🌟", rare: true},
  {kind: "gift", gift: "RoseMystery", title: "Таинственный знак вопроса",
   weight: 1, delivery: "manual", price: 0, art: "rose_mystery", rare: true},
];

function rareWheel(sectors: Sector[]) {
  const common = sectors.filter((prize) => !rarePresets.some((rare) => rare.gift === prize.gift));
  if (!common.length) common.push({ kind: "empty", title: "Без приза", weight: 1 });
  const target = 1000000 - rarePresets.reduce((sum, prize) => sum + prize.weight, 0);
  const total = common.reduce((sum, prize) => sum + prize.weight, 0);
  const scaled = common.map((prize) => ({ ...prize, weight: Math.max(1, Math.floor(prize.weight * target / total)) }));
  const remainder = target - scaled.reduce((sum, prize) => sum + prize.weight, 0);
  const heaviest = scaled.indexOf(scaled.reduce((a, b) => a.weight >= b.weight ? a : b));
  scaled[heaviest].weight += remainder;
  return [...scaled, ...rarePresets.map((prize) => ({
    ...prize, price: sectors.find((current) => current.gift === prize.gift)?.price ?? prize.price,
  }))];
}

export function Controls({sectors}: {sectors: Sector[]}) {
  const names = Object.keys(commands);
  const [name, select] = useState(names[0]),
    [fields, edit] = useState<Record<string, string>>({}),
    [result, set] = useState(""),
    [busy, lock] = useState(false);
  const example = commands[name].example as Record<string, unknown>;
  function choose(n: string) {
    select(n);
    const shape = commands[n].example as Record<string, unknown>;
    edit(
      Object.fromEntries(
        Object.entries(shape).map(([k, v]) => [
          k,
          k === "key"
            ? crypto.randomUUID()
            : typeof v === "string"
              ? v
              : JSON.stringify(v, null, 2),
        ]),
      ),
    );
    set("");
  }
  async function submit() {
    lock(true);
    try {
      const data = Object.fromEntries(
        Object.entries(example).map(([k, v]) => [
          k,
          typeof v === "string" ? fields[k] : JSON.parse(fields[k]),
        ]),
      );
      const path = commands[name].path.replace(/\{(\w+)\}/g, (_, k) =>
        encodeURIComponent(data[k]),
      );
      const method =
        ["reviews", "broadcasts"].includes(path) || path.startsWith("users?")
          ? "GET"
          : "POST";
      set(
        JSON.stringify(
          await api(
            "admin/" + path,
            method,
            method === "POST" ? data : undefined,
          ),
          null,
          2,
        ),
      );
    } catch (e) {
      set(String(e));
    } finally {
      lock(false);
    }
  }
  return (
    <section>
      <h2>Управление проектом</h2>
      {sectors.length > 0 && <details>
        <summary>Редкие призы</summary>
        <p>Мишка с росписью выпадает с шансом 1 к 100 000. NFT, Premium и «?» — по 1 к 1 000 000. Перед сохранением укажи стоимость ручных призов, заведи запас каждого подарка и выставь лимиты Stars.</p>
        <button type="button" disabled={busy || sectors.filter((prize) => !rarePresets.some((rare) => rare.gift === prize.gift)).length > 20}
          onClick={() => {
            select("Сохранить версию колеса");
            edit({sectors: JSON.stringify(rareWheel(sectors), null, 2)});
            set("");
          }}>Подставить редкие призы</button>
      </details>}
      <select
        aria-label="Действие"
        value={name}
        onChange={(e) => choose(e.target.value)}
      >
        {names.map((k) => (
          <option key={k}>{k}</option>
        ))}
      </select>
      {Object.entries(example).map(([k, v]) => (
        <label key={k}>
          {titles[k] ?? k}
          {typeof v === "object" ? (
            <textarea
              value={fields[k] ?? ""}
              onChange={(e) => edit({ ...fields, [k]: e.target.value })}
            />
          ) : typeof v === "boolean" ? (
            <input
              type="checkbox"
              checked={fields[k] === "true"}
              onChange={(e) =>
                edit({ ...fields, [k]: String(e.target.checked) })
              }
            />
          ) : (
            <input
              type={typeof v === "number" ? "number" : "text"}
              value={fields[k] ?? ""}
              onChange={(e) => edit({ ...fields, [k]: e.target.value })}
            />
          )}
        </label>
      ))}
      <button disabled={busy} onClick={submit}>
        {name}
      </button>
      <pre>{result}</pre>
    </section>
  );
}
