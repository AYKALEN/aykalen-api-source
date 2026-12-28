"""Forwarding to the live Guide service for the mobile app (etap 6, D.38).

The Guide itself (instructions to the model, model calls, tester access codes and the cost ledger)
runs in a separate private container, ``aykalen-guide``, on the VPS Docker network ``aykalen``.
This module only passes the app's request on and the answer back: it does not read, log or keep
the body, the access code or the answer. Reports of answers (``/v1/app/guide/report``) are passed
on the same way, without any access code.

The free profile's personal texts (``/v1/app/profile``, etap 5a) are written by the same service.
For its daily limits of new profiles and of new free Guide keys (``/v1/app/guide``) per caller,
the service gets ``client_key``: a hash of the
caller's address with a random salt made when this process starts, so it cannot be traced back
to the address and does not match across restarts.

The paid version (``/v1/app/full``, ``/v1/app/purchase``) is answered by the same service: it alone
knows what was bought, and it alone asks Google Play about a purchase.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import urllib.error
import urllib.request

GUIDE_URL = os.getenv("APP_GUIDE_URL", "http://aykalen-guide:8020").rstrip("/")
MAX_BODY_BYTES = 64 * 1024
MAX_REPLY_BYTES = 256 * 1024
# Below the reverse proxy's 60 s read timeout; the Guide gives the model 50 s.
TIMEOUT_S = 58
UNAVAILABLE = b'{"error":"unavailable"}'
_SALT = secrets.token_bytes(32)

# No proxies from the environment: the request goes straight to the container.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def client_key(address: str | None) -> str | None:
    """Salted SHA-256 of the caller's address (this process only); None without an address."""
    return hashlib.sha256(_SALT + address.encode()).hexdigest() if address else None


def forward(method: str, path: str, body: bytes | None, authorization: str | None,
            client: str | None = None) -> tuple[int, bytes]:
    """Status and JSON body from the Guide service; 503 ``unavailable`` when it cannot be reached
    or does not answer with a JSON object."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if authorization and len(authorization) <= 100:
        headers["Authorization"] = authorization
    if client:
        headers["X-Client-Key"] = client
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
