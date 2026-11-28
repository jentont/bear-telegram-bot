"""Measure PostgreSQL spin transactions on an isolated migrated orbit_load database."""

import asyncio
import os
import statistics
import time
from uuid import uuid4
from sqlalchemy.engine import make_url


async def main():
    url = make_url(os.environ["DATABASE_URL"])
    if url.database != "orbit_load" or url.host not in ("localhost", "127.0.0.1"):
        raise SystemExit("Используйте отдельную локальную базу orbit_load")
    from backend.db import engine, one
    from backend.game import spin, credit

    batch = uuid4().int % 10**12
    users = [batch + i for i in range(100)]
    async with engine.begin() as c:
        for u in users:
            await one(
                c,
                "INSERT INTO users(id,name,active) VALUES(:u,'Load',true) RETURNING id",
                u=u,
            )
            await credit(c, u, 10, "load")
    latency = []
    gate = asyncio.Semaphore(20)

    async def request(u):
        async with gate:
            start = time.perf_counter()
            async with engine.begin() as c:
                await spin(c, u, uuid4())
            latency.append(1000 * (time.perf_counter() - start))

    start = time.perf_counter()
    await asyncio.gather(*(request(u) for _ in range(10) for u in users))
    elapsed = time.perf_counter() - start
    async with engine.begin() as c:
        count = (
            await one(
                c,
                "SELECT count(*) AS n FROM spins WHERE uid=ANY(CAST(:ids AS bigint[]))",
                ids=users,
            )
        )["n"]
        mismatch = (
            await one(
                c,
                "SELECT count(*) AS n FROM users u WHERE id=ANY(CAST(:ids AS bigint[])) AND balance<>(SELECT sum(delta) FROM ledger WHERE uid=u.id)",
                ids=users,
            )
        )["n"]
    assert count == 1000 and mismatch == 0
    print(
        f"{count} committed; concurrency=20; {count / elapsed:.1f} transactions/s; p50={statistics.median(latency):.1f}ms; p95={statistics.quantiles(latency, n=100)[94]:.1f}ms; ledger mismatches={mismatch}"
    )
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
