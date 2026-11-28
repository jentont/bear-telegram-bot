import os
import secrets
from datetime import datetime, timezone, timedelta
from uuid import UUID
from typing import Literal
from fastapi import FastAPI, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from .db import cache, engine, one, rows
from .security import identity
from .game import credit, spin
from .bot import bot, member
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


async def admin(uid=Depends(auth)):
    async with engine.begin() as c:
        from .roles import role_of

        if await role_of(c, uid) not in ("Owner", "Administrator"):
            raise HTTPException(403, "Требуются права администратора")
    return uid


@app.get("/api/me")
async def me(uid=Depends(auth)):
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
        u["referral_target"] = settings.referral_target
        u["referral_reward"] = settings.referral_reward
        u["friends"] = (
            await one(
                c,
                "SELECT count(*) AS n FROM referrals WHERE inviter=:u AND status='confirmed'",
                u=uid,
            )
        )["n"]
        u["theme"] = bool(
            await one(
                c,
                "SELECT charge FROM payments WHERE uid=:u AND status='paid' LIMIT 1",
                u=uid,
            )
        )
        u["history"] = await rows(
            c,
            "SELECT id,prize,status,created FROM spins WHERE uid=:u ORDER BY created DESC LIMIT 30",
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
        u["wheel"] = await one(
            c, "SELECT * FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
        )
        u["ref"] = (
            "https://t.me/" + os.environ["BOT_USERNAME"] + "?start=ref_" + str(uid)
        )
        from .roles import role_of

        u["role"] = await role_of(c, uid)
        u["admin"] = bool(u["role"])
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
async def daily(uid=Depends(auth)):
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


@app.post("/api/task/{task}")
async def complete(task: int, uid=Depends(auth)):
    async with engine.begin() as c:
        ch = await one(
            c,
            "SELECT * FROM campaigns WHERE enabled AND NOT mandatory AND id=:i",
            i=task,
        )
        if not ch:
            raise HTTPException(404, "Задание завершено")
        try:
            ok = await member(uid, ch["chat"])
        except Exception:
            raise HTTPException(503, "Проверка канала недоступна")
        if not ok:
            raise HTTPException(409, "Подписка пока не подтверждена")
        from .sponsors import confirm

        await confirm(c, uid, task)
        await credit(c, uid, ch["reward"], f"task:{task}")
    return {"ok": True}


@app.post("/api/spin/{key}")
async def play(key: UUID, version: int, uid=Depends(auth)):
    async with engine.begin() as c:
        result = await spin(c, uid, key, version)
        cfg = await one(
            c,
            "SELECT sectors FROM wheel_config_versions WHERE id=:v",
            v=result["version"],
        )
    if result["prize"]["kind"] != "empty":
        await cache.lpush("winlogs:wakeup", str(result["id"]))
    return {**result, **cfg}


class Settings(BaseModel):
    channel: str = Field(default="", max_length=100)
    enabled: bool = False
    kinds: list[Literal["gift", "empty", "bonus"]] = ["gift"]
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
