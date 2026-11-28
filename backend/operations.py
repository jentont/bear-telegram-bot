import json
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from fastapi import Depends, HTTPException
from .main import app, admin, auth, audit, bot
from .db import engine, one


class Campaign(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    chat: str = Field(min_length=2, max_length=80)
    url: str = Field(pattern=r"^https://t\.me/[\w+/]+$")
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


@app.post("/api/admin/wheel")
async def configure(w: Wheel, uid=Depends(admin)):
    telegram_gifts = [
        s for s in w.sectors if s.kind == "gift" and s.delivery == "telegram"
    ]
    if telegram_gifts:
        catalog = {g.id: g.star_count for g in (await bot.get_available_gifts()).gifts}
        if any(catalog.get(s.gift) != s.price for s in telegram_gifts):
            raise HTTPException(422, "Проверьте цену и наличие подарка")
    async with engine.begin() as c:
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
        p = await one(
            c,
            "UPDATE payments SET status='refunding' WHERE charge=:k AND status='paid' RETURNING uid",
            k=charge,
        )
        if not p:
            raise HTTPException(409, "Проверьте состояние платежа")
        await audit(c, uid, "Возврат " + charge)
    await bot.refund_star_payment(p["uid"], charge)
    async with engine.begin() as c:
        await one(
            c,
            "UPDATE payments SET status='refunded',refunded_at=now() WHERE charge=:k RETURNING uid",
            k=charge,
        )
    return {"ok": True}
