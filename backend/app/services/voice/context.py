"""Context Manager & Dynamic Prompt Architecture.
Phase 4 — Stateful, bounded, layered conversation context for the Estate360 Voice AI pipeline.
"""
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.services.voice.prompts import BASE_IDENTITY, COMPLIANCE_BLOCK, QUALIFICATION_TASK
from app.services.voice.state import (
    CORE_QUALIFICATION_SLOTS,
    ConversationState,
    QualificationSlot,
    get_exhausted_slots,
    get_missing_slots,
    question_target_for_prompt,
)


class ContextDiagnostics(BaseModel):
    """Structured diagnostic metrics for context sizing and state verification."""
    recent_turn_count: int = 0
    summary_chars: int = 0
    summary_length: int = 0
    state_chars: int = 0
    current_message_chars: int = 0
    total_context_chars: int = 0
    estimated_context_characters: int = 0
    state_fields_present: list[str] = Field(default_factory=list)
    current_goal: str = "qualification"
    current_question: str | None = None


class ConversationContext(BaseModel):
    """Explicit multi-layer representation of the LLM context."""
    system_instructions: str
    customer_facts: str
    conversation_summary: str | None = None
    qualification_state: dict[str, Any] = Field(default_factory=dict)
    question_state: str
    recent_turns: list[Any] = Field(default_factory=list)
    current_user_utterance: str
    current_goal: str
    rag_knowledge: str | None = None
    diagnostics: ContextDiagnostics = Field(default_factory=ContextDiagnostics)

    def format_system_prompt(self) -> str:
        """Assembles the complete structured system prompt from authoritative layers."""
        sections = [
            self.system_instructions,
            "=== CONTEXT PRIORITY RULES ===\n"
            "Information must be evaluated in strict priority hierarchy:\n"
            "1. COMPLIANCE & SAFETY: Never fabricate prices or violate regulatory boundaries (highest constraint).\n"
            "2. CURRENT USER MESSAGE: The user's latest instruction or correction is the immediate active intent.\n"
            "3. STRUCTURED CUSTOMER STATE: Application-verified data below is authoritative and overrides older transcript text.\n"
            "4. QUESTION STATUS: Respect answered slots; never re-ask known fields.\n"
            "5. CONVERSATION SUMMARY: Durable context across earlier conversation phases.\n"
            "6. RECENT TURNS: Short-term conversational context (subject to override by newer state).",
            f"=== AUTHORITATIVE CUSTOMER QUALIFICATION STATE ===\n{self.customer_facts}",
            f"=== QUESTION STATUS ===\n{self.question_state}",
        ]

        if self.rag_knowledge:
            sections.append(
                f"=== RELEVANT PROJECT & INVENTORY KNOWLEDGE (QDRANT VECTOR DB) ===\n"
                f"{self.rag_knowledge}\n"
                "- Ground all factual statements about amenities, floor plans, RERA, possession, and pricing strictly in this knowledge."
            )

        if self.conversation_summary:
            sections.append(f"=== CONVERSATION SUMMARY ===\n{self.conversation_summary}")

        sections.append(
            f"=== CURRENT USER MESSAGE ===\n\"{self.current_user_utterance}\""
        )

        if self.current_goal == "site_visit" or self.qualification_state.get("stage") == "Qualified":
            guidance = (
                "=== INSTRUCTIONS FOR RESPONSE (SITE VISIT BOOKING) ===\n"
                "- This is a follow-up call to book a site visit for an already QUALIFIED buyer who received our matched properties on email.\n"
                "- Speak naturally, concisely, and conversationally in 1-2 spoken sentences (under 35 words). No markdown or bullet points.\n"
                "- When the caller names a property or option (e.g. Sea Breeze, Palm Meadows, Grandeur), acknowledge it warmly and ask for their preferred day and time (e.g. this Saturday or Sunday morning).\n"
                "- When they provide a day and time, explicitly confirm: 'Wonderful! Your site visit for [Property] is confirmed for [Day/Time]. Our site manager will be ready to welcome you. Have a great day!'\n"
                "- NEVER re-qualify the lead or ask about budget, configuration, or timeline."
            )
        elif self.qualification_state.get("brochure_dispatched"):
            # Brochure closing line already delivered — only allow polite farewell now
            guidance = (
                "=== INSTRUCTIONS FOR RESPONSE (CALL CLOSING) ===\n"
                "- You have ALREADY told the customer that matched properties were sent to their email and that the site visit agent will call.\n"
                "- Do NOT repeat that message again.\n"
                "- If the caller says anything further (e.g. 'Yes', 'Thank you', 'Hello', 'Okay'), reply ONLY with a warm farewell: 'You are most welcome! Have a wonderful day!' and end the call.\n"
                "- Do NOT offer new information, re-qualify, or repeat the properties email line."
            )
        else:
            guidance = (
                "=== INSTRUCTIONS FOR RESPONSE ===\n"
                "- Speak naturally, concisely, and conversationally in 1-2 spoken sentences (under 35 words). Never use lists, bullet points, or markdown.\n"
                "- If the user expresses disinterest (e.g. 'not interested', 'stop calling', 'not looking', 'no thanks'): politely say 'Understood, thank you for your time. I will update our records so you won't be contacted again. Have a great day!' and stop.\n"
                "- If the user just greeted (e.g. 'Hello?', 'Hi'), introduce yourself warmly: 'Hello Sir or Ma'am! This is NEXUS from Estate360. We noticed your interest in Mumbai properties. Are you currently exploring or looking to purchase a home?'\n"
                "- Never ask for information already present in AUTHORITATIVE CUSTOMER QUALIFICATION STATE.\n"
                "- Acknowledge what the caller just said in a few words, repeating the value you understood (for example 'Around 1.5 crore, got it.'), then ask ONLY the first item under 'Still needed'.\n"
                "- A restatement or correction of something already known is an ANSWER: acknowledge it and move on. Never ask the same question twice in a row, and never ask about a slot marked answered.\n"
                "- Short or garbled replies ('two c r', 'two b h k', 'the first', 'about 1.5') answer the question you last asked; trust the state above for what was understood. If you truly cannot tell, ask once more in different words with an example.\n"
                "- As soon as the customer mentions their preferred location or configuration, briefly highlight our matching projects from inventory.\n"
                "- Before ending the call, say the following EXACTLY ONCE (and ONLY ONCE): 'I have shared the matching properties according to your needs on your email, and our site visit scheduling agent will call you back shortly to help you choose your preferred home and schedule your tour. Have a wonderful day!' then end politely."
            )
        sections.append(guidance)

        return "\n\n".join(sections)

    def to_messages(self) -> list[BaseMessage]:
        """Returns bounded LangChain messages for consumption by the LLM."""
        system_msg = SystemMessage(content=self.format_system_prompt())
        messages: list[BaseMessage] = [system_msg]

        # Append sanitized recent turns
        for msg in self.recent_turns:
            if isinstance(msg, BaseMessage):
                messages.append(msg)
            elif isinstance(msg, dict):
                role = msg.get("role", "user")
                content = str(msg.get("content", ""))
                if role == "assistant":
                    messages.append(AIMessage(content=content))
                elif role == "system":
                    messages.append(SystemMessage(content=content))
                else:
                    messages.append(HumanMessage(content=content))

        # Append current user utterance as the final active message
        messages.append(HumanMessage(content=self.current_user_utterance))
        return messages


class ContextManager:
    """Orchestrates bounded, stateful, and layered conversation context for LLMs."""

    def __init__(
        self,
        max_recent_turns: int = 6,
        max_summary_chars: int = 1500,
        max_history_chars: int = 2500,
        system_instructions: str | None = None,
    ):
        self.max_recent_turns = max_recent_turns
        self.max_summary_chars = max_summary_chars
        self.max_history_chars = max_history_chars
        self._static_instructions_override = system_instructions

    def _build_default_instructions(self, stage: str) -> str:
        """Assembles static base instructions from prompts.py without dynamic customer state."""
        from app.services.voice.prompts import SITE_VISIT_TASK, QUOTATION_TASK, QUALIFICATION_TASK
        
        if stage.lower() == "qualified":
            task = SITE_VISIT_TASK
        elif stage.lower() == "site_visit_completed":
            task = QUOTATION_TASK
        else:
            task = QUALIFICATION_TASK.format(max_turns=10)
            
        return "\n\n".join([
            BASE_IDENTITY,
            COMPLIANCE_BLOCK,
            task,
        ])

    def build_context(
        self,
        state: ConversationState,
        recent_messages: list[Any] | None = None,
        current_user_utterance: str = "",
    ) -> ConversationContext:
        """Constructs an explicit, bounded ConversationContext from state and message history."""
        # Layer 1: Static System Instructions
        system_instructions = self._static_instructions_override or self._build_default_instructions(state.stage.value)

        # Layer 2: Structured Customer State
        present_fields: list[str] = []
        if state.configuration:
            present_fields.append("configuration")
        if state.location:
            present_fields.append("location")
        if state.budget_min is not None or state.budget_max is not None:
            present_fields.append("budget")
        if state.timeline:
            present_fields.append("timeline")

        config_str = state.configuration or "unknown"
        loc_str = state.location or "unknown"
        budget_str = state.format_budget_display()
        timeline_str = state.timeline or "unknown"
        stage_str = getattr(state.stage, "value", str(state.stage))

        customer_facts_parts = [
            f"- Configuration: {config_str}",
            f"- Location: {loc_str}",
            f"- Budget: {budget_str}",
            f"- Timeline: {timeline_str}",
        ]
        if state.selected_property_id:
            customer_facts_parts.append(f"- Selected Property: {state.selected_property_id}")
        if state.site_visit_status:
            visit_info = f"{state.site_visit_status}"
            if state.site_visit_date or state.site_visit_time:
                slot_info = f"{state.site_visit_date or ''} {state.site_visit_time or ''}".strip()
                visit_info += f" ({slot_info})"
            customer_facts_parts.append(f"- Site Visit: {visit_info}")

        customer_facts_parts.extend([
            f"Stage: {stage_str}",
            f"Active Goal: {state.goal}",
        ])
        customer_facts = "\n".join(customer_facts_parts)

        qualification_state = {
            "configuration": state.configuration,
            "location": state.location,
            "budget_min": state.budget_min,
            "budget_max": state.budget_max,
            "timeline": state.timeline,
            "stage": stage_str,
            "goal": state.goal,
            "selected_property_id": state.selected_property_id,
            "site_visit_status": state.site_visit_status,
            "site_visit_date": state.site_visit_date,
            "site_visit_time": state.site_visit_time,
            "brochure_dispatched": state.brochure_dispatched,
        }

        # Layer 3: Question Status
        ledger = state.question_ledger
        status_lines = []
        for slot in CORE_QUALIFICATION_SLOTS:
            status_str = "answered" if ledger.is_answered(slot) else "unanswered"
            status_lines.append(f"- {slot.capitalize()}: {status_str}")

        next_target = question_target_for_prompt(state)
        missing = get_missing_slots(state)
        if next_target:
            status_lines.append(f"Current Target: {next_target}")
        elif missing:
            # Not 'all collected': these were asked several times without an answer. Say so, so the model
            # neither claims they are known nor asks a fourth time.
            status_lines.append(
                f"Current Target: none - no answer yet for {', '.join(missing)} after several tries. Do NOT ask about them again; a person will follow up."
            )
        else:
            status_lines.append("Current Target: none (all core qualification information collected)")
        still_needed = [slot for slot in missing if slot not in get_exhausted_slots(state)]
        if still_needed:
            status_lines.append(f"Still needed, in order (ask ONLY the first): {', '.join(still_needed)}")
        last_said = (state.last_assistant_response or "").strip()
        if last_said:
            status_lines.append(f'You last said: "{last_said[:220]}"')
        question_state = "\n".join(status_lines)

        # Layer 4: Conversation Summary
        summary = state.conversation_summary
        if summary and len(summary) > self.max_summary_chars:
            summary = summary[:self.max_summary_chars].rstrip() + "..."

        # Layer 5: Recent Conversation Window (bounded)
        raw_history = list(recent_messages or [])
        # If the history already ends with the current user message, exclude it from prior turns
        if raw_history:
            last_msg = raw_history[-1]
            last_content = last_msg.content if isinstance(last_msg, BaseMessage) else str(last_msg.get("content", ""))
            if last_content.strip() == current_user_utterance.strip():
                raw_history = raw_history[:-1]

        # Slice to bounded recent turn limit (O(1) memory bound)
        bounded_turns = raw_history[-self.max_recent_turns:]

        # Layer 6: Current User Utterance
        clean_utterance = current_user_utterance.strip()

        # RAG retrieval from Qdrant Vector DB
        rag_knowledge = None
        rag_query = clean_utterance
        if state.location and state.location.lower() not in clean_utterance.lower():
            rag_query = f"{clean_utterance} in {state.location}"
        elif not rag_query or len(rag_query) <= 3:
            if state.location:
                rag_query = f"Properties in {state.location}"
            elif state.configuration:
                rag_query = f"{state.configuration} homes in Mumbai"

        if rag_query and len(rag_query) >= 3:
            try:
                from app.services.knowledge.service import search_knowledge
                chunks = search_knowledge(rag_query, k=2, score_threshold=0.30)
                if not chunks and state.location:
                    chunks = search_knowledge(f"Estate360 {state.location}", k=2, score_threshold=0.30)
                if chunks:
                    rag_knowledge = "\n---\n".join(c.get("text", str(c)) for c in chunks)
            except Exception:
                pass

        # Diagnostics measurement
        summary_len = len(summary) if summary else 0
        state_len = len(customer_facts)
        msg_len = len(clean_utterance)
        history_len = sum(
            len(m.content) if isinstance(m, BaseMessage) else len(str(m.get("content", "")))
            for m in bounded_turns
        )
        total_chars = len(system_instructions) + state_len + len(question_state) + summary_len + history_len + msg_len

        diagnostics = ContextDiagnostics(
            recent_turn_count=len(bounded_turns),
            summary_chars=summary_len,
            summary_length=summary_len,
            state_chars=state_len,
            current_message_chars=msg_len,
            total_context_chars=total_chars,
            estimated_context_characters=total_chars,
            state_fields_present=present_fields,
            current_goal=state.goal,
            current_question=next_target,
        )

        return ConversationContext(
            system_instructions=system_instructions,
            customer_facts=customer_facts,
            conversation_summary=summary,
            qualification_state=qualification_state,
            question_state=question_state,
            recent_turns=bounded_turns,
            current_user_utterance=clean_utterance,
            current_goal=state.goal,
            rag_knowledge=rag_knowledge,
            diagnostics=diagnostics,
        )
