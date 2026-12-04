import json
from sqlalchemy import text
from typing import Literal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from aiogram.exceptions import (
    TelegramRetryAfter,
    TelegramForbiddenError,
    TelegramBadRequest,
)
from aiogram.types import (
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    MessageEntity,
)
from .main import app, admin, auth, audit
from .db import engine, one, rows
from .bot import bot


class AlbumItem(BaseModel):
    media_type: Literal["audio", "document", "photo", "video"]
    file_id: str = Field(min_length=1, max_length=512)
    text: str = Field(default="", max_length=1024)
    entities: list[MessageEntity] = Field(default_factory=list, max_length=200)


class Broadcast(BaseModel):
    text: str = Field(default="", max_length=4096)
    entities: list[MessageEntity] = Field(default_factory=list, max_length=200)
    media_type: Literal[
        "text", "photo", "video", "animation", "audio", "document", "voice", "sticker", "video_note", "album",
    ] = "text"
    file_id: str = Field(default="", max_length=512)
    items: list[AlbumItem] = Field(default_factory=list, max_length=10)
    button: str = Field(default="", max_length=64)
    url: str = Field(default="", pattern=r"^(https://[^\s]+)?$")
    style: Literal["primary", "success", "danger", ""] = ""
    icon_custom_emoji_id: str = Field(default="", pattern=r"^[0-9]{0,25}$")
    segment: Literal["active", "today", "week", "spins", "referrals", "campaign", "sponsor_new"] = "active"
    campaign: int = Field(default=0, ge=0, le=2**63-1)

    @model_validator(mode="after")
    def validate_delivery(self):
        if bool(self.url) != bool(self.button):
            raise ValueError("Для кнопки нужны подпись и ссылка.")
        if self.media_type == "text" and not self.text.strip():
            raise ValueError("Введите текст рассылки.")
        if self.media_type == "album":
            if len(self.items) < 2:
                raise ValueError("Альбом должен содержать от 2 до 10 файлов.")
            types = {item.media_type for item in self.items}
            if len(types) > 1 and types != {"photo", "video"}:
                raise ValueError("Вместе можно отправлять фото и видео. Аудио и документы группируются отдельно.")
        elif self.media_type != "text" and not self.file_id:
            raise ValueError("Добавьте вложение.")
        if self.media_type in CAPTION_MEDIA and len(self.text) > 1024:
            raise ValueError("Подпись к вложению должна быть не длиннее 1024 символов.")
        if self.segment in {"campaign", "sponsor_new"} and not self.campaign:
            raise ValueError("Выберите кампанию.")
        return self


CAPTION_MEDIA = {"photo", "video", "animation", "audio", "document", "voice"}
ALBUM_MEDIA = {
    "audio": InputMediaAudio,
    "document": InputMediaDocument,
    "photo": InputMediaPhoto,
    "video": InputMediaVideo,
}


SEGMENTS = {
    "active": "true",
    "today": "created::date=current_date",
    "week": "last_seen>=now()-interval '7 days'",
    "spins": "balance>0",
    "referrals": "EXISTS(SELECT 1 FROM users r WHERE r.inviter=u.id AND r.active)",
    "campaign": "EXISTS(SELECT 1 FROM completions c WHERE c.uid=u.id AND c.campaign=:campaign)",
    "sponsor_new": """EXISTS(SELECT 1 FROM campaigns WHERE id=:campaign AND enabled AND NOT mandatory AND reward>0)
                      AND NOT EXISTS(SELECT 1 FROM completions c WHERE c.uid=u.id AND c.campaign=:campaign)""",
}


@app.post("/api/marketing/{enabled}")
async def marketing(enabled: bool, uid=Depends(auth)):
    async with engine.begin() as c:
        return await one(
            c,
            "UPDATE users SET marketing=:v WHERE id=:u RETURNING marketing",
            v=enabled,
            u=uid,
        )


@app.post("/api/admin/broadcast/{mode}")
async def broadcast(
    mode: Literal["preview", "queue"], b: Broadcast, uid=Depends(admin)
):
    return await save_broadcast(mode, b, uid)


async def save_broadcast(mode, b, uid, *, sponsor_reward=None, confirmation=None):
    select = (
        " FROM users u WHERE active AND NOT blocked AND marketing AND "
        + SEGMENTS[b.segment]
    )
    async with engine.begin() as c:
        if confirmation:
            await c.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": confirmation})
            previous = await one(c, "SELECT id FROM broadcasts WHERE body->>'confirmation'=:k", k=confirmation)
            if previous:
                return previous
        if sponsor_reward is not None:
            campaign = await one(
                c, "SELECT reward FROM campaigns WHERE id=:id AND enabled AND NOT mandatory FOR UPDATE",
                id=b.campaign,
            )
            if not campaign or campaign["reward"] != sponsor_reward:
                raise HTTPException(409, "Условия спонсорской акции изменились. Создай новый черновик.")
        if mode == "preview":
            return {
                **(
                    await one(
                        c, "SELECT count(*) AS recipients" + select, campaign=b.campaign
                    )
                ),
                "preview": b,
            }
        body = b.model_dump(mode="json")
        if confirmation:
            body["confirmation"] = confirmation
        item = await one(
            c,
            "INSERT INTO broadcasts(body) VALUES(CAST(:b AS jsonb)) RETURNING id",
            b=json.dumps(body, ensure_ascii=False),
        )
        await c.execute(
            text("INSERT INTO notifications(broadcast,uid) SELECT :id,id" + select),
            dict(id=item["id"], campaign=b.campaign),
        )
        await audit(c, uid, f"Рассылка {item['id']}")
        return item


@app.post("/api/admin/broadcasts/{bid}/cancel")
async def cancel(bid: int, uid=Depends(admin)):
    async with engine.begin() as c:
        await audit(c, uid, f"Отмена рассылки {bid}")
        return await one(
            c, "UPDATE broadcasts SET cancelled=true WHERE id=:i RETURNING id", i=bid
        )


@app.get("/api/admin/broadcasts")
async def history(uid=Depends(admin)):
    async with engine.begin() as c:
        return await rows(
            c,
            "SELECT b.id,b.cancelled,n.status,count(n.uid) AS recipients FROM broadcasts b LEFT JOIN notifications n ON n.broadcast=b.id GROUP BY b.id,n.status ORDER BY id DESC LIMIT 100",
        )


class PartialDelivery(Exception):
    pass


async def send_broadcast(bot_instance, chat, draft):
    has_custom = draft.icon_custom_emoji_id or any(
        entry.type == "custom_emoji"
        for entry in [*draft.entities, *(entity for item in draft.items for entity in item.entities)]
    )
    try:
        return await send_content(bot_instance, chat, draft, include_custom=True)
    except TelegramBadRequest as exc:
        error = exc.message.lower()
        if has_custom and ("emoji" in error or "premium" in error or "custom_entity" in error):
            return await send_content(bot_instance, chat, draft, include_custom=False)
        raise


async def send_content(bot_instance, chat, draft, *, include_custom):
    def entities(source):
        return [entity for entity in source if include_custom or entity.type != "custom_emoji"] or None

    buttons = None
    if draft.button:
        buttons = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text=draft.button, url=draft.url, style=draft.style or None,
                icon_custom_emoji_id=(draft.icon_custom_emoji_id or None) if include_custom else None,
            ),
        ]])

    if draft.media_type == "text":
        return await bot_instance.send_message(chat, draft.text, entities=entities(draft.entities), reply_markup=buttons)
    if draft.media_type == "album":
        sent = await bot_instance.send_media_group(chat, [
            ALBUM_MEDIA[item.media_type](
                media=item.file_id, caption=item.text or None,
                caption_entities=entities(item.entities),
            )
            for item in draft.items
        ])
        if buttons:
            # Telegram albums use a separate message for the inline keyboard.
            try:
                await bot_instance.send_message(chat, draft.button, reply_markup=buttons)
            except TelegramBadRequest:
                if not include_custom or not draft.icon_custom_emoji_id:
                    raise PartialDelivery from None
                buttons.inline_keyboard[0][0].icon_custom_emoji_id = None
                try:
                    await bot_instance.send_message(chat, draft.button, reply_markup=buttons)
                except Exception as exc:
                    raise PartialDelivery from exc
            except Exception as exc:
                raise PartialDelivery from exc
        return sent

    attachment = draft.file_id
    if draft.media_type == "photo" and attachment == "rose:sponsor-banner":
        from .rose_media import ROSE_SPONSOR_BANNER

        attachment = FSInputFile(ROSE_SPONSOR_BANNER)
    send = getattr(bot_instance, "send_" + draft.media_type)
    options = {"reply_markup": buttons}
    if draft.media_type in CAPTION_MEDIA:
        options.update(caption=draft.text or None, caption_entities=entities(draft.entities))
    return await send(chat, attachment, **options)


async def dispatch():
    async with engine.begin() as c:
        n = await one(
            c,
            """SELECT n.id,n.uid,b.body FROM notifications n JOIN broadcasts b ON n.broadcast=b.id
            JOIN users u ON u.id=n.uid WHERE n.status='waiting' AND NOT b.cancelled AND n.due<=now()
            AND u.active AND NOT u.blocked AND u.marketing
            AND (b.body->>'segment' IS DISTINCT FROM 'sponsor_new' OR
                 (EXISTS(SELECT 1 FROM campaigns c WHERE c.id=(b.body->>'campaign')::bigint AND c.enabled AND NOT c.mandatory)
                  AND NOT EXISTS(SELECT 1 FROM completions c WHERE c.uid=u.id AND c.campaign=(b.body->>'campaign')::bigint)))
            ORDER BY n.id LIMIT 1 FOR UPDATE OF n SKIP LOCKED""",
        )
        if not n:
            return
        await one(
            c,
            "UPDATE notifications SET status='sending' WHERE id=:i RETURNING id",
            i=n["id"],
        )
    delay = 0
    try:
        await send_broadcast(bot, n["uid"], Broadcast.model_validate(n["body"]))
        status = "delivered"
    except PartialDelivery:
        status = "review"
    except TelegramRetryAfter as exc:
        status, delay = "waiting", exc.retry_after
    except (TelegramBadRequest, TelegramForbiddenError):
        status = "failed"
    except Exception:
        status = "review"
    async with engine.begin() as c:
        await one(
            c,
            "UPDATE notifications SET status=:s,due=now()+make_interval(secs=>:d) WHERE id=:i RETURNING id",
            s=status,
            d=float(delay),
            i=n["id"],
        )
