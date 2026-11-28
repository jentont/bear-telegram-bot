import os
from .db import one, engine, cache


async def refresh(bot):
    if not await cache.set("fund:refresh", 1, nx=True, ex=60):
        return
    async with engine.begin() as c:
        cfg = await one(
            c, "SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
        )
        costs = [p["price"] for p in cfg["sectors"] if p["kind"] == "gift"]
        if not costs:
            return
        await one(c, "SELECT id FROM budget WHERE id=1 FOR UPDATE")
        start = (await one(c, "SELECT clock_timestamp() AS t"))["t"]
        balance = (await bot.get_my_star_balance()).amount
        await one(
            c,
            "UPDATE budget SET stars=:n,checked=:t WHERE id=1 RETURNING id",
            n=balance,
            t=start,
        )
    if balance < max(costs) and await cache.set("fund:alert", 1, nx=True, ex=3600):
        await bot.send_message(
            int(os.environ["OWNER_ID"]),
            f"В призовом фонде {balance} ⭐. Пополните баланс для новых розыгрышей.",
        )
