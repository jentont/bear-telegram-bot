import { useEffect, useState } from "react";
import { api, download } from "./api";
type Traffic = {
  sources: {
    source: string;
    starts: number;
    verified: number;
    admitted: number;
    opened: number;
    players: number;
    completed_task: number;
  }[];
  retention: { day: number; cohort: number; returned: number }[];
  finance: { sponsor_rub: string; cash_profit_rub:number; expense_rub:number;star_payout_rub:number; cash_margin:number|null;observed_revenue_per_user:number|null; gift_stars: number; sales_stars: number };
};
export function Traffic() {
  const [data, set] = useState<Traffic>(),
    [error, say] = useState("");
  useEffect(() => {
    api<Traffic>("admin/traffic")
      .then(set)
      .catch((e) => say(String(e)));
  }, []);
  return (
    <section>
      <h2>Трафик и финансы</h2>
      {error && <p>{error}</p>}
      {data && (
        <>
          <p>Доход от подписок · {data.finance.sponsor_rub} ₽</p>
          <p>Продажи · {data.finance.sales_stars} ⭐</p>
          <p>Выдано подарков · {data.finance.gift_stars} ⭐</p>
          <p>Фактические выплаты по Stars · {data.finance.star_payout_rub} ₽</p><p>Учтённые денежные расходы · {data.finance.expense_rub} ₽</p><p>Результат по внесённым суммам · {data.finance.cash_profit_rub} ₽</p><p>Маржа · {data.finance.cash_margin===null?'—':Number(data.finance.cash_margin).toFixed(1)+'%'}</p><p>Доход за период на участника · {Number(data.finance.observed_revenue_per_user??0).toFixed(2)} ₽</p><h3>Возвраты по когортам</h3>
          {data.retention.map((r) => (
            <div key={r.day}>
              <label>
                D{r.day} · {r.returned} из {r.cohort}
              </label>
              <progress max={Math.max(1, r.cohort)} value={r.returned} />
            </div>
          ))}
          <h3>Источники</h3>
          {data.sources.map((s) => (
            <article key={s.source}>
              <strong>{s.source}</strong>
              <p>
                Старт {s.starts} · CAPTCHA {s.verified} · допуск {s.admitted} ·
                Mini App {s.opened} · задание {s.completed_task} · вращение{" "}
                {s.players}
              </p>
            </article>
          ))}
          {["csv", "xlsx"].map((f) => (
            <button
              key={f}
              onClick={() => download(f).catch((e) => say(String(e)))}
            >
              Скачать {f.toUpperCase()}
            </button>
          ))}
        </>
      )}
    </section>
  );
}
