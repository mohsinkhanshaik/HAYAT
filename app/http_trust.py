"""The certificates httpx checks a server with are read once, and not at all for an address that has none.

httpx reads the whole list of trusted certificates whenever a client is made, and ``httpx.get``/``httpx.post`` make one per
call. That took 0.14 s on the owner's computer, twice for every question to the model server at http://127.0.0.1, which
has no certificate: 0.24 s of a short reply, 0.76 of 2.8 s of a weather question, 1.07 of 8.9 s of a look-up (2026-12-22).
"""
from __future__ import annotations

import ssl
import threading

import httpx

_lock = threading.Lock()
_nothing: ssl.SSLContext | None = None
_trusted: ssl.SSLContext | None = None


def verify_for(url: str, *, env: bool = False) -> ssl.SSLContext | bool:
    """What to give httpx as ``verify`` for this address.

    http://: a context that trusts no certificate, made in no time. The address needs none, and should it ever lead to an
    https:// one, that connection is refused rather than left unchecked. https://: the usual list, read once and shared;
    with ``env`` (a caller that lets httpx read the environment) httpx's own choice, which may name another list there.
    """
    global _nothing, _trusted
    if str(url).lower().startswith("http://"):
        if _nothing is None:
            _nothing = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)           # checks names and certificates, and knows no authority
        return _nothing
    if env:
        return True
    with _lock:
        if _trusted is None:
            _trusted = httpx.create_ssl_context(trust_env=False)
        return _trusted
