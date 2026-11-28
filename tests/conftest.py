import asyncio
import os
import sys
from pathlib import Path
from uuid import uuid4
import asyncpg
import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine


@pytest.fixture(autouse=True)
def isolated_postgres(request, monkeypatch):
    url = os.getenv("TEST_DATABASE_URL")
    if (
        not url
        or not request.node.get_closest_marker("skipif")
        or request.node.path.name == "test_mobile.py"
    ):
        yield
        return
    schema = "qa_" + uuid4().hex
    dsn = (
        make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    )

    async def setup():
        c = await asyncpg.connect(dsn)
        try:
            await c.execute(f'CREATE SCHEMA "{schema}"')
            await c.execute(f'SET search_path TO "{schema}"')
            for migration in sorted(
                (Path(__file__).resolve().parents[1] / "migrations").glob("*.sql")
            ):
                await c.execute(migration.read_text(encoding="utf8"))
        finally:
            await c.close()

    async def teardown():
        c = await asyncpg.connect(dsn)
        try:
            await c.execute(f'DROP SCHEMA "{schema}" CASCADE')
        finally:
            await c.close()

    asyncio.run(setup())
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    from backend import db

    previous = db.engine
    engine = create_async_engine(
        url,
        connect_args={"server_settings": {"search_path": schema, "timezone": "UTC"}},
    )
    for name, module in list(sys.modules.items()):
        if name.startswith("backend.") and getattr(module, "engine", None) is previous:
            monkeypatch.setattr(module, "engine", engine)
    try:
        yield
    finally:
        # Modules imported during the test also retain the scoped engine.
        for name, module in list(sys.modules.items()):
            if (
                name.startswith("backend.")
                and getattr(module, "engine", None) is engine
            ):
                module.engine = previous
        asyncio.run(teardown())
