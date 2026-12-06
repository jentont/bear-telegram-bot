import asyncio
import os
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required")
def test_rose_news_and_sponsors_are_checked_for_current_membership(monkeypatch):
    monkeypatch.setenv("BOT_USERNAME", "RoseDropBot")
    from backend.sponsors import missing_subscriptions
    from backend.db import engine, one

    async def run():
        async with engine.begin() as c:
            await one(c, """
                INSERT INTO campaigns(title,chat,url,mandatory)
                VALUES ('Rose News','@rose_new','https://t.me/rose_new',true),
                       ('Sponsor','@sponsor','https://t.me/sponsor',false)
                RETURNING id
            """)
        member = AsyncMock(side_effect=[True, False])
        assert [ch["chat"] for ch in await missing_subscriptions(7, member)] == ["@sponsor"]
        member.side_effect = [False, True]
        assert [ch["chat"] for ch in await missing_subscriptions(7, member)] == ["@rose_new"]
        member.side_effect = [RuntimeError(), True]
        with pytest.raises(HTTPException) as unavailable:
            await missing_subscriptions(7, member)
        assert unavailable.value.status_code == 503
        await engine.dispose()

    asyncio.run(run())
