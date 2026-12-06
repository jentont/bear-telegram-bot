import asyncio
import json
import os
from uuid import uuid4

import pytest
from fastapi import HTTPException


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required")
def test_petal_spin_and_rose_redemption(monkeypatch):
    monkeypatch.setenv("BOT_USERNAME", "RoseDropBot")
    from backend.db import engine, one
    from backend import game

    uid = 71
    rose = dict(kind="gift", title="Роза", gift=game.ROSE_GIFT_ID, price=25, weight=10)

    async def redeem(key=None):
        try:
            async with engine.begin() as c:
                return await game.redeem_petals(c, uid, key or uuid4())
        except HTTPException as error:
            return error

    async def run():
        async with engine.begin() as c:
            await one(c, "INSERT INTO users(id,name,active,balance) VALUES (:u,'Test',true,1) RETURNING id", u=uid)
            settings = await one(c, "SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
            sectors = [*settings["sectors"], rose]
            config = await one(c, """
                INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:s AS jsonb)) RETURNING id
            """, s=json.dumps(sectors))
            await one(c, "INSERT INTO stock(gift,qty) VALUES (:gift,1) RETURNING gift", gift=game.ROSE_GIFT_ID)
            await one(c, "UPDATE budget SET stars=100,checked=now(),daily=300,monthly=300,per_user=300 WHERE id=1 RETURNING id")
            for _ in range(24):
                await game.save_result(c, uid, uuid4(), config["id"], 3, {"kind": "petal"}, 10)
        assert isinstance(await redeem(), HTTPException)

        monkeypatch.setattr(game.secrets, "randbelow", lambda _: sum(p["weight"] for p in sectors))
        async with engine.begin() as c:
            key = uuid4()
            result = await game.spin(c, uid, key, config["id"])
            assert result["prize"]["kind"] == "petal"
            assert (await game.spin(c, uid, key, config["id"]))["id"] == result["id"]
            assert await game.petal_balance(c, uid) == 25
            await one(c, "UPDATE budget SET stars=0 WHERE id=1 RETURNING id")

        assert isinstance(await redeem(), HTTPException)
        async with engine.begin() as c:
            assert await game.petal_balance(c, uid) == 25
            await one(c, "UPDATE budget SET stars=100 WHERE id=1 RETURNING id")

        exchange = uuid4()
        results = await asyncio.gather(redeem(exchange), redeem(exchange))
        awards = [result for result in results if not isinstance(result, HTTPException)]
        assert len(awards) == 2 and awards[0]["id"] == awards[1]["id"]
        assert awards[0]["status"] == "pending"
        assert awards[0]["prize"]["gift"] == game.ROSE_GIFT_ID
        assert isinstance(await redeem(), HTTPException)
        async with engine.begin() as c:
            assert await game.petal_balance(c, uid) == 0
            assert (await one(c, "SELECT qty FROM stock WHERE gift=:g", g=game.ROSE_GIFT_ID))["qty"] == 0

    asyncio.run(run())


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required")
def test_gift_exchange_returns_stock_and_credits_once(monkeypatch):
    monkeypatch.setenv("BOT_USERNAME", "RoseDropBot")
    from backend.db import engine, one
    from backend import game

    uid, key = 72, uuid4()
    gift = dict(kind="gift", title="Алмаз", gift="5170521118301225164", price=100, weight=1)

    async def choose(action):
        async with engine.begin() as c:
            return await game.choose_gift(c, uid, key, action)

    async def run():
        async with engine.begin() as c:
            await one(c, "INSERT INTO users(id,name,active,balance) VALUES (:u,'Test',true,1) RETURNING id", u=uid)
            settings = await one(c, "SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
            sectors = [*settings["sectors"], gift]
            config = await one(c, "INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:s AS jsonb)) RETURNING id", s=json.dumps(sectors))
            await one(c, "INSERT INTO stock(gift,qty) VALUES (:gift,1) RETURNING gift", gift=gift["gift"])
            await one(c, "UPDATE budget SET stars=100,checked=now(),daily=300,monthly=300,per_user=300 WHERE id=1 RETURNING id")
            monkeypatch.setattr(game.secrets, "randbelow", lambda _: sum(p["weight"] for p in sectors[:-1]))
            assert game.rose_wheel(sectors)[1]["kind"] == "empty"
            result = await game.spin(c, uid, key, config["id"])
            assert result["status"] == "choice"
            assert result["prize"]["exchange_spins"] == 29
        first, retry = await asyncio.gather(choose("exchange"), choose("exchange"))
        assert first == retry == {"status": "exchanged", "spins": 29}
        with pytest.raises(HTTPException, match="уже обменян"):
            await choose("receive")
        async with engine.begin() as c:
            assert (await one(c, "SELECT balance FROM users WHERE id=:u", u=uid))["balance"] == 29
            assert (await one(c, "SELECT qty FROM stock WHERE gift=:g", g=gift["gift"]))["qty"] == 1
            limits = await one(c, "SELECT * FROM budget WHERE id=1")
            await game.check_fund(c, uid, limits, 100)

    asyncio.run(run())

@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required")
def test_account_gifts_on_unfunded_starter_wheel(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from backend import fund, game
    from backend.db import engine, one

    monkeypatch.setenv("BOT_USERNAME", "RoseDropBot")
    rose = SimpleNamespace(id=game.ROSE_GIFT_ID, star_count=25, remaining_count=None,
                           sticker=SimpleNamespace(emoji="🌹"))
    catalog = SimpleNamespace(get_available_gifts=AsyncMock(return_value=SimpleNamespace(gifts=[rose])))
    monkeypatch.setattr(fund.cache, "set", AsyncMock(return_value=True))

    async def run():
        await fund.refresh(catalog)
        await fund.refresh(catalog)
        catalog.get_available_gifts.assert_awaited_once()
        async with engine.begin() as c:
            cfg = await one(c, "SELECT * FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
            award = next(p for p in cfg["sectors"] if p.get("gift") == rose.id)
            assert award["delivery"] == "manual"
            await one(c, "INSERT INTO users(id,name,active,balance) VALUES(73,'Test',true,1) RETURNING id")
            monkeypatch.setattr(game.secrets, "randbelow", lambda _: sum(p["weight"] for p in cfg["sectors"][:-1]))
            win = await game.spin(c, 73, uuid4(), cfg["id"])
            assert win["prize"]["gift"] == rose.id
            assert (await game.choose_gift(c, 73, win["id"], "receive"))["status"] == "pending"
            for _ in range(25):
                await game.save_result(c, 73, uuid4(), cfg["id"], 0, {"kind": "petal"}, 10)
            redeemed = await game.redeem_petals(c, 73, uuid4())
            assert redeemed["prize"]["delivery"] == "manual"
            assert await game.petal_balance(c, 73) == 0

    asyncio.run(run())
