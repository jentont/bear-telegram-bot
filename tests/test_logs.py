import hashlib
import hmac
import time
import json
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlencode
import pytest
from backend.security import identity
from backend.win_logs_templates import render, validate


def test_privacy():
    row = dict(
        prize=dict(title="Роза", price=15),
        name="Ирина",
        username="secret",
        private=True,
        created=datetime.now(timezone.utc),
        chance=Decimal("0.500"),
        id="spin",
    )
    msg = render(row, {}, "orbit")
    assert "Анонимный участник" in msg and "secret" not in msg and "0.5%" in msg
    row.update(private=False, username=None)
    assert "Ирина" in render(row, {}, "orbit")


@pytest.mark.parametrize(
    "value", ["{username.upper}", "{unknown}", "{name:>500}", "{name!r}", ""]
)
def test_template_fields(value):
    with pytest.raises(ValueError):
        validate(value)


def test_identity():
    data = {"user": json.dumps({"id": 17}), "auth_date": str(int(time.time()))}
    key = hmac.digest(b"WebAppData", b"test", "sha256")
    body = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    data["hash"] = hmac.new(key, body.encode(), hashlib.sha256).hexdigest()
    assert identity(urlencode(data), "test") == 17
    data["user"] = '{"id":18}'
    with pytest.raises(ValueError):
        identity(urlencode(data), "test")
