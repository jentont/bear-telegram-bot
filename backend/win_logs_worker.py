import asyncio
import logging
import os
from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from .chances import format_chance
from .db import engine, cache, rows, one
from .win_logs_templates import render
from .win_logs_media import publication_image

bot = Bot(os.environ["BOT_TOKEN"])
username = os.environ["BOT_USERNAME"].lstrip("@")


async def deliver():
    async with engine.begin() as c:
        s = await one(
            c,
            """SELECT * FROM spins WHERE status='pending'
            OR (status='choice' AND created<=now()-interval '10 minutes')
            ORDER BY created LIMIT 1 FOR UPDATE SKIP LOCKED""",
        )
        if not s:
            return
        if s["status"] == "choice":
            from .win_logs_service import record

            await record(c, s)
        await rows(
            c,
            "UPDATE spins SET status='sending',dispatch_started=now() WHERE id=:i RETURNING id",
            i=s["id"],
        )
    status = "review"
    try:
        prize = s["prize"]
        method = prize.get("delivery", "telegram")
        if method == "premium":
            if await bot.gift_premium_subscription(
                user_id=s["uid"], month_count=prize["months"], star_count=prize["price"]
            ):
                status = "delivered"
        elif method == "telegram":
            catalog = await bot.get_available_gifts()
            if any(
                g.id == prize["gift"] and g.star_count == prize["price"]
                for g in catalog.gifts
            ):
                if await bot.send_gift(user_id=s["uid"], gift_id=prize["gift"]):
                    status = "delivered"
        # Manual fulfillment stays in review until an administrator records evidence.
    except Exception as exc:
        logging.warning("Gift requires review: %s", type(exc).__name__)
    async with engine.begin() as c:
        await rows(
            c,
            "UPDATE spins SET status=:s,delivered_at=CASE WHEN CAST(:s AS text)='delivered' THEN now() END WHERE id=:i RETURNING id",
            s=status,
            i=s["id"],
        )


async def publish():
    async with engine.begin() as c:
        settings = (await one(c, "SELECT config FROM win_logs_settings WHERE id=1"))[
            "config"
        ]
        enabled = settings.get("enabled", False)
        due = await rows(
            c,
            """SELECT p.spin,extract(epoch from min(p.due)) AS priority
            FROM win_log_publications p JOIN spins s ON s.id=p.spin
            WHERE p.status='waiting' AND p.due<=now() AND (p.audience='owner' OR
            (:enabled AND s.status='delivered' AND s.prize->>'kind'='gift'))
            GROUP BY p.spin ORDER BY priority LIMIT 128""",
            enabled=enabled,
        )
        if due:
            await cache.zadd(
                "winlogs:ready",
                {str(r["spin"]): float(r["priority"]) for r in due},
                nx=True,
            )
        candidates = await cache.zpopmin("winlogs:ready", count=32)
        if not candidates:
            return
        from uuid import UUID

        ids = [UUID(k) for k, _ in candidates]
        batch = await rows(
            c,
            """SELECT p.audience,p.channel,p.attempts,s.*,u.name,u.username,u.private
            FROM win_log_publications p JOIN spins s ON s.id=p.spin JOIN users u ON u.id=s.uid
            WHERE p.spin=ANY(CAST(:ids AS uuid[])) AND p.status='waiting' AND p.due<=now() AND (p.audience='owner' OR
            (:enabled AND s.status='delivered' AND s.prize->>'kind'='gift')) ORDER BY p.due,s.created
            LIMIT 8 FOR UPDATE OF p SKIP LOCKED""",
            enabled=enabled,
            ids=ids,
        )
        if not batch:
            return
        first = batch[0]
        group = [
            r
            for r in batch
            if (r["channel"], r["audience"]) == (first["channel"], first["audience"])
        ]
        with_image = first["audience"] == "public" and settings.get("images", False)
        if first["audience"] == "owner" or with_image or len(group) < 5:
            group = group[:1]
        if not await cache.set("rate:logs:" + first["channel"], 1, nx=True, ex=3):
            return
        body = []
        for r in group:
            if r["audience"] == "owner":
                who = "Анонимный участник" if r["private"] else r["name"]
                msg = f"🏆 {r['prize']['title']} · {format_chance(r['chance'])}%\nУчастник {who}\nПрокрутка {r['id']}\nСтатус выдачи {r['status']}"
            else:
                msg = render(r, settings, username)
            if sum(map(len, body)) + len(msg) + 2 * len(body) > 3900:
                break
            body.append(msg)
            await rows(
                c,
                "UPDATE win_log_publications SET status='sending',due=now(),attempts=attempts+1 WHERE spin=:i AND audience=:a RETURNING spin",
                i=r["id"],
                a=r["audience"],
            )
        group = group[: len(body)]
    status, error, mid, delay = "published", None, None, 0
    target = (
        int(first["channel"])
        if first["channel"].lstrip("-").isdigit()
        else first["channel"]
    )
    keyboard = (
        InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🌹 Крутить колесо", style="primary",
                        url=f"https://t.me/{username}?start=livewins",
                    )
                ]
            ]
        )
        if settings.get("button", True)
        else None
    )
    try:
        message = "\n\n".join(body)
        sent = None
        if with_image and len(message.encode("utf-16-le")) // 2 <= 1024:
            prize = first["prize"]
            if prize["kind"] == "gift" and (photo := prize.get("photo")):
                try:
                    sent = await bot.send_photo(target, photo, caption=message, reply_markup=keyboard)
                except TelegramBadRequest:
                    logging.info("Configured result photo rejected for spin %s", first["id"])
            if sent is None:
                photo = await publication_image(bot, prize)
                sent = await bot.send_photo(target, photo, caption=message, reply_markup=keyboard)
        if sent is None:
            sent = await bot.send_message(target, message, reply_markup=keyboard)
        mid = sent.message_id
    except TelegramRetryAfter as exc:
        status, error, delay = (
            "waiting",
            "FloodWait",
            max(exc.retry_after, min(3600, 2 ** min(10, first["attempts"]))),
        )
        await cache.set("rate:logs:" + first["channel"], 1, ex=delay)
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        status, error = "failed", type(exc).__name__
    except Exception as exc:
        status, error = "review", type(exc).__name__
    async with engine.begin() as c:
        for r in group:
            await rows(
                c,
                "UPDATE win_log_publications SET status=:s,error=:e,message=:m,due=now()+make_interval(secs=>:delay) WHERE spin=:i AND audience=:a RETURNING spin",
                s=status,
                e=error,
                m=mid,
                delay=float(delay),
                i=r["id"],
                a=r["audience"],
            )


async def main():
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from datetime import datetime, timezone
    from .engagement import daily_due, notify, check_retention
    from .fund import refresh

    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(daily_due, "interval", minutes=2, max_instances=1, coalesce=True)
    scheduler.add_job(
        check_retention, "interval", seconds=2, max_instances=1, coalesce=True
    )
    scheduler.add_job(refresh, "interval", args=[bot], seconds=15, max_instances=1,
                      coalesce=True, next_run_time=datetime.now(timezone.utc))
    scheduler.start()
    try:
        while True:
            try:
                await deliver()
                await publish()
                from .broadcasts import dispatch

                await dispatch()
                await notify()
                await cache.blpop("winlogs:wakeup", timeout=1)
            except Exception as exc:
                logging.error("Worker: %s", type(exc).__name__)
                await asyncio.sleep(2)
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()
        await cache.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
