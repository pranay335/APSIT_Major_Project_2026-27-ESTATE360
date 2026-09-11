import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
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
  digital: { icon: "📣", bg: "bg-gradient-to-br from-purple-400 via-pink-500 to-orange-400" },
  portal: { icon: "🌐", bg: "bg-emerald-500" },
  offline: { icon: "📍", bg: "bg-amber-500" },
  referral: { icon: "🤝", bg: "bg-purple-500" },
};

const DEFAULT_ACTOR = "Marketing Admin"; // no auth/RBAC exists yet — placeholder actor, never a fabricated named person

const TABS = [
  { id: "overview", label: "Overview", icon: "▦" },
  { id: "performance", label: "Performance", icon: "📈" },
  { id: "leads", label: "Leads", icon: "👤" },
  { id: "attribution", label: "Attribution", icon: "🔀" },
  { id: "timeline", label: "Timeline", icon: "🕐" },
  { id: "governance", label: "Governance", icon: "🛡" },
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

  if (error && !campaign) return <p className="text-danger p-6">{error}</p>;
  if (!campaign || !performance) return <p className="text-neutral p-6">Loading...</p>;

  const isChild = campaign.type === "child";
  const iconStyle = CHANNEL_ICON[campaign.source_type] ?? CHANNEL_ICON.digital;
  const actions = NON_GOVERNED_ACTIONS[campaign.status] ?? [];

  return (
    <div className="max-w-5xl mx-auto px-6 py-6">
      <div className="flex items-center justify-between mb-4">
        <Link to="/campaigns" className="text-sm text-primary">
          ← Back to Campaigns
        </Link>
        {isChild && campaign.status === "draft" && (
          <button
            disabled={busy}
            onClick={() => runAction(() => submitCampaignForApproval(campaignId, DEFAULT_ACTOR))}
            className="flex items-center gap-1.5 bg-primary text-white text-sm font-medium rounded-lg px-4 py-2 hover:bg-primary/90 disabled:opacity-50"
          >
            <span>➤</span> Submit for Approval
          </button>
        )}
        {isChild && campaign.status === "pending_approval" && (
          <div className="flex items-center gap-2">
            <button
              disabled={busy}
              onClick={() => runAction(() => approveCampaign(campaignId, DEFAULT_ACTOR, "Approved"))}
              className="text-sm px-4 py-2 rounded-lg bg-success text-white hover:bg-success/90 disabled:opacity-50"
            >
              Approve
            </button>
            <button
              disabled={busy}
              onClick={() => setShowRejectBox((v) => !v)}
              className="text-sm px-4 py-2 rounded-lg border border-danger text-danger hover:bg-danger/5 disabled:opacity-50"
            >
              Reject
            </button>
          </div>
        )}
      </div>

      {showRejectBox && (
        <div className="flex gap-2 mb-4">
          <input
            className="flex-1 border rounded-lg px-3 py-2 text-sm"
            placeholder="Reason for rejection"
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
          />
          <button
            disabled={busy}
            onClick={() => runAction(() => rejectCampaign(campaignId, DEFAULT_ACTOR, rejectReason || null)).then(() => setShowRejectBox(false))}
            className="text-sm px-4 py-2 bg-danger text-white rounded-lg disabled:opacity-50"
          >
            Confirm Reject
          </button>
        </div>
      )}

      {/* Compact header — detailed governance metadata lives in the
          Governance tab, not here (spec: reduce header height). */}
      <div className="border border-gray-200 rounded-xl p-5 bg-white mb-4">
        <div className="flex items-start justify-between">
          <div className="flex items-start gap-3">
            <span className={`w-12 h-12 rounded-xl flex items-center justify-center text-xl text-white shrink-0 ${iconStyle.bg}`}>
              {iconStyle.icon}
            </span>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-semibold text-gray-900">{campaign.name}</h1>
                <CampaignStatusBadge status={campaign.status} />
                <CampaignHealthBadge health={health} />
              </div>
              <p className="text-xs text-neutral mt-0.5">
                Child Campaign · {campaign.source_type}
                {campaign.end_date
                  ? ` · ${formatLongDate(campaign.start_date)} – ${formatLongDate(campaign.end_date)}`
                  : ` · Started ${formatLongDate(campaign.start_date)}`}
              </p>
              {parentCampaign && (
                <p className="text-xs text-neutral mt-0.5">
                  <Link to={`/campaigns/${parentCampaign.id}`} className="text-primary hover:underline">
                    {parentCampaign.name}
                  </Link>
                  <span className="mx-1">→</span>
                  <span className="text-gray-700">{campaign.name}</span>
                </p>
              )}
            </div>
          </div>
          <div className="relative">
            <button
              onClick={() => setMenuOpen((v) => !v)}
              className="w-8 h-8 rounded-lg hover:bg-gray-100 flex items-center justify-center text-neutral"
            >
              ⋮
            </button>
            {menuOpen && (
              <div className="absolute right-0 mt-1 w-40 bg-white border rounded-lg shadow-lg py-1 z-10">
                {actions.map((a) => (
                  <button
                    key={a.to}
                    disabled={busy}
                    onClick={() => {
                      setMenuOpen(false);
                      runAction(() => setCampaignStatus(campaignId, a.to));
                    }}
                    className="w-full text-left px-3 py-2 text-sm hover:bg-gray-50 disabled:opacity-50"
                  >
                    {a.label}
                  </button>
                ))}
                {actions.length === 0 && <p className="px-3 py-2 text-xs text-neutral">No actions available</p>}
              </div>
            )}
          </div>
        </div>
        {error && <p className="text-danger text-sm mt-3">{error}</p>}
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b border-gray-200 mb-5">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`flex items-center gap-1.5 text-sm px-3 py-2.5 border-b-2 -mb-px ${
              tab === t.id ? "border-primary text-primary font-medium" : "border-transparent text-neutral hover:text-gray-700"
            }`}
          >
            <span className="text-xs">{t.icon}</span>
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <div className="space-y-4">
          <Card title="Campaign Information" icon="ℹ">
            <div className="grid grid-cols-2 gap-x-6 gap-y-3">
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
            <Card title="Campaign Objective" icon="🎯">
              <p className="text-sm text-gray-700">{campaign.description}</p>
            </Card>
          )}

          <Card title="Campaign Health" icon="◉">
            <CampaignHealthSummary health={health} targetProgress={targetProgress} />
          </Card>

          <Card title="Targets & Progress" icon="◎">
            <div className="grid grid-cols-3 gap-3">
              <ProgressMetric metric={targetProgress?.leads} />
              <ProgressMetric metric={targetProgress?.qualified} />
              <ProgressMetric metric={targetProgress?.site_visits} />
              <ProgressMetric metric={targetProgress?.bookings} />
              <ProgressMetric metric={targetProgress?.revenue} />
            </div>
          </Card>

          <Card title="Data Quality & Insights" icon="🛡">
            <div className="space-y-4">
              <div>
                <p className="text-xs font-medium text-neutral mb-2">Data Quality</p>
                <DataQualityAlert health={funnelHealth} performance={performance} />
              </div>
              <div>
                <p className="text-xs font-medium text-neutral mb-2">NEXUS Insights</p>
                <IntelligenceCard intelligence={intelligence} />
              </div>
            </div>
          </Card>

          <div className="grid grid-cols-2 gap-4">
            <Card title="Recent Leads" icon="👤">
              <RecentLeads leads={leads} onViewAll={() => setTab("leads")} />
            </Card>
            <Card title="Recent Activity" icon="🕐">
              <RecentActivity timeline={timeline} />
              <button onClick={() => setTab("timeline")} className="inline-block mt-3 text-primary text-sm font-medium">
                View Timeline →
              </button>
            </Card>
          </div>
        </div>
      )}

      {tab === "performance" && (
        <div className="space-y-4">
          <Card title="Performance KPIs" icon="📊">
            <div className="grid grid-cols-4 gap-3">
              <KpiStat icon="💳" label="Budget" value={formatCurrency(performance.budget)} />
              <KpiStat icon="⇄" label="Actual Spend" value={formatCurrency(performance.actual_spend)} />
              <KpiStat icon="👥" label="Leads" value={formatNumber(performance.leads_generated)} />
              <KpiStat icon="👤" label="Qualified" value={formatNumber(performance.qualified_leads)} />
              <KpiStat icon="👁" label="Site Visits" value={formatNumber(performance.site_visits)} />
              <KpiStat icon="📅" label="Bookings" value={formatNumber(performance.bookings)} />
              <KpiStat icon="₹" label="Revenue" value={formatCurrency(performance.revenue)} />
              <KpiStat icon="📈" label="ROI" value={formatPercent(performance.roi)} />
            </div>
            <div className="grid grid-cols-4 gap-3 mt-3">
              <KpiStat label="Cost / Lead" value={formatCurrency(performance.cost_per_lead)} />
              <KpiStat label="Cost / Qualified Lead" value={formatCurrency(performance.cost_per_qualified_lead)} />
              <KpiStat label="Cost / Site Visit" value={formatCurrency(performance.cost_per_site_visit)} />
              <KpiStat label="Cost / Booking" value={formatCurrency(performance.cost_per_booking)} />
            </div>
          </Card>
          <Card title="Conversion Funnel" icon="▽">
            <ConversionFunnel funnel={funnel} />
          </Card>
        </div>
      )}

      {tab === "leads" && (
        <Card title={`Leads (${leads.length})`} icon="👤">
          <LeadsTable leads={leads} />
        </Card>
      )}

      {tab === "attribution" && (
        <div className="space-y-4">
          <Card title="Lead Acquisition" icon="📈">
            <LeadAcquisitionBreakdown breakdown={acquisition} />
          </Card>
          <Card title="First-Touch & Latest-Touch Distribution" icon="🔀">
            <AttributionJourney attribution={attribution} />
          </Card>
          <UtmAttributionCard campaign={campaign} />
        </div>
      )}

      {tab === "timeline" && (
        <Card title="Campaign Timeline & Activity" icon="🕐">
          <CampaignTimelineView timeline={timeline} />
        </Card>
      )}

      {tab === "governance" && (
        <GovernanceTab
          campaign={campaign}
          isChild={isChild}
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
      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="text-left border-b text-neutral">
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
            <tr key={lead.lead_id} className="border-b last:border-b-0 hover:bg-gray-50">
              <td className="py-2 px-3">
                <Link to={`/leads/${lead.lead_id}`} className="text-primary font-medium">
                  {lead.name}
                </Link>
              </td>
              <td className="py-2 px-3">
                <StatusBadge stage={lead.stage} />
              </td>
              <td className="py-2 px-3">{lead.lead_score}</td>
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
    <Card title="UTM Attribution" icon="🔗">
      <div className="grid grid-cols-2 gap-x-6 gap-y-3">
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
  if (!health) return <p className="text-sm text-neutral">Loading...</p>;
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
      <button onClick={onViewAll} className="inline-block mt-3 text-primary text-sm font-medium">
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

function GovernanceTab({ campaign, isChild, busy, showRejectBox, rejectReason, setRejectReason, setShowRejectBox, runAction, campaignId, timeline }) {
  return (
    <div className="space-y-4">
      <Card title="Approval Status" icon="🛡">
        <div className="grid grid-cols-2 gap-4">
          <GovRow icon="👤" iconBg="bg-blue-50 text-blue-600" label="Submitted By" value={campaign.submitted_by} sub={formatLongDateTime(campaign.submitted_at)} />
          <GovRow icon="✓" iconBg="bg-success/10 text-success" label="Approved By" value={campaign.approved_by} sub={formatLongDateTime(campaign.approved_at)} />
          <GovRow icon="✕" iconBg="bg-danger/10 text-danger" label="Rejected By" value={campaign.rejected_by} sub={formatLongDateTime(campaign.rejected_at)} />
          <GovRow icon="💬" iconBg="bg-purple-50 text-purple-600" label="Approval Comment" value={campaign.approval_comment} />
        </div>
      </Card>

      <Card title="Approval History" icon="🕐">
        <ApprovalHistory timeline={timeline} />
      </Card>

      {isChild && (
        <Card title="Governance Actions" icon="➤">
          {campaign.status === "draft" && (
            <button
              disabled={busy}
              onClick={() => runAction(() => submitCampaignForApproval(campaignId, DEFAULT_ACTOR))}
              className="bg-primary text-white text-sm font-medium rounded-lg px-4 py-2 hover:bg-primary/90 disabled:opacity-50"
            >
              Submit for Approval
            </button>
          )}
          {campaign.status === "pending_approval" && (
            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <button
                  disabled={busy}
                  onClick={() => runAction(() => approveCampaign(campaignId, DEFAULT_ACTOR, "Approved"))}
                  className="text-sm px-4 py-2 rounded-lg bg-success text-white hover:bg-success/90 disabled:opacity-50"
                >
                  Approve
                </button>
                <button
                  disabled={busy}
                  onClick={() => setShowRejectBox((v) => !v)}
                  className="text-sm px-4 py-2 rounded-lg border border-danger text-danger hover:bg-danger/5 disabled:opacity-50"
                >
                  Reject
                </button>
              </div>
              {showRejectBox && (
                <div className="flex gap-2">
                  <input
                    className="flex-1 border rounded-lg px-3 py-2 text-sm"
                    placeholder="Reason for rejection"
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                  />
                  <button
                    disabled={busy}
                    onClick={() => runAction(() => rejectCampaign(campaignId, DEFAULT_ACTOR, rejectReason || null)).then(() => setShowRejectBox(false))}
                    className="text-sm px-4 py-2 bg-danger text-white rounded-lg disabled:opacity-50"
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
              className="text-sm px-4 py-2 rounded-lg border text-neutral hover:bg-gray-50 disabled:opacity-50"
            >
              Resubmit (Move to Draft)
            </button>
          )}
          {campaign.status === "approved" && <p className="text-sm text-success">✓ Approved</p>}
          {!["draft", "pending_approval", "rejected", "approved"].includes(campaign.status) && (
            <p className="text-sm text-neutral">No governance actions available for this status.</p>
          )}
        </Card>
      )}
    </div>
  );
}

function Card({ title, icon, children }) {
  return (
    <section className="border border-gray-200 rounded-xl p-5 bg-white">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-gray-900 mb-4">
        <span className="text-primary text-xs">{icon}</span>
        {title}
      </h2>
      {children}
    </section>
  );
}

function KpiStat({ icon, label, value }) {
  return (
    <div className="flex items-center gap-2.5 border border-gray-100 rounded-lg px-3 py-2.5">
      {icon && (
        <span className="w-8 h-8 rounded-md bg-gray-50 flex items-center justify-center text-sm shrink-0">
          {icon}
        </span>
      )}
      <div className="min-w-0">
        <p className="text-neutral text-[11px] leading-tight truncate">{label}</p>
        <p className="font-semibold text-sm leading-tight">{value}</p>
      </div>
    </div>
  );
}

function GovRow({ icon, iconBg, label, value, sub }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className={`w-8 h-8 rounded-full flex items-center justify-center text-xs shrink-0 ${iconBg}`}>{icon}</span>
      <div>
        <p className="text-neutral text-[11px]">{label}</p>
        <p className="text-sm">{value || "Not available"}</p>
        {sub && sub !== "—" && <p className="text-[11px] text-neutral">{sub}</p>}
      </div>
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
