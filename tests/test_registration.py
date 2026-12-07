import asyncio
import os
from uuid import uuid4
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required"
)
def test_registration_captcha_referral_and_membership(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setenv("BOT_TOKEN", "12345:offline")
    monkeypatch.setenv("WEBAPP_URL", "https://example.org")
    from backend import bot as h
    from backend.db import engine, one
    from backend import engagement, game

    monkeypatch.setattr(h, "cache", AsyncMock())
    monkeypatch.setattr(h, "member", AsyncMock(return_value=True))
    monkeypatch.setattr(game.secrets, "randbelow", lambda _: 0)
    transport = AsyncMock()
    monkeypatch.setattr(engagement, "bot", transport)
    h.cache.exists.return_value = 0
    base = uuid4().int % 10**12 + 100

    async def run():
        async with engine.begin() as c:
            await one(
                c,
                "INSERT INTO users(id,name,active) VALUES(:u,'Inviter',true) RETURNING id",
                u=base,
            )
            campaign = await one(
                c,
                "INSERT INTO campaigns(title,chat,url,mandatory) VALUES('Test','@test','https://t.me/test',true) RETURNING id",
            )
        for i in range(1, 4):
            uid = base + i
            m = NS(
                from_user=NS(id=uid, username=None, first_name="Тест"),
                text=f"/start ref_{base}",
                answer=AsyncMock(),
                answer_photo=AsyncMock(),
            )
            await h.start(m)
            await h.start(m)
            code = h.cache.setex.await_args.args[-1]
            h.cache.getdel.return_value = code
            m.text = code
            await h.answer(m)
            q = NS(from_user=m.from_user, message=m, answer=AsyncMock())
            h.member.return_value = False
            await h.verify(q)
            async with engine.begin() as c:
                assert not (
                    await one(c, "SELECT active FROM users WHERE id=:u", u=uid)
                )["active"]
            h.member.return_value = True
            await h.verify(q)
            await h.verify(q)
            async with engine.begin() as c:
                assert not await one(c, "SELECT uid FROM referrals WHERE uid=:u", u=uid)
                key = uuid4()
                await game.spin(c, uid, key)
                await game.spin(c, uid, key)
                assert await one(c, "SELECT uid FROM referrals WHERE uid=:u AND status='confirmed'", u=uid)
        async with engine.begin() as c:
            assert (await one(c, "SELECT balance FROM users WHERE id=:u", u=base))[
                "balance"
            ] == 1
            assert (
                await one(
                    c, "SELECT sum(balance) AS b FROM users WHERE inviter=:u", u=base
                )
            )["b"] == 0
            assert (await one(c, """
                SELECT count(*) AS n FROM user_alerts
                WHERE uid=:u AND event LIKE 'referral-confirmed:%'
            """, u=base))["n"] == 3
            await one(
                c,
                "UPDATE campaigns SET enabled=false WHERE id=:i RETURNING id",
                i=campaign["id"],
            )
        for _ in range(3):
            await engagement.notify()
        photos = transport.send_photo.await_args_list
        assert [call.args[0] for call in photos] == [base] * 3
        assert [call.kwargs["caption"].splitlines()[-1] for call in photos] == [
            "Всего: 1 друг.", "Всего: 2 друга.", "Всего: 3 друга.",
        ]
        assert all("+1 друг" in call.kwargs["caption"] and call.args[1].data for call in photos)
        await engine.dispose()

    asyncio.run(run())
