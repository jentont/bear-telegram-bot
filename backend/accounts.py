from typing import Literal
from uuid import UUID
from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from .main import app, auth, audit
from .roles import authorize
from .game import credit
from .db import engine, one, rows


@app.post("/api/admin/roles/{user_id}")
async def assign(
    user_id: int,
    role: Literal["Administrator", "Moderator", "Support", "Sponsor Manager", "Remove"],
    uid=Depends(auth),
):
    async with engine.begin() as c:
        await authorize(c, uid, "roles")
        if role == "Remove":
            await one(
                c, "DELETE FROM admin_roles WHERE uid=:u RETURNING uid", u=user_id
            )
        else:
            await one(
                c,
                "INSERT INTO admin_roles VALUES(:u,:r) ON CONFLICT(uid) DO UPDATE SET role=excluded.role RETURNING uid",
                u=user_id,
                r=role,
            )
        await audit(c, uid, f"Права {user_id}: {role}")
    return {"ok": True}


@app.get("/api/admin/users")
async def search(
    q: str = Query("", max_length=80), offset: int = Query(0, ge=0), uid=Depends(auth)
):
    async with engine.begin() as c:
        await authorize(c, uid, "support")
        return await rows(
            c,
            "SELECT id,name,username,balance,active,blocked,created,last_seen FROM users WHERE CAST(id AS text)=:q OR name ILIKE :like OR username ILIKE :like ORDER BY id LIMIT 50 OFFSET :offset",
            q=q,
            like="%" + q + "%",
            offset=offset,
        )


class Adjustment(BaseModel):
    delta: int = Field(ge=-100000, le=100000)
    reason: str = Field(min_length=3, max_length=200)


@app.post("/api/admin/users/{user_id}/credit/{key}")
async def adjust(user_id: int, key: UUID, p: Adjustment, uid=Depends(auth)):
    async with engine.begin() as c:
        await authorize(c, uid, "finance")
        u = await one(c, "SELECT balance FROM users WHERE id=:u FOR UPDATE", u=user_id)
        if not u or u["balance"] + p.delta < 0:
            raise HTTPException(409, "Проверьте пользователя и баланс")
        await credit(c, user_id, p.delta, "admin:" + str(key))
        await audit(c, uid, f"Баланс {user_id}, {key}: {p.reason}")
    return {"ok": True}


@app.post("/api/admin/users/{user_id}/block/{blocked}")
async def block(user_id: int, blocked: bool, uid=Depends(auth)):
    async with engine.begin() as c:
        await authorize(c, uid, "moderate")
        from .roles import role_of

        if await role_of(c, user_id):
            raise HTTPException(409, "Сначала проверьте роль сотрудника")
        res = await one(
            c,
            "UPDATE users SET blocked=:b WHERE id=:u RETURNING id",
            u=user_id,
            b=blocked,
        )
        if not res:
            raise HTTPException(404, "Пользователь не найден")
        await audit(c, uid, f"Блокировка {user_id}: {blocked}")
    return res


@app.post("/api/admin/campaigns/{campaign}/archive")
async def archive(campaign: int, uid=Depends(auth)):
    async with engine.begin() as c:
        await authorize(c, uid, "campaigns")
        res = await one(
            c, "UPDATE campaigns SET enabled=false WHERE id=:i RETURNING id", i=campaign
        )
        if not res:
            raise HTTPException(404, "Кампания не найдена")
        await audit(c, uid, f"Архив кампании {campaign}")
    return res
