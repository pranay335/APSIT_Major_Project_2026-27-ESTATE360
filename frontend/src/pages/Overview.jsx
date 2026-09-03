// Overview.jsx — Admin Overview Dashboard
// Standalone page. Does NOT touch App.jsx or any teammate's files.
// Uses only the Tailwind semantic tokens already defined in tailwind.config.js
// (primary, success, warning, danger, info, neutral).
// All data is mock — replace each section's `mock*` constant with a
// real API call (axios/fetch) when the backend endpoint is ready.

import { useState } from "react";
import StatusBadge from "../components/StatusBadge";

// ─── MOCK DATA ────────────────────────────────────────────────────────────────

const mockKPIs = [
  {
    label: "Total Leads",
    value: "1,284",
    change: "+12%",
    positive: true,
    icon: "👥",
    sub: "vs last 30 days",
  },
  {
    label: "Qualified Leads",
    value: "347",
    change: "+8%",
    positive: true,
    icon: "✅",
    sub: "Qualification rate: 27%",
  },
  {
    label: "Site Visits Booked",
    value: "198",
    change: "+21%",
    positive: true,
    icon: "🏗️",
    sub: "Conversion from qualified: 57%",
  },
  {
    label: "Deals Booked",
    value: "43",
    change: "-3%",
    positive: false,
    icon: "📝",
    sub: "₹18.6 Cr pipeline value",
  },
  {
    label: "Avg. Lead Score",
    value: "62 / 100",
    change: "+4 pts",
    positive: true,
    icon: "⚡",
    sub: "Up from 58 last month",
  },
  {
    label: "Win Probability",
    value: "34%",
    change: "+2%",
    positive: true,
    icon: "🎯",
    sub: "Weighted avg. across pipeline",
  },
];

const mockFunnelStages = [
  { stage: "New",                count: 1284, pct: 100 },
  { stage: "Connected",         count: 820,  pct: 64  },
  { stage: "Qualified",         count: 347,  pct: 27  },
  { stage: "SiteVisitScheduled",count: 198,  pct: 15  },
  { stage: "SiteVisitDone",     count: 141,  pct: 11  },
  { stage: "Negotiation",       count: 78,   pct: 6   },
  { stage: "Booked",            count: 43,   pct: 3.3 },
];

const mockChurnRisk = [
  { name: "Arjun Mehta",    stage: "Negotiation",       score: 82, days: 12, risk: "High"   },
  { name: "Priya Sharma",   stage: "SiteVisitScheduled",score: 61, days: 8,  risk: "Medium" },
  { name: "Ravi Kumar",     stage: "Qualified",         score: 44, days: 21, risk: "High"   },
  { name: "Sneha Patil",    stage: "Connected",         score: 71, days: 5,  risk: "Low"    },
  { name: "Deepak Singh",   stage: "SiteVisitDone",     score: 55, days: 14, risk: "Medium" },
];

const mockDropout = [
  { stage: "New → Connected",          lost: 464, pct: 36.1 },
  { stage: "Connected → Qualified",    lost: 473, pct: 57.7 },
  { stage: "Qualified → SiteVisit",   lost: 149, pct: 42.9 },
  { stage: "SiteVisit → Negotiation", lost: 63,  pct: 44.7 },
  { stage: "Negotiation → Booked",    lost: 35,  pct: 44.9 },
];

const mockCampaigns = [
  { name: "99acres — 2BHK Thane",      leads: 312, qualRate: "31%", cpl: "₹1,240", roi: "High"   },
  { name: "MagicBricks — Andheri",     leads: 241, qualRate: "22%", cpl: "₹1,870", roi: "Medium" },
  { name: "Facebook — Kalyan Homes",   leads: 198, qualRate: "18%", cpl: "₹2,100", roi: "Low"    },
  { name: "Housing.com — 3BHK Pune",   leads: 187, qualRate: "35%", cpl: "₹990",   roi: "High"   },
  { name: "Google Ads — Luxury Villas",leads: 143, qualRate: "41%", cpl: "₹3,400", roi: "Medium" },
];

const mockGovernance = {
  disclosureRate: 100,
  dncBlocked: 14,
  outsideHoursQueued: 31,
  safeMode: false,
  pending: 3,
  lastAudit: "2 hours ago",
};

const mockActivity = [
  { time: "2 min ago", icon: "🤖", msg: "AI Qualification call completed — Arjun Mehta. Score updated to 82.", type: "ai"   },
  { time: "8 min ago", icon: "📅", msg: "Site visit auto-booked for Priya Sharma — Sep 6, 11 AM, Andheri Office.", type: "visit" },
  { time: "15 min ago",icon: "🚫", msg: "DNC block: outbound call to +91-98XXX-12345 blocked.", type: "block" },
  { time: "22 min ago",icon: "⚠️", msg: "Manager approval required: ₹1.2 Cr deal — Ravi Kumar moved to Negotiation.", type: "warn"  },
  { time: "34 min ago",icon: "✅", msg: "Webhook lead ingested from 99acres — campaign tagged: Thane 2BHK.", type: "ok"    },
  { time: "51 min ago",icon: "🤖", msg: "NBA Engine dispatched Follow-Up Agent for 12 stalled qualified leads.", type: "ai"   },
  { time: "1 hr ago",  icon: "📋", msg: "Call QA: 4 of 40 sampled calls flagged — RERA disclosure missing.", type: "block" },
];

// ─── SUB-COMPONENTS ───────────────────────────────────────────────────────────

function KPICard({ label, value, change, positive, icon, sub }) {
  return (
    <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-5 flex flex-col gap-2 hover:shadow-md transition-shadow">
      <div className="flex items-center justify-between">
        <span className="text-2xl">{icon}</span>
        <span
          className={`text-xs font-semibold px-2 py-0.5 rounded-full ${
            positive
              ? "bg-green-50 text-success"
              : "bg-red-50 text-danger"
          }`}
        >
          {positive ? "▲" : "▼"} {change}
        </span>
      </div>
      <p className="text-2xl font-bold text-gray-900 leading-tight">{value}</p>
      <p className="text-xs font-medium text-gray-500 uppercase tracking-wide">{label}</p>
      <p className="text-xs text-neutral">{sub}</p>
    </div>
  );
}

function RiskBadge({ risk }) {
  const styles = {
    High:   "bg-red-50 text-danger border border-red-200",
    Medium: "bg-amber-50 text-warning border border-amber-200",
    Low:    "bg-green-50 text-success border border-green-200",
  };
  return (
    <span className={`text-xs font-semibold px-2.5 py-1 rounded-full ${styles[risk]}`}>
      {risk}
    </span>
  );
}

function ROIBadge({ roi }) {
  const styles = {
    High:   "bg-green-50 text-success",
    Medium: "bg-amber-50 text-warning",
    Low:    "bg-red-50 text-danger",
  };
  return (
    <span className={`text-xs font-semibold px-2 py-0.5 rounded ${styles[roi]}`}>{roi}</span>
  );
}

function ActivityDot({ type }) {
  const styles = {
    ai:    "bg-info",
    visit: "bg-success",
    block: "bg-danger",
    warn:  "bg-warning",
    ok:    "bg-primary",
  };
  return <span className={`w-2 h-2 rounded-full mt-1.5 flex-shrink-0 ${styles[type] ?? "bg-neutral"}`} />;
}

function SectionHeader({ title, sub }) {
  return (
    <div className="mb-4">
      <h2 className="text-base font-semibold text-gray-800">{title}</h2>
      {sub && <p className="text-xs text-neutral mt-0.5">{sub}</p>}
    </div>
  );
}

// ─── MAIN PAGE ────────────────────────────────────────────────────────────────

export default function Overview() {
  const [activeTab, setActiveTab] = useState("overview");
  const gov = mockGovernance;

  return (
    <div className="min-h-screen bg-gray-50">
      {/* ── Page Header ── */}
      <div className="bg-white border-b px-8 py-5 flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-gray-900">Admin Overview</h1>
          <p className="text-xs text-neutral mt-0.5">
            Real-time CRM intelligence · Last refreshed: just now
          </p>
        </div>
        <div className="flex items-center gap-3">
          {gov.safeMode ? (
            <span className="flex items-center gap-1.5 bg-danger/10 text-danger text-xs font-bold px-3 py-1.5 rounded-full border border-red-200 animate-pulse">
              🔴 SAFE MODE ACTIVE
            </span>
          ) : (
            <span className="flex items-center gap-1.5 bg-green-50 text-success text-xs font-semibold px-3 py-1.5 rounded-full border border-green-200">
              🟢 Governance Online
            </span>
          )}
          {gov.pending > 0 && (
            <span className="flex items-center gap-1.5 bg-warning/10 text-warning text-xs font-semibold px-3 py-1.5 rounded-full border border-amber-200">
              ⚠️ {gov.pending} Approvals Pending
            </span>
          )}
        </div>
      </div>

      <div className="px-8 py-6 max-w-screen-2xl mx-auto space-y-8">

        {/* ── KPI Grid ── */}
        <section>
          <SectionHeader title="Key Performance Indicators" sub="Rolling 30-day window" />
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
            {mockKPIs.map((k) => (
              <KPICard key={k.label} {...k} />
            ))}
          </div>
        </section>

        {/* ── Row: Funnel + Dropout ── */}
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">

          {/* Lead Funnel */}
          <section className="bg-white rounded-xl border border-gray-100 shadow-sm p-5">
            <SectionHeader
              title="Lead Funnel"
              sub="Stage-by-stage conversion across all active leads"
            />
            <div className="space-y-2.5">
              {mockFunnelStages.map((s) => (
                <div key={s.stage}>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <StatusBadge stage={s.stage} />
                    <span className="font-semibold text-gray-700">{s.count.toLocaleString()}</span>
                  </div>
                  <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
                    <div
                      className="h-2 rounded-full bg-primary transition-all"
                      style={{ width: `${s.pct}%`, opacity: 0.3 + s.pct / 130 }}
                    />
                  </div>
                  <p className="text-right text-xs text-neutral mt-0.5">{s.pct}% of total</p>
                </div>
              ))}
            </div>
          </section>

          {/* Dropout Analysis */}
          <section className="bg-white rounded-xl border border-gray-100 shadow-sm p-5">
            <SectionHeader
              title="Stage Dropout Analysis"
              sub="Where leads are falling out of the pipeline"
            />
            <div className="space-y-3">
              {mockDropout.map((d) => (
                <div key={d.stage} className="flex items-center gap-4">
                  <div className="flex-1">
                    <p className="text-xs font-medium text-gray-700">{d.stage}</p>
                    <div className="mt-1 h-2 bg-gray-100 rounded-full overflow-hidden">
                      <div
                        className="h-2 rounded-full bg-danger transition-all"
                        style={{ width: `${d.pct}%`, opacity: 0.5 + d.pct / 200 }}
                      />
                    </div>
                  </div>
                  <div className="text-right min-w-[64px]">
                    <p className="text-sm font-bold text-danger">−{d.lost}</p>
                    <p className="text-xs text-neutral">{d.pct}% lost</p>
                  </div>
                </div>
              ))}
            </div>
            <p className="text-xs text-neutral mt-4 bg-amber-50 border border-amber-100 rounded-lg p-2">
              💡 Highest dropout: <strong>Connected → Qualified (57.7%)</strong>. NBA Engine dispatching Follow-Up Agent.
            </p>
          </section>
        </div>

        {/* ── Row: Churn Risk + Governance ── */}
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">

          {/* Churn Risk Table */}
          <section className="xl:col-span-2 bg-white rounded-xl border border-gray-100 shadow-sm p-5">
            <SectionHeader
              title="Churn & Dropout Risk — High Priority Leads"
              sub="Leads with stalled activity and high-value scores requiring intervention"
            />
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs text-neutral uppercase tracking-wide">
                  <th className="pb-2 pr-4 font-medium">Lead</th>
                  <th className="pb-2 pr-4 font-medium">Stage</th>
                  <th className="pb-2 pr-4 font-medium">Score</th>
                  <th className="pb-2 pr-4 font-medium">Stalled</th>
                  <th className="pb-2 font-medium">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-50">
                {mockChurnRisk.map((r) => (
                  <tr key={r.name} className="hover:bg-gray-50 transition-colors">
                    <td className="py-3 pr-4 font-medium text-gray-800">{r.name}</td>
                    <td className="py-3 pr-4">
                      <StatusBadge stage={r.stage} />
                    </td>
                    <td className="py-3 pr-4">
                      <div className="flex items-center gap-2">
                        <div className="w-20 h-1.5 bg-gray-100 rounded-full overflow-hidden">
                          <div
                            className={`h-1.5 rounded-full ${
                              r.score >= 70 ? "bg-success" : r.score >= 50 ? "bg-warning" : "bg-danger"
                            }`}
                            style={{ width: `${r.score}%` }}
                          />
                        </div>
                        <span className="text-xs font-semibold text-gray-700">{r.score}</span>
                      </div>
                    </td>
                    <td className="py-3 pr-4 text-xs text-neutral">{r.days}d inactive</td>
                    <td className="py-3">
                      <RiskBadge risk={r.risk} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          {/* Governance Health */}
          <section className="bg-white rounded-xl border border-gray-100 shadow-sm p-5">
            <SectionHeader
              title="Governance Engine Health"
              sub={`Last full audit: ${gov.lastAudit}`}
            />
            <div className="space-y-4">
              <div className="bg-green-50 border border-green-100 rounded-lg p-4 text-center">
                <p className="text-3xl font-bold text-success">{gov.disclosureRate}%</p>
                <p className="text-xs text-neutral mt-1">AI Disclosure Compliance Rate</p>
                <p className="text-xs font-medium text-success mt-1">Target: 100% ✓</p>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="bg-red-50 border border-red-100 rounded-lg p-3 text-center">
                  <p className="text-xl font-bold text-danger">{gov.dncBlocked}</p>
                  <p className="text-xs text-neutral mt-1">DNC Blocks</p>
                  <p className="text-xs text-gray-500">this week</p>
                </div>
                <div className="bg-amber-50 border border-amber-100 rounded-lg p-3 text-center">
                  <p className="text-xl font-bold text-warning">{gov.outsideHoursQueued}</p>
                  <p className="text-xs text-neutral mt-1">Queued</p>
                  <p className="text-xs text-gray-500">outside hours</p>
                </div>
              </div>
              <div className={`rounded-lg p-3 text-center border ${
                gov.pending > 0
                  ? "bg-amber-50 border-amber-200"
                  : "bg-green-50 border-green-100"
              }`}>
                <p className={`text-xl font-bold ${gov.pending > 0 ? "text-warning" : "text-success"}`}>
                  {gov.pending}
                </p>
                <p className="text-xs text-neutral mt-1">HITL Approvals Pending</p>
              </div>
              <div className={`rounded-lg p-3 flex items-center gap-3 border ${
                gov.safeMode
                  ? "bg-red-50 border-red-200"
                  : "bg-green-50 border-green-100"
              }`}>
                <span className="text-lg">{gov.safeMode ? "🔴" : "🟢"}</span>
                <div>
                  <p className={`text-xs font-semibold ${gov.safeMode ? "text-danger" : "text-success"}`}>
                    Safe Mode: {gov.safeMode ? "ACTIVE" : "Inactive"}
                  </p>
                  <p className="text-xs text-neutral">
                    {gov.safeMode
                      ? "All AI outreach halted"
                      : "All agents operating normally"}
                  </p>
                </div>
              </div>
            </div>
          </section>
        </div>

        {/* ── Campaign Performance ── */}
        <section className="bg-white rounded-xl border border-gray-100 shadow-sm p-5">
          <SectionHeader
            title="Campaign Performance"
            sub="Top 5 active campaigns by lead volume — qualification rate and cost-per-lead"
          />
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs text-neutral uppercase tracking-wide">
                  <th className="pb-2 pr-6 font-medium">Campaign</th>
                  <th className="pb-2 pr-6 font-medium">Leads</th>
                  <th className="pb-2 pr-6 font-medium">Qualification Rate</th>
                  <th className="pb-2 pr-6 font-medium">Cost / Lead</th>
                  <th className="pb-2 font-medium">ROI</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-50">
                {mockCampaigns.map((c) => (
                  <tr key={c.name} className="hover:bg-gray-50 transition-colors">
                    <td className="py-3 pr-6 font-medium text-gray-800">{c.name}</td>
                    <td className="py-3 pr-6 text-gray-700">{c.leads}</td>
                    <td className="py-3 pr-6">
                      <div className="flex items-center gap-2">
                        <div className="w-20 h-1.5 bg-gray-100 rounded-full overflow-hidden">
                          <div
                            className="h-1.5 rounded-full bg-primary"
                            style={{ width: c.qualRate }}
                          />
                        </div>
                        <span className="text-xs text-gray-700">{c.qualRate}</span>
                      </div>
                    </td>
                    <td className="py-3 pr-6 text-gray-700">{c.cpl}</td>
                    <td className="py-3">
                      <ROIBadge roi={c.roi} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* ── Live Activity Feed ── */}
        <section className="bg-white rounded-xl border border-gray-100 shadow-sm p-5">
          <SectionHeader
            title="Live Activity Feed"
            sub="Real-time AI agent actions and governance events"
          />
          <div className="space-y-3">
            {mockActivity.map((a, i) => (
              <div
                key={i}
                className="flex items-start gap-3 border-b border-gray-50 pb-3 last:border-0 last:pb-0"
              >
                <ActivityDot type={a.type} />
                <div className="flex-1">
                  <p className="text-sm text-gray-800">{a.msg}</p>
                </div>
                <span className="text-xs text-neutral whitespace-nowrap">{a.time}</span>
              </div>
            ))}
          </div>
        </section>

      </div>
    </div>
  );
}
