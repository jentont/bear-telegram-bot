import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required")
def test_owner_connects_delivery_account(monkeypatch):
    from fakeredis.aioredis import FakeRedis
    from fastapi import HTTPException

    monkeypatch.setenv("BOT_TOKEN", "12345:offline")
    monkeypatch.setenv("BOT_USERNAME", "RoseDropBot")
    monkeypatch.setenv("OWNER_ID", "1")
    from backend import delivery_account as account

    telegram = AsyncMock()
    telegram.session = SimpleNamespace(save=lambda: "private-session")
    telegram.send_code_request.return_value = SimpleNamespace(phone_code_hash="code-hash")
    telegram.get_me.return_value = SimpleNamespace(id=4321, username="rose_delivery", bot=False)
    redis = FakeRedis(decode_responses=True)
    monkeypatch.setattr(account, "cache", redis)
    monkeypatch.setattr(account, "client", lambda _: telegram)

    async def run():
        with pytest.raises(HTTPException) as denied:
            await account.owner(2)
        assert denied.value.status_code == 403
        assert await account.owner(1) == 1
        assert (await account.start(account.StartLogin(
            api_id=12345, api_hash="a" * 32, phone="+79991234567",
        ), 1)) == {"step": "code"}
        assert "private-session" not in await redis.get("delivery:login:1")

        telegram.sign_in.side_effect = account.errors.SessionPasswordNeededError(None)
        assert (await account.finish(account.FinishLogin(step="code", value="01234"), 1)) == {"step": "password"}
        telegram.sign_in.side_effect = None
        assert (await account.finish(account.FinishLogin(step="password", value="test-password"), 1)) == {
            "account": {"telegram_id": 4321, "username": "rose_delivery"},
        }

        async with account.engine.connect() as c:
            row = await account.one(c, "SELECT credentials FROM delivery_account WHERE id=1")
        assert "private-session" not in row["credentials"]
        assert account.decode(row["credentials"])["session"] == "private-session"
        assert await redis.get("delivery:login:1") is None
        assert (await account.status(1))["account"]["telegram_id"] == 4321
        assert await account.awards(1) == []
        await account.unlink(1)
        assert await account.status(1) == {"account": None}
        await account.engine.dispose()

    asyncio.run(run())
