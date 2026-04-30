from pydantic import BaseModel
from typing import Optional


class Session(BaseModel):
    customer_id: Optional[str] = None
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    # Signed JWT — issued after verify_customer_pin succeeds.
    session_token: Optional[str] = None
    # Returned on first turn, echoed back by the client on subsequent turns.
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
