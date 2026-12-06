from typing import Literal
from datetime import datetime, timezone
from pydantic import BaseModel, Field, model_validator
from fastapi import Depends, HTTPException
from .main import admin, app, audit, subscribed_player
from .db import engine, one, rows
from .game import credit


class Task(BaseModel):
    title: str = Field(min_length=1, max_length=90)
    description: str = Field(default="", max_length=500)
    method: Literal["friends", "streak", "manual"]
    target: int = Field(ge=1, le=100000)
    period: Literal["once", "daily", "weekly"] = "once"
    reward: int = Field(gt=0, le=100)
    capacity: int = Field(default=100000, ge=1)
    starts: datetime | None = None
    ends: datetime | None = None

    @model_validator(mode="after")
    def dates(self):
        if (
            any(d and not d.tzinfo for d in (self.starts, self.ends))
            or self.starts
            and self.ends
            and self.starts >= self.ends
        ):
            raise ValueError("Проверьте время начала и окончания")
        return self


@app.post("/api/admin/tasks")
async def add(t: Task, uid=Depends(admin)):
    async with engine.begin() as c:
        item = await one(
            c,
            "INSERT INTO tasks(title,description,method,target,period,reward,capacity,starts,ends) VALUES(:title,:description,:method,:target,:period,:reward,:capacity,:starts,:ends) RETURNING id",
            **t.model_dump(),
        )
        await audit(c, uid, "Задание " + str(item["id"]))
        return item


def period_key(mode):
    now = datetime.now(timezone.utc)
    if mode == "daily":
        return now.date().isoformat()
    if mode == "weekly":
        return now.strftime("%G-W%V")
    return "once"


async def available(c, uid):
    tasks = await rows(
        c,
        "SELECT * FROM tasks WHERE enabled AND capacity>0 AND (starts IS NULL OR starts<=now()) AND (ends IS NULL OR ends>now()) ORDER BY id LIMIT 100",
    )
    progress = await rows(
        c,
        "SELECT task,period,status FROM task_completions WHERE uid=:u AND period=ANY(:periods)",
        u=uid,
        periods=[period_key(k) for k in ("daily", "weekly", "once")],
    )
    statuses = {(r["task"], r["period"]): r["status"] for r in progress}
    return [
        {**t, "status": statuses.get((t["id"], period_key(t["period"])), "open")}
        for t in tasks
    ]


@app.post("/api/activity/{task}")
async def claim(task: int, uid=Depends(subscribed_player)):
    async with engine.begin() as c:
        t = await one(
            c,
            "SELECT * FROM tasks WHERE id=:t AND enabled AND capacity>0 AND (starts IS NULL OR starts<=now()) AND (ends IS NULL OR ends>now()) FOR UPDATE",
            t=task,
        )
        if not t:
            raise HTTPException(409, "Задание недоступно")
        key = period_key(t["period"])
        progress = await one(
            c,
            "SELECT streak,(SELECT count(*) FROM referrals WHERE inviter=:u AND status='confirmed') AS friends FROM users WHERE id=:u",
            u=uid,
        )
        if t["method"] != "manual" and progress[t["method"]] < t["target"]:
            raise HTTPException(409, "Условие пока не выполнено")
        status = "review" if t["method"] == "manual" else "complete"
        r = await one(
            c,
            "INSERT INTO task_completions(uid,task,period,status,reward) VALUES(:u,:t,:k,:s,:r) ON CONFLICT DO NOTHING RETURNING id",
            u=uid,
            t=task,
            k=key,
            s=status,
            r=t["reward"],
        )
        if r:
            await one(
                c,
                "UPDATE tasks SET capacity=capacity-1 WHERE id=:t RETURNING id",
                t=task,
            )
            if status == "complete":
                await credit(c, uid, t["reward"], "activity:" + str(r["id"]))
        return {"status": status}


@app.post("/api/admin/review-task/{claim_id}/{approved}")
async def review(claim_id: int, approved: bool, uid=Depends(admin)):
    async with engine.begin() as c:
        r = await one(
            c,
            "UPDATE task_completions SET status=:s WHERE id=:i AND status='review' RETURNING *",
            s="complete" if approved else "rejected",
            i=claim_id,
        )
        if not r:
            raise HTTPException(409, "Заявка уже рассмотрена")
        if approved:
            await credit(c, r["uid"], r["reward"], "activity:" + str(claim_id))
        else:
            await one(
                c,
                "UPDATE tasks SET capacity=capacity+1 WHERE id=:t RETURNING id",
                t=r["task"],
            )
        await audit(c, uid, f"Модерация задания {claim_id}: {approved}")
        return r
