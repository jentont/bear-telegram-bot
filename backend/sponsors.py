from fastapi import HTTPException
from .db import one


async def confirm(c, uid, campaign):
    ch = await one(c, "SELECT * FROM campaigns WHERE id=:i FOR UPDATE", i=campaign)
    if await one(
        c, "SELECT uid FROM completions WHERE uid=:u AND campaign=:i", u=uid, i=campaign
    ):
        return
    used = (
        await one(
            c, "SELECT count(*) AS n FROM completions WHERE campaign=:i", i=campaign
        )
    )["n"]
    if not ch["enabled"] or used >= ch["capacity"]:
        raise HTTPException(409, "Кампания завершена")
    await one(
        c,
        "INSERT INTO completions(uid,campaign,billed,agreed_price,billing_status,retention_due) VALUES(:u,:i,:v,:agreed,:status,now()+make_interval(hours=>:hours)) RETURNING uid",
        u=uid,
        i=campaign,
        v=0 if ch["hold_hours"] else ch["unit_price"],
        agreed=ch["unit_price"],
        status="holding" if ch["hold_hours"] else "confirmed",
        hours=ch["hold_hours"],
    )
    if used + 1 >= ch["capacity"]:
        await one(
            c, "UPDATE campaigns SET enabled=false WHERE id=:i RETURNING id", i=campaign
        )
