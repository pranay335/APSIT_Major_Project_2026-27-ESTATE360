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

// Campaign Detail — Feature 12 information architecture: Header, Targets &
// Progress, Performance KPIs, Funnel, Lead Acquisition, Leads Generated,
// Cross-Channel Attribution, Timeline, Data Quality, NEXUS Intelligence.
// Every section reads real backend data; unavailable metrics render "—".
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

const DEFAULT_ACTOR = "Marketing Admin"; // no auth/RBAC exists yet — placeholder actor, never a fabricated named person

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

  return (
    <div className="max-w-4xl mx-auto p-6 space-y-6">
      <Link to="/campaigns" className="text-sm text-primary">
        ← Back to Campaigns
      </Link>

      {/* Header */}
      <div>
        <div className="flex items-center justify-between mt-2 mb-1">
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-semibold">{campaign.name}</h1>
            <CampaignStatusBadge status={campaign.status} />
          </div>
          <div className="flex gap-2 flex-wrap justify-end">
            {isChild && campaign.status === "draft" && (
              <button
                disabled={busy}
                onClick={() => runAction(() => submitCampaignForApproval(campaignId, DEFAULT_ACTOR))}
                className="text-xs px-3 py-1 border rounded text-primary border-primary hover:bg-primary/5 disabled:opacity-50"
              >
                Submit for Approval
              </button>
            )}
            {isChild && campaign.status === "pending_approval" && (
              <>
                <button
                  disabled={busy}
                  onClick={() => runAction(() => approveCampaign(campaignId, DEFAULT_ACTOR, "Approved"))}
                  className="text-xs px-3 py-1 border rounded text-success border-success hover:bg-success/5 disabled:opacity-50"
                >
                  Approve
                </button>
                <button
                  disabled={busy}
                  onClick={() => setShowRejectBox((v) => !v)}
                  className="text-xs px-3 py-1 border rounded text-danger border-danger hover:bg-danger/5 disabled:opacity-50"
                >
                  Reject
                </button>
              </>
            )}
            {actions.map((a) => (
              <button
                key={a.to}
                disabled={busy}
                onClick={() => runAction(() => setCampaignStatus(campaignId, a.to))}
                className="text-xs px-3 py-1 border rounded text-neutral hover:bg-gray-50 disabled:opacity-50"
              >
                {a.label}
              </button>
            ))}
          </div>
        </div>

        {showRejectBox && (
          <div className="flex gap-2 mb-2">
            <input
              className="flex-1 border rounded px-2 py-1 text-sm"
              placeholder="Reason for rejection"
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
            />
            <button
              disabled={busy}
              onClick={() => runAction(() => rejectCampaign(campaignId, DEFAULT_ACTOR, rejectReason || null)).then(() => setShowRejectBox(false))}
              className="text-xs px-3 py-1 bg-danger text-white rounded disabled:opacity-50"
            >
              Confirm Reject
            </button>
          </div>
        )}

        <p className="text-sm text-neutral">
          {campaign.channel || campaign.source_type}
          {campaign.source ? ` · ${campaign.source}` : ""} · started {campaign.start_date}
          {campaign.end_date ? ` · ends ${campaign.end_date}` : ""}
          {campaign.project_name ? ` · Project: ${campaign.project_name}` : ""}
          {campaign.campaign_owner ? ` · Owner: ${campaign.campaign_owner}` : ""}
        </p>
        {error && <p className="text-danger text-sm mt-1">{error}</p>}
      </div>

      {/* Governance visibility (Feature 14) */}
      {isChild && (
        <Section title="Governance Status">
          <div className="grid grid-cols-2 gap-4 text-sm">
            <GovRow label="Submitted By" value={campaign.submitted_by} at={campaign.submitted_at} />
            <GovRow label="Approved By" value={campaign.approved_by} at={campaign.approved_at} />
            <GovRow label="Rejected By" value={campaign.rejected_by} at={campaign.rejected_at} />
            <div>
              <p className="text-neutral text-xs">Approval Comment</p>
              <p>{campaign.approval_comment || "Not available"}</p>
            </div>
          </div>
        </Section>
      )}

      {/* Targets & Progress */}
      <Section title="Targets & Progress">
        <div className="grid grid-cols-3 gap-3">
          <ProgressMetric metric={targetProgress?.leads} />
          <ProgressMetric metric={targetProgress?.qualified} />
          <ProgressMetric metric={targetProgress?.site_visits} />
          <ProgressMetric metric={targetProgress?.bookings} />
          <ProgressMetric metric={targetProgress?.revenue} />
        </div>
      </Section>

      {/* Performance KPIs */}
      <Section title="Performance KPIs">
        <div className="grid grid-cols-4 gap-4">
          <Stat label="Budget" value={formatCurrency(performance.budget)} />
          <Stat label="Actual Spend" value={formatCurrency(performance.actual_spend)} />
          <Stat label="Leads" value={formatNumber(performance.leads_generated)} />
          <Stat label="Qualified" value={formatNumber(performance.qualified_leads)} />
          <Stat label="Site Visits" value={formatNumber(performance.site_visits)} />
          <Stat label="Bookings" value={formatNumber(performance.bookings)} />
          <Stat label="Revenue" value={formatCurrency(performance.revenue)} />
          <Stat label="ROI" value={formatPercent(performance.roi)} />
        </div>
        <div className="grid grid-cols-4 gap-4 mt-4">
          <Stat label="Cost / Lead" value={formatCurrency(performance.cost_per_lead)} />
          <Stat label="Cost / Qualified Lead" value={formatCurrency(performance.cost_per_qualified_lead)} />
          <Stat label="Cost / Site Visit" value={formatCurrency(performance.cost_per_site_visit)} />
          <Stat label="Cost / Booking" value={formatCurrency(performance.cost_per_booking)} />
        </div>
      </Section>

      {/* Funnel */}
      <Section title="Funnel">
        <ConversionFunnel funnel={funnel} />
      </Section>

      {/* Lead Acquisition */}
      <Section title="Lead Acquisition">
        <LeadAcquisitionBreakdown breakdown={acquisition} />
      </Section>

      {/* Leads Generated */}
      <Section title="Leads Generated">
        <CampaignLeadsList leads={leads} campaignId={campaignId} />
      </Section>

      {/* Cross-Channel Attribution */}
      <Section title="Cross-Channel Attribution">
        <AttributionJourney attribution={attribution} />
      </Section>

      {/* Channel Performance (parent only) */}
      {campaign.type === "parent" && channels.length > 0 && <ChannelTable channels={channels} />}

      {/* Campaign Timeline */}
      <Section title="Campaign Timeline">
        <CampaignTimelineView timeline={timeline} />
      </Section>

      {/* Data Quality */}
      <Section title="Data Quality">
        <DataQualityAlert health={funnelHealth} performance={performance} />
      </Section>

      {/* NEXUS Intelligence */}
      <Section title="NEXUS Intelligence">
        <IntelligenceCard intelligence={intelligence} />
      </Section>

      {/* Activity & Audit */}
      <Section title="Activity & Audit Trail">
        <p className="text-sm text-neutral">
          Campaign activity tracking and detailed audit history will be available in a future release.
        </p>
      </Section>
    </div>
  );
}

function Section({ title, children }) {
  return (
    <section>
      <h2 className="text-sm font-semibold text-neutral mb-2">{title}</h2>
      {children}
    </section>
  );
}

function Stat({ label, value }) {
  return (
    <div className="border rounded p-4">
      <p className="text-xs text-neutral">{label}</p>
      <p className="text-lg font-semibold">{value}</p>
    </div>
  );
}

function GovRow({ label, value, at }) {
  return (
    <div>
      <p className="text-neutral text-xs">{label}</p>
      <p>{value || "Not available"}</p>
      {at && <p className="text-xs text-neutral">{new Date(at).toLocaleString()}</p>}
    </div>
  );
}

function ChannelTable({ channels }) {
  const bestLeadVolume = maxBy(channels, (c) => c.performance.leads_generated);
  const bestQualRate = maxBy(channels.filter((c) => c.performance.qualification_rate != null), (c) => c.performance.qualification_rate);
  const lowestCpl = minBy(channels.filter((c) => c.performance.cost_per_lead != null), (c) => c.performance.cost_per_lead);
  const bestBookings = maxBy(channels.filter((c) => c.performance.bookings > 0), (c) => c.performance.bookings);

  return (
    <Section title="Channel Performance">
      <div className="flex gap-4 flex-wrap mb-3 text-xs">
        {bestLeadVolume && <Highlight label="Best Lead Volume" name={bestLeadVolume.name} />}
        {bestQualRate && <Highlight label="Best Qualification Rate" name={bestQualRate.name} />}
        {lowestCpl && <Highlight label="Lowest CPL" name={lowestCpl.name} />}
        {bestBookings && <Highlight label="Best Booking Volume" name={bestBookings.name} />}
      </div>
      <div className="border rounded overflow-x-auto">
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
    </Section>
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
