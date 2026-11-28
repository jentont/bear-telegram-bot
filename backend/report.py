import csv
import io
from fastapi import Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from .main import app, admin, audit
from .db import engine, one, rows


class Limits(BaseModel):
    daily: int = Field(ge=0)
    monthly: int = Field(ge=0)
    per_user: int = Field(ge=0)


@app.post("/api/admin/budget")
async def budget(limits: Limits, uid=Depends(admin)):
    async with engine.begin() as c:
        saved = await one(
            c,
            "UPDATE budget SET daily=:daily,monthly=:monthly,per_user=:per_user RETURNING *",
            **limits.model_dump(),
        )
        await audit(c, uid, "Лимиты выдачи " + limits.model_dump_json())
        return saved


async def sources(c):
    return await rows(
        c,
        """SELECT source,count(*) AS starts,count(*) FILTER(WHERE captcha) AS verified,
        count(*) FILTER(WHERE active) AS admitted,count(*) FILTER(WHERE last_seen IS NOT NULL) AS opened,
        count(*) FILTER(WHERE EXISTS(SELECT 1 FROM spins s WHERE s.uid=u.id)) AS players,
        count(*) FILTER(WHERE EXISTS(SELECT 1 FROM completions t JOIN campaigns ch ON ch.id=t.campaign WHERE t.uid=u.id AND NOT ch.mandatory)) AS completed_task
        FROM users u GROUP BY source ORDER BY starts DESC""",
    )


@app.get("/api/admin/traffic")
async def traffic(uid=Depends(admin)):
    async with engine.begin() as c:
        retention = await rows(
            c,
            """SELECT n AS day,count(u.id) AS cohort,count(a.uid) AS returned
            FROM unnest(ARRAY[1,3,7,30]) n LEFT JOIN users u ON u.created::date+n<=current_date
            LEFT JOIN daily_activity a ON a.uid=u.id AND a.day=u.created::date+n GROUP BY n ORDER BY n""",
        )
        finance = await one(
            c,
            """SELECT (SELECT coalesce(sum(billed),0) FROM completions) AS sponsor_rub,
            (SELECT coalesce(sum(stars),0) FROM payments WHERE status='paid') AS sales_stars,
            (SELECT coalesce(sum((prize->>'price')::int),0) FROM spins WHERE status='delivered') AS gift_stars,
            (SELECT coalesce(sum(amount),0) FROM finance_entries WHERE category='star_payout') AS star_payout_rub,
            (SELECT coalesce(sum(amount),0) FROM finance_entries WHERE category<>'star_payout') AS expense_rub,
            (SELECT count(*) FROM users) AS users,
            (SELECT max(created)-min(created) FROM users) AS observed_span""",
        )
        revenue = finance["sponsor_rub"] + finance["star_payout_rub"]
        finance["observed_revenue_per_user"] = (
            revenue / finance["users"] if finance["users"] else None
        )
        finance["cash_profit_rub"] = revenue - finance["expense_rub"]
        finance["cash_margin"] = (
            100 * finance["cash_profit_rub"] / revenue if revenue else None
        )
        return {
            "sources": await sources(c),
            "retention": retention,
            "finance": finance,
        }


@app.get("/api/admin/export/{fmt}")
async def export(fmt: str, uid=Depends(admin)):
    async with engine.begin() as c:
        data = await sources(c)
    table = [
        [
            "Источник",
            "Старты",
            "CAPTCHA",
            "Допущены",
            "Открыли Mini App",
            "Крутили",
            "Выполнили задание",
        ]
    ]
    for row in data:
        source = str(row["source"] or "direct")
        table.append(
            [
                "'" + source
                if source.lstrip().startswith(("=", "+", "-", "@"))
                else source,
                *list(row.values())[1:],
            ]
        )
    if fmt == "csv":
        buffer = io.StringIO()
        csv.writer(buffer).writerows(table)
        return StreamingResponse(
            iter([buffer.getvalue().encode("utf-8-sig")]), media_type="text/csv"
        )
    if fmt != "xlsx":
        raise HTTPException(404)
    from openpyxl import Workbook

    wb = Workbook()
    for row in table:
        wb.active.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
