import json
from pathlib import Path
from backend.db import one

async def install(c):
    """Called only by the local demo, preserve custom configurations."""
    await one(c,"SELECT pg_advisory_xact_lock(7812401)")
    current=await one(c,"SELECT sectors FROM wheel_config_versions ORDER BY id DESC LIMIT 1")
    if [p["kind"] for p in current["sectors"]]!=["empty","bonus"] and [p.get("art") for p in current["sectors"]]!=['toy_bear', 'heart_locket', 'eternal_rose', 'valentine_box', 'stellar_rocket', 'homemade_cake', 'diamond_ring', 'lush_bouquet', 'perfume_bottle', 'spring_basket', 'cookie_heart', 'berry_box']:
        return
    catalog=Path(__file__).with_name("demo_wheel.json").read_text(encoding="utf8")
    await one(c,"INSERT INTO wheel_config_versions(sectors) VALUES(CAST(:v AS jsonb)) RETURNING id",v=catalog)
