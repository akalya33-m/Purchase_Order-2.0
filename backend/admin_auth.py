"""Password verification and short-lived signed admin access tokens."""

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Optional

from fastapi import Header, HTTPException

ACCESS_TOKEN_TTL_SECONDS = 30 * 60
VALID_ROLES = frozenset({"admin", "authorized_person"})


def authenticate_operator(role: str, password: str) -> str:
    """Verify a configured operator password and return its normalized role."""
    normalized_role = (role or "").strip().lower()
    if normalized_role not in VALID_ROLES:
        raise HTTPException(status_code=401, detail="Invalid credentials.")

    expected_password = os.getenv(
        "ADMIN_PASSWORD" if normalized_role == "admin" else "AUTHORIZED_PASSWORD"
    )
    if not expected_password:
        raise HTTPException(status_code=503, detail="Admin access is not configured.")
    if not isinstance(password, str) or not hmac.compare_digest(
        password.encode("utf-8"), expected_password.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Invalid credentials.")
    return normalized_role


def _session_secret(secret: Optional[str] = None) -> bytes:
    value = secret if secret is not None else os.getenv("ADMIN_SESSION_SECRET", "")
    if len(value) < 32:
        raise HTTPException(
            status_code=503,
            detail="Admin session signing secret is not configured correctly.",
        )
    return value.encode("utf-8")


def _encode_segment(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode_segment(value: str) -> bytes:
    return base64.b64decode(
        value + "=" * (-len(value) % 4),
        altchars=b"-_",
        validate=True,
    )


def issue_access_token(role: str, secret: Optional[str] = None, now: Optional[int] = None) -> str:
    """Create a signed, short-lived bearer token without persisting session data."""
    if role not in VALID_ROLES:
        raise HTTPException(status_code=401, detail="Invalid credentials.")

    issued_at = int(time.time()) if now is None else int(now)
    payload = _encode_segment(
        json.dumps(
            {"role": role, "iat": issued_at, "exp": issued_at + ACCESS_TOKEN_TTL_SECONDS},
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signature = hmac.new(_session_secret(secret), payload.encode("ascii"), hashlib.sha256).digest()
    return f"{payload}.{_encode_segment(signature)}"


def verify_access_token(
    token: str,
    secret: Optional[str] = None,
    now: Optional[int] = None,
) -> str:
    """Validate token signature, claims, role, and expiry."""
    try:
        payload_segment, signature_segment = token.split(".", 1)
        key = _session_secret(secret)
        expected_signature = hmac.new(
            key, payload_segment.encode("ascii"), hashlib.sha256
        ).digest()
        provided_signature = _decode_segment(signature_segment)
        if not hmac.compare_digest(provided_signature, expected_signature):
            raise ValueError("Invalid token signature.")

        payload = json.loads(_decode_segment(payload_segment).decode("utf-8"))
        current_time = int(time.time()) if now is None else int(now)
        issued_at = payload["iat"]
        expires_at = payload["exp"]
        role = payload["role"]
        if (
            role not in VALID_ROLES
            or type(issued_at) is not int
            or type(expires_at) is not int
            or issued_at > current_time
            or expires_at <= current_time
            or expires_at - issued_at != ACCESS_TOKEN_TTL_SECONDS
        ):
            raise ValueError("Invalid token claims.")
        return role
    except HTTPException:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(
            status_code=401,
            detail="Admin session is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_stock_operator(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> str:
    """FastAPI dependency that accepts only a valid admin bearer token."""
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Admin sign-in is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=401,
            detail="Admin sign-in is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return verify_access_token(token.strip())
