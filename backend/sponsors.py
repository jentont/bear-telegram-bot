import asyncio

from fastapi import HTTPException
from .db import engine, one, rows
from .game import credit, is_rose_bot

ROSE_NEWS_URL = "https://t.me/rose_new"


async def required_channels(c):
    return await rows(c, """
        SELECT id,title,chat,url,mandatory FROM campaigns
        WHERE enabled AND (mandatory OR :rose)
        ORDER BY CASE WHEN lower(rtrim(url,'/'))=:news THEN 0 ELSE 1 END,id
    """, rose=is_rose_bot(), news=ROSE_NEWS_URL)


async def missing_subscriptions(uid, member, channels=None):
    if channels is None:
        async with engine.connect() as c:
            channels = await required_channels(c)
    chats = dict.fromkeys(ch["chat"] for ch in channels)
    results = await asyncio.gather(
        *(asyncio.wait_for(member(uid, chat), 5) for chat in chats),
        return_exceptions=True,
    )
    status = dict(zip(chats, results))
    if any(isinstance(result, Exception) for result in status.values()):
        raise HTTPException(503, "Telegram временно не может проверить подписку. Попробуй чуть позже.")
    return [ch for ch in channels if not status[ch["chat"]]]


async def confirm(c, uid, campaign):
    ch = await one(c, "SELECT * FROM campaigns WHERE id=:i FOR UPDATE", i=campaign)
    if await one(
        c, "SELECT uid FROM completions WHERE uid=:u AND campaign=:i", u=uid, i=campaign
    ):
        return
    used = (
        await one(
            c, "SELECT count(*) AS n FROM completions WHERE campaign=:i", i=campaign
        )
    )["n"]
    if not ch["enabled"] or used >= ch["capacity"]:
        raise HTTPException(409, "Кампания завершена")
    await one(
        c,
        "INSERT INTO completions(uid,campaign,billed,agreed_price,billing_status,retention_due) VALUES(:u,:i,:v,:agreed,:status,now()+make_interval(hours=>:hours)) RETURNING uid",
        u=uid,
        i=campaign,
        v=0 if ch["hold_hours"] else ch["unit_price"],
        agreed=ch["unit_price"],
        status="holding" if ch["hold_hours"] else "confirmed",
        hours=ch["hold_hours"],
    )
    if used + 1 >= ch["capacity"]:
        await one(
            c, "UPDATE campaigns SET enabled=false WHERE id=:i RETURNING id", i=campaign
        )


async def available(uid, *, task=None, offset=0):
    async with engine.begin() as c:
        return await rows(
            c,
            """SELECT id,title,url,reward FROM campaigns
               WHERE enabled AND NOT mandatory AND reward>0
                 AND (CAST(:task AS bigint) IS NULL OR id=:task)
                 AND EXISTS(SELECT 1 FROM users WHERE id=:uid AND active AND NOT blocked)
                 AND NOT EXISTS(SELECT 1 FROM completions WHERE uid=:uid AND campaign=campaigns.id)
               ORDER BY id DESC LIMIT 9 OFFSET :offset""",
            uid=uid, task=task, offset=offset,
        )


async def claim(uid, task, check_member):
    async with engine.begin() as c:
        user = await one(
            c, "SELECT id FROM users WHERE id=:u AND active AND NOT blocked FOR UPDATE", u=uid,
        )
        if not user:
            raise HTTPException(403, "Сначала пройди проверку через /start")
        ch = await one(
            c,
            """SELECT chat,enabled,reward,EXISTS(
                   SELECT 1 FROM completions WHERE uid=:u AND campaign=campaigns.id
               ) AS done FROM campaigns WHERE NOT mandatory AND id=:i""",
            u=uid, i=task,
        )
        if ch and ch["done"]:
            return None
        if not ch or not ch["enabled"]:
            raise HTTPException(404, "Задание завершено")
        try:
            subscribed = await check_member(uid, ch["chat"])
        except Exception as exc:
            raise HTTPException(503, "Проверка канала недоступна") from exc
        if not subscribed:
            raise HTTPException(409, "Подписка пока не подтверждена")
        await confirm(c, uid, task)
        await credit(c, uid, ch["reward"], f"task:{task}")
        return ch["reward"]
