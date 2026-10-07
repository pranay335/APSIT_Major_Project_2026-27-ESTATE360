import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Activity, ArrowLeftRight, ArrowRight, BarChart3, CalendarCheck, CheckCircle2, ChevronRight, Clock, CreditCard, Eye, Filter, Globe, Handshake, IndianRupee, Info, LayoutGrid, Link2, MapPin, Megaphone, MessageSquare, MoreHorizontal, Send, ShieldCheck, Shuffle, Target, TrendingUp, UserRound, Users, XCircle } from "lucide-react";
import Tabs from "../components/ui/Tabs";
import SpendEditor from "../components/campaign/SpendEditor";
import { DetailPageSkeleton as CampaignDetailSkeleton, ErrorState, InlineError } from "../components/ui/States";
import {
  approveCampaign,
  getCampaign,
  getCampaignAcquisition,
  getCampaignAttribution,
  getCampaignFunnel,
  getCampaignFunnelHealth,
  getCampaignHealth,
  getCampaignIntelligence,
  getCampaignLeads,
  getCampaignPerformance,
  getCampaignTargetProgress,
  getCampaignTimeline,
  rejectCampaign,
  setCampaignStatus,
  submitCampaignForApproval,
} from "../api/campaigns";
import CampaignStatusBadge from "../components/CampaignStatusBadge";
import CampaignHealthBadge from "../components/CampaignHealthBadge";
import ProgressMetric from "../components/ProgressMetric";
import ConversionFunnel from "../components/ConversionFunnel";
import DataQualityAlert from "../components/DataQualityAlert";
import LeadAcquisitionBreakdown from "../components/LeadAcquisitionBreakdown";
import AttributionJourney from "../components/AttributionJourney";
import CampaignTimelineView from "../components/CampaignTimelineView";
import IntelligenceCard from "../components/IntelligenceCard";
import StatusBadge from "../components/StatusBadge";
import { scoresUnlocked } from "../config/leadStages";
import { formatCurrency, formatNumber, formatPercent } from "../utils/format";

// Campaign Detail — tabbed workspace (Overview / Performance / Leads /
// Attribution / Timeline / Governance). Each tab owns one piece of
// information; nothing detailed is duplicated across tabs (Overview shows
// only compact summaries + a link to the full section). Every section reads
// real backend data; unavailable metrics render "—", never fabricated.
const NON_GOVERNED_ACTIONS = {
  draft: [],
  pending_approval: [],
  approved: [{ label: "Schedule", to: "scheduled" }, { label: "Activate", to: "active" }],
  rejected: [{ label: "Move to Draft", to: "draft" }],
  scheduled: [{ label: "Activate", to: "active" }],
  active: [{ label: "Pause", to: "paused" }, { label: "Complete", to: "completed" }],
  paused: [{ label: "Resume", to: "active" }, { label: "Complete", to: "completed" }, { label: "Archive", to: "archived" }],
  completed: [{ label: "Archive", to: "archived" }],
  archived: [],
};

const CHANNEL_ICON = {
  digital: { icon: Megaphone, bg: "bg-gradient-to-br from-primary to-info" },
  portal: { icon: Globe, bg: "bg-gradient-to-br from-emerald-500 to-teal-500" },
  offline: { icon: MapPin, bg: "bg-gradient-to-br from-amber-500 to-orange-500" },
  referral: { icon: Handshake, bg: "bg-gradient-to-br from-violet-500 to-fuchsia-500" },
};

const DEFAULT_ACTOR = "Marketing Admin"; // no auth/RBAC exists yet — placeholder actor, never a fabricated named person

const TABS = [
  { id: "overview", label: "Overview", icon: LayoutGrid },
  { id: "performance", label: "Performance", icon: TrendingUp },
  { id: "leads", label: "Leads", icon: UserRound },
  { id: "attribution", label: "Attribution", icon: Shuffle },
  { id: "timeline", label: "Timeline", icon: Clock },
  { id: "governance", label: "Governance", icon: ShieldCheck },
];

// Child Campaign Detail — the operational view of a single channel/campaign.
// Rendered only for campaign.type === "child"; CampaignDetail.jsx dispatches
// here vs. ParentCampaignDetail based on the real campaign hierarchy.
export default function ChildCampaignDetail() {
  const { campaignId } = useParams();
  const [campaign, setCampaign] = useState(null);
  const [parentCampaign, setParentCampaign] = useState(null);
  const [performance, setPerformance] = useState(null);
  const [targetProgress, setTargetProgress] = useState(null);
  const [health, setHealth] = useState(null);
  const [funnel, setFunnel] = useState(null);
  const [funnelHealth, setFunnelHealth] = useState(null);
  const [acquisition, setAcquisition] = useState(null);
  const [leads, setLeads] = useState([]);
  const [attribution, setAttribution] = useState(null);
  const [timeline, setTimeline] = useState(null);
  const [intelligence, setIntelligence] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [tab, setTab] = useState("overview");
  const [menuOpen, setMenuOpen] = useState(false);

  function load() {
    return Promise.all([
      getCampaign(campaignId),
      getCampaignPerformance(campaignId),
      getCampaignTargetProgress(campaignId),
      getCampaignHealth(campaignId),
      getCampaignFunnel(campaignId),
      getCampaignFunnelHealth(campaignId),
      getCampaignAcquisition(campaignId),
      getCampaignLeads(campaignId),
      getCampaignAttribution(campaignId),
      getCampaignTimeline(campaignId),
      getCampaignIntelligence(campaignId),
    ]).then(
      ([campaignData, perf, targets, healthData, funnelData, funnelHealthData, acq, leadsData, attr, tl, intel]) => {
        setCampaign(campaignData);
        setPerformance(perf);
        setTargetProgress(targets);
        setHealth(healthData);
        setFunnel(funnelData);
        setFunnelHealth(funnelHealthData);
        setAcquisition(acq);
        setLeads(leadsData);
        setAttribution(attr);
        setTimeline(tl);
        setIntelligence(intel);
        setParentCampaign(null);
        if (campaignData.parent_id) {
          getCampaign(campaignData.parent_id).then(setParentCampaign).catch(() => {});
        }
      }
    );
  }

  useEffect(() => {
    let cancelled = false;
    load().catch((err) => {
      if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load campaign");
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [campaignId]);

  async function runAction(fn) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Action failed");
    } finally {
      setBusy(false);
    }
  }

  if (error && !campaign) {
    return (
      <div className="page">
        <ErrorState title="Unable to load this campaign" description="It may have been removed, or the API is unavailable." />
      </div>
    );
  }
  if (!campaign || !performance) return <CampaignDetailSkeleton />;

  const isChild = campaign.type === "child";
  // A child can only enter approval once its parent has been approved
  // (enforced by the backend too — this just explains it up front).
  const parentApproved = !isChild || !!parentCampaign?.approved_by;
  const iconStyle = CHANNEL_ICON[campaign.source_type] ?? CHANNEL_ICON.digital;
  const HeaderIcon = iconStyle.icon;
  const actions = NON_GOVERNED_ACTIONS[campaign.status] ?? [];

  return (
    <div className="page">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-xs text-neutral mb-4">
        <Link to="/campaigns" className="hover:text-gray-900 transition-colors">
          Campaigns
        </Link>
        {parentCampaign && (
          <>
            <ChevronRight size={12} className="text-gray-400" />
            <Link to={`/campaigns/${parentCampaign.id}`} className="hover:text-gray-900 transition-colors truncate">
              {parentCampaign.name}
            </Link>
          </>
        )}
        <ChevronRight size={12} className="text-gray-400" />
        <span className="text-gray-700 truncate">{campaign.name}</span>
      </nav>

      {/* Compact header — detailed governance metadata lives in the
          Governance tab, not here (spec: reduce header height). */}
      <div className="relative card p-5 sm:p-6 mb-5">
        {/* Clipped to the card's own radius so the glow doesn't bleed past the
            corner — a sibling of this wrapper, not overflow-hidden on the
            card itself, so the status dropdown below isn't clipped too. */}
        <div className="absolute inset-0 rounded-2xl overflow-hidden pointer-events-none" aria-hidden="true">
          <div className="absolute -top-20 -right-10 w-64 h-64 rounded-full bg-gradient-to-br from-primary/15 to-info/10 blur-3xl" />
        </div>
        <div className="relative flex flex-col md:flex-row md:items-start justify-between gap-4">
          <div className="flex items-start gap-4 min-w-0">
            <span className={`w-12 h-12 rounded-2xl flex items-center justify-center text-white shrink-0 shadow-lift ${iconStyle.bg}`}>
              <HeaderIcon size={22} strokeWidth={1.8} />
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-gray-900">{campaign.name}</h1>
                <CampaignStatusBadge status={campaign.status} />
                <CampaignHealthBadge health={health} />
              </div>
              <p className="text-sm text-neutral mt-1 flex flex-wrap items-center gap-x-2">
                <span>Child campaign</span>
                <span className="text-gray-300">·</span>
                <span className="capitalize">{campaign.source_type}</span>
                <span className="text-gray-300">·</span>
                <span className="flex items-center gap-1">
                  <CalendarCheck size={13} />
                  {campaign.end_date
                    ? `${formatLongDate(campaign.start_date)} – ${formatLongDate(campaign.end_date)}`
                    : `Started ${formatLongDate(campaign.start_date)}`}
                </span>
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {isChild && campaign.status === "draft" && (
              <button
                disabled={busy || !parentApproved}
                onClick={() => runAction(() => submitCampaignForApproval(campaignId, DEFAULT_ACTOR))}
                className="btn-primary"
                title={parentApproved ? undefined : "The parent campaign must be approved first"}
              >
                <Send size={14} /> Submit for approval
              </button>
            )}
            {isChild && campaign.status === "pending_approval" && (
              <>
                <button disabled={busy} onClick={() => runAction(() => approveCampaign(campaignId, DEFAULT_ACTOR, "Approved"))} className="btn bg-success text-white hover:bg-success/90">
                  <CheckCircle2 size={14} /> Approve
                </button>
                <button disabled={busy} onClick={() => setShowRejectBox((v) => !v)} className="btn-secondary hover:!border-danger/40 hover:!text-danger">
                  <XCircle size={14} /> Reject
                </button>
              </>
            )}
            <div className="relative">
              <button onClick={() => setMenuOpen((v) => !v)} className="icon-btn" aria-label="Campaign status actions" aria-haspopup="menu" aria-expanded={menuOpen}>
                <MoreHorizontal size={18} />
              </button>
              {menuOpen && (
                <div role="menu" className="absolute right-0 mt-1 w-44 card shadow-lift p-1 z-20">
                  {actions.map((a) => (
                    <button
                      key={a.to}
                      role="menuitem"
                      disabled={busy}
                      onClick={() => {
                        setMenuOpen(false);
                        runAction(() => setCampaignStatus(campaignId, a.to));
                      }}
                      className="w-full text-left px-3 h-9 rounded-lg text-sm text-gray-700 hover:bg-gray-100 disabled:opacity-50"
                    >
                      {a.label}
                    </button>
                  ))}
                  {actions.length === 0 && <p className="px-3 py-2 text-xs text-neutral">No actions available</p>}
                </div>
              )}
            </div>
          </div>
        </div>
        {showRejectBox && (
          <div className="relative flex flex-col sm:flex-row gap-2 mt-4 pt-4 border-t border-gray-100">
            <input className="field flex-1" placeholder="Reason for rejection" aria-label="Reason for rejection" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} />
            <button
              disabled={busy}
              onClick={() => runAction(() => rejectCampaign(campaignId, DEFAULT_ACTOR, rejectReason || null)).then(() => setShowRejectBox(false))}
              className="btn bg-danger text-white hover:bg-danger/90 h-10"
            >
              Confirm reject
            </button>
          </div>
        )}
        {isChild && campaign.status === "draft" && parentCampaign && !parentApproved && (
          <p className="relative mt-4 flex items-start gap-2 text-sm text-warning rounded-xl bg-warning/[0.06] border border-warning/20 px-3 py-2.5">
            <Info size={15} className="shrink-0 mt-0.5" />
            <span>
              This campaign can't be submitted for approval yet — its parent,{" "}
              <Link to={`/campaigns/${parentCampaign.id}`} className="font-medium underline">
                {parentCampaign.name}
              </Link>
              , must be approved first.
            </span>
          </p>
        )}
        {campaign.status === "archived" && (
          <p className="relative mt-4 flex items-start gap-2 text-sm text-neutral rounded-xl bg-gray-100 border border-gray-200 px-3 py-2.5">
            <Info size={15} className="shrink-0 mt-0.5" />
            <span>This campaign is archived. It is archived automatically when its parent campaign is rejected.</span>
          </p>
        )}
        {error && (
          <div className="relative mt-4">
            <InlineError>{error}</InlineError>
          </div>
        )}
      </div>

      <Tabs tabs={TABS} value={tab} onChange={setTab} ariaLabel="Campaign sections" />

      {tab === "overview" && (
        <div className="space-y-4">
          <Card title="Campaign Information" icon={Info}>
            <div className="grid sm:grid-cols-2 gap-x-6 gap-y-3">
              <InfoRow label="Parent Campaign" value={parentCampaign?.name} />
              <InfoRow label="Project" value={campaign.project_name} />
              <InfoRow label="Channel" value={campaign.channel} />
              <InfoRow label="Source" value={campaign.source} />
              <InfoRow label="Medium" value={campaign.medium} />
              <InfoRow label="Owner" value={campaign.campaign_owner} />
              <InfoRow label="Start Date" value={formatLongDate(campaign.start_date)} />
              <InfoRow label="End Date" value={campaign.end_date ? formatLongDate(campaign.end_date) : "Not set"} />
            </div>
          </Card>

          {campaign.description && (
            <Card title="Campaign Objective" icon={Target}>
              <p className="text-sm text-gray-700">{campaign.description}</p>
            </Card>
          )}

          <Card title="Campaign Health" icon={Activity}>
            <CampaignHealthSummary health={health} targetProgress={targetProgress} />
          </Card>

          <Card title="Targets & Progress" icon={Target}>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              <ProgressMetric metric={targetProgress?.leads} />
              <ProgressMetric metric={targetProgress?.qualified} />
              <ProgressMetric metric={targetProgress?.site_visits} />
              <ProgressMetric metric={targetProgress?.bookings} />
              <ProgressMetric metric={targetProgress?.revenue} />
            </div>
          </Card>

          <Card title="Data Quality & Insights" icon={ShieldCheck}>
            <div className="space-y-4">
              <div>
                <p className="text-xs font-medium text-neutral mb-2">Data Quality</p>
                <DataQualityAlert health={funnelHealth} performance={performance} />
              </div>
              <div>
                <p className="text-xs font-medium text-neutral mb-2">Estate360 Intelligence</p>
                <IntelligenceCard intelligence={intelligence} />
              </div>
            </div>
          </Card>

          <div className="grid md:grid-cols-2 gap-4">
            <Card title="Recent Leads" icon={UserRound}>
              <RecentLeads leads={leads} onViewAll={() => setTab("leads")} />
            </Card>
            <Card title="Recent Activity" icon={Clock}>
              <RecentActivity timeline={timeline} />
              <button onClick={() => setTab("timeline")} className="btn-ghost btn-sm mt-3 -ml-3 !text-primary">
                View Timeline →
              </button>
            </Card>
          </div>
        </div>
      )}

      {tab === "performance" && (
        <div className="space-y-4">
          <SpendEditor campaignId={campaignId} budget={campaign.budget} actualSpend={campaign.actual_spend} onSaved={load} />
          <Card title="Performance KPIs" icon={BarChart3}>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <KpiStat icon={CreditCard} label="Budget" value={formatCurrency(performance.budget)} />
              <KpiStat icon={ArrowLeftRight} label="Actual Spend" value={formatCurrency(performance.actual_spend)} />
              <KpiStat icon={Users} label="Leads" value={formatNumber(performance.leads_generated)} />
              <KpiStat icon={UserRound} label="Qualified" value={formatNumber(performance.qualified_leads)} />
              <KpiStat icon={Eye} label="Site Visits" value={formatNumber(performance.site_visits)} />
              <KpiStat icon={CalendarCheck} label="Bookings" value={formatNumber(performance.bookings)} />
              <KpiStat icon={IndianRupee} label="Revenue" value={formatCurrency(performance.revenue)} />
              <KpiStat icon={TrendingUp} label="ROI" value={formatPercent(performance.roi)} />
            </div>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-3">
              <KpiStat label="Cost / Lead" value={formatCurrency(performance.cost_per_lead)} />
              <KpiStat label="Cost / Qualified Lead" value={formatCurrency(performance.cost_per_qualified_lead)} />
              <KpiStat label="Cost / Site Visit" value={formatCurrency(performance.cost_per_site_visit)} />
              <KpiStat label="Cost / Booking" value={formatCurrency(performance.cost_per_booking)} />
            </div>
          </Card>
          <Card title="Conversion Funnel" icon={Filter}>
            <ConversionFunnel funnel={funnel} />
          </Card>
        </div>
      )}

      {tab === "leads" && (
        <Card title={`Leads (${leads.length})`} icon={UserRound}>
          <LeadsTable leads={leads} />
        </Card>
      )}

      {tab === "attribution" && (
        <div className="space-y-4">
          <Card title="Lead Acquisition" icon={TrendingUp}>
            <LeadAcquisitionBreakdown breakdown={acquisition} />
          </Card>
          <Card title="First-Touch & Latest-Touch Distribution" icon={Shuffle}>
            <AttributionJourney attribution={attribution} />
          </Card>
          <UtmAttributionCard campaign={campaign} />
        </div>
      )}

      {tab === "timeline" && (
        <Card title="Campaign Timeline & Activity" icon={Clock}>
          <CampaignTimelineView timeline={timeline} />
        </Card>
      )}

      {tab === "governance" && (
        <GovernanceTab
          campaign={campaign}
          isChild={isChild}
          parentApproved={parentApproved}
          busy={busy}
          showRejectBox={showRejectBox}
          rejectReason={rejectReason}
          setRejectReason={setRejectReason}
          setShowRejectBox={setShowRejectBox}
          runAction={runAction}
          campaignId={campaignId}
          timeline={timeline}
        />
      )}
    </div>
  );
}

function LeadsTable({ leads }) {
  if (!leads || leads.length === 0) {
    return <p className="text-sm text-neutral">No leads attributed to this campaign yet.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="table-e">
        <thead>
          <tr>
            <th className="py-2 px-3">Lead</th>
            <th className="py-2 px-3">Stage</th>
            <th className="py-2 px-3">Score</th>
            <th className="py-2 px-3">First Touch</th>
            <th className="py-2 px-3">Latest Touch</th>
            <th className="py-2 px-3">Touchpoints</th>
            <th className="py-2 px-3">Created</th>
          </tr>
        </thead>
        <tbody>
          {leads.map((lead) => (
            <tr key={lead.lead_id}>
              <td className="py-2 px-3">
                <Link to={`/leads/${lead.lead_id}`} className="text-primary font-medium">
                  {lead.name}
                </Link>
              </td>
              <td className="py-2 px-3">
                <StatusBadge stage={lead.stage} />
              </td>
              <td className="py-2 px-3">{scoresUnlocked(lead.stage) ? lead.lead_score : "—"}</td>
              <td className="py-2 px-3">{lead.original_campaign_name ?? "—"}</td>
              <td className="py-2 px-3">{lead.latest_campaign_name ?? "—"}</td>
              <td className="py-2 px-3">{lead.touchpoint_count}</td>
              <td className="py-2 px-3 text-neutral">{formatLongDate(lead.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const UTM_FIELDS = [
  { key: "utm_source", label: "Source" },
  { key: "utm_medium", label: "Medium" },
  { key: "utm_campaign", label: "Campaign" },
  { key: "utm_content", label: "Content" },
  { key: "utm_term", label: "Term" },
];

function UtmAttributionCard({ campaign }) {
  const populated = UTM_FIELDS.filter((f) => campaign[f.key]);
  if (populated.length === 0) return null;
  return (
    <Card title="UTM Attribution" icon={Link2}>
      <div className="grid sm:grid-cols-2 gap-x-6 gap-y-3">
        {populated.map((f) => (
          <InfoRow key={f.key} label={f.label} value={campaign[f.key]} />
        ))}
      </div>
    </Card>
  );
}

function InfoRow({ label, value }) {
  return (
    <div className="flex items-center justify-between text-sm border-b border-gray-50 pb-2 last:border-b-0">
      <span className="text-neutral">{label}</span>
      <span className="text-gray-900 font-medium text-right">{value || "—"}</span>
    </div>
  );
}

const HEALTH_EXPLANATION = {
  no_target_set: "No lead target has been configured for this campaign, so health cannot be assessed.",
  on_track: "The campaign is progressing in line with its configured targets.",
  ahead_of_target: "The campaign is exceeding its configured targets.",
  behind_target: "The campaign is currently below its expected targets.",
  at_risk: "The campaign is significantly behind target with limited time remaining in its window.",
};

function CampaignHealthSummary({ health, targetProgress }) {
  if (!health) return <div className="skeleton h-5 w-28" aria-label="Loading health" />;
  const leadsMetric = targetProgress?.leads;
  const achievementPct =
    leadsMetric && leadsMetric.target != null ? leadsMetric.progress_pct : null;

  return (
    <div>
      <CampaignHealthBadge health={health} />
      {achievementPct != null && (
        <p className="text-sm text-gray-700 mt-2">Lead target achievement: {achievementPct.toFixed(0)}%</p>
      )}
      <p className="text-xs text-neutral mt-1">{HEALTH_EXPLANATION[health.status] ?? ""}</p>
    </div>
  );
}

function RecentLeads({ leads, onViewAll }) {
  if (!leads || leads.length === 0) {
    return <p className="text-sm text-neutral">No leads attributed to this campaign yet.</p>;
  }
  const recent = leads.slice(0, 3);
  return (
    <div>
      <ul className="space-y-2">
        {recent.map((lead) => (
          <li key={lead.lead_id} className="flex items-center justify-between text-sm border-b border-gray-50 pb-2 last:border-b-0">
            <Link to={`/leads/${lead.lead_id}`} className="text-primary font-medium">
              {lead.name}
            </Link>
            <StatusBadge stage={lead.stage} />
          </li>
        ))}
      </ul>
      <button onClick={onViewAll} className="btn-ghost btn-sm mt-3 -ml-3 !text-primary">
        View all {leads.length} lead{leads.length === 1 ? "" : "s"} →
      </button>
    </div>
  );
}

function RecentActivity({ timeline }) {
  if (!timeline || timeline.events.length === 0) {
    return <p className="text-sm text-neutral">No lifecycle events recorded yet.</p>;
  }
  const last = timeline.events[timeline.events.length - 1];
  return (
    <div className="text-sm">
      <p className="font-medium">{last.event}</p>
      <p className="text-xs text-neutral mt-0.5">
        {last.occurred_at ? new Date(last.occurred_at).toLocaleString() : "—"}
        {last.actor ? ` · ${last.actor}` : ""}
      </p>
    </div>
  );
}

function ApprovalHistory({ timeline }) {
  if (!timeline || timeline.events.length === 0) {
    return <p className="text-sm text-neutral">No governance events recorded yet.</p>;
  }
  return (
    <ul className="space-y-2">
      {timeline.events.map((event) => (
        <li key={`${event.event}-${event.occurred_at}`} className="flex items-center justify-between text-sm border-b border-gray-50 pb-2 last:border-b-0">
          <span className="font-medium text-gray-900">{event.event}</span>
          <span className="text-xs text-neutral">
            {event.occurred_at ? new Date(event.occurred_at).toLocaleString() : "—"}
            {event.actor ? ` · ${event.actor}` : ""}
          </span>
        </li>
      ))}
    </ul>
  );
}

function GovernanceTab({ campaign, isChild, parentApproved, busy, showRejectBox, rejectReason, setRejectReason, setShowRejectBox, runAction, campaignId, timeline }) {
  return (
    <div className="space-y-4">
      <Card title="Approval Status" icon={ShieldCheck}>
        <div className="grid md:grid-cols-2 gap-4">
          <GovRow icon={UserRound} iconBg="bg-blue-50 text-blue-600" label="Submitted By" value={campaign.submitted_by} sub={formatLongDateTime(campaign.submitted_at)} />
          <GovRow icon={CheckCircle2} iconBg="bg-success/10 text-success" label="Approved By" value={campaign.approved_by} sub={formatLongDateTime(campaign.approved_at)} />
          <GovRow icon={XCircle} iconBg="bg-danger/10 text-danger" label="Rejected By" value={campaign.rejected_by} sub={formatLongDateTime(campaign.rejected_at)} />
          <GovRow icon={MessageSquare} iconBg="bg-purple-50 text-purple-600" label="Approval Comment" value={campaign.approval_comment} />
        </div>
      </Card>

      <Card title="Approval History" icon={Clock}>
        <ApprovalHistory timeline={timeline} />
      </Card>

      {isChild && (
        <Card title="Governance Actions" icon={Send}>
          {campaign.status === "draft" && (
            <div>
              <button
                disabled={busy || !parentApproved}
                onClick={() => runAction(() => submitCampaignForApproval(campaignId, DEFAULT_ACTOR))}
                className="btn-primary"
              >
                Submit for Approval
              </button>
              {!parentApproved && <p className="text-xs text-warning mt-2">Available once the parent campaign is approved.</p>}
            </div>
          )}
          {campaign.status === "pending_approval" && (
            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <button
                  disabled={busy}
                  onClick={() => runAction(() => approveCampaign(campaignId, DEFAULT_ACTOR, "Approved"))}
                  className="btn bg-success text-white hover:bg-success/90"
                >
                  Approve
                </button>
                <button
                  disabled={busy}
                  onClick={() => setShowRejectBox((v) => !v)}
                  className="btn-secondary hover:!border-danger/40 hover:!text-danger"
                >
                  Reject
                </button>
              </div>
              {showRejectBox && (
                <div className="flex gap-2">
                  <input
                    className="field flex-1"
                    placeholder="Reason for rejection"
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                  />
                  <button
                    disabled={busy}
                    onClick={() => runAction(() => rejectCampaign(campaignId, DEFAULT_ACTOR, rejectReason || null)).then(() => setShowRejectBox(false))}
                    className="btn bg-danger text-white hover:bg-danger/90"
                  >
                    Confirm Reject
                  </button>
                </div>
              )}
            </div>
          )}
          {campaign.status === "rejected" && (
            <button
              disabled={busy}
              onClick={() => runAction(() => setCampaignStatus(campaignId, "draft"))}
              className="btn-secondary"
            >
              Resubmit (Move to Draft)
            </button>
          )}
          {campaign.status === "approved" && <p className="pill-success">Approved</p>}
          {!["draft", "pending_approval", "rejected", "approved"].includes(campaign.status) && (
            <p className="text-sm text-neutral">No governance actions available for this status.</p>
          )}
        </Card>
      )}
    </div>
  );
}

function formatLongDate(isoDate) {
  if (!isoDate) return "—";
  return new Date(isoDate).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

function formatLongDateTime(isoDate) {
  if (!isoDate) return "—";
  return new Date(isoDate).toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
}

function Card({ title, icon: Icon, children }) {
  return (
    <section className="card p-5">
      <h2 className="flex items-center gap-2.5 text-[15px] font-semibold text-gray-900 mb-4">
        {Icon && (
          <span className="w-8 h-8 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center shrink-0">
            <Icon size={16} strokeWidth={1.9} />
          </span>
        )}
        {title}
      </h2>
      {children}
    </section>
  );
}

function KpiStat({ icon: Icon, label, value }) {
  return (
    <div className="flex items-center gap-2.5 rounded-xl border border-gray-100 bg-gray-50/50 px-3 py-2.5 transition-colors hover:border-gray-200 hover:bg-surface">
      {Icon && (
        <span className="w-8 h-8 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
          <Icon size={15} strokeWidth={1.9} />
        </span>
      )}
      <div className="min-w-0">
        <p className="text-neutral text-[11px] leading-tight truncate">{label}</p>
        <p className="font-semibold text-sm leading-tight text-gray-900 tabular-nums mt-0.5">{value}</p>
      </div>
    </div>
  );
}

function GovRow({ icon: Icon, iconBg, label, value, sub }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-gray-100 p-3">
      <span className={`w-9 h-9 rounded-full flex items-center justify-center shrink-0 ${iconBg}`}>
        <Icon size={15} />
      </span>
      <div className="min-w-0">
        <p className="text-neutral text-[11px]">{label}</p>
        <p className="text-sm text-gray-900 truncate">{value || "Not available"}</p>
        {sub && sub !== "—" && <p className="text-[11px] text-neutral">{sub}</p>}
      </div>
    </div>
  );
}
