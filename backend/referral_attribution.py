import re

from .db import one


REFERRAL_PAYLOAD = re.compile(r"ref_([1-9][0-9]{0,18})")


async def record_start(c, uid, name, username, payload):
    """Keep the first valid inviter received before registration is complete."""
    inviter = None
    if payload.startswith("ref_"):
        match = REFERRAL_PAYLOAD.fullmatch(payload)
        if match:
            candidate = int(match[1])
            if candidate != uid and candidate <= 2**63 - 1:
                inviter = await one(
                    c, "SELECT id FROM users WHERE id=:i AND active AND NOT blocked", i=candidate,
                )
        source = f"ref_{inviter['id']}" if inviter else "direct"
    else:
        source = payload or "direct"
    return await one(
        c,
        """INSERT INTO users(id,name,username,inviter,source) VALUES(:uid,:name,:username,:inviter,:source)
           ON CONFLICT(id) DO UPDATE SET
               name=excluded.name, username=excluded.username,
               inviter=CASE WHEN users.active OR users.blocked OR users.inviter IS NOT NULL
                   THEN users.inviter ELSE excluded.inviter END,
               source=CASE WHEN NOT users.active AND NOT users.blocked AND users.inviter IS NULL
                        AND excluded.inviter IS NOT NULL
                        AND (users.source IS NULL OR users.source='direct' OR left(users.source, 4)='ref_')
                   THEN excluded.source
                   WHEN NOT users.active AND NOT users.blocked AND left(excluded.source, 8)='sponsor_'
                        AND (users.source IS NULL OR users.source='direct')
                   THEN excluded.source ELSE users.source END
           RETURNING *""",
        uid=uid,
        name=name,
        username=username,
        inviter=inviter["id"] if inviter else None,
        source=source,
    )


async def referral_progress(c, uid):
    return await one(
        c,
        """SELECT
              (SELECT count(*) FROM referrals WHERE inviter=:uid AND status='confirmed') AS friends,
              (SELECT count(*) FROM users u LEFT JOIN referrals r ON r.uid=u.id
                 WHERE u.inviter=:uid AND NOT u.blocked AND (r.uid IS NULL OR r.status='review')
              ) AS friends_pending,
              (SELECT COALESCE(sum(delta),0) FROM ledger WHERE uid=:uid AND delta>0
                 AND (reason LIKE 'ref:%' OR reason LIKE 'milestone:%')
              ) AS referral_spins""",
        uid=uid,
    )
