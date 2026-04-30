"""
JWT session tokens for PIN-authenticated customers.
Issued after verify_customer_pin succeeds, validated on every subsequent request.
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import HTTPException

SESSION_SECRET = os.getenv("SESSION_SECRET", "change-me-in-production")
ALGORITHM = "HS256"
TOKEN_TTL_HOURS = 24


def create_session_token(
    customer_id: str,
    customer_email: str,
    customer_name: str,
) -> str:
    payload = {
        "sub": customer_id,
        "email": customer_email,
        "name": customer_name,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_TTL_HOURS),
    }
    return jwt.encode(payload, SESSION_SECRET, algorithm=ALGORITHM)


def decode_session_token(token: str) -> dict:
    """Returns the decoded payload or raises HTTP 401."""
    try:
        return jwt.decode(token, SESSION_SECRET, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired — please sign in again.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid session token.")


def extract_session_from_token(token: Optional[str]) -> Optional[dict]:
    """
    Non-raising version for use in the chat endpoint.
    Returns None if no token or token is invalid.
    """
    if not token:
        return None
    try:
        return jwt.decode(token, SESSION_SECRET, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
