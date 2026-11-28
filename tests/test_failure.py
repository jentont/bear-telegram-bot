import asyncio
import os
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required"
)
def test_delivery_gate_floodwait_and_uncertain_result(monkeypatch):
    from aiogram.exceptions import TelegramRetryAfter
    from aiogram.methods import SendMessage

    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setenv("BOT_TOKEN", "12345:offline")
    monkeypatch.setenv("BOT_USERNAME", "orbit_test")
    from backend import win_logs_worker as worker
    from backend.db import engine, one
    from backend.win_logs_service import record

    monkeypatch.setattr(worker, "bot", AsyncMock())
    from fakeredis.aioredis import FakeRedis

    monkeypatch.setattr(worker, "cache", FakeRedis(decode_responses=True))
    key = uuid4()

    async def run():
        async with engine.begin() as c:
            uid = uuid4().int % 10**13
            await one(
                c, "INSERT INTO users(id,name) VALUES(:u,'Private') RETURNING id", u=uid
            )
            await one(
                c,
                "UPDATE win_logs_settings SET config=CAST(:s AS jsonb) RETURNING id",
                s='{"enabled":true,"channel":"@test"}',
            )
            s = await one(
                c,
                "INSERT INTO spins(id,uid,version,sector,prize,chance,status) VALUES(:k,:u,1,0,CAST(:p AS jsonb),0.5,'pending') RETURNING *",
                k=key,
                u=uid,
                p='{"kind":"gift","price":15,"title":"Роза"}',
            )
            await record(c, s)
            await record(c, s)
        await worker.publish()
        worker.bot.send_message.assert_not_awaited()
        async with engine.begin() as c:
            await one(
                c, "UPDATE spins SET status='delivered' WHERE id=:k RETURNING id", k=key
            )
        worker.bot.send_message.side_effect = TelegramRetryAfter(
            method=SendMessage(chat_id=1, text="test"), message="limit", retry_after=30
        )
        await worker.publish()
        async with engine.begin() as c:
            r = await one(
                c,
                "SELECT *,due>now() AS delayed FROM win_log_publications WHERE spin=:k",
                k=key,
            )
            assert r["status"] == "waiting" and r["delayed"]
            await one(
                c,
                "UPDATE win_log_publications SET due=now() WHERE spin=:k RETURNING spin",
                k=key,
            )
        await worker.cache.delete("rate:logs:@test")
        worker.bot.send_message.side_effect = TimeoutError()
        await worker.publish()
        await worker.publish()
        async with engine.begin() as c:
            assert (
                await one(
                    c, "SELECT status FROM win_log_publications WHERE spin=:k", k=key
                )
            )["status"] == "review"
        assert worker.bot.send_message.await_count == 2
        await engine.dispose()

    asyncio.run(run())
