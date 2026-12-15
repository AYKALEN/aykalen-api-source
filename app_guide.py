"""Forwarding to the live Guide service for the mobile app (etap 6, D.38).

The Guide itself (instructions to the model, model calls, tester access codes and the cost ledger)
runs in a separate private container, ``aykalen-guide``, on the VPS Docker network ``aykalen``.
This module only passes the app's request on and the answer back: it does not read, log or keep
the body, the access code or the answer. Reports of answers (``/v1/app/guide/report``) are passed
on the same way, without any access code.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

GUIDE_URL = os.getenv("APP_GUIDE_URL", "http://aykalen-guide:8020").rstrip("/")
MAX_BODY_BYTES = 64 * 1024
MAX_REPLY_BYTES = 256 * 1024
# Below the reverse proxy's 60 s read timeout; the Guide gives the model 50 s.
TIMEOUT_S = 58
UNAVAILABLE = b'{"error":"unavailable"}'

# No proxies from the environment: the request goes straight to the container.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def forward(method: str, path: str, body: bytes | None, authorization: str | None) -> tuple[int, bytes]:
    """Status and JSON body from the Guide service; 503 ``unavailable`` when it cannot be reached
    or does not answer with a JSON object."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if authorization and len(authorization) <= 100:
        headers["Authorization"] = authorization
    request = urllib.request.Request(GUIDE_URL + path, data=body if method == "POST" else None,
                                     method=method, headers=headers)
    try:
        with _opener.open(request, timeout=TIMEOUT_S) as reply:
            status, data = reply.status, reply.read(MAX_REPLY_BYTES + 1)
    except urllib.error.HTTPError as error:
        status, data = error.code, error.read(MAX_REPLY_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError):
        return 503, UNAVAILABLE
    if len(data) > MAX_REPLY_BYTES or not 200 <= status < 600:
        return 503, UNAVAILABLE
    try:
        if not isinstance(json.loads(data), dict):
            return 503, UNAVAILABLE
    except ValueError:
        return 503, UNAVAILABLE
    return status, data
