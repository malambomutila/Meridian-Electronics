from pydantic import BaseModel
from typing import Optional


class Session(BaseModel):
    customer_id: Optional[str] = None
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    # Signed JWT — issued after verify_customer_pin succeeds.
    # Agent 2 (Clerk): replace this with a Clerk session token.
    session_token: Optional[str] = None
    # Postgres conversation UUID — returned on first turn, sent back on all subsequent turns.
    conversation_id: Optional[str] = None


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    session: Session = Session()


class ChatResponse(BaseModel):
    message: str
    session: Session
