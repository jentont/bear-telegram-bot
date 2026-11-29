"""Serve the Mini App and its API on the same Bothost domain."""
import os
from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .server import app

frontend = Path(os.getenv("FRONTEND_DIR", "frontend-dist")).resolve()


@app.get("/health", include_in_schema=False)
async def health():
    return {"ok": True}


@app.get("/", include_in_schema=False)
@app.get("/admin", include_in_schema=False)
async def mini_app():
    return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="frontend-assets")
