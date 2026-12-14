type TelegramApp = {
  initData: string;
  initDataUnsafe?:{user?:{photo_url?:string}};
  ready(): void;
  expand(): void;
  setHeaderColor?(color: string): void;
  setBackgroundColor?(color: string): void;
  openTelegramLink(url: string): void;
  isVersionAtLeast?(version: string): boolean;
  shareMessage?(id: string): void;
  openInvoice?(url: string, callback: (status: string) => void): void;
  HapticFeedback?: { impactOccurred(style: string): void };
};
declare global {
  interface Window {
    Telegram?: { WebApp: TelegramApp };
  }
}
export const tg = window.Telegram?.WebApp;
let token = "";
export async function download(fmt: string) {
  const res = await fetch("/api/admin/export/" + fmt, {
    headers: { Authorization: "Bearer " + token },
  });
  if (!res.ok) throw Error("Экспорт недоступен");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = "traffic." + fmt;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}
export class ApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}

export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch("/api/" + path, {
    method,
    signal: AbortSignal.timeout(15000),
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw new ApiError(response.status,
      typeof data?.detail === "string"
        ? data.detail
        : "Проверьте данные и повторите запрос",
    );
  return data;
}
export async function login() {
  if (!tg?.initData) throw Error("Откройте Rose Spin кнопкой в чате бота.");
  tg.setHeaderColor?.("#0b101b");
  tg.setBackgroundColor?.("#0b101b");
  tg.ready();
  tg.expand();
  token = (await api<{ token: string }>("login", "POST", { data: tg.initData }))
    .token;
}
export type Sector = { amount?:number; delivery?: string; title: string; kind: string; weight: number; price?:number; art?:string; gift?:string; emoji?:string; exchange_spins?:number };
export type Profile = {
  username?:string;
  name: string;
  activities: {
    id: number;
    title: string;
    description: string;
    status: string;
    reward: number;
  }[];
  referral_target: number;
  referral_reward: number;
  reminders: boolean;
  promotions: { title: string; description: string; url: string }[];
  payments: {
    charge: string;
    stars: number;
    status: string;
    created: string;
  }[];
  marketing: boolean;
  support: string;
  channel: string | null;
  balance: number;
  paid_spin_price: number | null;
  next_spin_boosted?: boolean;
  streak: number;
  petals?: number;
  petal_target?: number;
  award_choice?: { id: string; prize: Sector; status: string } | null;
  daily_rewards?: number[];
  next_bonus: string | null;
  server_time: string;
  claimed: string | null;
  private: boolean;
  friends: number;
  friends_pending: number;
  referral_spins: number;
  theme: boolean;
  ref: string;
  admin: boolean;
  role: string | null;
  missing_subscriptions?: { title: string; url: string }[];
  subscription_error?: string | null;
  history: { created?:string; id: string; prize: Sector; status: string }[];
  tasks: {
    id: number;
    title: string;
    url: string;
    reward: number;
    done: boolean;
  }[];
  wheel: { id: number; sectors: Sector[] };
};

export type WheelProfile = Omit<Profile, "activities" | "promotions" | "payments" | "theme" | "history" | "tasks">;
