"""The phone agent has no inventory data while qualifying, so its prompt must stop it inventing facts."""
from app.services.voice.context import ContextManager
from app.services.voice.prompts import BASE_IDENTITY, COMPLIANCE_BLOCK


def test_compliance_block_only_allows_facts_from_supplied_material():
    assert "ONLY if it appears in REFERENCE MATERIAL" in COMPLIANCE_BLOCK
    for topic in ("tenancy", "occupancy", "rental policy"):
        assert topic in COMPLIANCE_BLOCK
    assert "a human representative will confirm" in COMPLIANCE_BLOCK


def test_voice_persona_demands_short_spoken_replies():
    assert "live phone call" in BASE_IDENTITY
    assert "under 35 words" in BASE_IDENTITY


def test_context_manager_ships_both_rules_to_the_llm():
    instructions = ContextManager()._build_default_instructions("new")
    assert COMPLIANCE_BLOCK in instructions
    assert BASE_IDENTITY in instructions
