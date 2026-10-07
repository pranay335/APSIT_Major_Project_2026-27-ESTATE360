"""Conversation Brain endpoints. Text in, text out — a voice or chat channel
layer calls these; nothing here knows about telephony or speech.

    POST /conversations                  start (governance-gated), returns the opening line
    POST /conversations/{id}/turns       send the lead's words, get the agent's reply
    POST /conversations/{id}/end         hang up and finalise
    GET  /conversations/{id}
    GET  /conversations/by-lead/{lead_id}
"""
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.agent_runtime.service import LeadNotQualifiableError
from app.services.conversation.schemas import ConversationOut, ConversationStart, TurnIn, TurnOut
from app.services.conversation.service import (
    ConversationActiveError,
    ConversationClosedError,
    ConversationNotFoundError,
    GovernanceBlockedError,
    LLMUnavailableError,
    end_conversation,
    get_conversation,
    list_conversations,
    start_conversation,
    take_turn,
)
from app.services.lead.service import LeadNotFoundError
from app.services.llm.client import LLMClient, get_llm

router = APIRouter()


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": {"code": code, "message": message}})


@router.post("", response_model=ConversationOut, status_code=201)
async def post_start(payload: ConversationStart, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await start_conversation(db, payload.lead_id, payload.channel)
    except LeadNotFoundError as e:
        raise _err(404, "not_found", str(e))
    except (LeadNotQualifiableError, ConversationActiveError) as e:
        raise _err(409, "not_qualifiable" if isinstance(e, LeadNotQualifiableError) else "conversation_active", str(e))
    except GovernanceBlockedError as e:
        raise _err(423, "governance_blocked", str(e))


@router.post("/{conversation_id}/turns", response_model=TurnOut)
async def post_turn(
    conversation_id: str,
    payload: TurnIn,
    db: AsyncIOMotorDatabase = Depends(get_db),
    llm: LLMClient | None = Depends(get_llm),
):
    try:
        return await take_turn(db, llm, conversation_id, payload.text)
    except (ConversationNotFoundError, LeadNotFoundError) as e:
        raise _err(404, "not_found", str(e))
    except ConversationClosedError as e:
        raise _err(409, "conversation_closed", str(e))
    except LLMUnavailableError as e:
        raise _err(503, "llm_unavailable", str(e))


@router.post("/{conversation_id}/end", response_model=ConversationOut)
async def post_end(conversation_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await end_conversation(db, conversation_id)
    except (ConversationNotFoundError, LeadNotFoundError) as e:
        raise _err(404, "not_found", str(e))


# Declared before "/{conversation_id}" so "by-lead" isn't read as an id.
@router.get("/by-lead/{lead_id}", response_model=list[ConversationOut])
async def get_by_lead(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    return await list_conversations(db, lead_id)


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_one(conversation_id: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await get_conversation(db, conversation_id)
    except ConversationNotFoundError as e:
        raise _err(404, "not_found", str(e))
