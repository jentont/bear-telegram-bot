import asyncio
import os

import pytest


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="isolated PostgreSQL required")
def test_backup_round_trip_and_admin_copy(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "12345:offline")
    monkeypatch.setenv("OWNER_ID", "123")
    from backend.chat_admin import chat_copy, rare_wheel, stat_text, text_override
    from backend.chat_data import apply_backup, check_backup, decode_backup, export_backup
    from backend.db import engine

    async def verify():
        async with engine.begin() as connection:
            await connection.exec_driver_sql( "CREATE TABLE alembic_version(version_num text)")
            await connection.exec_driver_sql( "INSERT INTO alembic_version VALUES('test')")
            await connection.exec_driver_sql( "INSERT INTO users(id,name,balance) VALUES(123,'Owner',2)")
        assert "Пользователей: 1" in await stat_text()
        assert await chat_copy("home", "default") == "default"
        await text_override(123, "home", "Rose Spin")
        async with engine.begin() as connection:
            raw = await export_backup(connection, 12345)
            original, backup = decode_backup(raw, 12345)
            assert (await check_backup(connection, original, backup))["users"] == 1
        await text_override(123, "home", "New text")
        async with engine.begin() as connection:
            await apply_backup(connection, original, "test", 123)
        assert await chat_copy("home", "default") == "Rose Spin"
        wheel = rare_wheel([{"kind": "empty", "title": "Без приза", "weight": 1}])["sectors"]
        assert sum(item["weight"] for item in wheel) == 1_000_000
        assert [item["weight"] for item in wheel[1:]] == [10, 1, 1, 1]
        await engine.dispose()

    asyncio.run(verify())
