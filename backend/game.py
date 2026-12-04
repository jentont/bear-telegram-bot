import json
import secrets
from fastapi import HTTPException
from .db import one, rows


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
        if previous["uid"] != uid:
            raise HTTPException(409, "Создайте новый запрос на прокрут.")
        return previous
    if user["balance"] < 1:
        raise HTTPException(409, "Попытки закончились")
    limits = await one(c, "SELECT * FROM budget WHERE id=1 FOR UPDATE")
    cfg = await one(c, "SELECT * FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
    if expected_version is not None and cfg["id"] != expected_version:
        raise HTTPException(
            409, "Условия колеса обновились. Откройте приложение заново."
        )
    sectors = cfg["sectors"]
    gifts = [p for p in sectors if p["kind"] == "gift"]
    if gifts:
        costs = await one(
            c,
            """SELECT COALESCE(sum((prize->>'price')::int) FILTER(WHERE created>=date_trunc('day',now())),0) AS daily,
            COALESCE(sum((prize->>'price')::int) FILTER(WHERE created>=date_trunc('month',now())),0) AS monthly,
            COALESCE(sum((prize->>'price')::int) FILTER(WHERE uid=:u),0) AS per_user FROM spins WHERE prize->>'kind'='gift'""",
            u=uid,
        )
        maximum = max(p["price"] for p in gifts)
        fund = await one(
            c,
            """SELECT b.checked>now()-interval '3 minutes' AS fresh,b.stars-coalesce((
            SELECT sum((prize->>'price')::integer) FROM spins
            WHERE prize->>'kind'='gift' AND (status<>'delivered' OR delivered_at IS NULL OR delivered_at>=b.checked)
            ),0) AS available FROM budget b WHERE b.id=1""",
        )
        if not fund["fresh"] or fund["available"] < maximum:
            raise HTTPException(
                409, "Ждём подтверждения доступного фонда Stars. Попытка сохранена."
            )
        if any(costs[k] + maximum > limits[k] for k in costs):
            raise HTTPException(
                409, "Лимит призового фонда исчерпан. Попытка сохранена."
            )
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
    result = await one(
        c,
        "INSERT INTO spins(id,uid,version,sector,prize,chance,status) VALUES (:k,:u,:v,:i,CAST(:p AS jsonb),:chance,:s) RETURNING *",
        k=key,
        u=uid,
        v=cfg["id"],
        i=i,
        p=json.dumps(p),
        chance=100 * p["weight"] / total,
        s="pending" if pending else "complete",
    )
    from .win_logs_service import record

    await record(c, result)
    return result
