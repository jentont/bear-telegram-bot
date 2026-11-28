from .db import one, rows


async def record(c, spin):
    config = (await one(c, "SELECT config FROM win_logs_settings WHERE id=1"))["config"]
    p = spin["prize"]
    audiences = []
    if (
        config.get("enabled")
        and p["kind"] in config.get("kinds", ["gift"])
        and p.get("price", 0) >= config.get("minimum", 0)
        and (not p.get("rare") or config.get("publish_rare", True))
    ):
        audiences.append(("public", config["channel"]))
    if p["kind"] == "gift" and (
        p.get("rare") or p.get("price", 0) >= config.get("owner_threshold", 500)
    ):
        import os

        audiences.append(("owner", os.environ["OWNER_ID"]))
    for audience, channel in audiences:
        await rows(
            c,
            "INSERT INTO win_log_publications(spin,audience,channel) VALUES(:s,:a,:c) ON CONFLICT DO NOTHING RETURNING spin",
            s=spin["id"],
            a=audience,
            c=channel,
        )
