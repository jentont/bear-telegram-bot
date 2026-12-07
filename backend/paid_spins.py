import os
from uuid import uuid4

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.types import LabeledPrice
from fastapi import APIRouter, Depends, HTTPException

from .db import engine, one
from .game import credit, is_rose_bot

router = APIRouter()
PAID_SPIN_PRICE = 10
PREFIX = "rose-spin:"


def paid_spins_enabled():
    return is_rose_bot() or os.getenv("PAID_CHANCE_MODE_ENABLED", "true").strip().lower() == "true"


def valid_payment(payment, uid):
    return (
        payment.invoice_payload.startswith(f"{PREFIX}{uid}:")
        and payment.currency == "XTR"
        and payment.total_amount == PAID_SPIN_PRICE
    )


def register_paid_spin_api(app, auth, bot):
    @router.post("/api/paid-spin")
    async def invoice(uid=Depends(auth)):
        if not paid_spins_enabled():
            raise HTTPException(403, "Покупка прокрутов отключена")
        try:
            url = await bot.create_invoice_link(
                title="Один прокрут Rose Spin",
                description="Одна попытка с удвоенным шансом на подарок, максимум 100%.",
                payload=f"{PREFIX}{uid}:{uuid4().hex}",
                currency="XTR",
                prices=[LabeledPrice(label="Один прокрут", amount=PAID_SPIN_PRICE)],
            )
        except TelegramAPIError as exc:
            raise HTTPException(502, "Telegram не смог открыть оплату") from exc
        return {"url": url}

    app.include_router(router)


def register_paid_spin_handlers(dp, missing_subscriptions, member):
    @dp.pre_checkout_query(F.invoice_payload.startswith(PREFIX))
    async def checkout(query):
        uid = query.from_user.id
        if not paid_spins_enabled() or not valid_payment(query, uid):
            await query.answer(ok=False, error_message="Этот счёт недоступен")
            return
        async with engine.begin() as c:
            eligible = await one(
                c, "SELECT id FROM users WHERE id=:u AND active AND NOT blocked", u=uid,
            )
        if eligible:
            try:
                eligible = not await missing_subscriptions(uid, member)
            except HTTPException:
                eligible = False
        if eligible:
            await query.answer(ok=True)
        else:
            await query.answer(ok=False, error_message="Сначала пройди проверку в боте")

    @dp.message(F.successful_payment.invoice_payload.startswith(PREFIX))
    async def paid(message):
        payment = message.successful_payment
        uid = message.from_user.id
        if not valid_payment(payment, uid):
            return
        charge = payment.telegram_payment_charge_id
        async with engine.begin() as c:
            receipt = await one(
                c, """INSERT INTO payments(charge,uid,stars,kind)
                VALUES(:k,:u,:a,'spin') ON CONFLICT DO NOTHING RETURNING charge""",
                k=charge, u=uid, a=PAID_SPIN_PRICE,
            )
            if receipt:
                await credit(c, uid, 1, f"paid-spin-boost:{charge}")
        if receipt:
            await message.answer("Оплата прошла. На балансе +1 прокрут Rose Spin с повышенным шансом.")
