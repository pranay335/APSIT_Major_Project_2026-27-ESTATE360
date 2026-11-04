"""Durable Conversation Memory & Summarization Service.
Phase 7 — Long-term conversational memory, incremental bounded summarization,
and cross-call context continuity for Estate360 Voice AI.
"""
import asyncio
from datetime import datetime, timezone
import logging
import re
from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.lead.dedup import normalize_phone
from app.services.voice.prompts import MEMORY_SUMMARY_PROMPT
from app.services.voice.state import ConversationState

logger = logging.getLogger("app.services.voice.memory")


class ConversationMemoryService:
    """Manages durable, bounded conversation memory and incremental summarization.

    Responsibilities:
      - Load prior memory summaries for returning leads (cross-call memory).
      - Incrementally generate bounded summaries during calls and at call completion.
      - Enforce concurrency safety with per-session locks and version counters.
      - Persist durable summaries to MongoDB (leads.customer_state.memory_summary and call_records).
      - Maintain failure isolation: LLM/Mongo failures never block or crash active calls.
    """

    def __init__(
        self,
        db: AsyncIOMotorDatabase | None = None,
        llm_client: Any = None,
        max_summary_chars: int = 1500,
        summary_interval_turns: int = 4,
    ):
        self._db = db
        self._llm_client = llm_client
        self.max_summary_chars = max_summary_chars
        self.summary_interval_turns = summary_interval_turns
        self._session_locks: dict[str, asyncio.Lock] = {}
        self._session_versions: dict[str, int] = {}

    def _get_db(self) -> AsyncIOMotorDatabase:
        if self._db is not None:
            return self._db
        from app.db.mongo import get_db
        return get_db()

    def _get_session_lock(self, session_id: str) -> asyncio.Lock:
        """Returns or creates an asyncio.Lock for the given session ID."""
        if session_id not in self._session_locks:
            self._session_locks[session_id] = asyncio.Lock()
        return self._session_locks[session_id]

    async def load_prior_memory(
        self,
        lead_id: str | None = None,
        phone: str | None = None,
    ) -> str | None:
        """Retrieves durable prior conversation summary for a returning caller from MongoDB.

        Checks lead_id first, then falls back to normalized phone number lookup.
        """
        try:
            db = self._get_db()
            lead_doc = None

            if lead_id and ObjectId.is_valid(lead_id):
                lead_doc = await db.leads.find_one({"_id": ObjectId(lead_id)})

            if not lead_doc and phone:
                try:
                    norm_phone = normalize_phone(phone)
                    lead_doc = await db.leads.find_one({"phone": norm_phone})
                except Exception as e:
                    logger.warning(f"[MemoryService] Phone normalization error for {phone}: {e}")

            if lead_doc:
                summary = lead_doc.get("customer_state", {}).get("memory_summary")
                if summary and summary.strip():
                    logger.info(f"[MemoryService] Loaded prior summary ({len(summary)} chars) for lead {lead_doc.get('_id')}")
                    return summary.strip()

            return None
        except Exception as e:
            logger.error(f"[MemoryService] Error loading prior memory: {e}")
            return None

    def build_summary_prompt(
        self,
        existing_summary: str | None,
        state: ConversationState,
        turns: list[dict[str, Any]],
        outcome: str = "in_progress",
    ) -> str:
        """Constructs the prompt for incremental summarization using MEMORY_SUMMARY_PROMPT."""
        prior_parts = []
        if existing_summary and existing_summary.strip():
            prior_parts.append(f"Prior conversation summary:\n{existing_summary.strip()}")
        else:
            prior_parts.append("No prior interaction summary.")

        if turns:
            # Use bounded recent turns to keep summarizer prompt compact
            recent_turns = turns[-6:]
            turns_text = "\n".join(
                f"{t.get('role', 'speaker').capitalize()}: {t.get('text', '').strip()}"
                for t in recent_turns
                if t.get("text")
            )
            prior_parts.append(f"Recent conversation turns:\n{turns_text}")

        prior_context = "\n\n".join(prior_parts)

        budget_display = state.format_budget_display()
        config_display = state.configuration or "Not yet captured"
        loc_display = state.location or "Not yet captured"

        prompt = MEMORY_SUMMARY_PROMPT.format(
            prior_context=prior_context,
            outcome=outcome,
            budget=budget_display,
            config=config_display,
            location=loc_display,
            objections="None noted",
        )
        return prompt

    async def generate_summary(
        self,
        existing_summary: str | None,
        state: ConversationState,
        turns: list[dict[str, Any]],
        outcome: str = "in_progress",
    ) -> str:
        """Generates an updated, bounded conversation summary using the LLM.

        Ensures:
          - Authoritative structured state is supplied.
          - Failure preserves existing summary.
          - Summary length is strictly bounded.
        """
        prompt = self.build_summary_prompt(
            existing_summary=existing_summary,
            state=state,
            turns=turns,
            outcome=outcome,
        )

        try:
            raw_text = ""
            if self._llm_client is not None:
                # Mock or injected client (used in tests)
                if hasattr(self._llm_client, "ainvoke"):
                    resp = await self._llm_client.ainvoke(prompt)
                    raw_text = resp.content if hasattr(resp, "content") else str(resp)
                elif hasattr(self._llm_client, "astream"):
                    chunks = []
                    async for ch in self._llm_client.astream(prompt):
                        chunks.append(ch.content if hasattr(ch, "content") else str(ch))
                    raw_text = "".join(chunks)
                elif callable(self._llm_client):
                    res = self._llm_client(prompt)
                    raw_text = await res if asyncio.iscoroutine(res) else str(res)
                else:
                    raw_text = str(self._llm_client)
            else:
                from app.services.voice.llm import get_llm
                client = get_llm(temperature=0.2)
                resp = await client.ainvoke(prompt)
                raw_text = resp.content if hasattr(resp, "content") else str(resp)

            # Clean output and filter reasoning tags if present
            cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
            if not cleaned:
                logger.warning("[MemoryService] LLM returned empty summary; preserving existing.")
                return existing_summary or ""

            # Enforce bounded maximum length
            if len(cleaned) > self.max_summary_chars:
                cleaned = cleaned[:self.max_summary_chars].rstrip() + "..."

            return cleaned

        except Exception as e:
            logger.error(f"[MemoryService] Summarization failed: {e}; preserving existing summary.")
            return existing_summary or ""

    async def update_session_memory(
        self,
        session_id: str,
        state: ConversationState,
        turns: list[dict[str, Any]],
        outcome: str = "in_progress",
        lead_id: str | None = None,
    ) -> str:
        """Concurrency-safe, incremental memory update.

        Uses session lock and versioning to prevent simultaneous or stale background
        jobs from corrupting memory.
        """
        # Increment version for this session
        current_version = self._session_versions.get(session_id, 0) + 1
        self._session_versions[session_id] = current_version

        lock = self._get_session_lock(session_id)
        async with lock:
            # Stale generation check: if a newer job was scheduled, discard this one
            if current_version < self._session_versions.get(session_id, 0):
                logger.info(f"[MemoryService] Discarding stale summary generation v{current_version} for {session_id}")
                return state.conversation_summary or ""

            new_summary = await self.generate_summary(
                existing_summary=state.conversation_summary,
                state=state,
                turns=turns,
                outcome=outcome,
            )

            if new_summary:
                state.conversation_summary = new_summary
                effective_lead_id = lead_id or state.lead_id
                await self.save_summary(
                    lead_id=effective_lead_id,
                    session_id=session_id,
                    summary=new_summary,
                )

            return state.conversation_summary or ""

    async def dispatch_summary_job(
        self,
        session_id: str,
        state: ConversationState,
        turns: list[dict[str, Any]],
        outcome: str = "in_progress",
        lead_id: str | None = None,
        dispatcher: Any | None = None,
    ) -> Any:
        """Dispatches an incremental summarization job through the JobDispatcher boundary."""
        from app.services.jobs.dispatcher import get_job_dispatcher
        from app.services.jobs.models import JobRequest, JobType

        current_version = self._session_versions.get(session_id, 0) + 1
        idemp_key = f"memory_summary:{session_id}:{current_version}"
        d = dispatcher or get_job_dispatcher()

        async def _memory_runner(req: JobRequest) -> dict[str, Any]:
            summary = await self.update_session_memory(
                session_id=session_id,
                state=state,
                turns=turns,
                outcome=outcome,
                lead_id=lead_id,
            )
            return {"summary": summary, "session_id": session_id, "version": current_version}

        d.register_handler(JobType.MEMORY_SUMMARY, _memory_runner)

        req = JobRequest(
            job_type=JobType.MEMORY_SUMMARY,
            payload={
                "session_id": session_id,
                "version": current_version,
                "outcome": outcome,
                "lead_id": lead_id,
            },
            idempotency_key=idemp_key,
            max_retries=2,
            session_id=session_id,
            lead_id=lead_id,
        )
        return await d.dispatch(req, execute_inline=False)

    async def save_summary(
        self,
        lead_id: str | None,
        session_id: str | None,
        summary: str,
    ) -> bool:
        """Persists the updated summary to MongoDB leads and call_records collections."""
        if not summary or not summary.strip():
            return False

        try:
            db = self._get_db()
            now = datetime.now(timezone.utc)

            # Persist to Lead document (customer_state.memory_summary)
            if lead_id and ObjectId.is_valid(lead_id):
                await db.leads.update_one(
                    {"_id": ObjectId(lead_id)},
                    {
                        "$set": {
                            "customer_state.memory_summary": summary.strip(),
                            "updated_at": now,
                        }
                    },
                )

            # Persist to CallRecord document
            if session_id:
                match = {"$or": [{"call_id": session_id}, {"stream_sid": session_id}]}
                # A record created before any state was saved has qualification_state null, and Mongo refuses
                # to set a field inside null - make it an object first (matches null or missing only).
                await db.call_records.update_one({**match, "qualification_state": None}, {"$set": {"qualification_state": {}}})
                await db.call_records.update_one(
                    match,
                    {
                        "$set": {
                            "qualification_state.conversation_summary": summary.strip(),
                            "conversation_summary": summary.strip(),
                            "updated_at": now,
                        }
                    },
                )

            return True
        except Exception as e:
            logger.error(f"[MemoryService] Error saving summary to database: {e}")
            return False

    def cleanup_session(self, session_id: str) -> None:
        """Removes in-memory locks and version counters for a terminated session."""
        self._session_locks.pop(session_id, None)
        self._session_versions.pop(session_id, None)


_memory_singleton: ConversationMemoryService | None = None


def get_conversation_memory(
    db: AsyncIOMotorDatabase | None = None,
    llm_client: Any = None,
    max_summary_chars: int = 1500,
    summary_interval_turns: int = 4,
) -> ConversationMemoryService:
    """Returns a ConversationMemoryService instance."""
    global _memory_singleton
    if db is not None or llm_client is not None:
        return ConversationMemoryService(
            db=db,
            llm_client=llm_client,
            max_summary_chars=max_summary_chars,
            summary_interval_turns=summary_interval_turns,
        )
    if _memory_singleton is None:
        _memory_singleton = ConversationMemoryService(
            max_summary_chars=max_summary_chars,
            summary_interval_turns=summary_interval_turns,
        )
    return _memory_singleton
