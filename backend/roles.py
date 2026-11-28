import os
from fastapi import HTTPException
from .db import one

PERMISSIONS = {
    "Owner": {
        "logs",
        "campaigns",
        "finance",
        "wheel",
        "support",
        "moderate",
        "broadcast",
        "roles",
    },
    "Administrator": {
        "logs",
        "campaigns",
        "finance",
        "wheel",
        "support",
        "moderate",
        "broadcast",
    },
    "Moderator": {"moderate"},
    "Support": {"support"},
    "Sponsor Manager": {"campaigns"},
}


async def role_of(c, uid):
    if str(uid) == os.environ["OWNER_ID"]:
        return "Owner"
    r = await one(c, "SELECT role FROM admin_roles WHERE uid=:u", u=uid)
    return r["role"] if r else None


async def authorize(c, uid, permission):
    if permission not in PERMISSIONS.get(await role_of(c, uid), set()):
        raise HTTPException(403, "Недостаточно прав")
