from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import bothost


@pytest.mark.parametrize(
    ("domain", "webhook", "configured_url", "expected"),
    [
        ("rose.bothost.tech", "", "", "https://rose.bothost.tech"),
        ("", "https://rose.bothost.tech/webhook", "", "https://rose.bothost.tech"),
        ("rose.bothost.tech", "", "https://example.org/app", "https://example.org/app"),
    ],
)
def test_bothost_inherits_public_domain(monkeypatch, domain, webhook, configured_url, expected):
    for key, value in {
        "BOT_TOKEN": "test-token",
        "BOT_USERNAME": "@RoseDropBot",
        "OWNER_ID": "123",
        "DOMAIN": domain,
        "WEBHOOK_URL": webhook,
        "WEBAPP_URL": configured_url,
    }.items():
        monkeypatch.setenv(key, value)

    env = bothost.app_environment()
    assert env["BOT_USERNAME"] == "RoseDropBot"
    assert env["WEBAPP_URL"] == expected


def test_default_database_survives_container_restart(monkeypatch, tmp_path):
    socket_path = tmp_path / "run"
    pgdata = tmp_path / "rose-postgres"
    version = pgdata / "PG_VERSION"
    monkeypatch.setattr(bothost, "PG_SOCKET", socket_path)
    monkeypatch.setattr(bothost, "owned_directory", lambda path, user: path.mkdir(exist_ok=True))
    monkeypatch.setattr(bothost, "wait_ready", Mock())

    commands = []

    def run(command, **kwargs):
        binary = Path(command[0]).name
        commands.append(binary)
        if binary == "initdb":
            version.write_text("15")

    monkeypatch.setattr(bothost.subprocess, "run", run)
    database_exists = Mock(side_effect=[b"", b"1\n"])
    monkeypatch.setattr(bothost.subprocess, "check_output", database_exists)
    start = Mock()
    first_env = {"DATA_DIR": str(tmp_path)}
    second_env = first_env.copy()

    bothost.start_datastores(first_env, start)
    bothost.start_datastores(second_env, start)

    assert commands == ["initdb", "createdb"]
    assert first_env == second_env
    assert pgdata in start.call_args_list[0].args[1]
    assert pgdata in start.call_args_list[2].args[1]


def test_external_datastores_are_preserved():
    env = {"DATABASE_URL": "postgresql+asyncpg://db/orbit", "REDIS_URL": "redis://cache/0"}
    start = Mock()
    bothost.start_datastores(env, start)
    start.assert_not_called()
