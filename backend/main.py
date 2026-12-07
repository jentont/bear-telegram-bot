import os
import secrets
from datetime import datetime, timezone, timedelta
from uuid import UUID
from urllib.parse import urljoin
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, InlineQueryResultPhoto
from fastapi.responses import FileResponse
from typing import Literal
from fastapi import FastAPI, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from .db import cache, engine, one, rows
from .security import identity
from .game import (
    PETAL_TARGET, available_spin_boost, boosted_sectors, choose_gift, credit,
    petal_balance, redeem_petals, rose_wheel, spin,
)
from .referral_attribution import referral_progress
from .bot import bot, member
from .sponsors import missing_subscriptions
from .win_logs_templates import validate, NORMAL, RARE

app = FastAPI()


class Login(BaseModel):
    data: str = Field(max_length=10000)


@app.post("/api/login")
async def login(payload: Login):
    try:
        user = identity(payload.data, os.environ["BOT_TOKEN"])
    except (KeyError, ValueError, TypeError):
        raise HTTPException(401, "Откройте приложение в Telegram")
    key = secrets.token_urlsafe(32)
    await cache.setex("session:" + key, 3600, user)
    return {"token": key}


async def auth(authorization: str = Header("")):
    key = authorization.removeprefix("Bearer ")
    value = await cache.get("session:" + key)
    if not value:
        raise HTTPException(401, "Откройте приложение заново")
    uid = int(value)
    count = await cache.incr(f"requests:{uid}:{int(datetime.now().timestamp()) // 60}")
    if count == 1:
        await cache.expire(
            f"requests:{uid}:{int(datetime.now().timestamp()) // 60}", 120
        )
    if count > 100:
        raise HTTPException(429, "Слишком много запросов")
    async with engine.begin() as c:
        if not await one(
            c,
            "UPDATE users SET last_seen=now() WHERE id=:i AND active AND NOT blocked RETURNING id",
            i=uid,
        ):
            raise HTTPException(403, "Завершите регистрацию в боте")
        await one(
            c,
            "INSERT INTO daily_activity VALUES(:u,current_date) ON CONFLICT DO NOTHING RETURNING uid",
            u=uid,
        )
    return uid


async def subscribed_player(uid=Depends(auth)):
    if await missing_subscriptions(uid, member):
        raise HTTPException(403, "Подпишись на обязательные каналы и подтверди подписку в боте.")
    return uid


async def admin(uid=Depends(auth)):
    async with engine.begin() as c:
        from .roles import role_of

        if await role_of(c, uid) not in ("Owner", "Administrator"):
            raise HTTPException(403, "Требуются права администратора")
    return uid


@app.get("/api/rose-banner.jpg", include_in_schema=False)
async def rose_banner():
    from .rose_media import ROSE_INVITE_BANNER

    return FileResponse(ROSE_INVITE_BANNER, media_type="image/jpeg")


@app.get("/api/rose-invite/{gift}.jpg", include_in_schema=False)
async def rose_invite_poster(gift: Literal["bear", "rose"]):
    from .rose_media import ROSE_INVITE_POSTERS

    return FileResponse(ROSE_INVITE_POSTERS[gift], media_type="image/jpeg")


@app.get("/api/rose-menu.jpg", include_in_schema=False)
async def rose_menu_banner():
    from .rose_media import ROSE_BANNER
    return FileResponse(ROSE_BANNER, media_type="image/jpeg")


@app.get("/api/rose-card/{name}.jpg", include_in_schema=False)
async def rose_card(name: str):
    from .win_logs_media import GIFT_ART, SPECIAL_ART, RESULTS

    if name not in {"empty", "bonus", *GIFT_ART.values(), *SPECIAL_ART.values()}:
        raise HTTPException(404, "Карточка не найдена")
    return FileResponse(RESULTS / (name + ".jpg"), media_type="image/jpeg")


def referral_url(uid):
    return f"https://t.me/{os.environ['BOT_USERNAME'].lstrip('@')}?start=ref_{uid}"


@app.post("/api/invitation")
async def invitation(uid=Depends(subscribed_player)):
    gift = secrets.choice(("bear", "rose"))
    if gift == "bear":
        caption = "🧸 Попробуй выиграть мишку! Крути колесо Rose Spin бесплатно."
    else:
        caption = "🌹 Попробуй выиграть розу! Крути колесо Rose Spin бесплатно."
    banner = urljoin(os.environ["WEBAPP_URL"], f"/api/rose-invite/{gift}.jpg")
    try:
        prepared = await bot.save_prepared_inline_message(
            user_id=uid,
            result=InlineQueryResultPhoto(
                id=f"rose-invite-{gift}",
                photo_url=banner,
                thumbnail_url=banner,
                photo_width=640,
                photo_height=800,
                caption=caption,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="Крутить бесплатно", url=referral_url(uid), style="primary"),
                ]]),
            ),
            allow_user_chats=True,
            allow_group_chats=True,
        )
    except TelegramAPIError as exc:
        raise HTTPException(502, "Предпросмотр приглашения недоступен") from exc
    return {"id": prepared.id}


@app.get("/api/me")
async def me(uid=Depends(auth), view: Literal["full", "wheel", "admin"] = "full"):
    try:
        missing = await missing_subscriptions(uid, member) if view != "admin" else []
        subscription_error = None
    except HTTPException as error:
        missing = []
        subscription_error = error.detail
    async with engine.begin() as c:
        u = await one(
            c,
            "SELECT name,username,balance,streak,claimed,private,marketing,reminders FROM users WHERE id=:u",
            u=uid,
        )
        u.update(
            await one(
                c,
                "SELECT last_claim + interval '24 hours' AS next_bonus, now() AS server_time FROM users WHERE id=:u",
                u=uid,
            )
        )
        from .config import current

        settings = await current(c)
        u["daily_rewards"] = settings.daily
        u["referral_target"] = settings.referral_target
        u["referral_reward"] = settings.referral_reward
        u.update(await referral_progress(c, uid))
        from .paid_spins import PAID_SPIN_PRICE, paid_spins_enabled

        u["paid_spin_price"] = PAID_SPIN_PRICE if paid_spins_enabled() else None
        u["wheel"] = await one(
            c, "SELECT * FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
        )
        u["wheel"]["sectors"] = rose_wheel(u["wheel"]["sectors"])
        u["next_spin_boosted"] = bool(u["balance"] and await available_spin_boost(c, uid))
        if u["next_spin_boosted"]:
            u["wheel"]["sectors"] = boosted_sectors(u["wheel"]["sectors"])
        u["petals"] = await petal_balance(c, uid)
        u["petal_target"] = PETAL_TARGET
        u["ref"] = referral_url(uid)
        from .roles import role_of

        u["missing_subscriptions"] = [{"title": ch["title"], "url": ch["url"]} for ch in missing]
        u["subscription_error"] = subscription_error
        u["role"] = await role_of(c, uid)
        u["admin"] = bool(u["role"])
        if view in ("wheel", "admin"):
            return u
        u["theme"] = bool(
            await one(
                c,
                "SELECT charge FROM payments WHERE uid=:u AND status='paid' AND kind='theme' LIMIT 1",
                u=uid,
            )
        )
        u["history"] = await rows(
            c,
            "SELECT id,prize,status,created FROM spins WHERE uid=:u ORDER BY created DESC LIMIT 30",
            u=uid,
        )
        u["award_choice"] = await one(
            c, """SELECT id,prize,status FROM spins WHERE uid=:u AND status='choice'
            AND created>now()-interval '10 minutes' ORDER BY created LIMIT 1""",
            u=uid,
        )
        u["tasks"] = await rows(
            c,
            "SELECT id,title,url,reward,EXISTS(SELECT 1 FROM completions WHERE uid=:u AND campaign=id) AS done FROM campaigns WHERE enabled AND NOT mandatory ORDER BY id",
            u=uid,
        )
        from .tasks import available

        u["promotions"] = await rows(
            c,
            "SELECT title,description,url FROM campaigns_promotions WHERE starts<=now() AND ends>now() ORDER BY ends LIMIT 10",
        )
        u["payments"] = await rows(
            c,
            "SELECT charge,stars,status,created,refunded_at FROM payments WHERE uid=:u ORDER BY created DESC LIMIT 50",
            u=uid,
        )
        u["activities"] = await available(c, uid)
        u["support"] = os.environ.get("SUPPORT_CONTACT", "/paysupport")
        cfg = (await one(c, "SELECT config FROM win_logs_settings WHERE id=1"))[
            "config"
        ]
        channel = cfg.get("channel", "")
        u["channel"] = (
            "https://t.me/" + channel[1:] if channel.startswith("@") else None
        )
        return u


@app.post("/api/privacy/{private}")
async def privacy(private: bool, uid=Depends(auth)):
    async with engine.begin() as c:
        return await one(
            c,
            "UPDATE users SET private=:p WHERE id=:u RETURNING private",
            p=private,
            u=uid,
        )


@app.post("/api/daily")
async def daily(uid=Depends(subscribed_player)):
    today = datetime.now(timezone.utc).date()
    async with engine.begin() as c:
        u = await one(
            c,
            "SELECT last_claim,streak,now() AS current FROM users WHERE id=:u FOR UPDATE",
            u=uid,
        )
        elapsed = u["current"] - u["last_claim"] if u["last_claim"] else timedelta.max
        if elapsed >= timedelta(days=1):
            streak = u["streak"] + 1 if elapsed < timedelta(days=2) else 1
            from .config import current

            schedule = (await current(c)).daily
            await credit(
                c, uid, schedule[(streak - 1) % len(schedule)], "daily:" + str(today)
            )
            await one(
                c,
                "UPDATE users SET claimed=:d,last_claim=now(),streak=:s WHERE id=:u RETURNING id",
                d=today,
                s=streak,
                u=uid,
            )
    return {"ok": True}


@app.post("/api/petals/redeem/{key}")
async def petals_redeem(key: UUID, uid=Depends(subscribed_player)):
    async with engine.begin() as c:
        result = await redeem_petals(c, uid, key)
    return {"status": result["status"]}


@app.post("/api/gift-decision/{key}/{action}")
async def gift_decision(key: UUID, action: Literal["receive", "exchange"], uid=Depends(auth)):
    async with engine.begin() as c:
        return await choose_gift(c, uid, key, action)


@app.post("/api/task/{task}")
async def complete(task: int, uid=Depends(subscribed_player)):
    from .sponsors import claim

    await claim(uid, task, member)
    return {"ok": True}


@app.post("/api/spin/{key}")
async def play(key: UUID, version: int, uid=Depends(subscribed_player)):
    async with engine.begin() as c:
        result = await spin(c, uid, key, version)
        cfg = await one(
            c,
            "SELECT sectors FROM wheel_config_versions WHERE id=:v",
            v=result["version"],
        )
        cfg["sectors"] = rose_wheel(cfg["sectors"])
        if result["prize"].get("paid_boost"):
            cfg["sectors"] = boosted_sectors(cfg["sectors"])
    if result["prize"]["kind"] != "empty":
        await cache.lpush("winlogs:wakeup", str(result["id"]))
    from .win_logs_media import result_asset

    image = result_asset(result["prize"])
    return {**result, **cfg, "card": f"/api/rose-card/{image.name}?v=3" if image else None}


class Settings(BaseModel):
    channel: str = Field(default="", max_length=100)
    enabled: bool = False
    minimum: int = Field(default=0, ge=0)
    owner_threshold: int = Field(default=500, ge=0)
    publish_rare: bool = True
    images: bool = False
    button: bool = True
    template: str = NORMAL
    rare_template: str = RARE
    _validate = field_validator("template", "rare_template")(validate)


async def audit(c, uid, action):
    await one(
        c,
        "INSERT INTO admin_audit_logs(actor,action) VALUES(:u,:a) RETURNING id",
        u=uid,
        a=action,
    )


@app.get("/api/admin")
async def dashboard(uid=Depends(admin)):
    async with engine.begin() as c:
        cfg = (await one(c, "SELECT config FROM win_logs_settings WHERE id=1"))[
            "config"
        ]
        stats = await one(
            c,
            """SELECT count(*) AS total,count(*) FILTER(WHERE created>=date_trunc('day',now())) AS today,
            count(*) FILTER(WHERE created>=now()-interval '7 days') AS week,count(*) FILTER(WHERE created>=now()-interval '30 days') AS month,
            count(*) FILTER(WHERE (prize->>'rare')::boolean) AS rare,
            coalesce(sum((prize->>'price')::int) FILTER(WHERE status='delivered'),0) AS issued_value,
            max((prize->>'price')::int) FILTER(WHERE status='delivered') AS highest FROM spins WHERE prize->>'kind'='gift'""",
        )
        stats.update(
            await one(
                c,
                "SELECT count(DISTINCT(channel,message)) FILTER(WHERE status='published') AS posts,count(*) FILTER(WHERE error IS NOT NULL) AS errors FROM win_log_publications WHERE audience='public'",
            )
        )
        stats.update(await one(c, "SELECT count(*) AS starts FROM visits"))
        return {
            "settings": Settings(**cfg),
            "stats": stats,
            "publications": await rows(
                c, "SELECT * FROM win_log_publications ORDER BY due DESC LIMIT 100"
            ),
        }


@app.post("/api/admin/settings")
async def settings(cfg: Settings, uid=Depends(admin)):
    if cfg.enabled:
        target = int(cfg.channel) if cfg.channel.lstrip("-").isdigit() else cfg.channel
        try:
            chat = await bot.get_chat(target)
            rights = await bot.get_chat_member(chat.id, bot.id)
            if chat.type != "channel" or not getattr(
                rights, "can_post_messages", False
            ):
                raise ValueError()
        except Exception:
            raise HTTPException(422, "Проверьте канал и право публикации")
    async with engine.begin() as c:
        await one(
            c,
            "UPDATE win_logs_settings SET config=CAST(:v AS jsonb) WHERE id=1 RETURNING id",
            v=cfg.model_dump_json(),
        )
        await audit(c, uid, "Настройки канала")
    return {"ok": True}


@app.post("/api/admin/retry/{key}/{audience}")
async def retry(key: UUID, audience: str, uid=Depends(admin)):
    async with engine.begin() as c:
        item = await one(
            c,
            "UPDATE win_log_publications SET status='waiting',due=now() WHERE spin=:k AND audience=:a AND status='failed' RETURNING spin",
            k=key,
            a=audience,
        )
        if not item:
            raise HTTPException(409, "Для повтора требуется подтверждённая ошибка")
        await audit(c, uid, "Повтор " + str(key))
    return item
