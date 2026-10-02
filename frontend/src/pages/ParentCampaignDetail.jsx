import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeftRight, BarChart3, CalendarCheck, CheckCircle2, ChevronRight, Clock, CreditCard, Eye, Filter, Globe, Handshake, IndianRupee, LayoutGrid, MapPin, Megaphone, MessageSquare, MoreHorizontal, Plus, Puzzle, Search, Send, ShieldCheck, Shuffle, Target, TrendingUp, UserRound, Users, XCircle } from "lucide-react";
import Tabs from "../components/ui/Tabs";
import { DetailPageSkeleton, ErrorState, InlineError } from "../components/ui/States";
import {
  approveCampaign,
  getCampaign,
  getCampaignAcquisition,
  getCampaignAttribution,
  getCampaignChannels,
  getCampaignChildren,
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
import CompactFunnel from "../components/CompactFunnel";
import DataQualityAlert from "../components/DataQualityAlert";
import LeadAcquisitionBreakdown from "../components/LeadAcquisitionBreakdown";
import CampaignLeadsList from "../components/CampaignLeadsList";
import AttributionJourney from "../components/AttributionJourney";
import CampaignTimelineView from "../components/CampaignTimelineView";
import IntelligenceCard from "../components/IntelligenceCard";
import { formatCurrency, formatNumber, formatPercent } from "../utils/format";

// Parent Campaign Detail — "how is this overall marketing initiative
// performing?" Aggregates its Child Campaigns via the existing
// campaign_id/original_campaign_id-based backend aggregation (Feature 3's
// unique-lead-safe rollup, see campaign/service.py _resolve_campaign_ids) —
// no separate Parent-only aggregation logic is introduced here. Every
// number displayed is fetched from the same endpoints Child Campaign
// Detail uses, since those endpoints already resolve a Parent to its
// children's leads/pre-leads.
const DEFAULT_ACTOR = "Marketing Admin"; // no auth/RBAC exists yet — placeholder actor, never a fabricated named person

const NON_GOVERNED_ACTIONS = {
  draft: [],
  pending_approval: [],
  approved: [],
  rejected: [],
  scheduled: [],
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

const TABS = [
  { id: "overview", label: "Overview", icon: LayoutGrid },
  { id: "performance", label: "Performance", icon: TrendingUp },
  { id: "children", label: "Child Campaigns", icon: Puzzle },
  { id: "leads", label: "Leads", icon: UserRound },
  { id: "attribution", label: "Attribution", icon: Shuffle },
  { id: "timeline", label: "Timeline", icon: Clock },
  { id: "governance", label: "Governance", icon: ShieldCheck },
];

export default function ParentCampaignDetail() {
  const { campaignId } = useParams();
  const [campaign, setCampaign] = useState(null);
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
  const [children, setChildren] = useState([]);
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
      getCampaignHealth(campaignId),
      getCampaignFunnel(campaignId),
      getCampaignFunnelHealth(campaignId),
      getCampaignAcquisition(campaignId),
      getCampaignLeads(campaignId),
      getCampaignAttribution(campaignId),
      getCampaignTimeline(campaignId),
      getCampaignIntelligence(campaignId),
      getCampaignChildren(campaignId),
      getCampaignChannels(campaignId),
    ]).then(
      ([campaignData, perf, targets, healthData, funnelData, funnelHealthData, acq, leadsData, attr, tl, intel, childrenData, channelsData]) => {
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
        setChildren(childrenData);
        setChannels(channelsData);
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

  // Merge CampaignOut (governance/budget/date fields) with ChannelPerformance
  // (aggregated performance per child) — both already exist; no new backend
  // endpoint needed to build the operational Child Campaigns table.
  const childRows = useMemo(() => {
    const perfById = Object.fromEntries(channels.map((c) => [c.campaign_id, c.performance]));
    return children.map((c) => ({ ...c, performance: perfById[c.id] ?? null }));
  }, [children, channels]);

  const statusCounts = useMemo(() => {
    const counts = {};
    for (const c of children) counts[c.status] = (counts[c.status] ?? 0) + 1;
    return counts;
  }, [children]);

  if (error && !campaign) {
    return (
      <div className="page">
        <ErrorState title="Unable to load this campaign" description="It may have been removed, or the API is unavailable." />
      </div>
    );
  }
  if (!campaign || !performance) return <DetailPageSkeleton />;

  const iconStyle = CHANNEL_ICON[campaign.source_type] ?? CHANNEL_ICON.digital;
  const HeaderIcon = iconStyle.icon;
  const actions = NON_GOVERNED_ACTIONS[campaign.status] ?? [];

  return (
    <div className="page">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-xs text-neutral mb-4">
        <Link to="/campaigns" className="hover:text-gray-900 transition-colors">
          Campaigns
        </Link>
        <ChevronRight size={12} className="text-gray-400" />
        <span className="text-gray-700 truncate">{campaign.name}</span>
      </nav>

      {/* Compact header — detailed governance metadata lives in the
          Governance tab, not here. */}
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
                <span className="pill-primary">Parent campaign</span>
                <CampaignStatusBadge status={campaign.status} />
                <CampaignHealthBadge health={health} />
              </div>
              <p className="text-sm text-neutral mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="capitalize">{campaign.source_type}</span>
                <span className="text-gray-300">·</span>
                <span className="flex items-center gap-1">
                  <CalendarCheck size={13} /> Started {formatLongDate(campaign.start_date)}
                  {campaign.end_date ? ` – ${formatLongDate(campaign.end_date)}` : ""}
                </span>
                {campaign.project_name && (
                  <>
                    <span className="text-gray-300">·</span>
                    <span>{campaign.project_name}</span>
                  </>
                )}
                {campaign.campaign_owner && (
                  <>
                    <span className="text-gray-300">·</span>
                    <span>Owner: {campaign.campaign_owner}</span>
                  </>
                )}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {campaign.status === "draft" && (
              <button disabled={busy} onClick={() => runAction(() => submitCampaignForApproval(campaignId, DEFAULT_ACTOR))} className="btn-secondary">
                <Send size={14} /> Submit for approval
              </button>
            )}
            <Link to={`/campaigns/new?parentId=${campaignId}`} className="btn-primary btn-shine">
              <Plus size={15} /> Child campaign
            </Link>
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
        {error && (
          <div className="relative mt-4">
            <InlineError>{error}</InlineError>
          </div>
        )}
      </div>

      <Tabs tabs={TABS} value={tab} onChange={setTab} ariaLabel="Campaign sections" />

      {tab === "overview" && (
        <div className="space-y-4">
          <Card title="Targets & Progress" icon={Target}>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              <ProgressMetric metric={targetProgress?.leads} />
              <ProgressMetric metric={targetProgress?.qualified} />
              <ProgressMetric metric={targetProgress?.site_visits} />
              <ProgressMetric metric={targetProgress?.bookings} />
              <ProgressMetric metric={targetProgress?.revenue} />
            </div>
          </Card>

          <div className="grid md:grid-cols-2 gap-4">
            <Card title="Aggregate KPI Summary" icon={BarChart3}>
              <div className="grid sm:grid-cols-2 gap-3">
                <KpiStat icon={Users} label="Unique Leads" value={formatNumber(performance.leads_generated)} />
                <KpiStat icon={UserRound} label="Qualified" value={formatNumber(performance.qualified_leads)} />
                <KpiStat icon={CalendarCheck} label="Bookings" value={formatNumber(performance.bookings)} />
                <KpiStat icon={CheckCircle2} label="Qualification Rate" value={formatPercent(performance.qualification_rate)} />
              </div>
            </Card>
            <Card title="Funnel" icon={Filter}>
              <CompactFunnel funnel={funnel} />
            </Card>
          </div>

          <ChildCampaignSummaryTable childRows={childRows} onViewAll={() => setTab("children")} />

          <Card title="Campaign Insights & Data Quality" icon={ShieldCheck}>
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

          <Card title="Recent Activity" icon={Clock}>
            <RecentActivity timeline={timeline} />
            <Link to="#" onClick={() => setTab("timeline")} className="btn-ghost btn-sm mt-3 -ml-3 !text-primary">
              View Timeline →
            </Link>
          </Card>
        </div>
      )}

      {tab === "performance" && (
        <div className="space-y-4">
          <Card title="Performance KPIs" icon={BarChart3}>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <KpiStat icon={CreditCard} label="Budget" value={formatCurrency(performance.budget)} />
              <KpiStat icon={ArrowLeftRight} label="Actual Spend" value={formatCurrency(performance.actual_spend)} />
              <KpiStat icon={Users} label="Unique Leads" value={formatNumber(performance.leads_generated)} />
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

          <BudgetOverview campaign={campaign} performance={performance} childRows={childRows} />

          <ChildCampaignComparison childRows={childRows} />
        </div>
      )}

      {tab === "children" && (
        <ChildCampaignsTab campaignId={campaignId} childRows={childRows} statusCounts={statusCounts} />
      )}

      {tab === "leads" && (
        <Card title={`Leads Generated (${leads.length})`} icon={UserRound}>
          <CampaignLeadsList leads={leads} campaignId={campaignId} limit={leads.length} />
        </Card>
      )}

      {tab === "attribution" && (
        <div className="space-y-4">
          <Card title="Lead Acquisition by Child Campaign" icon={TrendingUp}>
            <LeadAcquisitionBreakdown breakdown={acquisition} />
          </Card>
          <Card title="Cross-Channel Attribution" icon={Users}>
            <AttributionJourney attribution={attribution} />
          </Card>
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
          busy={busy}
          showRejectBox={showRejectBox}
          rejectReason={rejectReason}
          setRejectReason={setRejectReason}
          setShowRejectBox={setShowRejectBox}
          runAction={runAction}
          campaignId={campaignId}
        />
      )}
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

function ChildCampaignSummaryTable({ childRows, onViewAll }) {
  return (
    <Card title="Child Campaign Performance" icon={Puzzle}>
      {childRows.length === 0 ? (
        <EmptyChildrenState />
      ) : (
        <>
          <div className="rounded-xl border border-gray-200 overflow-x-auto">
            <table className="table-e">
              <thead>
                <tr>
                  <th className="py-2 px-3">Child Campaign</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Budget</th>
                  <th className="py-2 px-3">Spend</th>
                  <th className="py-2 px-3">Leads</th>
                  <th className="py-2 px-3">Qualified</th>
                  <th className="py-2 px-3">Bookings</th>
                  <th className="py-2 px-3">Qual. Rate</th>
                </tr>
              </thead>
              <tbody>
                {childRows.slice(0, 5).map((row) => (
                  <tr key={row.id}>
                    <td className="py-2 px-3">
                      <Link to={`/campaigns/${row.id}`} className="text-primary font-medium">
                        {row.name}
                      </Link>
                    </td>
                    <td className="py-2 px-3">
                      <CampaignStatusBadge status={row.status} />
                    </td>
                    <td className="py-2 px-3">{formatCurrency(row.budget)}</td>
                    <td className="py-2 px-3">{formatCurrency(row.actual_spend)}</td>
                    <td className="py-2 px-3">{row.performance ? formatNumber(row.performance.leads_generated) : "—"}</td>
                    <td className="py-2 px-3">{row.performance ? formatNumber(row.performance.qualified_leads) : "—"}</td>
                    <td className="py-2 px-3">{row.performance ? formatNumber(row.performance.bookings) : "—"}</td>
                    <td className="py-2 px-3">{row.performance ? formatPercent(row.performance.qualification_rate) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {childRows.length > 5 && (
            <p className="text-xs text-neutral mt-2">Showing 5 of {childRows.length} child campaigns.</p>
          )}
          <button onClick={onViewAll} className="btn-ghost btn-sm mt-3 -ml-3 !text-primary">
            View All Child Campaigns →
          </button>
        </>
      )}
    </Card>
  );
}

function ChildCampaignsTab({ campaignId, childRows, statusCounts }) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const searchLower = search.trim().toLowerCase();
  const filtered = childRows.filter(
    (c) =>
      (!searchLower || c.name.toLowerCase().includes(searchLower)) &&
      (!statusFilter || c.status === statusFilter)
  );

  const allStatuses = [...new Set(childRows.map((c) => c.status))];

  return (
    <div className="space-y-4">
      <Card title="Child Campaigns" icon={Puzzle}>
        <div className="flex items-center justify-between mb-3">
          <p className="text-sm text-neutral">
            {childRows.length} Total
            {Object.entries(statusCounts).map(([status, count]) => (
              <span key={status} className="ml-3">
                {count} {STATUS_LABELS[status] ?? status}
              </span>
            ))}
          </p>
          <Link
            to={`/campaigns/new?parentId=${campaignId}`}
            className="btn-primary"
          >
            <Plus size={15} /> Create child campaign
          </Link>
        </div>

        {childRows.length === 0 ? (
          <EmptyChildrenState campaignId={campaignId} />
        ) : (
          <>
            <div className="flex gap-3 mb-3">
              <input
                className="field flex-1"
                placeholder="Search child campaigns..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <select
                className="field sm:!w-48"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">All statuses</option>
                {allStatuses.map((s) => (
                  <option key={s} value={s}>
                    {STATUS_LABELS[s] ?? s}
                  </option>
                ))}
              </select>
            </div>

            {filtered.length === 0 ? (
              <p className="text-sm text-neutral">No child campaigns match your filters.</p>
            ) : (
              <div className="rounded-xl border border-gray-200 overflow-x-auto">
                <table className="table-e">
                  <thead>
                    <tr>
                      <th className="py-2 px-3">Child Campaign</th>
                      <th className="py-2 px-3">Channel</th>
                      <th className="py-2 px-3">Source</th>
                      <th className="py-2 px-3">Status</th>
                      <th className="py-2 px-3">Start</th>
                      <th className="py-2 px-3">End</th>
                      <th className="py-2 px-3">Budget</th>
                      <th className="py-2 px-3">Spend</th>
                      <th className="py-2 px-3">Leads</th>
                      <th className="py-2 px-3">Qualified</th>
                      <th className="py-2 px-3">Site Visits</th>
                      <th className="py-2 px-3">Bookings</th>
                      <th className="py-2 px-3">Qual. Rate</th>
                      <th className="py-2 px-3">Booking Conv.</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((row) => {
                      const perf = row.performance;
                      const bookingConv = perf && perf.leads_generated > 0 ? perf.bookings / perf.leads_generated : null;
                      return (
                        <tr key={row.id}>
                          <td className="py-2 px-3">
                            <Link to={`/campaigns/${row.id}`} className="text-primary font-medium">
                              {row.name}
                            </Link>
                            <p className="text-[11px] text-neutral">{approvalLabel(row)}</p>
                          </td>
                          <td className="py-2 px-3">{row.channel ?? "—"}</td>
                          <td className="py-2 px-3">{row.source ?? "—"}</td>
                          <td className="py-2 px-3">
                            <CampaignStatusBadge status={row.status} />
                          </td>
                          <td className="py-2 px-3">{formatLongDate(row.start_date)}</td>
                          <td className="py-2 px-3">{row.end_date ? formatLongDate(row.end_date) : "—"}</td>
                          <td className="py-2 px-3">{formatCurrency(row.budget)}</td>
                          <td className="py-2 px-3">{formatCurrency(row.actual_spend)}</td>
                          <td className="py-2 px-3">{perf ? formatNumber(perf.leads_generated) : "—"}</td>
                          <td className="py-2 px-3">{perf ? formatNumber(perf.qualified_leads) : "—"}</td>
                          <td className="py-2 px-3">{perf ? formatNumber(perf.site_visits) : "—"}</td>
                          <td className="py-2 px-3">{perf ? formatNumber(perf.bookings) : "—"}</td>
                          <td className="py-2 px-3">{perf ? formatPercent(perf.qualification_rate) : "—"}</td>
                          <td className="py-2 px-3">{formatPercent(bookingConv)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </Card>
    </div>
  );
}

function approvalLabel(child) {
  if (child.approved_by) return `Approved by ${child.approved_by}`;
  if (child.rejected_by) return `Rejected by ${child.rejected_by}`;
  if (child.submitted_by) return `Submitted by ${child.submitted_by}`;
  return "Not submitted";
}

function BudgetOverview({ campaign, performance, childRows }) {
  const utilization =
    performance.actual_spend != null && performance.budget
      ? (performance.actual_spend / performance.budget) * 100
      : null;
  const remaining =
    performance.budget != null && performance.actual_spend != null ? performance.budget - performance.actual_spend : null;

  const withBudget = childRows.filter((c) => c.budget != null);

  return (
    <Card title="Budget Overview" icon={CreditCard}>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
        <KpiStat label="Total Budget" value={formatCurrency(performance.budget)} />
        <KpiStat label="Actual Spend" value={formatCurrency(performance.actual_spend)} />
        <KpiStat label="Remaining" value={formatCurrency(remaining)} />
        <KpiStat label="Utilization" value={utilization != null ? `${utilization.toFixed(1)}%` : "—"} />
      </div>
      {withBudget.length > 0 && (
        <div>
          <p className="text-xs font-medium text-neutral mb-2">Budget Distribution by Child Campaign</p>
          <div className="space-y-2">
            {withBudget.map((c) => {
              const max = Math.max(1, ...withBudget.map((x) => x.budget));
              return (
                <div key={c.id} className="flex items-center gap-3">
                  <span className="w-32 text-xs text-neutral truncate" title={c.name}>
                    {c.name}
                  </span>
                  <div className="flex-1 bg-gray-100 rounded-full h-2.5 overflow-hidden">
                    <div className="bg-gradient-to-r from-primary to-info h-full rounded-full" style={{ width: `${(c.budget / max) * 100}%` }} />
                  </div>
                  <span className="w-24 text-right text-xs">{formatCurrency(c.budget)}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </Card>
  );
}

function ChildCampaignComparison({ childRows }) {
  const withPerf = childRows.filter((c) => c.performance);
  return (
    <Card title="Child Campaign Comparison" icon={BarChart3}>
      {withPerf.length === 0 ? (
        <p className="text-sm text-neutral">No child campaign performance data yet.</p>
      ) : (
        <div className="grid sm:grid-cols-2 gap-3">
          {withPerf.map((c) => {
            const perf = c.performance;
            return (
              <div key={c.id} className="rounded-xl border border-gray-200 p-4 hover:border-gray-300 hover:shadow-card transition-all">
                <Link to={`/campaigns/${c.id}`} className="text-primary font-medium text-sm">
                  {c.name}
                </Link>
                <div className="grid grid-cols-2 gap-x-3 gap-y-1 mt-2 text-xs">
                  <span className="text-neutral">Leads</span>
                  <span className="text-right font-medium">{formatNumber(perf.leads_generated)}</span>
                  <span className="text-neutral">Qualified</span>
                  <span className="text-right font-medium">{formatNumber(perf.qualified_leads)}</span>
                  <span className="text-neutral">Bookings</span>
                  <span className="text-right font-medium">{formatNumber(perf.bookings)}</span>
                  <span className="text-neutral">Qualification Rate</span>
                  <span className="text-right font-medium">{formatPercent(perf.qualification_rate)}</span>
                  {perf.actual_spend != null && (
                    <>
                      <span className="text-neutral">CPL</span>
                      <span className="text-right font-medium">{formatCurrency(perf.cost_per_lead)}</span>
                      <span className="text-neutral">CPQL</span>
                      <span className="text-right font-medium">{formatCurrency(perf.cost_per_qualified_lead)}</span>
                      <span className="text-neutral">CPB</span>
                      <span className="text-right font-medium">{formatCurrency(perf.cost_per_booking)}</span>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}

function GovernanceTab({ campaign, busy, showRejectBox, rejectReason, setRejectReason, setShowRejectBox, runAction, campaignId }) {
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

      <Card title="Governance Actions" icon={Send}>
        {campaign.status === "draft" && (
          <button
            disabled={busy}
            onClick={() => runAction(() => submitCampaignForApproval(campaignId, DEFAULT_ACTOR))}
            className="btn-primary"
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
              <div className="space-y-2">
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
                <p className="text-xs text-warning">
                  Rejecting this parent campaign automatically archives all of its child campaigns, and archived campaigns can't be reopened.
                </p>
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
    </div>
  );
}

function EmptyChildrenState({ campaignId }) {
  return (
    <div className="text-center py-8">
      <p className="text-sm text-gray-700">No child campaigns yet</p>
      <p className="text-xs text-neutral mt-1">Create your first child campaign to start tracking channel performance.</p>
      {campaignId && (
        <Link
          to={`/campaigns/new?parentId=${campaignId}`}
          className="btn-primary mt-4"
        >
          <Plus size={15} /> Create child campaign
        </Link>
      )}
    </div>
  );
}

const STATUS_LABELS = { pending_approval: "Pending Approval" };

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
