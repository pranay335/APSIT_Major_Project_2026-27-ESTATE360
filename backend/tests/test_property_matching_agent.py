"""Property Matching Agent — Agent_Architecture_V1.md §2, FR-INV-006.
Deterministic structured-attribute matching over PropertyUnit records,
against an in-memory Mongo double.
"""
from datetime import date

import pytest
from mongomock_motor import AsyncMongoMockClient

from app.services.agent_runtime.matching import find_matching_units, has_any_preference
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign
from app.services.knowledge.schemas import (
    AvailabilityStatus,
    Configuration,
    PropertyProjectCreate,
    PropertyUnitCreate,
)
from app.services.knowledge.service import create_project, create_unit
from app.services.lead.schemas import LeadCreate, PreferencesUpdate
from app.services.lead.service import create_lead, get_lead, update_preferences


@pytest.fixture
def db():
    client = AsyncMongoMockClient()
    return client["estate360_test"]


async def _make_lead_doc(db, **pref_kwargs):
    parent = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.PARENT, name="Digital Media", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    child = await create_campaign(
        db,
        CampaignCreate(type=CampaignType.CHILD, parent_id=parent.id, name="Instagram Ads", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1)),
    )
    lead = await create_lead(db, LeadCreate(name="Ravi Sharma", phone="9876543210", campaign_id=child.id, channel="webform"))
    if pref_kwargs:
        await update_preferences(db, lead.id, PreferencesUpdate(**pref_kwargs))
    return await get_lead(db, lead.id)


async def _make_project(db, name="Estate360 Heights", location="Thane West"):
    return await create_project(
        db, PropertyProjectCreate(name=name, location=location, rera_registration_number="P51700012345")
    )


async def test_has_any_preference_is_false_for_a_fresh_lead(db):
    lead_doc = await _make_lead_doc(db)
    assert has_any_preference(lead_doc) is False


async def test_no_preferences_returns_no_matches_not_a_guess(db):
    """Matching without any stated preference would be fabricated
    relevance — must return [], not an arbitrary top-3."""
    lead_doc = await _make_lead_doc(db)
    project = await _make_project(db)
    await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
    )

    matches = await find_matching_units(db, lead_doc)
    assert matches == []


async def test_matches_rank_configuration_and_budget_fit_above_partial_match(db):
    project = await _make_project(db)
    exact_match = await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
    )
    wrong_config = await create_unit(
        db, PropertyUnitCreate(project_id=project.id, unit_number="A-102", carpet_area=900, configuration=Configuration.THREE_BHK, base_price=7800000)
    )
    lead_doc = await _make_lead_doc(db, budget_min=6000000, budget_max=8500000, configuration_preference=Configuration.TWO_BHK, location_preference="Thane")

    matches = await find_matching_units(db, lead_doc)

    assert len(matches) == 2
    assert matches[0].unit_id == exact_match.id
    assert matches[0].match_score > next(m.match_score for m in matches if m.unit_id == wrong_config.id)


async def test_unavailable_units_are_never_matched(db):
    project = await _make_project(db)
    await create_unit(
        db,
        PropertyUnitCreate(
            project_id=project.id, unit_number="A-101", carpet_area=650, configuration=Configuration.TWO_BHK,
            base_price=7500000, availability_status=AvailabilityStatus.BOOKED,
        ),
    )
    lead_doc = await _make_lead_doc(db, configuration_preference=Configuration.TWO_BHK)

    matches = await find_matching_units(db, lead_doc)
    assert matches == []


async def test_matches_respect_the_limit(db):
    project = await _make_project(db)
    for i in range(5):
        await create_unit(
            db, PropertyUnitCreate(project_id=project.id, unit_number=f"A-{i}", carpet_area=650, configuration=Configuration.TWO_BHK, base_price=7500000)
        )
    lead_doc = await _make_lead_doc(db, configuration_preference=Configuration.TWO_BHK)

    matches = await find_matching_units(db, lead_doc, limit=3)
    assert len(matches) == 3
