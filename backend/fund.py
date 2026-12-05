import json
import os
from .db import one, engine, cache

DAILY_LIMIT = 300
STARTER_GIFTS = (
    ("5168103777563050263", "Роза", 50),
    ("5170233102089322756", "Мишка", 20),
    ("5168043875654172773", "Кубок", 30),
)


async def fill_starter_wheel(c, bot, cfg, limits, balance):
    available = {gift.id: gift for gift in (await bot.get_available_gifts()).gifts}
    prizes = []
    for gift_id, title, weight in STARTER_GIFTS:
        gift = available.get(gift_id)
        if not gift or not 0 < gift.star_count <= min(balance, DAILY_LIMIT):
            continue
        maximum_stock = 100000
        quantity = maximum_stock if gift.remaining_count is None else min(maximum_stock, gift.remaining_count)
        if quantity:
            prizes.append((quantity, dict(
                kind="gift", title=title, weight=weight, gift=gift_id, price=gift.star_count,
                delivery="telegram", emoji=gift.sticker.emoji or "🎁",
            )))
    if not prizes:
        return []
    maximum = max(prize["price"] for _, prize in prizes)
    if any(0 < limits[field] < maximum for field in ("monthly", "per_user")):
        return []
    for qty, prize in prizes:
        await one(c, """
            INSERT INTO stock(gift,qty) VALUES(:gift,:qty)
            ON CONFLICT(gift) DO UPDATE SET qty=excluded.qty RETURNING gift
        """, gift=prize["gift"], qty=qty)
    sectors = cfg["sectors"] + [prize for _, prize in prizes]
    await one(c, """
        INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:sectors AS jsonb)) RETURNING id
    """, sectors=json.dumps(sectors))
    await one(c, """
        UPDATE budget SET daily=:daily, monthly=CASE WHEN monthly=0 THEN :monthly ELSE monthly END,
        per_user=CASE WHEN per_user=0 THEN :daily ELSE per_user END WHERE id=1 RETURNING id
    """, daily=DAILY_LIMIT, monthly=DAILY_LIMIT * 30)
    return [prize["price"] for _, prize in prizes]


async def refresh(bot):
    if not await cache.set("fund:refresh", 1, nx=True, ex=60):
        return
    async with engine.begin() as c:
        limits = await one(c, "SELECT * FROM budget WHERE id=1 FOR UPDATE")
        cfg = await one(
            c, "SELECT id,sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
        )
        costs = [p["price"] for p in cfg["sectors"] if p["kind"] == "gift"]
        starter = cfg["id"] == 1 and not costs and os.environ.get("BOT_USERNAME", "").lstrip("@").lower() == "rosedropbot"
        if not costs and not starter:
            return
        if starter:
            await one(c, "UPDATE budget SET daily=:limit WHERE id=1 AND daily<>:limit RETURNING id",
                      limit=DAILY_LIMIT)
        start = (await one(c, "SELECT clock_timestamp() AS t"))["t"]
        balance = (await bot.get_my_star_balance()).amount
        if starter and balance > 0:
            costs = await fill_starter_wheel(c, bot, cfg, limits, balance)
        await one(
            c,
            "UPDATE budget SET stars=:n,checked=:t WHERE id=1 RETURNING id",
            n=balance,
            t=start,
        )
    if costs and balance < max(costs) and await cache.set("fund:alert", 1, nx=True, ex=3600):
        await bot.send_message(
            int(os.environ["OWNER_ID"]),
            f"В призовом фонде {balance} ⭐. Пополните баланс для новых розыгрышей.",
        )
