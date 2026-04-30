import pytest
import time
import jwt as pyjwt

from backend.security import (
    create_session_token,
    decode_session_token,
    extract_session_from_token,
    SESSION_SECRET,
    ALGORITHM,
)
from fastapi import HTTPException


def test_create_and_decode_round_trip():
    token = create_session_token("cust-123", "alice@example.com", "Alice")
    payload = decode_session_token(token)
    assert payload["sub"] == "cust-123"
    assert payload["email"] == "alice@example.com"
    assert payload["name"] == "Alice"


def test_expired_token_raises_401():
    # Craft a token that already expired
    expired = pyjwt.encode(
        {"sub": "x", "email": "x@x.com", "name": "X", "exp": 1},
        SESSION_SECRET,
        algorithm=ALGORITHM,
    )
    with pytest.raises(HTTPException) as exc:
        decode_session_token(expired)
    assert exc.value.status_code == 401
    assert "expired" in exc.value.detail.lower()


def test_tampered_token_raises_401():
    token = create_session_token("cust-1", "a@b.com", "A")
    tampered = token[:-4] + "XXXX"
    with pytest.raises(HTTPException) as exc:
        decode_session_token(tampered)
    assert exc.value.status_code == 401


def test_extract_session_returns_none_for_missing():
    assert extract_session_from_token(None) is None
    assert extract_session_from_token("") is None


def test_extract_session_returns_none_for_bad_token():
    assert extract_session_from_token("not.a.token") is None


def test_extract_session_returns_payload_for_valid():
    token = create_session_token("id-99", "bob@example.com", "Bob")
    result = extract_session_from_token(token)
    assert result is not None
    assert result["sub"] == "id-99"
