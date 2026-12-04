import json
import os
import secrets

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from fastapi import HTTPException
from pydantic import ValidationError

from .db import cache, engine, one, rows


DRAFT_TTL = 3600
STYLES = {"синяя": "primary", "зелёная": "success", "зеленая": "success", "красная": "danger"}
AUDIENCES = {"active": "Все подписанные на рассылку", "today": "Новые сегодня", "week": "Заходили за неделю", "spins": "Есть прокруты", "referrals": "Приглашали друзей"}
ALBUM_TYPES = {"photo", "video", "document", "audio"}


def markup(*buttons):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=action, style=style)]
        for label, action, style in buttons
    ])


HOME = ("Назад в /admin", "adm:home", None)
CANCEL = ("Отменить черновик", "adm:mail:cancel", "danger")


def draft_menu(sponsor):
    common = (("Предпросмотр", "adm:mail:preview", "primary"), CANCEL, HOME)
    if sponsor:
        return markup(*common)
    return markup(
        ("Кнопка и её цвет", "adm:mail:button", None),
        ("Аудитория", "adm:mail:audience", None),
        *common,
    )


def payload(message):
    if message.text is not None:
        kind, file_id, text, entities = "text", "", message.text, message.entities
    else:
        for kind in ("animation", "photo", "video", "audio", "voice", "sticker", "video_note", "document"):
            media = getattr(message, kind)
            if media:
                file_id = (media[-1] if kind == "photo" else media).file_id
                text, entities = message.caption or "", message.caption_entities
                break
        else:
            return None
    return {
        "media_type": kind, "file_id": file_id, "text": text,
        "entities": [item.model_dump(mode="json", exclude_none=True) for item in entities or []],
    }


async def read_draft(uid):
    raw = await cache.get(f"rose:mail:{uid}")
    return json.loads(raw) if raw else None


async def write_draft(uid, draft):
    await cache.setex(f"rose:mail:{uid}", DRAFT_TTL, json.dumps(draft, ensure_ascii=False))


def owner(uid):
    return str(uid) == os.environ.get("OWNER_ID")


async def update_marketing(uid, enabled):
    async with engine.begin() as c:
        return await one(
            c, "UPDATE users SET marketing=:v WHERE id=:u RETURNING marketing",
            u=uid, v=enabled,
        )


def register_chat_mail(dp):
    @dp.message(Command("offers"), F.chat.type == "private")
    async def offers(message):
        await message.answer(
            "Бонусы от спонсоров и новости Rose Spin. Выбери, получать ли их в этом чате.",
            reply_markup=markup(
                ("Получать уведомления", "rose:offers:on", "success"),
                ("Отключить уведомления", "rose:offers:off", None),
            ),
        )

    @dp.callback_query(F.message.chat.type == "private", F.data.in_({"rose:offers:on", "rose:offers:off"}))
    async def opt_in(query):
        result = await update_marketing(query.from_user.id, query.data.endswith(":on"))
        if not result:
            await query.answer("Сначала открой бота через /start.", show_alert=True)
        else:
            await query.answer("Уведомления включены" if result["marketing"] else "Уведомления отключены")

    @dp.callback_query(
        F.message.chat.type == "private",
        F.data.regexp(r"^adm:(?:mail|bait)(?::[a-z0-9]+)*$"),
    )
    async def mail_action(query):
        uid = query.from_user.id
        if not owner(uid):
            await query.answer("Рассылки доступны владельцу.", show_alert=True)
            return
        await query.answer()
        message, action = query.message, query.data

        if action == "adm:mail":
            await message.answer("Рассылки Rose Spin", reply_markup=markup(
                ("Новая рассылка", "adm:mail:new", "primary"),
                ("История и отмена", "adm:mail:history", None),
                HOME,
            ))
            return
        if action == "adm:mail:history":
            from .broadcasts import history

            entries = await history(uid)
            grouped = {}
            for item in entries:
                grouped.setdefault(item["id"], [item["cancelled"], []])[1].append(
                    f"{item['status'] or 'без получателей'}: {item['recipients']}"
                )
            lines, buttons = [], []
            for bid, (cancelled, counts) in list(grouped.items())[:10]:
                lines.append(f"#{bid} · " + ("отменена" if cancelled else ", ".join(counts)))
                if not cancelled and any(count.startswith("waiting:") for count in counts):
                    buttons.append((f"Остановить #{bid}", f"adm:mail:stop:{bid}", "danger"))
            await message.answer("\n".join(lines) or "Рассылок пока нет.", reply_markup=markup(*buttons, HOME))
            return
        if action.startswith("adm:mail:stop:") and action.rsplit(":", 1)[1].isdigit():
            from .broadcasts import cancel

            item = await cancel(int(action.rsplit(":", 1)[1]), uid)
            await message.answer("Отправка остановлена." if item else "Рассылка не найдена.", reply_markup=markup(HOME))
            return
        if action == "adm:bait" or action.startswith("adm:bait:page:"):
            suffix = action.rsplit(":", 1)[1]
            offset = int(suffix) if suffix.isascii() and suffix.isdigit() and len(suffix) < 8 else 0
            async with engine.begin() as c:
                campaigns = await rows(
                    c, """SELECT id,title,reward FROM campaigns WHERE enabled AND NOT mandatory AND reward>0
                          ORDER BY id DESC LIMIT 9 OFFSET :offset""",
                    offset=offset,
                )
            buttons = [(f"{x['title'][:45]} · +{x['reward']}", f"adm:bait:pick:{x['id']}", None) for x in campaigns[:8]]
            if offset:
                buttons.append(("Назад по списку", f"adm:bait:page:{max(0, offset-8)}", None))
            if len(campaigns) > 8:
                buttons.append(("Ещё каналы", f"adm:bait:page:{offset+8}", None))
            await message.answer(
                "Выбери кампанию для спонсорской рассылки." if campaigns else "Активных бонусных кампаний пока нет.",
                reply_markup=markup(*buttons, HOME),
            )
            return

        async with cache.lock(f"rose:mail-lock:{uid}", timeout=90, blocking_timeout=20):
            draft = await read_draft(uid)
            if action == "adm:mail:new":
                await write_draft(uid, {"stage": "content", "segment": "active", "body": {}})
                await message.answer(
                    "Отправь текст, фото, видео, GIF, альбом, аудио, голосовое, документ или стикер. "
                    "Форматирование добавляй прямо в редакторе Telegram.",
                    reply_markup=draft_menu(False),
                )
                return
            if action.startswith("adm:bait:pick:"):
                suffix = action.rsplit(":", 1)[1]
                if not suffix.isascii() or not suffix.isdecimal() or len(suffix) > 18:
                    return
                async with engine.begin() as c:
                    campaign = await one(
                        c, """SELECT id,title,reward FROM campaigns WHERE id=:i
                              AND enabled AND NOT mandatory AND reward>0""",
                        i=int(suffix),
                    )
                if not campaign:
                    await message.answer("Кампания недоступна.", reply_markup=markup(HOME))
                    return
                from .rose_sponsors_bot import spins

                reward = campaign["reward"]
                username = os.environ["BOT_USERNAME"].lstrip("@")
                text = (
                    f"🌹 +{reward} {spins(reward)} за подписку\n\n"
                    f"Открой «{campaign['title']}», подпишись и подтверди подписку в боте."
                )
                draft = {
                    "stage": "content", "segment": "sponsor_new", "campaign": campaign["id"], "reward": reward,
                    "promo_text": text, "body": {
                        "media_type": "photo", "file_id": "rose:sponsor-banner", "text": text,
                    },
                    "button": {"button": "Получить прокрутки", "url": f"https://t.me/{username}?start=sponsor_{campaign['id']}", "style": "success"},
                }
                await write_draft(uid, draft)
                await message.answer(
                    "Пришли реальный скриншот из бота или нажми «Предпросмотр», чтобы использовать баннер Rose Spin.",
                    reply_markup=draft_menu(True),
                )
                return
            if action == "adm:mail:cancel":
                await cache.delete(f"rose:mail:{uid}")
                await message.answer("Черновик удалён.", reply_markup=markup(HOME))
                return
            if not draft:
                await message.answer("Открой новый черновик в /admin.", reply_markup=markup(HOME))
                return

            is_sponsor = "campaign" in draft
            if action == "adm:mail:button" and not is_sponsor:
                await change_stage(uid, draft, "button")
                await message.answer(
                    "Отправь подпись, ссылку и цвет одной строкой.\n"
                    "Пример: Открыть бота | https://t.me/RoseDropBot | зелёная\n"
                    "Можно добавить премиум-эмодзи в начало подписи. Сообщение «-» удалит кнопку.",
                    reply_markup=markup(CANCEL, HOME),
                )
            elif action == "adm:mail:audience" and not is_sponsor:
                await message.answer("Кому отправить?", reply_markup=markup(
                    *((label, f"adm:mail:list:{value}", None) for value, label in AUDIENCES.items()), HOME,
                ))
            elif action.startswith("adm:mail:list:") and not is_sponsor:
                selected = action.rsplit(":", 1)[1]
                if selected in AUDIENCES:
                    draft["segment"] = selected
                    await change_stage(uid, draft, "content")
                    await message.answer(f"Аудитория: {AUDIENCES[selected]}", reply_markup=draft_menu(False))
            elif action == "adm:mail:preview:edit":
                await change_stage(uid, draft, "content")
                await message.answer("Отправь новый текст или вложение.", reply_markup=draft_menu(is_sponsor))
            elif action == "adm:mail:preview" or action.startswith("adm:mail:send:"):
                await process_draft(message, uid, action, draft)

    @dp.message(F.chat.type == "private", mail_input)
    async def compose(message):
        uid = message.from_user.id
        async with cache.lock(f"rose:mail-lock:{uid}", timeout=90, blocking_timeout=20):
            draft = await read_draft(uid)
            if not draft or draft["stage"] not in {"content", "button"}:
                return
            is_sponsor = "campaign" in draft
            if draft["stage"] == "button":
                if not await save_button(message, draft):
                    return
            else:
                item = payload(message)
                if item is None or (is_sponsor and item["media_type"] not in {"photo", "video", "animation"}):
                    await message.answer(
                        "Пришли фото, видео или GIF." if is_sponsor else "Этот тип вложения пока недоступен."
                    )
                    return
                if is_sponsor:
                    item.update(text=draft["promo_text"], entities=[])
                group = message.media_group_id
                if group and item["media_type"] in ALBUM_TYPES:
                    item["message_id"] = message.message_id
                    new_group = draft.get("group") != group
                    if new_group:
                        draft.update(group=group, body={"media_type": "album", "items": []})
                    draft["body"]["items"].append(item)
                    draft["body"]["items"].sort(key=lambda entry: entry["message_id"])
                    if is_sponsor:
                        for index, entry in enumerate(draft["body"]["items"]):
                            entry["text"] = draft["promo_text"] if index == 0 else ""
                    await change_stage(uid, draft, "content")
                    if new_group:
                        await message.answer("Альбом добавляется. Когда файлы загрузятся, открой предпросмотр.", reply_markup=draft_menu(is_sponsor))
                    return
                draft.pop("group", None)
                draft["body"] = item
            await change_stage(uid, draft, "content")
            await message.answer("Черновик обновлён.", reply_markup=draft_menu(is_sponsor))


async def mail_input(message):
    if not owner(message.from_user.id) or (message.text and message.text.startswith("/")):
        return False
    draft = await read_draft(message.from_user.id)
    return bool(draft and draft["stage"] in {"content", "button"})


async def change_stage(uid, draft, stage):
    draft["stage"] = stage
    draft.pop("confirmation", None)
    await write_draft(uid, draft)


async def save_button(message, draft):
    if message.text == "-":
        draft.pop("button", None)
        return True
    parts = [part.strip() for part in (message.text or "").split("|")]
    if len(parts) not in {2, 3} or not parts[0] or len(parts[0]) > 64 or not parts[1].startswith("https://") or any(c.isspace() for c in parts[1]) or (len(parts) == 3 and parts[2] not in STYLES):
        await message.answer("Формат кнопки: Подпись | https://ссылка | синяя / зелёная / красная.")
        return False
    names = [entity for entity in message.entities or [] if entity.type == "custom_emoji" and entity.offset == 0]
    label = parts[0]
    if names:
        label = label.removeprefix(names[0].extract_from(message.text)).strip() or label
    draft["button"] = {
        "button": label, "url": parts[1], "style": STYLES.get(parts[2], "") if len(parts) == 3 else "",
        "icon_custom_emoji_id": names[0].custom_emoji_id if names else "",
    }
    return True


async def process_draft(message, uid, action, draft):
    from .broadcasts import Broadcast, PartialDelivery, save_broadcast, send_broadcast

    is_sponsor = "campaign" in draft
    if action.startswith("adm:mail:send:") and action.rsplit(":", 1)[1] != draft.get("confirmation"):
        await message.answer("Открой новый предпросмотр перед отправкой.", reply_markup=draft_menu(is_sponsor))
        return
    try:
        item = Broadcast.model_validate({
            **draft["body"], **draft.get("button", {}),
            "segment": draft["segment"], "campaign": draft.get("campaign", 0),
        })
        if action == "adm:mail:preview":
            await change_stage(uid, draft, "content")
            preview = await save_broadcast("preview", item, uid, sponsor_reward=draft.get("reward"))
            await send_broadcast(message.bot, message.chat.id, item)
            count = preview["recipients"]
            if not count:
                await message.answer("Предпросмотр готов. Сейчас в выбранной аудитории нет получателей, включивших рассылку через /offers.", reply_markup=draft_menu(is_sponsor))
                return
            confirmation = secrets.token_hex(8)
            draft["confirmation"] = confirmation
            await write_draft(uid, draft)
            await message.answer(
                f"Предпросмотр готов · получателей: {count}.",
                reply_markup=markup(
                    ("Подтвердить отправку", f"adm:mail:send:{confirmation}", "success"),
                    ("Изменить черновик", "adm:mail:preview:edit", None),
                    CANCEL,
                    HOME,
                ),
            )
            return
        result = await save_broadcast("queue", item, uid, sponsor_reward=draft.get("reward"), confirmation=draft["confirmation"])
        await cache.delete(f"rose:mail:{uid}")
        await message.answer(f"Рассылка #{result['id']} поставлена в очередь.", reply_markup=markup(HOME))
    except ValidationError as exc:
        detail = exc.errors()[0]["msg"].removeprefix("Value error, ")
        await message.answer(detail, reply_markup=draft_menu(is_sponsor))
    except HTTPException as exc:
        await message.answer(str(exc.detail), reply_markup=draft_menu(is_sponsor))
    except (TelegramAPIError, PartialDelivery):
        await message.answer("Telegram не смог отправить предпросмотр. Проверь вложения и кнопку.", reply_markup=draft_menu(is_sponsor))
