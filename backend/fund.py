import json
import logging
import os
from .db import one, engine, cache

DAILY_LIMIT = 300
STARTER_GIFTS = (
    ("5168103777563050263", "Роза", 12),
    ("5170233102089322756", "Мишка", 12),
    ("5170145012310081615", "Сердце", 10),
    ("5170250947678437525", "Подарок", 8),
    ("5170144170496491616", "Торт", 5),
    ("5170314324215857265", "Букет", 5),
    ("6028601630662853006", "Шампанское", 4),
    ("5170690322832818290", "Кольцо", 3),
    ("5170521118301225164", "Алмаз", 3),
    ("5168043875654172773", "Кубок", 3),
)


def is_starter_wheel(sectors):
    return (
        sorted(prize["kind"] for prize in sectors) == ["bonus", "empty"]
        and all(not prize.get("gift") and prize.get("amount", 1) == 1 for prize in sectors)
    )


async def fill_starter_wheel(c, bot, cfg, limits):
    available = {gift.id: gift for gift in (await bot.get_available_gifts()).gifts}
    prizes = []
    for gift_id, title, weight in STARTER_GIFTS:
        gift = available.get(gift_id)
        if not gift or not 0 < gift.star_count <= DAILY_LIMIT:
            continue
        maximum_stock = 100000
        quantity = maximum_stock if gift.remaining_count is None else min(maximum_stock, gift.remaining_count)
        if quantity:
            prizes.append((quantity, dict(
                kind="gift", title=title, weight=weight, gift=gift_id, price=gift.star_count,
                delivery="manual", emoji=gift.sticker.emoji or "🎁",
            )))
    if not prizes:
        logging.info("Rose starter gifts: catalogue has no configured item within the configured limit")
        return []
    maximum = max(prize["price"] for _, prize in prizes)
    if any(0 < limits[field] < maximum for field in ("monthly", "per_user")):
        logging.info("Rose starter gifts: monthly or per-user limit is below the gift cost")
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
    logging.info("Rose starter gifts: added %d prizes to the wheel", len(prizes))
    return [prize["price"] for _, prize in prizes]


async def refresh(bot):
    if not await cache.set("fund:refresh", 1, nx=True, ex=60):
        return
    async with engine.begin() as c:
        limits = await one(c, "SELECT * FROM budget WHERE id=1 FOR UPDATE")
        cfg = await one(
            c, "SELECT id,sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
        )
        costs = [p["price"] for p in cfg["sectors"] if p["kind"] == "gift" and p.get("delivery") != "manual"]
        starter = (
            is_starter_wheel(cfg["sectors"])
            and os.environ.get("BOT_USERNAME", "").strip().lstrip("@").lower() == "rosedropbot"
        )
        if starter:
            await fill_starter_wheel(c, bot, cfg, limits)
            return
        if not costs:
            return
        start = (await one(c, "SELECT clock_timestamp() AS t"))["t"]
        balance = (await bot.get_my_star_balance()).amount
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
