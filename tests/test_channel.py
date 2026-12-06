import asyncio
import os
from uuid import uuid4
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required"
)
def test_rare_photo_and_channel_admin(monkeypatch):
    for k, v in dict(
        DATABASE_URL=os.environ["TEST_DATABASE_URL"],
        REDIS_URL="redis://localhost",
        BOT_TOKEN="12345:offline",
        BOT_USERNAME="orbit_test",
        OWNER_ID="1",
    ).items():
        monkeypatch.setenv(k, v)
    from fakeredis.aioredis import FakeRedis
    from backend import main as api, operations, win_logs_worker as worker
    from backend.win_logs_service import record
    from backend.db import engine, one
    from fastapi import HTTPException

    transport = AsyncMock()
    transport.get_chat.return_value = NS(id=-1001, type="channel", pinned_message=None)
    transport.get_chat_member.return_value = NS(can_post_messages=False)
    transport.send_photo.return_value = NS(message_id=456)
    transport.send_message.return_value = NS(message_id=789)
    for module in (api, operations, worker):
        monkeypatch.setattr(module, "bot", transport)
    monkeypatch.setattr(worker, "cache", FakeRedis(decode_responses=True))
    uid = uuid4().int % 10**13

    async def run():
        settings = api.Settings(channel="@test", enabled=True, images=True)
        with pytest.raises(HTTPException):
            await api.settings(settings, 1)
        transport.get_chat_member.return_value = NS(can_post_messages=True)
        await api.settings(settings, 1)
        await operations.pin(1)
        transport.pin_chat_message.assert_awaited_once()
        async with engine.begin() as c:
            await one(
                c,
                "INSERT INTO users(id,name,username,private) VALUES(:u,'Name','handle',true) RETURNING id",
                u=uid,
            )
            s = await one(
                c,
                "INSERT INTO spins(id,uid,version,prize,chance,status) VALUES(:k,:u,1,CAST(:p AS jsonb),0.001,'delivered') RETURNING *",
                k=uuid4(),
                u=uid,
                p='{"kind":"gift","title":"Приз","price":1000,"rare":true,"photo":"real-image-file-id"}',
            )
            await record(c, s)
            empty = await one(c, """
                INSERT INTO spins(id,uid,version,prize,chance,status)
                VALUES(:k,:u,1,'{"kind":"empty","title":"Пусто"}',99,'complete') RETURNING *
            """, k=uuid4(), u=uid)
            await record(c, empty)
            assert not await one(c, "SELECT spin FROM win_log_publications WHERE spin=:s", s=empty["id"])
            await one(c, """
                INSERT INTO win_log_publications(spin,audience,channel)
                VALUES(:s,'public','@test') RETURNING spin
            """, s=empty["id"])
        await worker.publish()
        await worker.publish()
        public = [
            call
            for call in transport.send_photo.await_args_list
            if call.args[0] == "@test"
        ]
        assert len(public) == 1 and "Анонимный участник" in public[0].kwargs["caption"]
        assert not any(call.args[0] == "@test" and "Пусто" in str(call)
                       for call in transport.send_message.await_args_list)
        stats = (await api.dashboard(1))["stats"]
        assert stats["highest"] >= 1000 and stats["rare"] >= 1 and stats["posts"] >= 1
        await api.settings(api.Settings(), 1)
        await engine.dispose()

    asyncio.run(run())
