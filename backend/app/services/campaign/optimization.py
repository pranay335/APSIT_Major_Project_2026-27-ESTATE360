"""Campaign Optimization Agent — which campaigns are working, which aren't,
why, and where an underperformer's unspent budget should go.

Deliberately NOT an LLM: every number and every sentence below comes from a
fixed, documented calculation over real campaign/lead/site-visit/booking
records, so the same data always produces the same recommendation and every
conclusion can be traced to the metrics that caused it. The full method is
returned with each report (`methodology`) so the UI can show it.

Method (summary):
1. Per child campaign compute: qualification rate, site-visit rate (qualified
   leads that got a visit), booking rate (booked / leads), cost per qualified
   lead, and ROI — from ACTUAL spend only, never from budget.
2. Compare each metric against the portfolio MEDIAN (campaigns with enough
   leads). A metric equal to the median scores 50; much better scores up to
   100; much worse down to 0.
3. Efficiency score = weighted average of the metrics that actually have data
   (weights are re-scaled over the available metrics, so a campaign isn't
   punished for data that doesn't exist yet).
4. >= 60 performing well, <= 40 underperforming, otherwise average. Too few
   leads, or fewer than two comparable campaigns, means "insufficient data"
   rather than a guess.
5. An underperformer's unspent budget (a severity-scaled 25-50% of it) is
   proposed to move to performing-well campaigns in proportion to how far
   above average they score. Recommendations are advisory — a human applies them.
"""
from datetime import datetime, timezone
from enum import Enum
from statistics import median

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import BaseModel

from app.services.lead.lifecycle import BOOKED_STAGES, QUALIFIED_OR_BEYOND

# "Qualified or beyond" / "booked" come from the one lifecycle definition
# (lead/lifecycle.py), so campaign analytics can't drift from the stages.
QUALIFIED_OR_BEYOND_STAGES = QUALIFIED_OR_BEYOND

# Campaigns in these statuses have no meaningful live performance to judge.
EXCLUDED_STATUSES = {"rejected", "archived"}
# Completed campaigns are judged but can't receive new budget.
CANNOT_RECEIVE_STATUSES = {"completed"}

MIN_LEADS_FOR_ASSESSMENT = 5
WELL_THRESHOLD = 60.0
UNDER_THRESHOLD = 40.0
TOLERANCE_PCT = 10.0  # within +/-10% of the median counts as "in line"
MIN_REALLOCATION_INR = 1000
REALLOC_RATE_MIN = 0.25
REALLOC_RATE_MAX = 0.50
ROI_POINTS_PER_100PCT = 25.0  # +100 ROI-percentage-points vs median = +25 score points


class Classification(str, Enum):
    PERFORMING_WELL = "performing_well"
    AVERAGE = "average"
    UNDERPERFORMING = "underperforming"
    INSUFFICIENT_DATA = "insufficient_data"


# key, label, weight, higher_is_better, kind
_METRICS = [
    ("qualification_rate", "Qualification rate", 0.20, True, "rate"),
    ("site_visit_rate", "Site-visit rate", 0.15, True, "rate"),
    ("booking_rate", "Booking rate", 0.25, True, "rate"),
    ("cost_per_qualified_lead", "Cost per qualified lead", 0.20, False, "money"),
    ("roi", "ROI", 0.20, True, "roi"),
]


class MetricAssessment(BaseModel):
    key: str
    label: str
    value: float | None = None
    benchmark: float | None = None
    component_score: float | None = None
    weight: float
    verdict: str = "unavailable"  # better | worse | in_line | unavailable
    delta_pct: float | None = None


class CampaignAssessment(BaseModel):
    campaign_id: str
    name: str
    parent_name: str | None = None
    channel: str | None = None
    status: str
    budget: float | None = None
    actual_spend: float | None = None
    unspent_budget: float | None = None
    leads: int = 0
    qualified_leads: int = 0
    site_visit_leads: int = 0
    bookings: int = 0
    revenue: float | None = None
    cost_per_lead: float | None = None
    cost_per_qualified_lead: float | None = None
    cost_per_booking: float | None = None
    qualification_rate: float | None = None
    site_visit_rate: float | None = None
    booking_rate: float | None = None
    roi: float | None = None
    efficiency_score: float | None = None
    classification: Classification = Classification.INSUFFICIENT_DATA
    reasons: list[str] = []
    metrics: list[MetricAssessment] = []


class ReallocationTarget(BaseModel):
    campaign_id: str
    name: str
    amount: float
    efficiency_score: float | None = None


class Recommendation(BaseModel):
    from_campaign_id: str
    from_name: str
    amount: float
    targets: list[ReallocationTarget]
    message: str


class OptimizationReport(BaseModel):
    generated_at: datetime
    campaigns: list[CampaignAssessment]
    recommendations: list[Recommendation]
    benchmarks: dict[str, float | None]
    counts: dict[str, int]
    warnings: list[str]
    methodology: dict


# --------------------------------------------------------------------------
# Pure helpers (no DB) — directly unit-testable
# --------------------------------------------------------------------------

def _safe_div(n: float | None, d: float | None) -> float | None:
    if n is None or d is None or d == 0:
        return None
    return n / d


def _clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def _inr(amount: float) -> str:
    """Indian digit grouping (₹1,23,456)."""
    n = int(round(amount))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return f"{sign}₹{s}"
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return f"{sign}₹{','.join(groups)},{tail}"


def _round_to(amount: float, step: int = 100) -> float:
    return float(int(round(amount / step)) * step)


def component_score(key: str, value: float | None, benchmark: float | None) -> float | None:
    """0-100 score for one metric vs the portfolio median (50 == at median)."""
    if value is None or benchmark is None:
        return None
    if key == "roi":
        return _clamp(50.0 + ROI_POINTS_PER_100PCT * (value - benchmark))
    if key == "cost_per_qualified_lead":  # lower is better
        if value <= 0:
            return 100.0
        if benchmark <= 0:
            return 0.0
        return _clamp(50.0 * benchmark / value)
    # higher-is-better rates
    if benchmark <= 0:
        return 50.0 if value <= 0 else 100.0
    return _clamp(50.0 * value / benchmark)


def _verdict(key: str, value: float | None, benchmark: float | None) -> tuple[str, float | None]:
    if value is None or benchmark is None:
        return "unavailable", None
    if key == "roi":
        diff_pts = (value - benchmark) * 100.0
        if abs(diff_pts) <= TOLERANCE_PCT:
            return "in_line", diff_pts
        return ("better" if diff_pts > 0 else "worse"), diff_pts
    if benchmark == 0:
        if value == 0:
            return "in_line", 0.0
        return ("worse" if key == "cost_per_qualified_lead" else "better"), None
    delta = (value - benchmark) / benchmark * 100.0
    if abs(delta) <= TOLERANCE_PCT:
        return "in_line", delta
    higher_is_better = key != "cost_per_qualified_lead"
    good = delta > 0 if higher_is_better else delta < 0
    return ("better" if good else "worse"), delta


def _fmt_value(key: str, value: float) -> str:
    if key == "cost_per_qualified_lead":
        return _inr(value)
    if key == "roi":
        return f"{value * 100:.0f}%"
    return f"{value * 100:.1f}%"


def _reason_text(m: MetricAssessment) -> str:
    base = f"{m.label} {_fmt_value(m.key, m.value)} vs portfolio median {_fmt_value(m.key, m.benchmark)}"
    if m.delta_pct is None:
        return base
    if m.key == "roi":
        return f"{base} ({abs(m.delta_pct):.0f} points {'above' if m.delta_pct > 0 else 'below'})"
    if m.key == "cost_per_qualified_lead":
        return f"{base} ({abs(m.delta_pct):.0f}% {'higher' if m.delta_pct > 0 else 'lower'})"
    return f"{base} ({abs(m.delta_pct):.0f}% {'higher' if m.delta_pct > 0 else 'lower'})"


def score_campaigns(assessments: list[CampaignAssessment]) -> dict[str, float | None]:
    """Fills in metrics, efficiency score, classification and reasons on each
    assessment in place, and returns the portfolio benchmarks (medians)."""
    comparable = [a for a in assessments if a.leads >= MIN_LEADS_FOR_ASSESSMENT]

    benchmarks: dict[str, float | None] = {}
    for key, *_ in _METRICS:
        values = [getattr(a, key) for a in comparable if getattr(a, key) is not None]
        benchmarks[key] = median(values) if values else None

    can_compare = len(comparable) >= 2

    for a in assessments:
        # A campaign that spent money and produced nothing is a clear case
        # regardless of how much portfolio data exists.
        if (a.actual_spend or 0) > 0 and a.leads == 0:
            a.efficiency_score = 0.0
            a.classification = Classification.UNDERPERFORMING
            a.reasons = [f"{_inr(a.actual_spend)} spent but no leads generated"]
            continue

        if a.leads < MIN_LEADS_FOR_ASSESSMENT:
            a.classification = Classification.INSUFFICIENT_DATA
            a.reasons = [f"Only {a.leads} lead(s) so far — at least {MIN_LEADS_FOR_ASSESSMENT} are needed for a fair comparison"]
            continue
        if not can_compare:
            a.classification = Classification.INSUFFICIENT_DATA
            a.reasons = ["Fewer than two campaigns have enough leads to compare against each other"]
            continue

        metric_rows: list[MetricAssessment] = []
        weighted, weight_sum = 0.0, 0.0
        for key, label, weight, _higher, _kind in _METRICS:
            value = getattr(a, key)
            bench = benchmarks[key]
            comp = component_score(key, value, bench)
            verdict, delta = _verdict(key, value, bench)
            metric_rows.append(
                MetricAssessment(
                    key=key, label=label, value=value, benchmark=bench,
                    component_score=comp, weight=weight, verdict=verdict, delta_pct=delta,
                )
            )
            if comp is not None:
                weighted += weight * comp
                weight_sum += weight
        a.metrics = metric_rows

        available = [m for m in metric_rows if m.component_score is not None]
        if len(available) < 2:
            a.classification = Classification.INSUFFICIENT_DATA
            a.reasons = ["Not enough measurable metrics yet (needs at least two)"]
            continue

        a.efficiency_score = round(weighted / weight_sum, 1)
        if a.efficiency_score >= WELL_THRESHOLD:
            a.classification = Classification.PERFORMING_WELL
            best = sorted((m for m in available if m.verdict == "better"), key=lambda m: -m.component_score)[:3]
            a.reasons = [_reason_text(m) for m in best] or [
                f"Efficiency score {a.efficiency_score:.0f}/100 is above the {WELL_THRESHOLD:.0f} threshold"
            ]
        elif a.efficiency_score <= UNDER_THRESHOLD:
            a.classification = Classification.UNDERPERFORMING
            worst = sorted((m for m in available if m.verdict == "worse"), key=lambda m: m.component_score)[:3]
            a.reasons = [_reason_text(m) for m in worst] or [
                f"Efficiency score {a.efficiency_score:.0f}/100 is below the {UNDER_THRESHOLD:.0f} threshold"
            ]
        else:
            a.classification = Classification.AVERAGE
            a.reasons = [f"Efficiency score {a.efficiency_score:.0f}/100 — broadly in line with the portfolio"]

    return benchmarks


def build_recommendations(assessments: list[CampaignAssessment]) -> list[Recommendation]:
    receivers = [
        a for a in assessments
        if a.classification == Classification.PERFORMING_WELL and a.status not in CANNOT_RECEIVE_STATUSES
    ]
    weights = {a.campaign_id: max(0.0, (a.efficiency_score or 0.0) - 50.0) for a in receivers}
    total_weight = sum(weights.values())

    out: list[Recommendation] = []
    for a in assessments:
        if a.classification != Classification.UNDERPERFORMING or a.budget is None:
            continue
        unspent = max(0.0, a.budget - (a.actual_spend or 0.0))
        if unspent <= 0:
            continue
        severity = _clamp((UNDER_THRESHOLD - (a.efficiency_score or 0.0)) / UNDER_THRESHOLD, 0.0, 1.0)
        rate = REALLOC_RATE_MIN + (REALLOC_RATE_MAX - REALLOC_RATE_MIN) * severity
        movable = _round_to(unspent * rate)
        if movable < MIN_REALLOCATION_INR:
            continue

        why = "; ".join(a.reasons[:2]) if a.reasons else "low overall efficiency"
        score_txt = f"efficiency {a.efficiency_score:.0f}/100" if a.efficiency_score is not None else "no leads"
        spend_note = "" if a.actual_spend else " (no spend recorded yet — assuming none has been spent)"

        if not receivers or total_weight <= 0:
            out.append(
                Recommendation(
                    from_campaign_id=a.campaign_id, from_name=a.name, amount=0.0, targets=[],
                    message=(
                        f"{a.name} is underperforming ({score_txt}): {why}. Up to {_inr(movable)} of its "
                        f"{_inr(unspent)} unspent budget{spend_note} is at risk, but no campaign is currently "
                        f"performing well enough to receive it — hold the funds or revise this campaign."
                    ),
                )
            )
            continue

        targets: list[ReallocationTarget] = []
        for r in sorted(receivers, key=lambda r: -weights[r.campaign_id]):
            share = _round_to(movable * weights[r.campaign_id] / total_weight)
            if share > 0:
                targets.append(
                    ReallocationTarget(
                        campaign_id=r.campaign_id, name=r.name, amount=share, efficiency_score=r.efficiency_score
                    )
                )
        if not targets:
            continue
        # Put any rounding residual on the strongest receiver so amounts add up.
        residual = movable - sum(t.amount for t in targets)
        targets[0].amount += residual

        names = " and ".join(f"{t.name} ({_inr(t.amount)})" for t in targets[:3])
        if len(targets) > 3:
            names += f" and {len(targets) - 3} more"
        out.append(
            Recommendation(
                from_campaign_id=a.campaign_id, from_name=a.name, amount=movable, targets=targets,
                message=(
                    f"{a.name} is underperforming ({score_txt}): {why}. {_inr(movable)} of its "
                    f"{_inr(unspent)} unspent budget{spend_note} could be reallocated to {names}, which are "
                    f"converting leads to qualified leads and bookings at better rates."
                ),
            )
        )
    return out


def methodology() -> dict:
    return {
        "metrics": [
            {"key": k, "label": lbl, "weight": w, "better": "higher" if hi else "lower"}
            for k, lbl, w, hi, _ in _METRICS
        ],
        "scoring": [
            "Each metric is compared with the portfolio median: equal to the median scores 50, "
            "much better up to 100, much worse down to 0.",
            "ROI is scored by difference instead: each +100 percentage points over the median adds 25 points.",
            "Efficiency score is the weighted average of the metrics that have data; weights are re-scaled "
            "over the available metrics.",
            f"Performing well >= {WELL_THRESHOLD:.0f}, underperforming <= {UNDER_THRESHOLD:.0f}, otherwise average.",
            f"A campaign needs at least {MIN_LEADS_FOR_ASSESSMENT} leads, and at least two campaigns must be "
            "comparable, otherwise it is marked insufficient data.",
            "Cost metrics use actual spend only — never the planned budget.",
        ],
        "reallocation": [
            f"{REALLOC_RATE_MIN * 100:.0f}-{REALLOC_RATE_MAX * 100:.0f}% of an underperformer's unspent budget "
            "(larger the worse its score) is proposed to move.",
            "It is split across performing-well campaigns in proportion to how far above 50 each one scores.",
            f"Moves smaller than {_inr(MIN_REALLOCATION_INR)} are ignored. Recommendations are advisory only.",
        ],
        "thresholds": {
            "well": WELL_THRESHOLD, "under": UNDER_THRESHOLD, "min_leads": MIN_LEADS_FOR_ASSESSMENT,
            "in_line_tolerance_pct": TOLERANCE_PCT,
        },
    }


# --------------------------------------------------------------------------
# Data gathering
# --------------------------------------------------------------------------

async def build_optimization_report(db: AsyncIOMotorDatabase) -> OptimizationReport:
    campaigns = await db.campaigns.find({"type": "child"}).to_list(length=None)
    # Older seeded campaigns have no stored status — treat as Draft.
    for c in campaigns:
        c.setdefault("status", "draft")
    campaigns = [c for c in campaigns if c["status"] not in EXCLUDED_STATUSES]
    campaign_ids = [str(c["_id"]) for c in campaigns]

    parents = {
        str(p["_id"]): p["name"]
        for p in await db.campaigns.find({"type": "parent"}).to_list(length=None)
    }

    leads = await db.leads.find({"campaign_id": {"$in": campaign_ids}}).to_list(length=None) if campaign_ids else []
    lead_campaign: dict[ObjectId, str] = {lead["_id"]: lead["campaign_id"] for lead in leads}
    lead_ids = list(lead_campaign)

    visits = await db.site_visits.find({"lead_id": {"$in": lead_ids}}).to_list(length=None) if lead_ids else []
    bookings = await db.bookings.find({"lead_id": {"$in": lead_ids}}).to_list(length=None) if lead_ids else []
    deal_ids = [b["deal_id"] for b in bookings if b.get("deal_id")]
    deals = await db.deals.find({"_id": {"$in": deal_ids}}).to_list(length=None) if deal_ids else []
    deal_value = {d["_id"]: d.get("deal_value") for d in deals}

    per: dict[str, dict] = {
        cid: {"leads": 0, "qualified": 0, "visit_leads": set(), "booked_leads": set(), "revenue": 0.0, "revenue_known": False}
        for cid in campaign_ids
    }
    for lead in leads:
        bucket = per[lead["campaign_id"]]
        bucket["leads"] += 1
        stage = lead.get("customer_state", {}).get("stage")
        if stage in QUALIFIED_OR_BEYOND_STAGES:
            bucket["qualified"] += 1
        if stage in BOOKED_STAGES:
            bucket["booked_leads"].add(lead["_id"])
    for v in visits:
        cid = lead_campaign.get(v["lead_id"])
        if cid:
            per[cid]["visit_leads"].add(v["lead_id"])
    for b in bookings:
        cid = lead_campaign.get(b["lead_id"])
        if not cid:
            continue
        per[cid]["booked_leads"].add(b["lead_id"])
        value = deal_value.get(b.get("deal_id"))
        if value is not None:
            per[cid]["revenue"] += value
            per[cid]["revenue_known"] = True

    assessments: list[CampaignAssessment] = []
    for c in campaigns:
        cid = str(c["_id"])
        p = per[cid]
        budget, spend = c.get("budget"), c.get("actual_spend")
        spend_known = spend is not None and spend > 0
        booked = len(p["booked_leads"])
        visit_leads = len(p["visit_leads"])
        # Revenue is only meaningful with at least one priced booking; zero
        # bookings is a real, truthful zero.
        revenue = p["revenue"] if (p["revenue_known"] or booked == 0) else None
        roi = _safe_div(revenue - spend, spend) if (spend_known and revenue is not None) else None

        assessments.append(
            CampaignAssessment(
                campaign_id=cid,
                name=c["name"],
                parent_name=parents.get(c.get("parent_id")),
                channel=c.get("channel"),
                status=c["status"],
                budget=budget,
                actual_spend=spend,
                unspent_budget=(max(0.0, budget - (spend or 0.0)) if budget is not None else None),
                leads=p["leads"],
                qualified_leads=p["qualified"],
                site_visit_leads=visit_leads,
                bookings=booked,
                revenue=revenue,
                cost_per_lead=_safe_div(spend, p["leads"]) if spend_known else None,
                cost_per_qualified_lead=_safe_div(spend, p["qualified"]) if spend_known else None,
                cost_per_booking=_safe_div(spend, booked) if spend_known else None,
                qualification_rate=_safe_div(p["qualified"], p["leads"]),
                site_visit_rate=_safe_div(visit_leads, p["qualified"]),
                booking_rate=_safe_div(booked, p["leads"]),
                roi=roi,
            )
        )

    benchmarks = score_campaigns(assessments)
    recommendations = build_recommendations(assessments)

    warnings: list[str] = []
    no_spend = sum(1 for a in assessments if not (a.actual_spend or 0) > 0 and a.leads > 0)
    if no_spend:
        warnings.append(
            f"{no_spend} campaign(s) have leads but no recorded actual spend, so their cost metrics and ROI "
            "were left out of scoring."
        )
    order = {
        Classification.UNDERPERFORMING: 0, Classification.PERFORMING_WELL: 1,
        Classification.AVERAGE: 2, Classification.INSUFFICIENT_DATA: 3,
    }
    assessments.sort(key=lambda a: (order[a.classification], -(a.efficiency_score or 0.0), a.name))
    counts = {c.value: sum(1 for a in assessments if a.classification == c) for c in Classification}

    return OptimizationReport(
        generated_at=datetime.now(timezone.utc),
        campaigns=assessments,
        recommendations=recommendations,
        benchmarks=benchmarks,
        counts=counts,
        warnings=warnings,
        methodology=methodology(),
    )
