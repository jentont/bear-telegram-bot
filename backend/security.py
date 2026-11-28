import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def identity(raw, token):
    pairs = parse_qsl(raw, strict_parsing=True, max_num_fields=32)
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate fields")
    signature = data.pop("hash")
    secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
    body = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    expected = hmac.new(secret, body.encode(), hashlib.sha256).hexdigest()
    if (
        not hmac.compare_digest(signature, expected)
        or not 0 <= time.time() - int(data["auth_date"]) <= 600
    ):
        raise ValueError("expired or invalid")
    return int(json.loads(data["user"])["id"])
