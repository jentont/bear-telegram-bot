import json
import os
import secrets
from fastapi import HTTPException
from .db import one, rows

PETAL_TARGET = 25
ROSE_GIFT_ID = "5168103777563050263"


def is_rose_bot():
    return os.getenv("BOT_USERNAME", "").strip().lstrip("@").lower() == "rosedropbot"


def rose_wheel(sectors):
    if not is_rose_bot():
        return sectors
    total = sum(p["weight"] for p in sectors)
    return [
        *(
            {"kind": "empty", "title": "Без приза", "weight": p["weight"]}
            if p.get("gift") == "RoseNft"
            or (p["kind"] == "bonus" and p["title"].strip().lower().replace("ё", "е") == "еще попытка")
            else p
            for p in sectors
        ),
        {"kind": "petal", "title": "Лепесток розы", "art": "rose_petal", "weight": max(1, total // 9)},
        {"kind": "bonus", "title": "Crazy Wheel", "art": "rose_crazy", "amount": 3,
         "weight": max(1, total // 100)},
    ]


async def petal_balance(c, uid):
    result = await one(c, """
        SELECT count(*) FILTER (WHERE prize->>'kind'='petal')
          - :target * count(*) FILTER (WHERE prize->>'source'='petals') AS balance
        FROM spins WHERE uid=:uid
    """, target=PETAL_TARGET, uid=uid)
    return result["balance"]


async def check_fund(c, uid, limits, maximum, *, largest_award=None):
    costs = await one(
        c,
        """SELECT COALESCE(sum((prize->>'price')::int) FILTER(WHERE created>=date_trunc('day',now())),0) AS daily,
        COALESCE(sum((prize->>'price')::int) FILTER(WHERE created>=date_trunc('month',now())),0) AS monthly,
        COALESCE(sum((prize->>'price')::int) FILTER(WHERE uid=:u),0) AS per_user
        FROM spins WHERE prize->>'kind'='gift' AND status<>'exchanged'""",
        u=uid,
    )
    fund = await one(
        c,
        """SELECT b.checked>now()-interval '3 minutes' AS fresh,b.stars-coalesce((
        SELECT sum((prize->>'price')::integer) FROM spins
        WHERE prize->>'kind'='gift' AND status<>'exchanged'
        AND prize->>'delivery' IS DISTINCT FROM 'manual'
        AND (status<>'delivered' OR delivered_at IS NULL OR delivered_at>=b.checked)
        ),0) AS available FROM budget b WHERE b.id=1""",
    )
    if maximum and (not fund["fresh"] or fund["available"] < maximum):
        raise HTTPException(409, "Ждём подтверждения доступного фонда Stars.")
    if any(costs[k] + (maximum if largest_award is None else largest_award) > limits[k] for k in costs):
        raise HTTPException(409, "Лимит призового фонда исчерпан.")


async def redeem_petals(c, uid, key):
    await one(c, "SELECT pg_advisory_xact_lock(hashtextextended(:k,0)) AS lock", k=str(key))
    if not await one(c, "SELECT id FROM users WHERE id=:u AND active AND NOT blocked FOR UPDATE", u=uid):
        raise HTTPException(403, "Завершите регистрацию в боте.")
    previous = await one(c, "SELECT * FROM spins WHERE id=:k", k=key)
    if previous:
        if previous["uid"] != uid or previous["prize"].get("source") != "petals":
            raise HTTPException(409, "Создайте новый запрос на обмен.")
        return previous
    if await petal_balance(c, uid) < PETAL_TARGET:
        raise HTTPException(409, "Для обмена нужно 25 лепестков.")
    limits = await one(c, "SELECT * FROM budget WHERE id=1 FOR UPDATE")
    cfg = await one(c, "SELECT * FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
    rose = next((p for p in cfg["sectors"] if p["kind"] == "gift" and p.get("gift") == ROSE_GIFT_ID
                 and p.get("delivery", "telegram") in ("telegram", "manual")), None)
    if not rose:
        raise HTTPException(409, "Розы сейчас нет в фонде. Лепестки сохранены.")
    await check_fund(c, uid, limits, 0 if rose.get("delivery") == "manual" else rose["price"], largest_award=rose["price"])
    item = await one(c, "SELECT qty FROM stock WHERE gift=:g FOR UPDATE", g=ROSE_GIFT_ID)
    if not item or item["qty"] < 1:
        raise HTTPException(409, "Розы закончились. Лепестки сохранены.")
    await one(c, "UPDATE stock SET qty=qty-1 WHERE gift=:g RETURNING qty", g=ROSE_GIFT_ID)
    return await save_result(c, uid, key, cfg["id"], -1, {**rose, "source": "petals"}, 100)


async def save_result(c, uid, key, version, sector, prize, chance):
    result = await one(
        c,
        "INSERT INTO spins(id,uid,version,sector,prize,chance,status) VALUES (:k,:u,:v,:i,CAST(:p AS jsonb),:chance,:s) RETURNING *",
        k=key,
        u=uid,
        v=version,
        i=sector,
        p=json.dumps(prize),
        chance=chance,
        s="choice" if "exchange_spins" in prize else "pending" if prize["kind"] == "gift" else "complete",
    )
    from .win_logs_service import record

    if result["status"] != "choice":
        await record(c, result)
    return result


async def choose_gift(c, uid, key, action):
    if not await one(c, "SELECT id FROM users WHERE id=:u AND active AND NOT blocked FOR UPDATE", u=uid):
        raise HTTPException(403, "Завершите регистрацию в боте.")
    await one(c, "SELECT id FROM budget WHERE id=1 FOR UPDATE")
    result = await one(c, """
        SELECT *, created > clock_timestamp()-interval '10 minutes' AS choice_open
        FROM spins WHERE id=:k AND uid=:u FOR UPDATE
    """, k=key, u=uid)
    if not result or "exchange_spins" not in result["prize"]:
        raise HTTPException(404, "Выигрыш для обмена не найден.")
    amount = result["prize"]["exchange_spins"]
    if result["status"] == "exchanged":
        if action == "exchange":
            return {"status": "exchanged", "spins": amount}
        raise HTTPException(409, "Подарок уже обменян на прокруты.")
    if result["status"] != "choice":
        if action == "receive":
            return {"status": result["status"]}
        raise HTTPException(409, "Подарок уже передан на выдачу.")
    if action == "exchange":
        if not result["choice_open"]:
            raise HTTPException(409, "Время обмена истекло. Бот отправит подарок.")
        await credit(c, uid, amount, f"gift-exchange:{key}")
        await one(c, "UPDATE stock SET qty=qty+1 WHERE gift=:g RETURNING qty", g=result["prize"]["gift"])
        await one(c, "UPDATE spins SET status='exchanged' WHERE id=:k RETURNING id", k=key)
        return {"status": "exchanged", "spins": amount}
    await one(c, "UPDATE spins SET status='pending' WHERE id=:k RETURNING id", k=key)
    from .win_logs_service import record

    await record(c, result)
    return {"status": "pending"}


async def credit(c, uid, amount, reason):
    user = await one(c, "SELECT balance FROM users WHERE id=:u FOR UPDATE", u=uid)
    new = user["balance"] + amount
    entry = await one(
        c,
        "INSERT INTO ledger(uid,reason,delta,after_balance) VALUES (:u,:r,:d,:a) ON CONFLICT DO NOTHING RETURNING id",
        u=uid,
        r=reason,
        d=amount,
        a=new,
    )
    if entry:
        if amount > 0:
            await one(
                c,
                "INSERT INTO user_alerts(uid,event,body) SELECT id,:r,:b FROM users WHERE id=:u AND reminders AND NOT blocked ON CONFLICT DO NOTHING RETURNING id",
                r=reason,
                u=uid,
                b=f"Начислено попыток: {amount}. Новый баланс: {new}.",
            )
        await rows(
            c, "UPDATE users SET balance=:a WHERE id=:u RETURNING id", u=uid, a=new
        )


async def spin(c, uid, key, expected_version=None):
    await one(c, "SELECT pg_advisory_xact_lock(hashtextextended(:k,0)) AS lock", k=str(key))
    user = await one(
        c,
        "SELECT * FROM users WHERE id=:u AND active AND NOT blocked FOR UPDATE",
        u=uid,
    )
    if not user:
        raise HTTPException(403, "Пройдите проверку в боте")
    previous = await one(c, "SELECT * FROM spins WHERE id=:k", k=key)
    if previous:
        if previous["uid"] != uid or previous["prize"].get("source") == "petals":
            raise HTTPException(409, "Создайте новый запрос на прокрут.")
        return previous
    if user["balance"] < 1:
        raise HTTPException(409, "Попытки закончились")
    if user["inviter"] and not await one(c, "SELECT uid FROM referrals WHERE uid=:u", u=uid):
        from .config import current
        from .referrals import qualify

        # This is part of the spin transaction. A rejected spin rolls it back.
        await qualify(c, uid, user["inviter"], await current(c))
    limits = await one(c, "SELECT * FROM budget WHERE id=1 FOR UPDATE")
    cfg = await one(c, "SELECT * FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
    if expected_version is not None and cfg["id"] != expected_version:
        raise HTTPException(
            409, "Условия колеса обновились. Откройте приложение заново."
        )
    sectors = rose_wheel(cfg["sectors"])
    gifts = [p for p in sectors if p["kind"] == "gift"]
    if gifts:
        bot_cost = max((p["price"] for p in gifts if p.get("delivery") != "manual"), default=0)
        await check_fund(c, uid, limits, bot_cost, largest_award=max(p["price"] for p in gifts))
    for p in sectors:
        if p["kind"] == "gift":
            item = await one(
                c, "SELECT qty FROM stock WHERE gift=:g FOR UPDATE", g=p["gift"]
            )
            if not item or item["qty"] < 1:
                raise HTTPException(409, "Розыгрыш приостановлен до пополнения фонда")
    total = sum(p["weight"] for p in sectors)
    ticket = secrets.randbelow(total)
    for i, p in enumerate(sectors):
        ticket -= p["weight"]
        if ticket < 0:
            break
    await credit(c, uid, -1, f"spin:{key}")
    if p["kind"] == "bonus":
        await credit(c, uid, p.get("amount", 1), f"bonus:{key}")
    pending = p["kind"] == "gift"
    if pending:
        await rows(
            c, "UPDATE stock SET qty=qty-1 WHERE gift=:g RETURNING qty", g=p["gift"]
        )
        if is_rose_bot():
            p = {**p, "exchange_spins": max(1, p["price"] * 29 // 100)}
    return await save_result(c, uid, key, cfg["id"], i, p, 100 * p["weight"] / total)
