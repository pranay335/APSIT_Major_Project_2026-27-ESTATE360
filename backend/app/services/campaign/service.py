"""Campaign Service — Database_Design_V1.md §4.1, SRS FR-CAM-001/002/003/006.

Production-grade Campaign Management + Marketing Attribution:
hierarchy, lifecycle, editing with historical-attribution safety, funnel/
channel analytics with safe division, and deterministic UTM mapping.
"""
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.campaign.schemas import (
    ALLOWED_STATUS_TRANSITIONS,
    CRITICAL_FIELDS_REQUIRING_REAPPROVAL,
    AcquisitionBreakdown,
    AcquisitionSourceBreakdown,
    CampaignCreate,
    CampaignHealth,
    CampaignHealthStatus,
    CampaignIntelligence,
    CampaignOut,
    CampaignPerformance,
    CampaignStatus,
    CampaignTimeline,
    CampaignType,
    CampaignUpdate,
    ChannelPerformance,
    CrossChannelAttribution,
    CrossChannelJourney,
    DataQualityIssue,
    Funnel,
    FunnelHealth,
    FunnelStage,
    IntelligenceInsight,
    LeadAttribution,
    SourceType,
    TargetMetric,
    TargetProgress,
    TargetStatus,
    TimelineEvent,
    TouchDistributionRow,
    UtmMappingResult,
    _validate_attribution_matches_source_type,
)
from app.services.lead.lifecycle import BOOKED_STAGES, QUALIFIED_OR_BEYOND
from app.services.governance.audit_log import write_entry as write_governance_entry
from app.services.governance.schemas import ActionType, Decision


class InvalidStatusTransitionError(ValueError):
    """Raised when a requested status change isn't a valid lifecycle
    transition (spec §5/Feature 7) — e.g. Draft -> Active directly without
    going through the approval workflow."""


class ApprovalRequiredError(ValueError):
    """Raised when an action is only valid in a specific approval state —
    e.g. approving a campaign that isn't Pending Approval (Feature 14: a
    campaign must not activate merely because an API call asked it to)."""


class ParentNotApprovedError(ValueError):
    """Raised when a Child Campaign tries to enter the approval workflow
    (Draft -> Pending Approval) before its Parent Campaign has itself been
    approved. A Child's governance status is meaningless while the overall
    initiative it belongs to hasn't been signed off — the Child must wait."""


class SpendExceedsBudgetError(ValueError):
    """Raised when an edit would leave a campaign's actual spend negative,
    recorded without any allocated budget, or greater than that budget."""


def _status_of(doc: dict) -> CampaignStatus:
    """Older seeded campaigns have no stored `status`; like `to_out` and the
    child listing, treat a missing status as Draft instead of crashing."""
    return CampaignStatus(doc.get("status", CampaignStatus.DRAFT.value))


def _validate_spend_within_budget(budget: float | None, spend: float | None) -> None:
    """Invariant: 0 <= actual_spend <= budget. Checked on every edit that
    touches either value, so lowering a budget below what has already been
    spent is rejected the same way as overspending."""
    if spend is None:
        return
    if spend < 0:
        raise SpendExceedsBudgetError("Actual spend cannot be negative.")
    if budget is None:
        raise SpendExceedsBudgetError("No budget is allocated to this campaign, so spend can't be recorded yet.")
    if spend > budget:
        raise SpendExceedsBudgetError(
            f"Actual spend (₹{spend:,.0f}) cannot be greater than the allocated budget (₹{budget:,.0f})."
        )


def _safe_div(numerator: float | None, denominator: float | None) -> float | None:
    """Never returns NaN/Infinity (spec §13/§32 Rule 6) — None means
    'not meaningful right now', which the frontend renders as '—'."""
    if not numerator and numerator != 0:
        return None
    if not denominator:
        return None
    return numerator / denominator


def _safe_pct(numerator: float | None, denominator: float | None) -> float | None:
    """Same as _safe_div but expressed as a 0-100 percentage, used by the
    funnel/target-progress endpoints (kept distinct from the 0-1 fraction
    `qualification_rate` on CampaignPerformance for backward compatibility
    with the existing frontend contract there)."""
    ratio = _safe_div(numerator, denominator)
    return ratio * 100 if ratio is not None else None


async def _assert_parent_approved_for_submission(db: AsyncIOMotorDatabase, doc: dict) -> None:
    """A Child Campaign cannot enter the approval workflow until its Parent
    has gone through — and passed — approval first. `approved_by` being set
    is the unambiguous signal that the Parent was approved at some point;
    once set it is never cleared by a later status change (the transition map
    has no path from Approved back to Rejected), so this stays correct even
    if the Parent has since moved on to Active/Paused/etc. (The one way it is
    cleared is editing a critical field, which reverts the Parent to Draft —
    and a Child shouldn't be submitted under a Parent that must be re-approved.)"""
    if doc["type"] != CampaignType.CHILD.value or not doc.get("parent_id"):
        return
    parent = await get_campaign(db, doc["parent_id"])
    if parent is None or not parent.get("approved_by"):
        raise ParentNotApprovedError(
            "This Child Campaign's Parent Campaign has not been approved yet — "
            "get the Parent approved before submitting this Child for approval."
        )


async def _cascade_archive_children(db: AsyncIOMotorDatabase, parent_id: str, actor: str) -> None:
    """Business rule: rejecting a Parent Campaign automatically archives
    every one of its Child Campaigns, whatever each child's current status —
    a rejected initiative has no live channels underneath it. This bypasses
    ALLOWED_STATUS_TRANSITIONS (Archived is otherwise only reachable from
    Paused/Completed) because it's a system-forced cascade, not a requested
    lifecycle step; Archived stays terminal afterwards."""
    now = datetime.now(timezone.utc)
    for child in await get_children(db, parent_id):
        previous = child.get("status", CampaignStatus.DRAFT.value)
        if previous == CampaignStatus.ARCHIVED.value:
            continue
        await db.campaigns.update_one(
            {"_id": child["_id"]},
            {"$set": {"status": CampaignStatus.ARCHIVED.value, "updated_at": now}},
        )
        await write_governance_entry(
            db, action_type=ActionType.CAMPAIGN_STATUS_CHANGE.value, proposed_by=actor,
            decision=Decision.ALLOWED, rules_checked=[], human_approval_required=False,
            subject_campaign_id=str(child["_id"]),
            approval_decision=f"{previous} -> archived (parent campaign rejected)",
        )


async def create_campaign(db: AsyncIOMotorDatabase, payload: CampaignCreate, created_by: str | None = None) -> CampaignOut:
    if payload.type == CampaignType.CHILD:
        parent = await get_campaign(db, payload.parent_id)
        if parent is None or parent["type"] != CampaignType.PARENT.value:
            raise ValueError(f"parent_id {payload.parent_id} does not reference an existing Parent Campaign")

    now = datetime.now(timezone.utc)
    doc = {
        "type": payload.type.value,
        "parent_id": payload.parent_id,
        "name": payload.name,
        "description": payload.description,
        "status": CampaignStatus.DRAFT.value,
        "source_type": payload.source_type.value,
        "channel": payload.channel,
        "source": payload.source,
        "medium": payload.medium,
        "project_id": payload.project_id,
        "project_name": payload.project_name,
        "start_date": payload.start_date.isoformat(),
        "end_date": payload.end_date.isoformat() if payload.end_date else None,
        "budget": payload.budget,
        "actual_spend": None,
        "expected_leads_target": payload.expected_leads_target,
        "expected_qualified_leads": payload.expected_qualified_leads,
        "expected_site_visits": payload.expected_site_visits,
        "expected_bookings": payload.expected_bookings,
        "expected_revenue": payload.expected_revenue,
        "campaign_owner": payload.campaign_owner,
        "created_by": created_by,
        "utm_source": payload.utm_source,
        "utm_medium": payload.utm_medium,
        "utm_campaign": payload.utm_campaign,
        "utm_content": payload.utm_content,
        "utm_term": payload.utm_term,
        "portal_listing_id": payload.portal_listing_id,
        "portal_campaign_id": payload.portal_campaign_id,
        "offline_location": payload.offline_location,
        "offline_reference": payload.offline_reference,
        "event_name": payload.event_name,
        "event_date": payload.event_date.isoformat() if payload.event_date else None,
        "hoarding_code": payload.hoarding_code,
        "referrer_id": payload.referrer_id,
        "referral_code": payload.referral_code,
        "referral_type": payload.referral_type,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.campaigns.insert_one(doc)
    doc["_id"] = result.inserted_id
    return to_out(doc)


async def get_campaign(db: AsyncIOMotorDatabase, campaign_id: str) -> dict | None:
    try:
        oid = ObjectId(campaign_id)
    except InvalidId:
        return None
    return await db.campaigns.find_one({"_id": oid})


async def campaign_exists(db: AsyncIOMotorDatabase, campaign_id: str) -> bool:
    """Used by Lead creation (FR-CAM-003) to validate campaign_id before
    accepting a new Lead/Pre-Lead."""
    doc = await get_campaign(db, campaign_id)
    return doc is not None


async def list_campaigns(
    db: AsyncIOMotorDatabase,
    *,
    campaign_type: str | None = None,
    parent_id: str | None = None,
    status: str | None = None,
    project_id: str | None = None,
    channel: str | None = None,
    source: str | None = None,
) -> list[dict]:
    query: dict = {}
    if campaign_type:
        query["type"] = campaign_type
    if parent_id:
        query["parent_id"] = parent_id
    if status:
        query["status"] = status
    if project_id:
        query["project_id"] = project_id
    if channel:
        query["channel"] = channel
    if source:
        query["source"] = source
    cursor = db.campaigns.find(query)
    return [doc async for doc in cursor]


async def update_campaign(db: AsyncIOMotorDatabase, campaign_id: str, payload: CampaignUpdate) -> dict | None:
    """PATCH /campaigns/{id}. Only non-identity fields are editable
    (schema-enforced — `type`/`parent_id`/`source_type` are not part of
    CampaignUpdate) so historical Lead/Pre-Lead attribution recorded
    against this campaign_id is never silently reinterpreted (spec §19,
    §32 Rule 3).

    Feature 7: editing a critical field (budget, channel, dates, targets,
    ...) on a Campaign that has already been Approved/Scheduled/Active
    invalidates that approval — it reverts to Draft and clears approval
    metadata rather than silently keeping stale sign-off."""
    doc = await get_campaign(db, campaign_id)
    if doc is None:
        return None

    updates = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if "end_date" in updates:
        updates["end_date"] = updates["end_date"].isoformat()
    if "event_date" in updates:
        updates["event_date"] = updates["event_date"].isoformat()
    if not updates:
        return doc

    # Attribution fields must match the campaign's own (immutable) source_type
    # — same rule CampaignCreate enforces, re-applied here since source_type
    # itself isn't part of CampaignUpdate (spec §9: reject a Property Portal
    # campaign silently accepting Digital UTM attribution on edit too).
    _validate_attribution_matches_source_type(SourceType(doc["source_type"]), updates)

    if "budget" in updates or "actual_spend" in updates:
        _validate_spend_within_budget(
            updates.get("budget", doc.get("budget")),
            updates.get("actual_spend", doc.get("actual_spend")),
        )

    touches_critical_field = bool(set(updates) & CRITICAL_FIELDS_REQUIRING_REAPPROVAL)
    current_status = _status_of(doc)
    reapproval_triggered = touches_critical_field and current_status in {
        CampaignStatus.APPROVED, CampaignStatus.SCHEDULED, CampaignStatus.ACTIVE, CampaignStatus.PAUSED,
    }
    if reapproval_triggered:
        updates["status"] = CampaignStatus.DRAFT.value
        updates["approved_by"] = None
        updates["approved_at"] = None
        updates["approval_comment"] = None
        updates["submitted_by"] = None
        updates["submitted_at"] = None

    updates["updated_at"] = datetime.now(timezone.utc)
    await db.campaigns.update_one({"_id": doc["_id"]}, {"$set": updates})
    updated = await get_campaign(db, campaign_id)

    if reapproval_triggered:
        await write_governance_entry(
            db, action_type=ActionType.CAMPAIGN_STATUS_CHANGE.value, proposed_by="system",
            decision=Decision.ESCALATED, rules_checked=[], human_approval_required=True,
            subject_campaign_id=campaign_id,
            approval_decision=f"Reverted to Draft — critical field(s) changed after approval: {sorted(set(updates) & CRITICAL_FIELDS_REQUIRING_REAPPROVAL)}",
        )
    return updated


async def transition_status(db: AsyncIOMotorDatabase, campaign_id: str, new_status: CampaignStatus) -> dict:
    """Validated lifecycle transition (spec §5/Feature 7/14). Scheduled and
    Active are unreachable except via Approved — enforced here in the
    backend, not just withheld by frontend buttons, since a governed CRM
    must not let a raw API call skip approval."""
    doc = await get_campaign(db, campaign_id)
    if doc is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")

    current = _status_of(doc)
    if new_status == current:
        return doc
    if new_status not in ALLOWED_STATUS_TRANSITIONS[current]:
        raise InvalidStatusTransitionError(
            f"Cannot transition Campaign from {current.value!r} to {new_status.value!r}"
        )
    # Scheduled/Active are unreachable from Draft/Rejected/Pending Approval
    # by the transition map itself (only Approved allows them) — the map is
    # the actual enforcement point for "no activation without approval"
    # (Feature 14), verified by test_scheduled_also_requires_approval etc.
    if new_status == CampaignStatus.PENDING_APPROVAL:
        await _assert_parent_approved_for_submission(db, doc)

    now = datetime.now(timezone.utc)
    await db.campaigns.update_one(
        {"_id": doc["_id"]}, {"$set": {"status": new_status.value, "updated_at": now}}
    )
    doc["status"] = new_status.value
    doc["updated_at"] = now

    await write_governance_entry(
        db, action_type=ActionType.CAMPAIGN_STATUS_CHANGE.value, proposed_by="system",
        decision=Decision.ALLOWED, rules_checked=[], human_approval_required=False,
        subject_campaign_id=campaign_id,
        approval_decision=f"{current.value} -> {new_status.value}",
    )
    return doc


async def submit_for_approval(db: AsyncIOMotorDatabase, campaign_id: str, actor: str) -> dict:
    """Feature 7 — Draft -> Pending Approval. A Child Campaign cannot skip
    straight to Active without this explicit governed step."""
    doc = await get_campaign(db, campaign_id)
    if doc is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")
    current = _status_of(doc)
    if CampaignStatus.PENDING_APPROVAL not in ALLOWED_STATUS_TRANSITIONS[current]:
        raise InvalidStatusTransitionError(f"Cannot submit for approval from status {current.value!r}")
    await _assert_parent_approved_for_submission(db, doc)

    now = datetime.now(timezone.utc)
    await db.campaigns.update_one(
        {"_id": doc["_id"]},
        {"$set": {"status": CampaignStatus.PENDING_APPROVAL.value, "submitted_by": actor, "submitted_at": now, "updated_at": now}},
    )
    await write_governance_entry(
        db, action_type=ActionType.CAMPAIGN_STATUS_CHANGE.value, proposed_by=actor,
        decision=Decision.ESCALATED, rules_checked=[], human_approval_required=True,
        subject_campaign_id=campaign_id, approval_decision="Submitted for approval",
    )
    return await get_campaign(db, campaign_id)


async def approve_campaign(db: AsyncIOMotorDatabase, campaign_id: str, actor: str, comment: str | None) -> dict:
    """Feature 7/14 — explicit governed approval. Only valid from Pending
    Approval; does not itself activate the campaign (a separate, still-
    validated status transition to Scheduled/Active is required after)."""
    doc = await get_campaign(db, campaign_id)
    if doc is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")
    if _status_of(doc) != CampaignStatus.PENDING_APPROVAL:
        raise ApprovalRequiredError("Only a campaign Pending Approval can be approved")

    now = datetime.now(timezone.utc)
    await db.campaigns.update_one(
        {"_id": doc["_id"]},
        {"$set": {
            "status": CampaignStatus.APPROVED.value, "approved_by": actor, "approved_at": now,
            "approval_comment": comment, "updated_at": now,
        }},
    )
    await write_governance_entry(
        db, action_type=ActionType.CAMPAIGN_STATUS_CHANGE.value, proposed_by=actor,
        decision=Decision.ALLOWED, rules_checked=[], human_approval_required=False,
        subject_campaign_id=campaign_id, approver_id=actor, approval_decision="Approved",
    )
    return await get_campaign(db, campaign_id)


async def reject_campaign(db: AsyncIOMotorDatabase, campaign_id: str, actor: str, comment: str | None) -> dict:
    """Feature 7 — rejection with a required-in-spirit reason/comment.
    A rejected campaign cannot activate; it must return to Draft (via the
    allowed Rejected -> Draft transition) before it can be resubmitted."""
    doc = await get_campaign(db, campaign_id)
    if doc is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")
    if _status_of(doc) != CampaignStatus.PENDING_APPROVAL:
        raise ApprovalRequiredError("Only a campaign Pending Approval can be rejected")

    now = datetime.now(timezone.utc)
    await db.campaigns.update_one(
        {"_id": doc["_id"]},
        {"$set": {
            "status": CampaignStatus.REJECTED.value, "rejected_by": actor, "rejected_at": now,
            "approval_comment": comment, "updated_at": now,
        }},
    )
    await write_governance_entry(
        db, action_type=ActionType.CAMPAIGN_STATUS_CHANGE.value, proposed_by=actor,
        decision=Decision.BLOCKED, rules_checked=[], human_approval_required=False,
        subject_campaign_id=campaign_id, approver_id=actor, approval_decision=f"Rejected: {comment or 'no reason given'}",
    )
    if doc["type"] == CampaignType.PARENT.value:
        await _cascade_archive_children(db, campaign_id, actor)
    return await get_campaign(db, campaign_id)


async def _resolve_campaign_ids(db: AsyncIOMotorDatabase, campaign_id: str) -> tuple[list[str], list[dict]]:
    """A Parent Campaign has no Leads of its own — Leads only ever
    attribute to a Child Campaign's campaign_id — so every rollup query
    for a Parent must expand to its children's ids. Because each Lead has
    exactly one campaign_id, summing counts across a parent's disjoint set
    of child ids can never double-count a Lead (Feature 3's "avoid double
    counting" requirement)."""
    children = await db.campaigns.find({"parent_id": campaign_id}).to_list(length=None)
    campaign_ids = [campaign_id] + [str(c["_id"]) for c in children]
    return campaign_ids, children


async def get_campaign_performance(db: AsyncIOMotorDatabase, campaign_id: str) -> CampaignPerformance:
    """FR-CAM-006 — leads, pre-leads, qualification, funnel, and cost
    metrics for a single Campaign (Parent or Child). Site Visit/Booking/
    Revenue are real fields but read as 0/None until those modules exist
    (spec §12/§27: never fabricate missing data)."""
    campaign_ids = [campaign_id]
    children = await db.campaigns.find({"parent_id": campaign_id}).to_list(length=None)
    if children:
        # Parent Campaign: aggregate across all Child Campaigns too, since
        # Leads are only ever attributed to a Child Campaign's campaign_id.
        campaign_ids.extend(str(c["_id"]) for c in children)

    match_query = {"campaign_id": {"$in": campaign_ids}}
    leads_generated = await db.leads.count_documents(match_query)
    pre_leads = await db.pre_leads.count_documents(match_query)

    qualified_or_beyond = {"customer_state.stage": {"$in": sorted(QUALIFIED_OR_BEYOND)}}
    qualified_count = await db.leads.count_documents({**match_query, **qualified_or_beyond})
    # Kept as a 0-1 fraction (not *100) — matches the original contract that
    # the existing frontend and tests already multiply by 100 themselves.
    qualification_rate = _safe_div(qualified_count, leads_generated)

    booked_count = await db.leads.count_documents(
        {**match_query, "customer_state.stage": {"$in": sorted(BOOKED_STAGES)}}
    )

    # Distinct leads of this campaign that have had a site visit booked — a lead
    # that went on to book is still a lead that visited.
    lead_ids = [l["_id"] for l in await db.leads.find(match_query, {"_id": 1}).to_list(length=None)]
    site_visit_count = len(await db.site_visits.distinct("lead_id", {"lead_id": {"$in": lead_ids}})) if lead_ids else 0

    campaign = await get_campaign(db, campaign_id)
    budget = campaign.get("budget") if campaign else None
    actual_spend = campaign.get("actual_spend") if campaign else None
    if children:
        # Parent's budget/spend is the sum of its own (if any) + children's.
        # A campaign with budget=None contributes nothing (not 0) unless at
        # least one sibling has a real value — otherwise the whole rollup
        # stays "unavailable" rather than silently becoming ₹0.
        child_budgets = [c.get("budget") for c in children if c.get("budget") is not None]
        child_spends = [c.get("actual_spend") for c in children if c.get("actual_spend") is not None]
        own_budget = [budget] if budget is not None else []
        own_spend = [actual_spend] if actual_spend is not None else []
        budget = sum(own_budget + child_budgets) if (own_budget or child_budgets) else None
        actual_spend = sum(own_spend + child_spends) if (own_spend or child_spends) else None

    # IMPORTANT (spec Feature 1 / "Data Consistency Rule"): budget and
    # actual_spend are different concepts. Cost metrics must be computed
    # from actual_spend ONLY — never silently fall back to budget, since
    # budget is a plan, not what was actually spent.
    cost_per_lead = _safe_div(actual_spend, leads_generated)
    cost_per_qualified_lead = _safe_div(actual_spend, qualified_count)
    cost_per_booking = _safe_div(actual_spend, booked_count)

    return CampaignPerformance(
        campaign_id=campaign_id,
        leads_generated=leads_generated,
        unique_leads=leads_generated,
        pre_leads=pre_leads,
        qualified_leads=qualified_count,
        qualification_rate=qualification_rate,
        site_visits=site_visit_count,
        site_visit_conversion_rate=None,
        bookings=booked_count,
        booking_conversion_rate=None,  # needs real Site Visit count as denominator
        revenue=None,  # populated once Booking/Deal revenue records exist
        budget=budget,
        actual_spend=actual_spend,
        cost_per_lead=cost_per_lead,
        cost_per_qualified_lead=cost_per_qualified_lead,
        cost_per_site_visit=None,  # needs real Site Visit count — never derived from budget
        cost_per_booking=cost_per_booking,
        roi=None,  # needs real revenue — never fabricated
    )


async def get_channel_performance(db: AsyncIOMotorDatabase, parent_id: str) -> list[ChannelPerformance]:
    """Spec §15 — for a Parent Campaign, compare each Child Campaign's
    performance side by side."""
    children = await db.campaigns.find({"parent_id": parent_id}).to_list(length=None)
    rows = []
    for child in children:
        child_id = str(child["_id"])
        perf = await get_campaign_performance(db, child_id)
        rows.append(
            ChannelPerformance(
                campaign_id=child_id,
                name=child["name"],
                channel=child.get("channel"),
                source=child.get("source"),
                status=CampaignStatus(child.get("status", CampaignStatus.DRAFT.value)),
                performance=perf,
            )
        )
    return rows


async def get_children(db: AsyncIOMotorDatabase, parent_id: str) -> list[dict]:
    return await db.campaigns.find({"parent_id": parent_id}).to_list(length=None)


async def map_utm(db: AsyncIOMotorDatabase, *, utm_campaign: str | None, utm_source: str | None) -> UtmMappingResult:
    """Spec §10 — deterministic UTM -> Campaign mapping. Matches a Child
    Campaign whose own utm_campaign field equals the inbound utm_campaign.
    No match => matched=False with the raw values retained by the caller;
    never fabricates a campaign."""
    if not utm_campaign:
        return UtmMappingResult(matched=False, reason="No utm_campaign supplied")

    query: dict = {"utm_campaign": utm_campaign, "type": CampaignType.CHILD.value}
    if utm_source:
        query["utm_source"] = utm_source
    doc = await db.campaigns.find_one(query)
    if doc is None:
        # Retry without utm_source in case only utm_campaign was configured.
        doc = await db.campaigns.find_one({"utm_campaign": utm_campaign, "type": CampaignType.CHILD.value})
    if doc is None:
        return UtmMappingResult(
            matched=False, reason=f"No Child Campaign configured with utm_campaign={utm_campaign!r}"
        )
    return UtmMappingResult(
        matched=True, campaign_id=str(doc["_id"]), campaign_name=doc["name"],
        reason="Matched on utm_campaign",
    )


def _target_metric(label: str, actual: int | float | None, target: int | float | None) -> TargetMetric:
    """Feature 1 — deterministic target-vs-actual with a capped progress
    bar but an uncapped actual number, and a status label that is never a
    subjective 'successful' judgement."""
    if target is None:
        return TargetMetric(label=label, actual=actual, target=None, progress_pct=None, status=TargetStatus.NOT_SET)

    actual_value = actual or 0
    progress = _safe_pct(actual_value, target)
    capped_progress = min(progress, 100) if progress is not None else None

    if actual_value >= target:
        status = TargetStatus.TARGET_ACHIEVED
    elif progress is not None and progress >= 70:
        status = TargetStatus.ON_TRACK
    else:
        status = TargetStatus.BEHIND_TARGET

    return TargetMetric(label=label, actual=actual, target=target, progress_pct=capped_progress, status=status)


async def get_target_progress(db: AsyncIOMotorDatabase, campaign_id: str) -> TargetProgress:
    """Feature 1 — Target vs Actual for Leads/Qualified/Site Visits/
    Bookings/Revenue. Revenue only ever shows real actual revenue (None
    today, since no Booking/Deal module exists) against its target."""
    campaign = await get_campaign(db, campaign_id)
    if campaign is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")
    perf = await get_campaign_performance(db, campaign_id)

    return TargetProgress(
        campaign_id=campaign_id,
        leads=_target_metric("Leads", perf.leads_generated, campaign.get("expected_leads_target")),
        qualified=_target_metric("Qualified", perf.qualified_leads, campaign.get("expected_qualified_leads")),
        site_visits=_target_metric("Site Visits", perf.site_visits, campaign.get("expected_site_visits")),
        bookings=_target_metric("Bookings", perf.bookings, campaign.get("expected_bookings")),
        revenue=_target_metric("Revenue", perf.revenue, campaign.get("expected_revenue")),
    )


async def get_campaign_health(db: AsyncIOMotorDatabase, campaign_id: str) -> CampaignHealth:
    """Data-driven replacement for a hardcoded 'On Track' label. Rolls up
    the same TargetMetric statuses shown in Targets & Progress, so the
    header can never contradict that section (spec issue: header said
    'On Track' while Targets & Progress said 'Behind Target')."""
    campaign = await get_campaign(db, campaign_id)
    if campaign is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")
    progress = await get_target_progress(db, campaign_id)

    metrics = [progress.leads, progress.qualified, progress.site_visits, progress.bookings, progress.revenue]
    set_metrics = [m for m in metrics if m.status != TargetStatus.NOT_SET]

    time_elapsed_pct = None
    start_date = campaign.get("start_date")
    end_date = campaign.get("end_date")
    if start_date and end_date:
        start = datetime.fromisoformat(start_date) if isinstance(start_date, str) else start_date
        end = datetime.fromisoformat(end_date) if isinstance(end_date, str) else end_date
        now = datetime.now(timezone.utc)
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        total_seconds = (end - start).total_seconds()
        if total_seconds > 0:
            elapsed_seconds = (now - start).total_seconds()
            time_elapsed_pct = max(0.0, min(100.0, (elapsed_seconds / total_seconds) * 100))

    if not set_metrics:
        health = CampaignHealthStatus.NO_TARGET_SET
    elif any(m.status == TargetStatus.TARGET_ACHIEVED for m in set_metrics) and all(
        m.status in (TargetStatus.TARGET_ACHIEVED, TargetStatus.ON_TRACK) for m in set_metrics
    ):
        health = CampaignHealthStatus.AHEAD_OF_TARGET
    elif all(m.status == TargetStatus.ON_TRACK or m.status == TargetStatus.TARGET_ACHIEVED for m in set_metrics):
        health = CampaignHealthStatus.ON_TRACK
    elif time_elapsed_pct is not None and time_elapsed_pct >= 75 and any(
        m.status == TargetStatus.BEHIND_TARGET for m in set_metrics
    ):
        health = CampaignHealthStatus.AT_RISK
    else:
        health = CampaignHealthStatus.BEHIND_TARGET

    return CampaignHealth(campaign_id=campaign_id, status=health, time_elapsed_pct=time_elapsed_pct)


async def get_funnel(db: AsyncIOMotorDatabase, campaign_id: str) -> Funnel:
    """Feature 4 — Leads -> Qualified -> Site Visits -> Bookings, with
    stage-to-stage and stage-to-leads conversion percentages. A zero
    denominator renders as None (frontend shows "—"), never a misleading 0%."""
    if await get_campaign(db, campaign_id) is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")
    perf = await get_campaign_performance(db, campaign_id)

    raw_stages = [
        ("Leads", perf.leads_generated),
        ("Qualified", perf.qualified_leads),
        ("Site Visits", perf.site_visits),
        ("Bookings", perf.bookings),
    ]
    stages = []
    for i, (label, count) in enumerate(raw_stages):
        prev_count = raw_stages[i - 1][1] if i > 0 else None
        stages.append(FunnelStage(
            label=label,
            count=count,
            conversion_from_previous=_safe_pct(count, prev_count) if i > 0 else None,
            conversion_from_leads=_safe_pct(count, perf.leads_generated) if i > 0 else None,
        ))
    return Funnel(campaign_id=campaign_id, stages=stages)


async def get_funnel_health(db: AsyncIOMotorDatabase, campaign_id: str) -> FunnelHealth:
    """Feature 5 — deterministic anomaly detection. States WHAT is
    inconsistent, never WHY (no fabricated explanations)."""
    campaign = await get_campaign(db, campaign_id)
    if campaign is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")
    perf = await get_campaign_performance(db, campaign_id)

    issues: list[DataQualityIssue] = []
    if perf.qualified_leads > perf.leads_generated:
        issues.append(DataQualityIssue(
            code="qualified_exceeds_leads", severity="warning",
            message=f"Qualified leads ({perf.qualified_leads}) exceed total leads ({perf.leads_generated}).",
        ))
    if perf.site_visits > perf.qualified_leads:
        issues.append(DataQualityIssue(
            code="site_visits_exceed_qualified", severity="warning",
            message=f"Site visits ({perf.site_visits}) exceed qualified leads ({perf.qualified_leads}).",
        ))
    if perf.bookings > perf.site_visits:
        issues.append(DataQualityIssue(
            code="bookings_exceed_site_visits", severity="warning",
            message=f"{perf.bookings} booking(s) exist but {perf.site_visits} site visit(s) are recorded.",
        ))

    budget_exceeded = (
        perf.actual_spend is not None and perf.budget is not None and perf.actual_spend > perf.budget
    )

    return FunnelHealth(
        campaign_id=campaign_id, issues=issues,
        budget_exceeded=budget_exceeded, is_healthy=len(issues) == 0,
    )


async def get_acquisition_breakdown(db: AsyncIOMotorDatabase, campaign_id: str) -> AcquisitionBreakdown:
    """Feature 6 — Lead Source breakdown. Counts unique Leads via the same
    source of truth as get_leads_for_campaign/get_campaign_performance
    (Lead.campaign_id, i.e. original first-touch attribution) so all three
    "how many leads for this campaign" queries always agree. Each Lead is
    credited to exactly one source — its own campaign_id — never to every
    campaign a Pre-Lead happens to reference, which is a touchpoint count,
    not a lead count."""
    campaign_ids, children = await _resolve_campaign_ids(db, campaign_id)
    id_to_campaign = {campaign_id: await get_campaign(db, campaign_id)}
    for c in children:
        id_to_campaign[str(c["_id"])] = c

    leads = await db.leads.find({"campaign_id": {"$in": campaign_ids}}).to_list(length=None)

    counts: dict[str, int] = {}
    for doc in leads:
        counts[doc["campaign_id"]] = counts.get(doc["campaign_id"], 0) + 1

    total = sum(counts.values())
    rows = []
    for cid, count in counts.items():
        camp = id_to_campaign.get(cid)
        source_label = (camp.get("source") if camp else None) or (camp.get("name") if camp else cid)
        rows.append(AcquisitionSourceBreakdown(
            source=source_label,
            channel=camp.get("channel") if camp else None,
            lead_count=count,
            pct=round(_safe_pct(count, total) or 0, 1),
        ))
    rows.sort(key=lambda r: r.lead_count, reverse=True)

    return AcquisitionBreakdown(campaign_id=campaign_id, total_leads=total, by_source=rows)


async def get_leads_for_campaign(db: AsyncIOMotorDatabase, campaign_id: str) -> list[LeadAttribution]:
    """Feature 2 — the actual unique Leads attributed to this campaign
    (its own campaign_id, i.e. original first-touch attribution for a
    Child; or any Lead whose campaign_id is one of a Parent's children).
    Never counts a Pre-Lead as a separate Lead."""
    campaign_ids, children = await _resolve_campaign_ids(db, campaign_id)
    leads = await db.leads.find({"campaign_id": {"$in": campaign_ids}, "deleted_at": None}).sort("created_at", -1).to_list(length=None)
    if not leads:
        return []

    lead_ids = [doc["_id"] for doc in leads]
    counts = {
        row["_id"]: row["count"]
        async for row in db.pre_leads.aggregate([
            {"$match": {"lead_id": {"$in": lead_ids}}},
            {"$group": {"_id": "$lead_id", "count": {"$sum": 1}}},
        ])
    }

    referenced_campaign_ids = {doc.get("original_campaign_id") or doc["campaign_id"] for doc in leads}
    referenced_campaign_ids |= {doc.get("latest_campaign_id") or doc["campaign_id"] for doc in leads}
    campaign_names: dict[str, str] = {}
    for cid in referenced_campaign_ids:
        camp = await get_campaign(db, cid)
        if camp:
            campaign_names[cid] = camp["name"]

    results = []
    for doc in leads:
        original_id = doc.get("original_campaign_id") or doc["campaign_id"]
        latest_id = doc.get("latest_campaign_id") or doc["campaign_id"]
        results.append(LeadAttribution(
            lead_id=str(doc["_id"]),
            name=doc["name"],
            phone=doc["phone"],
            email=doc.get("email"),
            lead_score=doc.get("lead_score", 0),
            stage=doc["customer_state"]["stage"],
            original_campaign_id=original_id,
            original_campaign_name=campaign_names.get(original_id),
            latest_campaign_id=latest_id,
            latest_campaign_name=campaign_names.get(latest_id),
            touchpoint_count=counts.get(doc["_id"], 0),
            created_at=doc["created_at"],
        ))
    return results


async def get_cross_channel_attribution(db: AsyncIOMotorDatabase, campaign_id: str) -> CrossChannelAttribution:
    """Feature 11 — first/latest-touch distributions and multi-touch
    journeys, built only from Leads that genuinely have 2+ distinct
    campaign touchpoints. original_campaign_id is read as-is (never
    recomputed here) so first-touch stays immutable by construction."""
    campaign_ids, _ = await _resolve_campaign_ids(db, campaign_id)
    leads = await db.leads.find({"campaign_id": {"$in": campaign_ids}}).to_list(length=None)
    if not leads:
        return CrossChannelAttribution(
            campaign_id=campaign_id, first_touch_distribution=[], latest_touch_distribution=[],
            journeys=[], multi_touch_lead_count=0,
        )

    lead_ids = [doc["_id"] for doc in leads]
    pre_leads_by_lead: dict = {}
    async for pl in db.pre_leads.find({"lead_id": {"$in": lead_ids}}).sort("contacted_at", 1):
        pre_leads_by_lead.setdefault(pl["lead_id"], []).append(pl["campaign_id"])

    # Must include every campaign_id actually touched by a Pre-Lead, not
    # just each Lead's original/latest — a journey's from/to endpoints come
    # from the touched sequence, and can differ from original/latest (e.g.
    # a middle touchpoint). Missing one here previously showed a raw
    # ObjectId instead of a campaign name in the Cross-Channel Attribution UI.
    referenced_ids = {doc.get("original_campaign_id") or doc["campaign_id"] for doc in leads}
    referenced_ids |= {doc.get("latest_campaign_id") or doc["campaign_id"] for doc in leads}
    for touched in pre_leads_by_lead.values():
        referenced_ids.update(touched)
    campaign_names: dict[str, str] = {}
    for cid in referenced_ids:
        camp = await get_campaign(db, cid)
        if camp:
            campaign_names[cid] = camp["name"]

    first_counts: dict[str, int] = {}
    latest_counts: dict[str, int] = {}
    journey_counts: dict[tuple[str, str], int] = {}
    multi_touch_count = 0

    for doc in leads:
        original_id = doc.get("original_campaign_id") or doc["campaign_id"]
        latest_id = doc.get("latest_campaign_id") or doc["campaign_id"]
        first_counts[original_id] = first_counts.get(original_id, 0) + 1
        latest_counts[latest_id] = latest_counts.get(latest_id, 0) + 1

        # A journey requires at least 2 DISTINCT campaigns actually touched
        # (spec: "do not infer a journey if only one touchpoint exists").
        touched = pre_leads_by_lead.get(doc["_id"], [])
        distinct_sequence = [c for i, c in enumerate(touched) if i == 0 or c != touched[i - 1]]
        if len(distinct_sequence) >= 2:
            multi_touch_count += 1
            pair = (distinct_sequence[0], distinct_sequence[-1])
            journey_counts[pair] = journey_counts.get(pair, 0) + 1

    total_leads = len(leads)

    def _distribution(counts: dict[str, int]) -> list[TouchDistributionRow]:
        rows = [
            TouchDistributionRow(
                campaign_id=cid, campaign_name=campaign_names.get(cid, cid),
                lead_count=count, pct=round(_safe_pct(count, total_leads) or 0, 1),
            )
            for cid, count in counts.items()
        ]
        rows.sort(key=lambda r: r.lead_count, reverse=True)
        return rows

    journeys = [
        CrossChannelJourney(
            from_campaign_id=from_id, from_campaign_name=campaign_names.get(from_id, from_id),
            to_campaign_id=to_id, to_campaign_name=campaign_names.get(to_id, to_id),
            lead_count=count,
        )
        for (from_id, to_id), count in sorted(journey_counts.items(), key=lambda kv: kv[1], reverse=True)
    ]

    return CrossChannelAttribution(
        campaign_id=campaign_id,
        first_touch_distribution=_distribution(first_counts),
        latest_touch_distribution=_distribution(latest_counts),
        journeys=journeys,
        multi_touch_lead_count=multi_touch_count,
    )


async def get_campaign_timeline(db: AsyncIOMotorDatabase, campaign_id: str) -> CampaignTimeline:
    """Feature 7/8 — governed lifecycle timeline built from the campaign
    document's own real approval metadata and current status, plus the
    governance audit log's status-change entries for this campaign. No
    fabricated users/timestamps — a step not yet reached is simply absent."""
    campaign = await get_campaign(db, campaign_id)
    if campaign is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")

    events: list[TimelineEvent] = []
    events.append(TimelineEvent(
        event="Created", status_after=CampaignStatus.DRAFT,
        occurred_at=campaign.get("created_at"), actor=campaign.get("created_by"),
    ))
    if campaign.get("submitted_at"):
        events.append(TimelineEvent(
            event="Submitted for Approval", status_after=CampaignStatus.PENDING_APPROVAL,
            occurred_at=campaign["submitted_at"], actor=campaign.get("submitted_by"),
        ))
    if campaign.get("approved_at"):
        events.append(TimelineEvent(
            event="Approved", status_after=CampaignStatus.APPROVED,
            occurred_at=campaign["approved_at"], actor=campaign.get("approved_by"),
            comment=campaign.get("approval_comment"),
        ))
    if campaign.get("rejected_at"):
        events.append(TimelineEvent(
            event="Rejected", status_after=CampaignStatus.REJECTED,
            occurred_at=campaign["rejected_at"], actor=campaign.get("rejected_by"),
            comment=campaign.get("approval_comment"),
        ))

    # Fold in real status-change audit entries beyond submit/approve/reject
    # (Scheduled/Active/Paused/Completed/Archived) so the timeline reflects
    # actual transitions, not just the approval steps.
    audit_docs = await db.governance_audit_log.find(
        {"subject_campaign_id": campaign_id, "action_type": ActionType.CAMPAIGN_STATUS_CHANGE.value}
    ).sort("timestamp", 1).to_list(length=None)
    seen_statuses = {e.status_after for e in events}
    for entry in audit_docs:
        decision_text = entry.get("approval_decision") or ""
        if "->" not in decision_text:
            continue
        _, _, target = decision_text.partition("->")
        target = target.strip()
        try:
            status_after = CampaignStatus(target)
        except ValueError:
            continue
        if status_after in seen_statuses:
            continue
        seen_statuses.add(status_after)
        events.append(TimelineEvent(
            event=status_after.value.replace("_", " ").title(),
            status_after=status_after,
            occurred_at=entry.get("timestamp"),
            actor=entry.get("proposed_by"),
        ))

    events.sort(key=lambda e: e.occurred_at or datetime.min.replace(tzinfo=timezone.utc))
    return CampaignTimeline(campaign_id=campaign_id, events=events)


async def get_campaign_intelligence(db: AsyncIOMotorDatabase, campaign_id: str) -> CampaignIntelligence:
    """Feature 10 — deterministic, rule-based insights ONLY. No LLM
    integration exists in this codebase, so `ai_available` is always False
    here and insights are plain comparisons over real numbers — never
    presented as AI-generated, never inventing revenue/ROI/behavior."""
    campaign = await get_campaign(db, campaign_id)
    if campaign is None:
        raise ValueError(f"Campaign {campaign_id!r} does not exist")

    insights: list[IntelligenceInsight] = []

    if campaign["type"] == CampaignType.PARENT.value:
        channels = await get_channel_performance(db, campaign_id)
        with_leads = [c for c in channels if c.performance.leads_generated > 0]

        if with_leads:
            most_leads = max(with_leads, key=lambda c: c.performance.leads_generated)
            insights.append(IntelligenceInsight(
                code="highest_lead_volume",
                message=f"{most_leads.name} generated the most leads ({most_leads.performance.leads_generated}).",
            ))

        with_qual_rate = [c for c in with_leads if c.performance.qualification_rate is not None]
        if len(with_qual_rate) >= 2:
            best_qual = max(with_qual_rate, key=lambda c: c.performance.qualification_rate)
            worst_qual = min(with_qual_rate, key=lambda c: c.performance.qualification_rate)
            if best_qual.campaign_id != worst_qual.campaign_id:
                insights.append(IntelligenceInsight(
                    code="qualification_rate_comparison",
                    message=(
                        f"{best_qual.name} has a higher qualification rate "
                        f"({best_qual.performance.qualification_rate * 100:.0f}%) than {worst_qual.name} "
                        f"({worst_qual.performance.qualification_rate * 100:.0f}%)."
                    ),
                ))

        with_cpl = [c for c in with_leads if c.performance.cost_per_lead is not None]
        if with_cpl:
            lowest_cpl = min(with_cpl, key=lambda c: c.performance.cost_per_lead)
            insights.append(IntelligenceInsight(
                code="lowest_cpl",
                message=f"{lowest_cpl.name} has the lowest cost per lead (₹{lowest_cpl.performance.cost_per_lead:,.0f}).",
            ))

    budget = campaign.get("budget")
    perf = await get_campaign_performance(db, campaign_id)
    if budget and perf.actual_spend is not None:
        spend_ratio = perf.actual_spend / budget
        target = campaign.get("expected_leads_target")
        if spend_ratio >= 0.8 and target and perf.leads_generated < target:
            insights.append(IntelligenceInsight(
                code="spend_approaching_budget_below_target",
                message=(
                    f"Spend has reached {spend_ratio * 100:.0f}% of budget while lead generation "
                    f"({perf.leads_generated}) remains below target ({target})."
                ),
            ))

    cross_channel = await get_cross_channel_attribution(db, campaign_id)
    if cross_channel.multi_touch_lead_count > 0:
        insights.append(IntelligenceInsight(
            code="multi_touch_leads",
            message=f"{cross_channel.multi_touch_lead_count} lead(s) have multiple distinct campaign touchpoints.",
        ))

    return CampaignIntelligence(campaign_id=campaign_id, insights=insights, ai_available=False)


def to_out(doc: dict) -> CampaignOut:
    return CampaignOut(
        id=str(doc["_id"]),
        type=doc["type"],
        parent_id=doc.get("parent_id"),
        name=doc["name"],
        description=doc.get("description"),
        status=doc.get("status", CampaignStatus.DRAFT.value),
        source_type=doc["source_type"],
        channel=doc.get("channel"),
        source=doc.get("source"),
        medium=doc.get("medium"),
        project_id=doc.get("project_id"),
        project_name=doc.get("project_name"),
        start_date=doc["start_date"],
        end_date=doc.get("end_date"),
        budget=doc.get("budget"),
        actual_spend=doc.get("actual_spend"),
        expected_leads_target=doc.get("expected_leads_target"),
        expected_qualified_leads=doc.get("expected_qualified_leads"),
        expected_site_visits=doc.get("expected_site_visits"),
        expected_bookings=doc.get("expected_bookings"),
        expected_revenue=doc.get("expected_revenue"),
        campaign_owner=doc.get("campaign_owner"),
        created_by=doc.get("created_by"),
        utm_source=doc.get("utm_source"),
        utm_medium=doc.get("utm_medium"),
        utm_campaign=doc.get("utm_campaign"),
        utm_content=doc.get("utm_content"),
        utm_term=doc.get("utm_term"),
        portal_listing_id=doc.get("portal_listing_id"),
        portal_campaign_id=doc.get("portal_campaign_id"),
        offline_location=doc.get("offline_location"),
        offline_reference=doc.get("offline_reference"),
        event_name=doc.get("event_name"),
        event_date=doc.get("event_date"),
        hoarding_code=doc.get("hoarding_code"),
        referrer_id=doc.get("referrer_id"),
        referral_code=doc.get("referral_code"),
        referral_type=doc.get("referral_type"),
        submitted_by=doc.get("submitted_by"),
        submitted_at=doc.get("submitted_at"),
        approved_by=doc.get("approved_by"),
        approved_at=doc.get("approved_at"),
        rejected_by=doc.get("rejected_by"),
        rejected_at=doc.get("rejected_at"),
        approval_comment=doc.get("approval_comment"),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )
