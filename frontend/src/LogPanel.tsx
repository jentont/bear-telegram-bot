import { useEffect, useState } from "react";
import { api } from "./api";
type Config = {
  channel: string;
  enabled: boolean;
  kinds: string[];
  minimum: number;
  owner_threshold: number;
  publish_rare: boolean;
  images: boolean;
  button: boolean;
  template: string;
  rare_template: string;
};
type Pub = {
  spin: string;
  audience: string;
  channel: string;
  message: number | null;
  error: string | null;
  status: string;
};
type Panel = {
  settings: Config;
  stats: Record<string, number | null>;
  publications: Pub[];
};
const labels: Record<string, string> = {
  total: "Реальные выигрыши",
  today: "Сегодня",
  week: "За 7 дней",
  month: "За 30 дней",
  rare: "Редкие призы",
  issued_value: "Выдано, ⭐",
  highest: "Самый дорогой, ⭐",
  posts: "Публикации",
  errors: "События с ошибками",
  starts: "Запуски по ссылке канала",
};
export function LogPanel() {
  const [p, set] = useState<Panel>(),
    [s, edit] = useState<Config>(),
    [note, say] = useState(""),
    [busy, lock] = useState(false);
  async function load() {
    const d = await api<Panel>("admin");
    set(d);
    edit(d.settings);
  }
  useEffect(() => {
    load().catch((e) => say(String(e)));
  }, []);
  async function action(path: string, data?: unknown) {
    lock(true);
    try {
      await api("admin/" + path, "POST", data);
      await load();
      say("Готово");
    } catch (e) {
      say(String(e));
    } finally {
      lock(false);
    }
  }
  if (!s || !p) return <p>{note || "Загружаем настройки канала…"}</p>;
  const toggles = {
    enabled: "Автопубликация",
    publish_rare: "Публиковать редкие призы",
    images: "Прикреплять изображения к результатам",
    button: "Добавлять кнопку в бота",
  };
  return (
    <section>
      <h2>Канал выигрышей</h2>
      <label>
        Канал
        <input
          value={s.channel}
          placeholder="@channel или ID"
          onChange={(e) => edit({ ...s, channel: e.target.value })}
        />
      </label>
      {(Object.keys(toggles) as (keyof typeof toggles)[]).map((k) => (
        <label key={k}>
          <input
            type="checkbox"
            checked={s[k]}
            onChange={(e) => edit({ ...s, [k]: e.target.checked })}
          />
          {toggles[k]}
        </label>
      ))}
      <p>Ник виден, когда участник включает его публикацию в мини-приложении.</p>
      <h3>Что публиковать</h3>
      {Object.entries({
        gift: "Подарки",
        bonus: "Внутренние бонусы",
        empty: "Пустые результаты",
      }).map(([k, v]) => (
        <label key={k}>
          <input
            type="checkbox"
            checked={s.kinds.includes(k)}
            onChange={(e) =>
              edit({
                ...s,
                kinds: e.target.checked
                  ? [...s.kinds, k]
                  : s.kinds.filter((x) => x !== k),
              })
            }
          />
          {v}
        </label>
      ))}
      <label>
        Минимальная стоимость, ⭐
        <input
          type="number"
          min="0"
          value={s.minimum}
          onChange={(e) => edit({ ...s, minimum: +e.target.value })}
        />
      </label>
      <label>
        Уведомлять владельца от, ⭐
        <input
          type="number"
          min="0"
          value={s.owner_threshold}
          onChange={(e) => edit({ ...s, owner_threshold: +e.target.value })}
        />
      </label>
      <details>
        <summary>Шаблоны сообщений</summary>
        <p>
          {
            "{username}, {name}, {gift_name}, {gift_price}, {chance}, {bot_username}, {date}, {time}, {spin_id}"
          }
        </p>
        {(["template", "rare_template"] as const).map((k) => (
          <label key={k}>
            {k === "template" ? "Обычный выигрыш" : "Редкий выигрыш"}
            <textarea
              value={s[k]}
              onChange={(e) => edit({ ...s, [k]: e.target.value })}
            />
          </label>
        ))}
      </details>
      <button disabled={busy} onClick={() => action("settings", s)}>
        Проверить и сохранить
      </button>
      <p role="status">{note}</p>
      <div className="metrics">
        {Object.entries(p.stats).map(([k, v]) => (
          <div key={k}>
            <b>{v ?? "—"}</b>
            <small>{labels[k] ?? k}</small>
          </div>
        ))}
      </div>
      <h3>Последние публикации</h3>
      {!p.publications.length && <p>Публикаций пока нет.</p>}
      {p.publications.map((r) => (
        <article key={r.spin + r.audience}>
          <strong>{r.status}</strong>
          <p>
            {r.channel} · {r.message ?? "без номера"}
          </p>
          <code>{r.spin}</code>
          {r.error && <p>{r.error}</p>}
          {r.status === "failed" && (
            <button
              disabled={busy}
              onClick={() => action("retry/" + r.spin + "/" + r.audience)}
            >
              Повторить
            </button>
          )}
        </article>
      ))}
    </section>
  );
}
