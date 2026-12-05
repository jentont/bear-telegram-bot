import asyncio
import json
import os
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required"
)
def test_budget_version_refunds_and_moderation(monkeypatch):
    for key, val in {
        "DATABASE_URL": os.environ["TEST_DATABASE_URL"],
        "REDIS_URL": "redis://localhost",
        "BOT_TOKEN": "12345:offline",
        "OWNER_ID": "1",
    }.items():
        monkeypatch.setenv(key, val)
    from backend.db import engine, one
    from backend import game, operations
    from backend.tasks import Task, add, claim, review, available
    from backend.main import daily
    from backend.report import traffic
    from backend.referrals import qualify, review as review_referral
    from backend.config import GameSettings
    from fastapi import HTTPException

    uid = uuid4().int % 10**14

    async def run():
        async with engine.begin() as c:
            for i in range(3):
                await one(
                    c,
                    "INSERT INTO users(id,name,active) VALUES(:u,'Test',true) RETURNING id",
                    u=uid + i,
                )
            await game.credit(c, uid, 5, "setup")
            await qualify(c, uid + 1, uid, GameSettings(referral_review_threshold=1))
            await qualify(c, uid + 2, uid, GameSettings(referral_review_threshold=1))
        await review_referral(uid + 2, True, 1)
        await daily(uid)
        async with engine.begin() as c:
            await one(
                c,
                "UPDATE users SET last_claim=now()-interval '25 hours',claimed=current_date-1,streak=6 WHERE id=:u RETURNING id",
                u=uid,
            )
            # Move the first test claim to yesterday as well.
            await one(
                c,
                "UPDATE ledger SET reason='prior-day' WHERE uid=:u AND reason LIKE 'daily:%' RETURNING id",
                u=uid,
            )
        await daily(uid)
        async with engine.begin() as c:
            assert (await one(c, "SELECT streak FROM users WHERE id=:u", u=uid))[
                "streak"
            ] == 7
            assert (await one(c, "SELECT delta FROM ledger WHERE uid=:u AND reason LIKE 'daily:%'", u=uid))[
                "delta"
            ] == 2
            await one(
                c,
                "UPDATE users SET last_claim=now()-interval '49 hours',claimed=current_date-2 WHERE id=:u RETURNING id",
                u=uid,
            )
            await one(
                c,
                "UPDATE ledger SET reason='previous-claim' WHERE uid=:u AND reason LIKE 'daily:%' RETURNING id",
                u=uid,
            )
        await daily(uid)
        task = await add(
            Task(title="На проверку", method="manual", target=1, reward=2), 1
        )
        assert (await claim(task["id"], uid))["status"] == "review"
        async with engine.begin() as c:
            assert any(t["status"] == "review" for t in await available(c, uid))
            request = await one(
                c,
                "SELECT id FROM task_completions WHERE uid=:u AND task=:t",
                u=uid,
                t=task["id"],
            )
            assert (await one(c, "SELECT streak FROM users WHERE id=:u", u=uid))[
                "streak"
            ] == 1
        await review(request["id"], True, 1)
        with pytest.raises(HTTPException):
            await review(request["id"], True, 1)
        charge = str(uuid4())
        async with engine.begin() as c:
            await one(
                c,
                "INSERT INTO payments(charge,uid,stars) VALUES(:p,:u,10) RETURNING uid",
                p=charge,
                u=uid,
            )
        monkeypatch.setattr(operations, "bot", AsyncMock())
        await operations.refund(charge, 1)
        with pytest.raises(HTTPException):
            await operations.refund(charge, 1)
        operations.bot.refund_star_payment.assert_awaited_once()
        async with engine.begin() as c:
            baseline = await one(
                c, "SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
            )
            cfg = await one(
                c,
                "INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:s AS jsonb)) RETURNING id",
                s=json.dumps(
                    [
                        dict(kind="empty", weight=1, title="нет"),
                        dict(kind="gift", weight=1, title="Приз", price=15, gift="1"),
                    ]
                ),
            )
            await one(c, "INSERT INTO stock VALUES('1',1) RETURNING qty")
            await one(
                c,
                "UPDATE budget SET daily=1000,monthly=1000,per_user=15,stars=0,checked=now() RETURNING id",
            )
        with pytest.raises(HTTPException):
            async with engine.begin() as c:
                await game.spin(c, uid, uuid4(), cfg["id"])
        monkeypatch.setattr(game.secrets, "randbelow", lambda n: n - 1)
        async with engine.begin() as c:
            await one(c, "UPDATE budget SET stars=10000 RETURNING id")
            win = await game.spin(c, uid, uuid4(), cfg["id"])
            assert win["status"] == "pending" and win["chance"] == 50
            assert (await one(c, "SELECT qty FROM stock WHERE gift='1'"))["qty"] == 0
            await one(
                c,
                "INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:s AS jsonb)) RETURNING id",
                s=json.dumps(baseline["sectors"]),
            )
        with pytest.raises(HTTPException):
            async with engine.begin() as c:
                await game.spin(c, uid, uuid4(), cfg["id"])
        assert (await traffic(1))["retention"]
        await engine.dispose()

    asyncio.run(run())
