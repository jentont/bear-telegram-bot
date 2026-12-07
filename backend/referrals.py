from fastapi import Depends, HTTPException
from .db import one, rows, engine
from .game import credit
from .main import app, auth, audit
from .roles import authorize
from .rose_media import friend_count
from .config import current


async def reward(c, inviter, settings):
    n = (
        await one(
            c,
            "SELECT count(*) AS n FROM referrals WHERE inviter=:u AND status='confirmed'",
            u=inviter,
        )
    )["n"]
    if n and n % settings.referral_target == 0:
        await credit(c, inviter, settings.referral_reward, f"ref:{n}")
    if n in settings.milestones:
        await credit(c, inviter, settings.milestones[n], f"milestone:{n}")
    return n


async def confirm_reward(c, uid, inviter, settings):
    count = await reward(c, inviter, settings)
    body = (
        "🌹 Приглашение засчитано · +1 друг.\n"
        "Твой друг подписался на обязательные каналы и сделал первый прокрут.\n\n"
        f"Всего: {friend_count(count)}."
    )
    await one(c, """
        INSERT INTO user_alerts(uid,event,body,referral_count)
        VALUES(:inviter,:event,:body,:count)
        ON CONFLICT DO NOTHING RETURNING id
    """, inviter=inviter, event=f"referral-confirmed:{uid}", body=body, count=count)


async def qualify(c, uid, inviter, settings):
    account = await one(c, "SELECT active,blocked FROM users WHERE id=:u FOR UPDATE", u=inviter)
    if not account or not account["active"] or account["blocked"] or uid == inviter:
        return
    recent = await one(
        c,
        "SELECT count(*) AS n FROM referrals WHERE inviter=:u AND created>now()-interval '10 minutes'",
        u=inviter,
    )
    status = (
        "review" if recent["n"] >= settings.referral_review_threshold else "confirmed"
    )
    saved = await one(
        c,
        "INSERT INTO referrals(uid,inviter,status) VALUES(:u,:i,:s) ON CONFLICT DO NOTHING RETURNING uid",
        u=uid,
        i=inviter,
        s=status,
    )
    if saved and status == "confirmed":
        await confirm_reward(c, uid, inviter, settings)
    elif saved:
        await one(
            c,
            "INSERT INTO antifraud_flags(uid,reason) VALUES(:u,'Серия регистраций за десять минут') RETURNING id",
            u=uid,
        )


@app.get("/api/admin/reviews")
async def reviews(uid=Depends(auth)):
    async with engine.begin() as c:
        await authorize(c, uid, "moderate")
        return {
            "referrals": await rows(
                c,
                "SELECT f.id,f.uid,f.reason,r.inviter FROM antifraud_flags f JOIN referrals r ON r.uid=f.uid WHERE r.status='review' ORDER BY f.id LIMIT 100",
            ),
            "tasks": await rows(
                c,
                "SELECT id,uid,task,period FROM task_completions WHERE status='review' ORDER BY id LIMIT 100",
            ),
            "gifts": await rows(
                c,
                "SELECT id,uid,prize,status FROM spins WHERE status IN ('review','sending') ORDER BY created LIMIT 100",
            ),
        }


@app.post("/api/admin/referral/{user_id}/{approve}")
async def review(user_id: int, approve: bool, uid=Depends(auth)):
    async with engine.begin() as c:
        await authorize(c, uid, "moderate")
        r = await one(
            c,
            "SELECT * FROM referrals WHERE uid=:u AND status='review' FOR UPDATE",
            u=user_id,
        )
        if not r:
            raise HTTPException(409, "Реферал уже рассмотрен")
        inviter = await one(c, "SELECT active,blocked FROM users WHERE id=:u FOR UPDATE", u=r["inviter"])
        if approve and (not inviter or not inviter["active"] or inviter["blocked"]):
            raise HTTPException(409, "Пригласивший участник неактивен или заблокирован")
        await one(
            c,
            "UPDATE referrals SET status=:s WHERE uid=:u RETURNING uid",
            s="confirmed" if approve else "rejected",
            u=user_id,
        )
        if approve:
            await confirm_reward(c, user_id, r["inviter"], await current(c))
        await audit(c, uid, f"Модерация приглашения {user_id}: {approve}")
        return {"approved": approve}
