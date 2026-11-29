"""Start the web app, bot and worker in a single Bothost container."""
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

PG_BIN = Path("/usr/lib/postgresql/15/bin")
PG_SOCKET = Path("/run/rose-postgres")
REDIS_PORT = 6379


def app_environment():
    env = dict(os.environ)
    for key in ("BOT_TOKEN", "BOT_USERNAME", "OWNER_ID"):
        if not env.get(key, "").strip():
            raise RuntimeError(f"Set {key} in Bothost settings")
    env["BOT_USERNAME"] = env["BOT_USERNAME"].strip().lstrip("@")
    if not env["BOT_USERNAME"] or not env["OWNER_ID"].isascii() or not env["OWNER_ID"].isdigit():
        raise RuntimeError("Set BOT_USERNAME and a numeric OWNER_ID in Bothost settings")

    web_url = env.get("WEBAPP_URL", "").strip()
    if not web_url:
        domain = env.get("DOMAIN", "").strip() or env.get("WEBHOOK_URL", "").strip()
        if domain:
            address = urlsplit(domain if "://" in domain else "https://" + domain)
            web_url = f"https://{address.netloc}"
    address = urlsplit(web_url)
    if address.scheme != "https" or not address.hostname or address.username or address.password:
        raise RuntimeError("Enable the Bothost domain or set WEBAPP_URL to the public HTTPS Mini App URL")
    env["WEBAPP_URL"] = web_url
    if not env.get("SUPPORT_CONTACT", "").strip():
        env["SUPPORT_CONTACT"] = "Свяжитесь с администратором Rose Drop."
    return env


def owned_directory(path: Path, user: str):
    path.mkdir(parents=True, exist_ok=True)
    shutil.chown(path, user=user, group=user)
    path.chmod(0o700)


def wait_ready(process, command, name):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} exited before becoming ready")
        try:
            check = subprocess.run(command, capture_output=True, timeout=2)
            if check.returncode == 0:
                return
        except subprocess.TimeoutExpired:
            pass
        time.sleep(.3)
    raise RuntimeError(f"Timed out waiting for {name}")


def start_datastores(env, start):
    data = Path(env.get("DATA_DIR") or "/app/data")
    if not env.get("DATABASE_URL", "").strip():
        pgdata = data / "rose-postgres"
        owned_directory(pgdata, "postgres")
        owned_directory(PG_SOCKET, "postgres")
        as_postgres = {"user": "postgres", "group": "postgres", "extra_groups": []}
        if not (pgdata / "PG_VERSION").is_file():
            subprocess.run(
                [PG_BIN / "initdb", "-D", pgdata, "-U", "orbit", "--auth=trust",
                 "--locale=C", "--encoding=UTF8"],
                check=True,
                **as_postgres,
            )
        # Trust is limited to a private Unix socket. PostgreSQL listens on no TCP port.
        process = start(
            "PostgreSQL", [PG_BIN / "postgres", "-D", pgdata,
                           "-c", "listen_addresses=", "-c", f"unix_socket_directories={PG_SOCKET}",
                           "-c", "unix_socket_permissions=0700", "-c", "shared_buffers=32MB",
                           "-c", "max_connections=30"],
            **as_postgres,
        )
        pg_args = ["-h", str(PG_SOCKET), "-U", "orbit"]
        wait_ready(process, [PG_BIN / "pg_isready", *pg_args, "-d", "postgres"], "PostgreSQL")
        found = subprocess.check_output(
            [PG_BIN / "psql", *pg_args, "-d", "postgres", "-Atc",
             "SELECT 1 FROM pg_database WHERE datname='orbit'"],
            **as_postgres,
        ).strip()
        if not found:
            subprocess.run(
                [PG_BIN / "createdb", *pg_args, "--maintenance-db=postgres", "orbit"],
                check=True,
                **as_postgres,
            )
        env["DATABASE_URL"] = "postgresql+asyncpg://orbit@/orbit?host=" + quote(str(PG_SOCKET))

    if not env.get("REDIS_URL", "").strip():
        redis_data = data / "rose-redis"
        owned_directory(redis_data, "redis")
        process = start(
            "Redis", ["redis-server", "--bind", "127.0.0.1", "--port", str(REDIS_PORT),
                      "--dir", str(redis_data), "--appendonly", "yes"],
            user="redis", group="redis", extra_groups=[],
        )
        wait_ready(process, ["redis-cli", "-p", str(REDIS_PORT), "ping"], "Redis")
        env["REDIS_URL"] = f"redis://127.0.0.1:{REDIS_PORT}/0"


def main():
    env = app_environment()
    port = str(int(env.get("PORT") or "3000"))
    children = []

    def start(name, command, **kwargs):
        process = subprocess.Popen(command, env=env, **kwargs)
        children.append((name, process))
        return process

    def stop(_signal, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        start_datastores(env, start)
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
        start("Mini App and API", [sys.executable, "-m", "uvicorn", "backend.bothost_web:app",
                               "--host", "0.0.0.0", "--port", port])
        start("Telegram bot", [sys.executable, "-m", "backend.bot"])
        start("Gift worker", [sys.executable, "-m", "backend.win_logs_worker"])
        while True:
            for name, process in children:
                status = process.poll()
                if status is not None:
                    raise RuntimeError(f"{name} stopped with exit code {status}")
            time.sleep(.5)
    finally:
        for _, process in reversed(children):
            if process.poll() is None:
                process.terminate()
        deadline = time.monotonic() + 8
        for _, process in reversed(children):
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
