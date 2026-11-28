"""Run as python -m scripts.local_demo after building frontend and migrating orbit_demo."""

import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode
from sqlalchemy.engine import make_url


def main():
    url = make_url(os.environ["DATABASE_URL"])
    if url.database not in {"orbit_demo","orbit_demo_preview"} or url.host not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise SystemExit(
            "Локальный режим использует отдельную базу orbit_demo на localhost."
        )
    if not Path("frontend/dist/index.html").exists():
        raise SystemExit("Сначала соберите frontend: npm ci и npm run build.")
    os.environ.update(
        BOT_TOKEN="12345:" + secrets.token_urlsafe(30),
        BOT_USERNAME="orbit_local",
        OWNER_ID="1",
        REDIS_URL="redis://localhost",
        SUPPORT_CONTACT="Локальная проверка",
    )
    from fakeredis.aioredis import FakeRedis
    from backend import db

    db.cache = FakeRedis(decode_responses=True)
    from backend.server import app
    from fastapi.responses import HTMLResponse, Response
    from fastapi.staticfiles import StaticFiles
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    from backend import bot, main as api, operations

    class Offline:
        def __getattr__(self, name):
            from fastapi import HTTPException

            raise HTTPException(503, "В локальном режиме Telegram отключён")

    bot.bot = api.bot = operations.bot = Offline()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.get("/admin")
    @app.get("/")
    async def index():
        async with db.engine.begin() as c:
            from scripts.demo_catalog import install
            await install(c)
            fresh = await db.one(
                c,
                "INSERT INTO users(id,name,captcha,active) VALUES(1,'Участник',true,true) ON CONFLICT DO NOTHING RETURNING id",
            )
            if fresh:
                from backend.game import credit

                await credit(c, 1, 3, "local:welcome")
            from backend.game import credit
            await credit(c,1,5,"local:gift-catalog-preview")
        html = Path("frontend/dist/index.html").read_text(encoding="utf8")
        return HTMLResponse(
            html.replace(
                "https://telegram.org/js/telegram-web-app.js", "/local-telegram.js"
            )
        )

    @app.get("/local-telegram.js")
    async def sdk():
        fields = {"user": json.dumps({"id": 1}), "auth_date": str(int(time.time()))}
        secret = hmac.digest(b"WebAppData", os.environ["BOT_TOKEN"].encode(), "sha256")
        body = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        fields["hash"] = hmac.new(secret, body.encode(), hashlib.sha256).hexdigest()
        return Response(
            "window.Telegram={WebApp:{ready(){},expand(){},openTelegramLink(url){window.open(url)},initData:"
            + json.dumps(urlencode(fields))
            + "}}",
            media_type="application/javascript",
            headers={"Cache-Control": "no-store"},
        )

    app.mount("/assets", StaticFiles(directory="frontend/dist/assets"))
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("LOCAL_PORT", "8081")))


if __name__ == "__main__":
    main()
