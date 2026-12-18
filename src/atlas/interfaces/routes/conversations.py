"""Versioned ATLAS HTTP API."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import (
    BaseModel,
    PositiveInt,
    StringConstraints,
)

from atlas.application.conversations import ConversationBusy, GenerationFailed
from atlas.interfaces.dependencies import Runtime

router = APIRouter()


class InvokeRequest(BaseModel):
    prompt: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    conversation_id: PositiveInt | None = None


class InvokeResponse(BaseModel):
    response: str
    conversation_id: int


class ConversationResponse(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime


@router.get("/conversations", response_model=list[ConversationResponse])
async def conversations(runtime: Runtime):
    return runtime.conversations.list_conversations()


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[MessageResponse],
)
async def messages(runtime: Runtime, conversation_id: PositiveInt):
    try:
        return runtime.conversations.messages(conversation_id)
    except LookupError:
        raise HTTPException(404, "Conversation not found") from None


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete(runtime: Runtime, conversation_id: PositiveInt):
    try:
        runtime.conversations.delete(conversation_id)
    except LookupError:
        raise HTTPException(404, "Conversation not found") from None
    except ConversationBusy:
        raise HTTPException(409, "Conversation is busy") from None
    return Response(status_code=204)


@router.post("/invoke", response_model=InvokeResponse)
async def invoke(runtime: Runtime, body: InvokeRequest):
    try:
        return await runtime.conversations.invoke(body.prompt, body.conversation_id)
    except LookupError:
        raise HTTPException(404, "Conversation not found") from None
    except ConversationBusy:
        raise HTTPException(409, "Conversation is busy") from None
    except TimeoutError:
        raise HTTPException(504, "Response generation timed out") from None
    except GenerationFailed:
        raise HTTPException(502, "Response generation failed") from None
