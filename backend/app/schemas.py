from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class UserView(BaseModel):
    id: str
    email: EmailStr

    model_config = ConfigDict(from_attributes=True)


class TokenView(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserView


class DocumentView(BaseModel):
    id: str
    filename: str
    media_type: str
    status: str
    error: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    document_ids: list[str] | None = None


class Citation(BaseModel):
    id: int
    document_id: str
    filename: str
    location: str
    excerpt: str
    score: float


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    citations: list[Citation]


class ConversationView(BaseModel):
    id: str
    title: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
