import hashlib
import hmac
import os
import time

from fastapi import HTTPException, Request, Response

from .config import COOKIE_SECURE

COOKIE_NAME = "cc_model_access"
LIFETIME = 8 * 60 * 60


def operator_key() -> bytes | None:
    token = os.getenv("CC_MODEL_ACCESS_TOKEN", "").encode("utf-8")
    return token if len(token) >= 32 else None


def signature(key: bytes, session: str, expires: str) -> str:
    payload = f"context-compiler/model-access/v1:{session}:{expires}".encode("ascii")
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def model_access_granted(request: Request) -> bool:
    key = operator_key()
    if not key:
        return False
    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and hmac.compare_digest(key, credential.encode("utf-8")):
        return True
    expires, _, proof = request.cookies.get(COOKIE_NAME, "").partition(".")
    if len(expires) > 12 or not expires.isascii() or not expires.isdecimal():
        return False
    current = int(time.time())
    if not current <= int(expires) <= current + LIFETIME:
        return False
    return hmac.compare_digest(proof.encode("utf-8"),
                               signature(key, request.state.session, expires).encode("ascii"))


def unlock(request: Request, credential: str) -> Response:
    key = operator_key()
    if not key:
        raise HTTPException(503, "Configure a server-side model access token of at least 32 bytes.")
    if not hmac.compare_digest(key, credential.encode("utf-8")):
        raise HTTPException(403, "The model access token is invalid.")
    expires = str(int(time.time()) + LIFETIME)
    proof = signature(key, request.state.session, expires)
    response = Response(status_code=204)
    response.set_cookie(COOKIE_NAME, f"{expires}.{proof}", max_age=LIFETIME, path="/api",
                        httponly=True, samesite="strict", secure=COOKIE_SECURE)
    return response
