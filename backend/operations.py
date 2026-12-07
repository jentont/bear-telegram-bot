import json
from typing import Literal
from aiogram.exceptions import TelegramAPIError
from pydantic import BaseModel, Field, model_validator
from fastapi import Depends, HTTPException
from .main import app, admin, auth, audit, bot
from .db import engine, one
from .game import credit, is_rose_bot
from .report import Limits


class Campaign(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    chat: str = Field(min_length=2, max_length=80)
    url: str = Field(pattern=r"^https://t\.me/(?:[A-Za-z0-9_]+|(?:\+|joinchat/)[A-Za-z0-9_-]+)$")
    sponsor: str = Field(default="", max_length=100)
    hold_hours: int = Field(default=0, ge=0, le=2160)
    mandatory: bool = False
    reward: int = Field(default=1, ge=0, le=100)
    unit_price: float = Field(default=0, ge=0)
    capacity: int = Field(default=100000, ge=1)


@app.post("/api/admin/campaigns")
async def campaign(ch: Campaign, uid=Depends(auth)):
    async with engine.begin() as c:
        from .roles import authorize

        await authorize(c, uid, "campaigns")
        row = await one(
            c,
            "INSERT INTO campaigns(title,chat,url,mandatory,reward,unit_price,capacity,sponsor,hold_hours) VALUES(:title,:chat,:url,:mandatory,:reward,:unit_price,:capacity,:sponsor,:hold_hours) RETURNING id",
            **ch.model_dump(),
        )
        await audit(c, uid, "Кампания " + str(row["id"]))
    return row


class Prize(BaseModel):
    kind: Literal["empty", "bonus", "gift"]
    title: str = Field(min_length=1, max_length=60)
    weight: int = Field(gt=0, le=100000000)
    gift: str = Field(default="", max_length=64)
    delivery: Literal["telegram", "premium", "manual"] = "telegram"
    months: Literal[3, 6, 12] = 3
    price: int = Field(default=0, ge=0)
    rare: bool = False
    amount: int = Field(default=1, ge=1, le=100)
    photo: str = Field(default="", max_length=512)
    emoji: str = Field(default="", max_length=32)
    art: Literal["standard_bear", "diamond_ring", "rose_mystery"] | None = None

    @model_validator(mode="after")
    def valid_gift(self):
        if (
            self.delivery == "premium"
            and self.price != {3: 1000, 6: 1500, 12: 2500}[self.months]
        ):
            raise ValueError("Проверьте стоимость срока Premium")
        if self.kind == "gift" and (
            not self.gift.isalnum()
            or self.price < 1
            or self.delivery == "telegram"
            and not self.gift.isdecimal()
        ):
            raise ValueError("Нужен ID подарка и цена")
        return self


class Wheel(BaseModel):
    sectors: list[Prize] = Field(min_length=2, max_length=24)


async def telegram_gifts():
    try:
        return (await bot.get_available_gifts()).gifts
    except TelegramAPIError as exc:
        raise HTTPException(502, "Каталог подарков Telegram временно недоступен") from exc


async def stars_balance():
    try:
        return (await bot.get_my_star_balance()).amount
    except TelegramAPIError as exc:
        raise HTTPException(502, "Баланс Stars временно недоступен") from exc


@app.get("/api/admin/gift-catalog")
async def gift_catalog(uid=Depends(admin)):
    gifts = await telegram_gifts()
    balance = None if is_rose_bot() else await stars_balance()
    async with engine.begin() as c:
        limits = await one(c, "SELECT daily, monthly, per_user FROM budget WHERE id=1")
    return {
        "gifts": [
            {"id": g.id, "price": g.star_count, "emoji": g.sticker.emoji or "🎁"}
            for g in gifts
            if g.star_count > 0
        ],
        "balance": balance,
        "limits": limits,
    }


class GiftSetup(Limits):
    gift: str = Field(pattern=r"^[0-9]{1,64}$")
    title: str = Field(min_length=1, max_length=60)
    quantity: int = Field(ge=1, le=100000)
    weight: int = Field(ge=1, le=100000000)
    price: int = Field(gt=0)


@app.post("/api/admin/gift-catalog")
async def add_catalog_gift(setup: GiftSetup, uid=Depends(admin)):
    available = {g.id: g for g in await telegram_gifts()}
    gift = available.get(setup.gift)
    if gift is None or gift.star_count != setup.price:
        raise HTTPException(409, "Цена или доступность изменились. Обнови каталог.")
    if gift.remaining_count is not None and setup.quantity > gift.remaining_count:
        raise HTTPException(422, "В Telegram осталось меньше подарков, чем указано в запасе")
    if min(setup.daily, setup.monthly, setup.per_user) < setup.price:
        raise HTTPException(422, "Каждый лимит выдачи должен покрывать цену подарка")
    account_delivery = is_rose_bot()
    if not account_delivery and await stars_balance() < setup.price:
        raise HTTPException(409, "Баланс бота в Stars должен покрывать цену подарка")

    async with engine.begin() as c:
        await one(c, "SELECT id FROM budget WHERE id=1 FOR UPDATE")
        current = await one(
            c, "SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
        )
        sectors = current["sectors"]
        if any(s["kind"] == "gift" and s.get("gift") == gift.id for s in sectors):
            raise HTTPException(409, "Подарок уже на колесе. Меняй остаток и вес в «Управлении проектом».")
        if len(sectors) >= 24:
            raise HTTPException(409, "Колесо уже содержит 24 сектора")
        if any(s["kind"] == "gift" and s["price"] > min(setup.daily, setup.monthly, setup.per_user) for s in sectors):
            raise HTTPException(422, "Выставь лимиты с учётом остальных подарков на колесе")
        prize = Prize(
            kind="gift", title=setup.title, weight=setup.weight, gift=gift.id,
            delivery="manual" if account_delivery else "telegram",
            price=setup.price, emoji=gift.sticker.emoji or "🎁",
        )
        await one(
            c,
            "INSERT INTO stock VALUES(:g,:n) ON CONFLICT(gift) DO UPDATE SET qty=excluded.qty RETURNING qty",
            g=gift.id,
            n=setup.quantity,
        )
        await one(
            c,
            "UPDATE budget SET daily=:daily,monthly=:monthly,per_user=:per_user WHERE id=1 RETURNING id",
            daily=setup.daily, monthly=setup.monthly, per_user=setup.per_user,
        )
        saved = await one(
            c,
            "INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:s AS jsonb)) RETURNING id",
            s=json.dumps([*sectors, prize.model_dump()]),
        )
        await audit(c, uid, "Подарок Telegram " + gift.id + " · версия колеса " + str(saved["id"]))
    return saved


@app.post("/api/admin/wheel")
async def configure(w: Wheel, uid=Depends(admin)):
    selected_gifts = [
        s for s in w.sectors if s.kind == "gift" and s.delivery == "telegram"
    ]
    if selected_gifts:
        catalog = {g.id: g.star_count for g in await telegram_gifts()}
        if any(catalog.get(s.gift) != s.price for s in selected_gifts):
            raise HTTPException(422, "Проверьте цену и наличие подарка")
    async with engine.begin() as c:
        await one(c, "SELECT id FROM budget WHERE id=1 FOR UPDATE")
        result = await one(
            c,
            "INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:s AS jsonb)) RETURNING id",
            s=json.dumps([s.model_dump() for s in w.sectors]),
        )
        await audit(c, uid, "Версия колеса " + str(result["id"]))
        return result


@app.post("/api/admin/stock/{gift}/{quantity}")
async def stock(gift: str, quantity: int, uid=Depends(admin)):
    if not gift.isalnum() or len(gift) > 64 or not 0 <= quantity <= 100000:
        raise HTTPException(422, "Проверьте ID и остаток")
    async with engine.begin() as c:
        await one(
            c,
            "INSERT INTO stock VALUES(:g,:n) ON CONFLICT(gift) DO UPDATE SET qty=excluded.qty RETURNING qty",
            g=gift,
            n=quantity,
        )
        await audit(c, uid, f"Остаток {gift} = {quantity}")
    return {"ok": True}


@app.post("/api/admin/pin")
async def pin(uid=Depends(admin)):
    async with engine.begin() as c:
        config = (
            await one(c, "SELECT config FROM win_logs_settings WHERE id=1 FOR UPDATE")
        )["config"]
        channel = config.get("channel")
        if not channel:
            raise HTTPException(409, "Сначала настройте канал")
        target = int(channel) if channel.lstrip("-").isdigit() else channel
        import os

        text = (
            "🎁 Здесь публикуются подтверждённые выигрыши участников.\n\nhttps://t.me/"
            + os.environ["BOT_USERNAME"]
            + "?start=livewins"
        )
        chat = await bot.get_chat(target)
        pinned = chat.pinned_message
        if pinned and pinned.text == text:
            return {"message": pinned.message_id}
        sent = await bot.send_message(target, text)
        await bot.pin_chat_message(target, sent.message_id, disable_notification=True)
        await audit(c, uid, "Закреплено " + str(sent.message_id))
        return {"message": sent.message_id}


@app.post("/api/admin/refund/{charge}")
async def refund(charge: str, uid=Depends(admin)):
    async with engine.begin() as c:
        user = await one(c, """
            SELECT u.id, u.balance, p.kind FROM payments p JOIN users u ON u.id=p.uid
            WHERE p.charge=:charge AND p.status='paid' FOR UPDATE OF u
        """, charge=charge)
        if not user:
            raise HTTPException(409, "Проверьте состояние платежа")
        if user["kind"] == "spin":
            used = await one(c, "SELECT id FROM ledger WHERE uid=:uid AND reason=:reason",
                             uid=user["id"], reason=f"spin-boost:{charge}")
            if used:
                raise HTTPException(409, "Оплаченный прокрут уже использован")
            if user["balance"] < 1:
                raise HTTPException(409, "На балансе участника нет прокрута для возврата")
        p = await one(c, """
            UPDATE payments SET status='refunding' WHERE charge=:charge AND status='paid' RETURNING uid
        """, charge=charge)
        if not p:
            raise HTTPException(409, "Проверьте состояние платежа")
        if user["kind"] == "spin":
            await credit(c, p["uid"], -1, f"refund-spin:{charge}")
        await audit(c, uid, "Возврат " + charge)
    await bot.refund_star_payment(p["uid"], charge)
    async with engine.begin() as c:
        await one(
            c,
            "UPDATE payments SET status='refunded',refunded_at=now() WHERE charge=:k RETURNING uid",
            k=charge,
        )
    return {"ok": True}
