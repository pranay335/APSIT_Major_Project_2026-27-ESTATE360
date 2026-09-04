import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  approveCampaign,
  getCampaign,
  getCampaignAcquisition,
  getCampaignAttribution,
  getCampaignChannels,
  getCampaignFunnel,
  getCampaignFunnelHealth,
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
import ProgressMetric from "../components/ProgressMetric";
import ConversionFunnel from "../components/ConversionFunnel";
import DataQualityAlert from "../components/DataQualityAlert";
import LeadAcquisitionBreakdown from "../components/LeadAcquisitionBreakdown";
import CampaignLeadsList from "../components/CampaignLeadsList";
import AttributionJourney from "../components/AttributionJourney";
import CampaignTimelineView from "../components/CampaignTimelineView";
import IntelligenceCard from "../components/IntelligenceCard";
import { formatCurrency, formatNumber, formatPercent } from "../utils/format";

// Campaign Detail — tabbed layout (Overview / Performance / Leads /
// Attribution / Timeline / Activity), governed approval actions, and
// governance-status visibility. Every section reads real backend data;
// unavailable metrics render "—", never fabricated.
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
  { id: "activity", label: "Activity", icon: "☰" },
];

export default function CampaignDetail() {
  const { campaignId } = useParams();
  const [campaign, setCampaign] = useState(null);
  const [performance, setPerformance] = useState(null);
  const [targetProgress, setTargetProgress] = useState(null);
  const [funnel, setFunnel] = useState(null);
  const [funnelHealth, setFunnelHealth] = useState(null);
  const [acquisition, setAcquisition] = useState(null);
  const [leads, setLeads] = useState([]);
  const [attribution, setAttribution] = useState(null);
  const [timeline, setTimeline] = useState(null);
  const [intelligence, setIntelligence] = useState(null);
  const [channels, setChannels] = useState([]);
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
      getCampaignFunnel(campaignId),
      getCampaignFunnelHealth(campaignId),
      getCampaignAcquisition(campaignId),
      getCampaignLeads(campaignId),
      getCampaignAttribution(campaignId),
      getCampaignTimeline(campaignId),
      getCampaignIntelligence(campaignId),
    ]).then(
      ([campaignData, perf, targets, funnelData, health, acq, leadsData, attr, tl, intel]) => {
        setCampaign(campaignData);
        setPerformance(perf);
        setTargetProgress(targets);
        setFunnel(funnelData);
        setFunnelHealth(health);
        setAcquisition(acq);
        setLeads(leadsData);
        setAttribution(attr);
        setTimeline(tl);
        setIntelligence(intel);
        if (campaignData.type === "parent") {
          return getCampaignChannels(campaignId).then(setChannels);
        }
        setChannels([]);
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

  const actions = NON_GOVERNED_ACTIONS[campaign.status] ?? [];
  const isChild = campaign.type === "child";
  const iconStyle = CHANNEL_ICON[campaign.source_type] ?? CHANNEL_ICON.digital;
  const isBehind = performance.leads_generated === 0 && campaign.status === "active";
  const bookingConversion = performance.leads_generated > 0 ? performance.bookings / performance.leads_generated : null;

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

      {/* Header card */}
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
              </div>
              <p className="text-xs text-neutral mt-0.5">
                {campaign.source_type} · 📅 Started on {formatLongDate(campaign.start_date)}
                {campaign.project_name ? ` · ${campaign.project_name}` : ""}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-full whitespace-nowrap ${
                isBehind ? "bg-warning/10 text-warning" : "bg-success/10 text-success"
              }`}
            >
              <span className="text-[10px]">{isBehind ? "⚠" : "●"}</span>
              {isBehind ? "Behind Target" : "On Track"}
            </span>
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
        </div>

        {isChild && (
          <div className="border-t border-gray-100 mt-4 pt-4">
            <p className="text-xs font-medium text-neutral mb-3">Governance Status</p>
            <div className="grid grid-cols-4 gap-4">
              <GovRow icon="👤" iconBg="bg-blue-50 text-blue-600" label="Submitted By" value={campaign.submitted_by} />
              <GovRow icon="✓" iconBg="bg-success/10 text-success" label="Approved By" value={campaign.approved_by} />
              <GovRow icon="✕" iconBg="bg-danger/10 text-danger" label="Rejected By" value={campaign.rejected_by} />
              <GovRow icon="💬" iconBg="bg-purple-50 text-purple-600" label="Approval Comment" value={campaign.approval_comment} />
            </div>
          </div>
        )}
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
          <Card title="Targets & Progress" icon="◎">
            <div className="grid grid-cols-3 gap-3">
              <ProgressMetric metric={targetProgress?.leads} />
              <ProgressMetric metric={targetProgress?.qualified} />
              <ProgressMetric metric={targetProgress?.site_visits} />
              <ProgressMetric metric={targetProgress?.bookings} />
              <ProgressMetric metric={targetProgress?.revenue} />
            </div>
          </Card>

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

          <div className="grid grid-cols-2 gap-4">
            <Card title="Funnel" icon="▽">
              <ConversionFunnel funnel={funnel} />
            </Card>
            <Card title="Lead Acquisition" icon="📈">
              <LeadAcquisitionBreakdown breakdown={acquisition} />
            </Card>
          </div>

          <Card title="Leads Generated" icon="👤">
            <CampaignLeadsList leads={leads} campaignId={campaignId} limit={5} />
          </Card>

          <div className="grid grid-cols-2 gap-4">
            <Card title="Cross-Channel Attribution" icon="👥">
              <AttributionJourney attribution={attribution} />
            </Card>
            <Card title="Data Quality & Intelligence" icon="🛡">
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
          </div>

          <Card title="Campaign Timeline" icon="🕐">
            <CampaignTimelineView timeline={timeline} />
          </Card>

          {campaign.type === "parent" && channels.length > 0 && <ChannelTable channels={channels} />}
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
          </Card>
          <Card title="Funnel" icon="▽">
            <ConversionFunnel funnel={funnel} />
          </Card>
          {campaign.type === "parent" && channels.length > 0 && <ChannelTable channels={channels} />}
        </div>
      )}

      {tab === "leads" && (
        <Card title="Leads Generated" icon="👤">
          <CampaignLeadsList leads={leads} campaignId={campaignId} limit={leads.length} />
        </Card>
      )}

      {tab === "attribution" && (
        <div className="space-y-4">
          <Card title="Lead Acquisition" icon="📈">
            <LeadAcquisitionBreakdown breakdown={acquisition} />
          </Card>
          <Card title="Cross-Channel Attribution" icon="👥">
            <AttributionJourney attribution={attribution} />
          </Card>
        </div>
      )}

      {tab === "timeline" && (
        <Card title="Campaign Timeline" icon="🕐">
          <CampaignTimelineView timeline={timeline} />
        </Card>
      )}

      {tab === "activity" && (
        <Card title="Activity & Audit Trail" icon="☰">
          <p className="text-sm text-neutral">
            Campaign activity tracking and detailed audit history will be available in a future release.
          </p>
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

function GovRow({ icon, iconBg, label, value }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className={`w-8 h-8 rounded-full flex items-center justify-center text-xs shrink-0 ${iconBg}`}>{icon}</span>
      <div>
        <p className="text-neutral text-[11px]">{label}</p>
        <p className="text-sm">{value || "Not available"}</p>
      </div>
    </div>
  );
}

function ChannelTable({ channels }) {
  const bestLeadVolume = maxBy(channels, (c) => c.performance.leads_generated);
  const bestQualRate = maxBy(channels.filter((c) => c.performance.qualification_rate != null), (c) => c.performance.qualification_rate);
  const lowestCpl = minBy(channels.filter((c) => c.performance.cost_per_lead != null), (c) => c.performance.cost_per_lead);
  const bestBookings = maxBy(channels.filter((c) => c.performance.bookings > 0), (c) => c.performance.bookings);

  return (
    <Card title="Channel Performance" icon="📊">
      <div className="flex gap-4 flex-wrap mb-3 text-xs">
        {bestLeadVolume && <Highlight label="Best Lead Volume" name={bestLeadVolume.name} />}
        {bestQualRate && <Highlight label="Best Qualification Rate" name={bestQualRate.name} />}
        {lowestCpl && <Highlight label="Lowest CPL" name={lowestCpl.name} />}
        {bestBookings && <Highlight label="Best Booking Volume" name={bestBookings.name} />}
      </div>
      <div className="border rounded-lg overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="text-left border-b text-neutral">
              <th className="py-2 px-3">Channel</th>
              <th className="py-2 px-3">Status</th>
              <th className="py-2 px-3">Leads</th>
              <th className="py-2 px-3">Qualified</th>
              <th className="py-2 px-3">Visits</th>
              <th className="py-2 px-3">Bookings</th>
              <th className="py-2 px-3">CPL</th>
              <th className="py-2 px-3">Qual. Rate</th>
            </tr>
          </thead>
          <tbody>
            {channels.map((row) => (
              <tr key={row.campaign_id} className="border-b last:border-b-0">
                <td className="py-2 px-3">
                  <Link to={`/campaigns/${row.campaign_id}`} className="text-primary">
                    {row.name}
                  </Link>
                </td>
                <td className="py-2 px-3">
                  <CampaignStatusBadge status={row.status} />
                </td>
                <td className="py-2 px-3">{formatNumber(row.performance.leads_generated)}</td>
                <td className="py-2 px-3">{formatNumber(row.performance.qualified_leads)}</td>
                <td className="py-2 px-3">{formatNumber(row.performance.site_visits)}</td>
                <td className="py-2 px-3">{formatNumber(row.performance.bookings)}</td>
                <td className="py-2 px-3">{formatCurrency(row.performance.cost_per_lead)}</td>
                <td className="py-2 px-3">{formatPercent(row.performance.qualification_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Highlight({ label, name }) {
  return (
    <span className="px-2 py-1 bg-primary/10 text-primary rounded">
      {label}: <span className="font-medium">{name}</span>
    </span>
  );
}

function maxBy(arr, fn) {
  if (!arr || arr.length === 0) return null;
  return arr.reduce((best, item) => (fn(item) > fn(best) ? item : best), arr[0]);
}

function minBy(arr, fn) {
  if (!arr || arr.length === 0) return null;
  return arr.reduce((best, item) => (fn(item) < fn(best) ? item : best), arr[0]);
}

function formatLongDate(isoDate) {
  if (!isoDate) return "—";
  return new Date(isoDate).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
