import asyncio
import os
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4
import pytest
from backend.economy import forecast


def test_margin_and_repeat_cost():
    sectors = [
        dict(kind="gift", weight=1, price=15),
        dict(kind="bonus", weight=5),
        dict(kind="empty", weight=4),
    ]
    f = forecast(sectors, 100, 10, Decimal("1.5"), 1, 1, Decimal("1.5"), 0, 0)
    assert f["expected_cost"] == Decimal("4.50")
    assert f["margin"] == 70
    assert forecast(sectors, 1, 0, 0, 0, 1, 1, 0, 0)["margin"] is None


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required"
)
def test_daily_promo_payment_and_delivery(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setenv("BOT_TOKEN", "12345:offline")
    monkeypatch.setenv("BOT_USERNAME", "orbit_test")
    monkeypatch.setenv("OWNER_ID", "1")
    from backend.main import daily, admin
    from backend.management import create, Promo, activate
    from backend import bot as handlers, win_logs_worker as worker
    from backend.db import engine, one
    from fastapi import HTTPException
    from types import SimpleNamespace as NS

    async def run():
        uid = uuid4().int % 10**14
        code = uuid4().hex
        async with engine.begin() as c:
            await one(
                c,
                "INSERT INTO users(id,name,active) VALUES(:u,'Tester',true) RETURNING id",
                u=uid,
            )
        await asyncio.gather(daily(uid), daily(uid))
        await create(
            Promo(
                code=code,
                reward=2,
                remaining=5,
                expires=datetime.now(timezone.utc) + timedelta(days=1),
            ),
            1,
        )
        await activate(code, uid)
        with pytest.raises(HTTPException):
            await activate(code, uid)
        with pytest.raises(HTTPException):
            await admin(uid)
        payment = NS(
            successful_payment=NS(
                invoice_payload="aurora-v1",
                total_amount=10,
                currency="XTR",
                telegram_payment_charge_id=code,
            ),
            from_user=NS(id=uid),
            answer=AsyncMock(),
        )
        await handlers.paid(payment)
        await handlers.paid(payment)
        gift = uuid4()
        async with engine.begin() as c:
            assert (await one(c, "SELECT balance FROM users WHERE id=:u", u=uid))[
                "balance"
            ] == 3
            assert (
                await one(c, "SELECT count(*) AS n FROM payments WHERE uid=:u", u=uid)
            )["n"] == 1
            await one(
                c,
                "INSERT INTO spins(id,uid,version,sector,prize,chance,status) VALUES(:k,:u,1,0,CAST(:p AS jsonb),0.5,'pending') RETURNING id",
                k=gift,
                u=uid,
                p='{"kind":"gift","gift":"123","price":15,"title":"Роза"}',
            )
        monkeypatch.setattr(worker, "bot", AsyncMock())
        worker.bot.get_available_gifts.return_value = NS(
            gifts=[NS(id="123", star_count=15)]
        )
        worker.bot.send_gift.return_value = True
        await worker.deliver()
        await worker.deliver()
        worker.bot.send_gift.assert_awaited_once()
        async with engine.begin() as c:
            assert (await one(c, "SELECT status FROM spins WHERE id=:k", k=gift))[
                "status"
            ] == "delivered"
        await engine.dispose()

    asyncio.run(run())
