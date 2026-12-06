"""Run only against a throwaway PostgreSQL database with 001.sql applied."""

import asyncio
import os
from uuid import uuid4
import pytest
from unittest.mock import AsyncMock


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required"
)
def test_concurrent_spin_and_publication(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setenv("BOT_TOKEN", "12345:offline")
    monkeypatch.setenv("BOT_USERNAME", "orbit_test")
    from backend.db import engine, one
    from backend.game import spin
    from backend import win_logs_worker as worker
    import backend.game as game

    monkeypatch.setattr(game.secrets, "randbelow", lambda n: n - 1)
    from fakeredis.aioredis import FakeRedis

    monkeypatch.setattr(worker, "cache", FakeRedis(decode_responses=True))
    monkeypatch.setattr(worker, "bot", AsyncMock())
    worker.bot.send_message.return_value.message_id = 42

    async def run():
        uid = uuid4().int % 10**14
        async with engine.begin() as c:
            await one(
                c,
                "INSERT INTO users(id,name,active,balance) VALUES(:u,'Test',true,10) RETURNING id",
                u=uid,
            )
            await one(
                c,
                "UPDATE win_logs_settings SET config=CAST(:v AS jsonb) RETURNING id",
                v='{"enabled":true,"kinds":["bonus"],"channel":"@test"}',
            )

        async def play(key):
            async with engine.begin() as c:
                return await spin(c, uid, key)

        key = uuid4()
        result = await asyncio.gather(*(play(key) for _ in range(8)))
        assert len({s["id"] for s in result}) == 1
        for _ in range(6):
            await play(uuid4())
        await worker.publish()
        worker.bot.send_message.assert_not_awaited()
        from backend.win_logs_service import record

        async with engine.begin() as c:
            for _ in range(7):
                win = await one(c, """
                    INSERT INTO spins(id,uid,version,prize,chance,status)
                    VALUES(:k,:u,1,CAST(:prize AS jsonb),0.5,'delivered')
                    RETURNING *
                """, k=uuid4(), u=uid, prize='{"kind":"gift","title":"Роза","price":25}')
                await record(c, win)
        await worker.publish()
        assert worker.bot.send_message.await_count == 1
        async with engine.begin() as c:
            r = await one(
                c,
                "SELECT count(*) AS n FROM win_log_publications p JOIN spins s ON s.id=p.spin WHERE uid=:u AND message=42",
                u=uid,
            )
            assert r["n"] == 7
        await engine.dispose()

    asyncio.run(run())
