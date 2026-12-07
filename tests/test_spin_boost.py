import asyncio
import json
import os
from uuid import uuid4

import pytest


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required")
def test_paid_spin_doubles_gift_chance_once(monkeypatch):
    monkeypatch.setenv("BOT_USERNAME", "testbot")
    from backend import game
    from backend.db import engine, one

    monkeypatch.setattr(game.secrets, "randbelow", lambda total: 85 * total // 100)

    async def run():
        sectors = [
            {"kind": "empty", "title": "Без приза", "weight": 90},
            {"kind": "gift", "title": "Роза", "weight": 10, "gift": game.ROSE_GIFT_ID,
             "price": 25, "delivery": "manual"},
        ]
        async with engine.begin() as c:
            await one(c, "INSERT INTO users(id,name,active) VALUES(85,'Test',true) RETURNING id")
            await one(c, "UPDATE budget SET daily=100,monthly=100,per_user=100 RETURNING id")
            await one(c, "INSERT INTO stock(gift,qty) VALUES(:gift,2) RETURNING gift", gift=game.ROSE_GIFT_ID)
            await one(c, "INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:s AS jsonb)) RETURNING id",
                      s=json.dumps(sectors))
            await game.credit(c, 85, 1, "welcome")
            await one(c, "INSERT INTO payments(charge,uid,stars,kind) VALUES('test-charge',85,10,'spin') RETURNING charge")
            await game.credit(c, 85, 1, "paid-spin-boost:test-charge")
            key = uuid4()
            paid = await game.spin(c, 85, key)
            assert paid["prize"]["kind"] == "gift"
            assert paid["prize"]["paid_boost"]
            assert paid["chance"] == 20
            assert (await game.spin(c, 85, key))["id"] == paid["id"]
            assert not await game.available_spin_boost(c, 85)
            regular = await game.spin(c, 85, uuid4())
            assert regular["prize"]["kind"] == "empty"
            assert regular["chance"] == 90
        await engine.dispose()

    asyncio.run(run())
