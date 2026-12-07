from datetime import datetime
from decimal import Decimal
from typing import Literal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from .db import engine, one, rows
from .main import app, auth, admin, audit
from .bot import bot, member
from .rose_media import referral_banner


async def alert(c, uid, event, body):
    await one(
        c,
        "INSERT INTO user_alerts(uid,event,body) SELECT id,:e,:b FROM users WHERE id=:u AND reminders AND NOT blocked ON CONFLICT DO NOTHING RETURNING id",
        u=uid,
        e=event,
        b=body,
    )


@app.post("/api/reminders/{enabled}")
async def reminders(enabled: bool, uid=Depends(auth)):
    async with engine.begin() as c:
        return await one(
            c,
            "UPDATE users SET reminders=:e WHERE id=:u RETURNING reminders",
            e=enabled,
            u=uid,
        )


async def daily_due():
    async with engine.begin() as c:
        await c.exec_driver_sql("""INSERT INTO user_alerts(uid,event,body)
          SELECT id,'daily:'||last_claim::text,'Ежедневная попытка доступна. Откройте Орбиту через /start.'
          FROM users WHERE reminders AND active AND NOT blocked AND last_claim<=now()-interval '24 hours'
          ON CONFLICT DO NOTHING""")


async def notify():
    async with engine.begin() as c:
        a = await one(
            c,
            """SELECT a.* FROM user_alerts a JOIN users u ON u.id=a.uid WHERE a.status='waiting' AND a.due<=now()
            AND (u.reminders OR a.event LIKE 'referral-confirmed:%')
            AND NOT u.blocked ORDER BY a.id LIMIT 1 FOR UPDATE OF a SKIP LOCKED""",
        )
        if not a:
            return
        await one(
            c,
            "UPDATE user_alerts SET status='sending' WHERE id=:i RETURNING id",
            i=a["id"],
        )
    delay = 0
    try:
        if a["referral_count"]:
            try:
                await bot.send_photo(a["uid"], referral_banner(a["referral_count"]), caption=a["body"])
            except (OSError, TelegramBadRequest):
                await bot.send_message(a["uid"], a["body"])
        else:
            await bot.send_message(a["uid"], a["body"])
        status = "sent"
    except TelegramRetryAfter as e:
        status, delay = "waiting", e.retry_after
    except TelegramForbiddenError:
        status = "failed"
    except Exception:
        status = "review"
    async with engine.begin() as c:
        await one(
            c,
            "UPDATE user_alerts SET status=:s,due=now()+make_interval(secs=>:d) WHERE id=:i RETURNING id",
            s=status,
            d=float(delay),
            i=a["id"],
        )


async def check_retention():
    async with engine.begin() as c:
        r = await one(
            c,
            """SELECT s.*,c.chat FROM completions s JOIN campaigns c ON c.id=s.campaign WHERE s.billing_status='holding'
          AND s.retention_due<=now() ORDER BY s.retention_due LIMIT 1 FOR UPDATE OF s SKIP LOCKED""",
        )
        if not r:
            return
        try:
            retained = await member(r["uid"], r["chat"])
        except Exception:
            await one(
                c,
                "UPDATE completions SET retention_due=now()+interval '15 minutes' WHERE uid=:u AND campaign=:c RETURNING uid",
                u=r["uid"],
                c=r["campaign"],
            )
            return
        await one(
            c,
            "UPDATE completions SET billing_status=:s,billed=:p WHERE uid=:u AND campaign=:c RETURNING uid",
            s="confirmed" if retained else "lost",
            p=r["agreed_price"] if retained else 0,
            u=r["uid"],
            c=r["campaign"],
        )


class Promotion(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=500)
    url: str = Field(pattern="^https://")
    starts: datetime
    ends: datetime


@app.post("/api/admin/promotions")
async def promotion(p: Promotion, uid=Depends(admin)):
    if not p.starts.tzinfo or not p.ends.tzinfo or p.ends <= p.starts:
        raise HTTPException(422, "Проверьте даты акции")
    async with engine.begin() as c:
        await audit(c, uid, "Акция " + p.title)
        return await one(
            c,
            "INSERT INTO campaigns_promotions(title,description,url,starts,ends) VALUES(:title,:description,:url,:starts,:ends) RETURNING id",
            **p.model_dump(),
        )


class Expense(BaseModel):
    category: Literal["acquisition", "fees", "operations", "other", "star_payout"]
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    reason: str = Field(min_length=3, max_length=200)


@app.post("/api/admin/finance-entry")
async def entry(p: Expense, uid=Depends(admin)):
    async with engine.begin() as c:
        await audit(c, uid, "Финансовая запись " + p.reason)
        return await one(
            c,
            "INSERT INTO finance_entries(category,amount,reason,actor) VALUES(:category,:amount,:reason,:actor) RETURNING id",
            actor=uid,
            **p.model_dump(),
        )
