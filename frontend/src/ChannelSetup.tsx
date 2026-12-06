import { useState, type FormEvent } from "react";
import { api } from "./api";

export function ChannelSetup() {
  const [privateChannel, setPrivateChannel] = useState(false);
  const [official, setOfficial] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const url = String(fields.get("url")).trim().replace(/\/$/, "");
    const username = /^https:\/\/t\.me\/([a-z0-9_]+)$/i.exec(url)?.[1];
    if (!privateChannel && !username) {
      setNotice("Введи публичную ссылку вида https://t.me/название. Для пригласительной ссылки выбери «Закрытый канал».");
      return;
    }
    if (privateChannel && !/^https:\/\/t\.me\/(?:\+|joinchat\/)[a-z0-9_-]+$/i.test(url)) {
      setNotice("Введи пригласительную ссылку вида https://t.me/+… или https://t.me/joinchat/…");
      return;
    }
    const title = String(fields.get("title")).trim();
    if (!title) {
      setNotice("Введи название канала или группы.");
      return;
    }
    setBusy(true);
    setNotice("");
    try {
      await api("admin/campaigns", "POST", {
        title, url, chat: privateChannel ? String(fields.get("chat")).trim() : "@" + username,
        mandatory: official, reward: official ? 0 : Number(fields.get("reward")),
      });
      setNotice(`Канал «${title}» добавлен.`);
      form.reset();
      setPrivateChannel(false);
      setOfficial(false);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  return <section>
    <h2>Добавить канал или группу</h2>
    <p>Добавь бота в администраторы канала, чтобы он мог проверять подписку.</p>
    <form onSubmit={save}>
      <label>Название<input name="title" placeholder="Rose News" maxLength={80} required /></label>
      <label>Ссылка на канал<input name="url" type="url" placeholder="https://t.me/rose_new" required /></label>
      <label><input type="checkbox" checked={privateChannel} onChange={event => setPrivateChannel(event.target.checked)} />Закрытый канал или группа</label>
      {privateChannel && <label>Telegram ID канала<input name="chat" placeholder="-1001234567890" pattern="-100[0-9]+" required /></label>}
      <label><input type="checkbox" checked={official} onChange={event => setOfficial(event.target.checked)} />Требовать подписку перед входом</label>
      {!official && <label>Прокруты за подписку<input name="reward" type="number" min={0} max={100} defaultValue={1} required /></label>}
      <button disabled={busy}>Добавить канал</button>
    </form>
    {!!notice && <p role="status">{notice}</p>}
  </section>;
}
