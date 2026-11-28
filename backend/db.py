import os
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from redis.asyncio import Redis

engine = create_async_engine(
    os.environ["DATABASE_URL"],
    pool_pre_ping=True,
    connect_args={"server_settings": {"timezone": "UTC"}},
)
cache = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)


async def rows(conn, sql, **params):
    return [dict(row) for row in (await conn.execute(text(sql), params)).mappings()]


async def one(conn, sql, **params):
    result = await rows(conn, sql, **params)
    return result[0] if result else None
