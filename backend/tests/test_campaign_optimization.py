"""Campaign Optimization Agent — every classification, score and
reallocation figure must come from the documented formula, so these tests
pin the formula down with small hand-checkable portfolios."""
from datetime import date

import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

from app.services.campaign.optimization import (
    CampaignAssessment,
    Classification,
    build_optimization_report,
    build_recommendations,
    component_score,
    score_campaigns,
)
from app.services.campaign.schemas import CampaignCreate, CampaignType, SourceType
from app.services.campaign.service import create_campaign


def _assessment(cid, name, *, leads, qualified, visit_leads, booked, budget, spend, status="active"):
    return CampaignAssessment(
        campaign_id=cid, name=name, status=status, budget=budget, actual_spend=spend,
        unspent_budget=max(0.0, budget - spend) if budget is not None else None,
        leads=leads, qualified_leads=qualified, site_visit_leads=visit_leads, bookings=booked,
        qualification_rate=qualified / leads if leads else None,
        site_visit_rate=visit_leads / qualified if qualified else None,
        booking_rate=booked / leads if leads else None,
        cost_per_qualified_lead=spend / qualified if (spend and qualified) else None,
    )


def _portfolio():
    strong = _assessment("a", "Strong", leads=20, qualified=10, visit_leads=6, booked=4, budget=40000, spend=20000)
    weak = _assessment("b", "Weak", leads=20, qualified=4, visit_leads=1, booked=0, budget=60000, spend=40000)
    middle = _assessment("c", "Middle", leads=20, qualified=7, visit_leads=3, booked=2, budget=40000, spend=28000)
    return [strong, weak, middle]


# --- component scores -------------------------------------------------------

def test_a_metric_equal_to_the_median_scores_50():
    assert component_score("qualification_rate", 0.3, 0.3) == 50.0
    assert component_score("cost_per_qualified_lead", 4000, 4000) == 50.0
    assert component_score("roi", 0.5, 0.5) == 50.0


def test_cost_per_qualified_lead_lower_is_better():
    assert component_score("cost_per_qualified_lead", 2000, 4000) == 100.0
    assert component_score("cost_per_qualified_lead", 8000, 4000) == 25.0


def test_rate_scores_are_clamped_to_0_100():
    assert component_score("booking_rate", 0.9, 0.1) == 100.0
    assert component_score("booking_rate", 0.0, 0.1) == 0.0


def test_unavailable_metric_has_no_score():
    assert component_score("roi", None, 0.2) is None
    assert component_score("roi", 0.2, None) is None


# --- classification ---------------------------------------------------------

def test_strong_weak_and_middle_campaigns_are_classified():
    portfolio = _portfolio()
    score_campaigns(portfolio)
    by_name = {a.name: a for a in portfolio}
    assert by_name["Strong"].classification == Classification.PERFORMING_WELL
    assert by_name["Weak"].classification == Classification.UNDERPERFORMING
    assert by_name["Middle"].classification == Classification.AVERAGE
    assert by_name["Weak"].efficiency_score < 40 < 60 < by_name["Strong"].efficiency_score


def test_every_classification_carries_reasons():
    portfolio = _portfolio()
    score_campaigns(portfolio)
    assert all(a.reasons for a in portfolio)
    weak = next(a for a in portfolio if a.name == "Weak")
    assert any("Booking rate" in r or "Cost per qualified lead" in r for r in weak.reasons)


def test_too_few_leads_is_insufficient_data_not_a_guess():
    portfolio = _portfolio()
    portfolio.append(_assessment("d", "Tiny", leads=2, qualified=2, visit_leads=2, booked=2, budget=10000, spend=1000))
    score_campaigns(portfolio)
    tiny = next(a for a in portfolio if a.name == "Tiny")
    assert tiny.classification == Classification.INSUFFICIENT_DATA
    assert tiny.efficiency_score is None


def test_a_single_comparable_campaign_cannot_be_judged():
    only = [_assessment("a", "Alone", leads=20, qualified=10, visit_leads=6, booked=4, budget=40000, spend=20000)]
    score_campaigns(only)
    assert only[0].classification == Classification.INSUFFICIENT_DATA


def test_spend_with_zero_leads_is_underperforming():
    portfolio = _portfolio()
    portfolio.append(_assessment("e", "Burner", leads=0, qualified=0, visit_leads=0, booked=0, budget=50000, spend=15000))
    score_campaigns(portfolio)
    burner = next(a for a in portfolio if a.name == "Burner")
    assert burner.classification == Classification.UNDERPERFORMING
    assert "no leads" in burner.reasons[0]


def test_scoring_is_deterministic():
    first, second = _portfolio(), _portfolio()
    score_campaigns(first)
    score_campaigns(second)
    assert [a.efficiency_score for a in first] == [a.efficiency_score for a in second]


# --- reallocation -----------------------------------------------------------

def test_underperformer_budget_moves_only_to_performing_well_campaigns():
    portfolio = _portfolio()
    score_campaigns(portfolio)
    recs = build_recommendations(portfolio)
    assert len(recs) == 1
    rec = recs[0]
    assert rec.from_name == "Weak"
    assert [t.name for t in rec.targets] == ["Strong"]
    assert rec.amount == sum(t.amount for t in rec.targets)


def test_reallocation_never_exceeds_half_of_unspent_budget():
    portfolio = _portfolio()
    score_campaigns(portfolio)
    weak = next(a for a in portfolio if a.name == "Weak")
    rec = build_recommendations(portfolio)[0]
    assert 0 < rec.amount <= weak.unspent_budget * 0.5


def test_recommendation_message_names_the_campaigns_and_amounts():
    portfolio = _portfolio()
    score_campaigns(portfolio)
    message = build_recommendations(portfolio)[0].message
    assert "Weak" in message and "Strong" in message and "₹" in message


def test_no_performing_well_campaign_means_no_receiver():
    portfolio = _portfolio()
    score_campaigns(portfolio)
    strong = next(a for a in portfolio if a.name == "Strong")
    strong.classification = Classification.AVERAGE  # nobody qualifies to receive funds
    rec = build_recommendations(portfolio)[0]
    assert rec.targets == [] and rec.amount == 0.0
    assert "no campaign is currently performing well" in rec.message


def test_campaign_with_nothing_unspent_gets_no_recommendation():
    portfolio = _portfolio()
    score_campaigns(portfolio)
    weak = next(a for a in portfolio if a.name == "Weak")
    weak.budget, weak.actual_spend = 40000, 40000
    assert build_recommendations(portfolio) == []


# --- end to end against the database ---------------------------------------

@pytest.fixture
def db():
    return AsyncMongoMockClient()["estate360_test"]


async def _child(db, parent_id, name):
    return await create_campaign(
        db,
        CampaignCreate(
            type=CampaignType.CHILD, parent_id=parent_id, name=name,
            source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1), budget=60000,
        ),
    )


async def _add_leads(db, campaign_id, n, qualified):
    for i in range(n):
        await db.leads.insert_one(
            {
                "_id": ObjectId(), "campaign_id": campaign_id, "name": f"L{i}",
                "customer_state": {"stage": "Qualified" if i < qualified else "New"},
            }
        )


async def test_report_is_built_from_real_lead_and_spend_records(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="P", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))
    )
    good, bad = await _child(db, parent.id, "Good"), await _child(db, parent.id, "Bad")
    await _add_leads(db, good.id, 10, qualified=8)
    await _add_leads(db, bad.id, 10, qualified=1)
    await db.campaigns.update_one({"_id": ObjectId(good.id)}, {"$set": {"actual_spend": 10000}})
    await db.campaigns.update_one({"_id": ObjectId(bad.id)}, {"$set": {"actual_spend": 30000}})

    report = await build_optimization_report(db)
    by_name = {c.name: c for c in report.campaigns}
    assert by_name["Good"].qualified_leads == 8
    assert by_name["Good"].cost_per_qualified_lead == 1250
    assert by_name["Bad"].cost_per_qualified_lead == 30000
    assert by_name["Good"].efficiency_score > by_name["Bad"].efficiency_score
    assert by_name["Bad"].classification == Classification.UNDERPERFORMING
    assert report.methodology["thresholds"]["well"] == 60.0


async def test_archived_campaigns_are_excluded_from_the_report(db):
    parent = await create_campaign(
        db, CampaignCreate(type=CampaignType.PARENT, name="P", source_type=SourceType.DIGITAL, start_date=date(2026, 1, 1))
    )
    child = await _child(db, parent.id, "Gone")
    await db.campaigns.update_one({"_id": ObjectId(child.id)}, {"$set": {"status": "archived"}})
    report = await build_optimization_report(db)
    assert report.campaigns == []
