from sqlalchemy import text
from typing import Literal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from aiogram.exceptions import (
    TelegramRetryAfter,
    TelegramForbiddenError,
    TelegramBadRequest,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from .main import app, admin, auth, audit
from .db import engine, one, rows
from .bot import bot


class Broadcast(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    media_type: Literal["text", "photo", "video"] = "text"
    file_id: str = Field(default="", max_length=512)
    button: str = Field(default="", max_length=64)
    url: str = Field(default="", pattern=r"^(https://[^\s]+)?$")
    segment: Literal["active", "today", "week", "spins", "referrals", "campaign"] = (
        "active"
    )
    campaign: int = 0


SEGMENTS = {
    "active": "true",
    "today": "created::date=current_date",
    "week": "last_seen>=now()-interval '7 days'",
    "spins": "balance>0",
    "referrals": "EXISTS(SELECT 1 FROM users r WHERE r.inviter=u.id AND r.active)",
    "campaign": "EXISTS(SELECT 1 FROM completions c WHERE c.uid=u.id AND c.campaign=:campaign)",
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
    if b.media_type != "text" and not b.file_id or bool(b.url) != bool(b.button):
        raise HTTPException(422, "Проверьте вложение и параметры кнопки")
    select = (
        " FROM users u WHERE active AND NOT blocked AND marketing AND "
        + SEGMENTS[b.segment]
    )
    async with engine.begin() as c:
        if mode == "preview":
            return {
                **(
                    await one(
                        c, "SELECT count(*) AS recipients" + select, campaign=b.campaign
                    )
                ),
                "preview": b,
            }
        item = await one(
            c,
            "INSERT INTO broadcasts(body) VALUES(CAST(:b AS jsonb)) RETURNING id",
            b=b.model_dump_json(),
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


async def dispatch():
    async with engine.begin() as c:
        n = await one(
            c,
            """SELECT n.id,n.uid,b.body FROM notifications n JOIN broadcasts b ON n.broadcast=b.id
            JOIN users u ON u.id=n.uid WHERE n.status='waiting' AND NOT b.cancelled AND n.due<=now()
            AND NOT u.blocked AND u.marketing ORDER BY n.id LIMIT 1 FOR UPDATE OF n SKIP LOCKED""",
        )
        if not n:
            return
        await one(
            c,
            "UPDATE notifications SET status='sending' WHERE id=:i RETURNING id",
            i=n["id"],
        )
    b = n["body"]
    buttons = (
        InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text=b["button"], url=b["url"])]]
        )
        if b["button"]
        else None
    )
    delay = 0
    try:
        if b["media_type"] == "video":
            await bot.send_video(
                n["uid"], b["file_id"], caption=b["text"], reply_markup=buttons
            )
        elif b["media_type"] == "photo":
            await bot.send_photo(
                n["uid"], b["file_id"], caption=b["text"], reply_markup=buttons
            )
        else:
            await bot.send_message(n["uid"], b["text"], reply_markup=buttons)
        status = "delivered"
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
