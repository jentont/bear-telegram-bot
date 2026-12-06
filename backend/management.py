from decimal import Decimal
from datetime import datetime, timezone
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from .main import admin, app, audit, subscribed_player
from .db import engine, one
from .game import credit
from .economy import forecast


class Simulation(BaseModel):
    users: int = Field(gt=0)
    sponsors: int = Field(ge=0)
    price: Decimal = Field(ge=0)
    conversion: Decimal = Field(ge=0, le=1)
    attempts: Decimal = Field(ge=0)
    star_cost: Decimal = Field(gt=0)
    acquisition: Decimal = Field(ge=0)
    fees: Decimal = Field(ge=0, le=1)


@app.post("/api/admin/forecast")
async def simulation(s: Simulation, uid=Depends(admin)):
    async with engine.begin() as c:
        cfg = await one(
            c, "SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1"
        )
    result = {}
    for title, factor in [
        ("Пессимистичный", "0.75"),
        ("Базовый", "1"),
        ("Оптимистичный", "1.25"),
    ]:
        values = s.model_dump()
        values["conversion"] = min(1, s.conversion * Decimal(factor))
        try:
            result[title] = forecast(cfg["sectors"], **values)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    return result


class Promo(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{2,48}$")
    reward: int = Field(gt=0, le=100)
    remaining: int = Field(gt=0, le=100000)
    expires: datetime


@app.post("/api/admin/promo")
async def create(p: Promo, uid=Depends(admin)):
    if not p.expires.tzinfo or p.expires < datetime.now(timezone.utc):
        raise HTTPException(422, "Укажите будущую дату с часовым поясом")
    async with engine.begin() as c:
        item = await one(
            c,
            "INSERT INTO promo_codes VALUES(:code,:reward,:remaining,:expires) ON CONFLICT DO NOTHING RETURNING code",
            **p.model_dump(),
        )
        if not item:
            raise HTTPException(409, "Код занят")
        await audit(c, uid, "Промокод " + p.code)
    return item


@app.post("/api/promo/{code}")
async def activate(code: str, uid=Depends(subscribed_player)):
    async with engine.begin() as c:
        p = await one(
            c,
            "SELECT * FROM promo_codes WHERE code=:k AND remaining>0 AND expires>now() FOR UPDATE",
            k=code,
        )
        if not p:
            raise HTTPException(409, "Код недоступен")
        if not await one(
            c,
            "INSERT INTO promo_activations VALUES(:u,:k) ON CONFLICT DO NOTHING RETURNING uid",
            u=uid,
            k=code,
        ):
            raise HTTPException(409, "Код уже использован")
        await one(
            c,
            "UPDATE promo_codes SET remaining=remaining-1 WHERE code=:k RETURNING code",
            k=code,
        )
        await credit(c, uid, p["reward"], "promo:" + code)
    return {"reward": p["reward"]}


class Reconcile(BaseModel):
    delivered: bool
    evidence: str = Field(min_length=5, max_length=400)
    message: int = Field(default=0, ge=0)


from uuid import UUID


@app.post("/api/admin/reconcile/{key}/{target}")
async def reconcile(key: UUID, target: str, r: Reconcile, uid=Depends(admin)):
    async with engine.begin() as c:
        if target == "gift":
            changed = await one(
                c,
                "UPDATE spins SET status=:s,delivered_at=CASE WHEN CAST(:s AS text)='delivered' THEN now() END WHERE id=:k AND status IN ('review','sending') AND dispatch_started<now()-interval '10 minutes' RETURNING id",
                k=key,
                s="delivered" if r.delivered else "pending",
            )
        else:
            if r.delivered and not r.message:
                raise HTTPException(422, "Введите номер публикации")
            changed = await one(
                c,
                "UPDATE win_log_publications SET status=:s,message=:m,due=now(),error=NULL WHERE spin=:k AND audience=:a AND status IN ('review','sending') AND due<now()-interval '10 minutes' RETURNING spin",
                s="published" if r.delivered else "waiting",
                m=r.message or None,
                k=key,
                a=target,
            )
        if not changed:
            raise HTTPException(409, "Событие ещё обрабатывается или уже закрыто")
        await audit(c, uid, f"Сверка {key}: {r.evidence}")
    return changed
