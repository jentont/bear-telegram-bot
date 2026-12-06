import asyncio
import json
import os
from base64 import urlsafe_b64encode
from hashlib import sha256
from typing import Literal

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr
from telethon import TelegramClient, errors
from telethon.sessions import StringSession

from .db import cache, engine, one, rows
from .main import app, audit, auth

LOGIN_TTL = 300


async def owner(uid=Depends(auth)):
    if str(uid) != os.environ["OWNER_ID"]:
        raise HTTPException(403, "Подключить аккаунт может только владелец.")
    return uid


def secret_box():
    key = sha256(b"rose-spin/delivery-account/v1:" + os.environ["BOT_TOKEN"].encode()).digest()
    return Fernet(urlsafe_b64encode(key))


def encode(data):
    return secret_box().encrypt(json.dumps(data).encode()).decode()


def decode(value):
    try:
        return json.loads(secret_box().decrypt(value.encode()))
    except InvalidToken as exc:
        raise HTTPException(409, "Подключите аккаунт заново после смены токена бота.") from exc


def client(data):
    return TelegramClient(
        StringSession(data.get("session", "")), data["api_id"], data["api_hash"],
        device_model="Rose Spin", timeout=5, request_retries=0,
        connection_retries=0, flood_sleep_threshold=0,
    )


async def connect(telegram):
    try:
        await asyncio.wait_for(telegram.connect(), timeout=8)
    except (OSError, TimeoutError, errors.RPCError) as exc:
        raise HTTPException(502, "Сервер не смог подключиться к Telegram.") from exc


class StartLogin(BaseModel):
    api_id: int = Field(gt=0, le=2147483647)
    api_hash: str = Field(pattern=r"^[0-9a-fA-F]{32}$")
    phone: str = Field(pattern=r"^\+[1-9][0-9]{6,14}$")


class FinishLogin(BaseModel):
    step: Literal["code", "password"]
    value: SecretStr


@app.get("/api/admin/delivery-account")
async def status(uid=Depends(owner)):
    async with engine.connect() as c:
        account = await one(c, "SELECT telegram_id, username FROM delivery_account WHERE id=1")
    return {"account": account}


@app.post("/api/admin/delivery-account/start")
async def start(payload: StartLogin, uid=Depends(owner)):
    if not await cache.set(f"delivery:login-rate:{uid}", "1", ex=30, nx=True):
        raise HTTPException(429, "Подождите 30 секунд перед запросом нового кода.")
    data = payload.model_dump()
    telegram = client(data)
    try:
        await connect(telegram)
        sent = await telegram.send_code_request(payload.phone)
        data.update(session=telegram.session.save(), code_hash=sent.phone_code_hash, step="code")
        await cache.setex(f"delivery:login:{uid}", LOGIN_TTL, encode(data))
    except (errors.ApiIdInvalidError, errors.PhoneNumberInvalidError) as exc:
        raise HTTPException(422, "Telegram отклонил API ID, API Hash или номер телефона.") from exc
    except (errors.RPCError, OSError, TimeoutError) as exc:
        raise HTTPException(502, "Telegram не отправил код. Проверьте данные и повторите запрос позже.") from exc
    finally:
        await telegram.disconnect()
    return {"step": "code"}


@app.post("/api/admin/delivery-account/finish")
async def finish(payload: FinishLogin, uid=Depends(owner)):
    key = f"delivery:login:{uid}"
    value = payload.value.get_secret_value()
    if not 1 <= len(value) <= 256:
        raise HTTPException(422, "Проверьте код или пароль.")
    encrypted = await cache.get(key)
    if not encrypted:
        raise HTTPException(409, "Время входа вышло. Запросите новый код.")
    data = decode(encrypted)
    if payload.step != data["step"]:
        raise HTTPException(409, "Завершите текущий шаг входа.")
    telegram = client(data)
    try:
        await connect(telegram)
        if payload.step == "code":
            await telegram.sign_in(data["phone"], value, phone_code_hash=data["code_hash"])
        else:
            await telegram.sign_in(password=value)
        user = await telegram.get_me()
        if not user or user.bot:
            raise HTTPException(422, "Подключите личный аккаунт Telegram.")
        credentials = encode({k: data[k] for k in ("api_id", "api_hash")} | {
            "session": telegram.session.save(),
        })
        async with engine.begin() as c:
            await one(c, """
                INSERT INTO delivery_account VALUES (1,:credentials,:telegram_id,:username)
                ON CONFLICT (id) DO UPDATE SET credentials=excluded.credentials,
                telegram_id=excluded.telegram_id,username=excluded.username RETURNING id
            """, credentials=credentials, telegram_id=user.id, username=user.username)
            await audit(c, uid, "Подключён аккаунт выдачи")
        await cache.delete(key)
        return {"account": {"telegram_id": user.id, "username": user.username}}
    except errors.SessionPasswordNeededError:
        data.update(step="password", session=telegram.session.save())
        await cache.set(f"delivery:login:{uid}", encode(data), keepttl=True, xx=True)
        return {"step": "password"}
    except (errors.PhoneCodeInvalidError, errors.PasswordHashInvalidError) as exc:
        raise HTTPException(422, "Неверный код или пароль Telegram.") from exc
    except errors.PhoneCodeExpiredError as exc:
        await cache.delete(key)
        raise HTTPException(409, "Код истёк. Запросите новый.") from exc
    except (errors.RPCError, OSError, TimeoutError) as exc:
        raise HTTPException(502, "Telegram не завершил вход. Повторите позже.") from exc
    finally:
        await telegram.disconnect()


@app.delete("/api/admin/delivery-account")
async def unlink(uid=Depends(owner)):
    await cache.delete(f"delivery:login:{uid}")
    async with engine.begin() as c:
        if await one(c, "DELETE FROM delivery_account WHERE id=1 RETURNING id"):
            await audit(c, uid, "Удалено подключение аккаунта выдачи")
    return {"account": None}

@app.get("/api/admin/delivery-account/awards")
async def awards(uid=Depends(owner)):
    async with engine.connect() as c:
        return await rows(c, """
            SELECT s.id, s.uid, s.prize->>'title' AS title, s.prize->>'gift' AS gift,
                u.username, s.dispatch_started < now()-interval '10 minutes' AS can_confirm
            FROM spins s JOIN users u ON s.uid=u.id
            WHERE s.status='review' AND s.prize->>'delivery'='manual'
            ORDER BY s.created LIMIT 50
        """)
