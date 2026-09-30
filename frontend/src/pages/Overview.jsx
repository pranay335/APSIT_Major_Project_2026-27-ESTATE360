import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Users,
  UserCheck,
  MapPin,
  KeyRound,
  Filter,
  TrendingDown,
  Flame,
  ShieldCheck,
  Download,
  Megaphone,
  Activity,
  ArrowRight,
  Inbox,
} from "lucide-react";
import { listLeads } from "../api/leads";
import { listSiteVisits } from "../api/siteVisits";
import { listBookings } from "../api/bookings";
import { listCampaigns } from "../api/campaigns";
import { getAuditLog, getGovernanceSummary } from "../api/governance";
import PageHeader from "../components/ui/PageHeader";
import SectionCard from "../components/ui/SectionCard";
import SegmentedControl from "../components/ui/SegmentedControl";
import { useToast } from "../components/ui/Toast";
import { ErrorState, KpiSkeletonGrid, Skeleton } from "../components/ui/States";
import MetricCard from "../components/dashboard/MetricCard";
import FunnelChart from "../components/dashboard/FunnelChart";
import DropoffList from "../components/dashboard/DropoffCard";
import { StatusDot, StatusRing } from "../components/dashboard/GovernanceHealth";
import Avatar from "../components/ui/Avatar";
import StatusBadge from "../components/StatusBadge";
import DecisionBadge from "../components/DecisionBadge";
import { stagger } from "../components/animations/motion";
import { downloadCsv, formatCurrencyCompact, formatRelativeTime } from "../utils/format";

// Admin Overview — every number here is derived from the live API
// (leads, site visits, bookings, campaigns, governance). Nothing is mocked.

const DAY = 86_400_000;
const RANGES = [
  { value: "1", label: "Today" },
  { value: "7", label: "7D" },
  { value: "30", label: "30D" },
  { value: "90", label: "90D" },
  { value: "all", label: "All" },
];

// Stages at or beyond Qualified (Lost is excluded — it's an exit).
const QUALIFIED_PLUS = new Set(["Qualified", "SiteVisitScheduled", "SiteVisitDone", "Negotiation", "Booked", "Registered"]);
const CLOSED = new Set(["Booked", "Registered", "Lost"]);

function rangeBounds(range, datasets) {
  const now = Date.now();
  if (range === "all") {
    const times = datasets.flat().map((d) => new Date(d.created_at).getTime()).filter(Number.isFinite);
    const start = times.length ? Math.min(...times) : now - 30 * DAY;
    return { from: start, to: now, prevFrom: null };
  }
  if (range === "1") {
    const midnight = new Date();
    midnight.setHours(0, 0, 0, 0);
    return { from: midnight.getTime(), to: now, prevFrom: midnight.getTime() - DAY };
  }
  const span = Number(range) * DAY;
  return { from: now - span, to: now, prevFrom: now - 2 * span };
}

const inWindow = (items, from, to) => items.filter((d) => {
  const t = new Date(d.created_at).getTime();
  return t >= from && t <= to;
});

function change(cur, prev) {
  if (prev == null || prev === 0) return null;
  return (cur - prev) / prev;
}

function series(items, from, to, bins = 12) {
  const out = new Array(bins).fill(0);
  const span = Math.max(to - from, 1);
  items.forEach((d) => {
    const t = new Date(d.created_at).getTime();
    if (t < from || t > to) return;
    out[Math.min(bins - 1, Math.floor(((t - from) / span) * bins))] += 1;
  });
  return out;
}

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function Overview() {
  const { notify } = useToast();
  const [range, setRange] = useState("all");
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    Promise.allSettled([listLeads(), listSiteVisits(), listBookings(), listCampaigns({}), getGovernanceSummary(), getAuditLog()]).then(
      ([leads, visits, bookings, campaigns, summary, audit]) => {
        if (cancelled) return;
        const val = (r) => (r.status === "fulfilled" ? r.value : null);
        if (!val(leads) && !val(visits) && !val(bookings)) {
          setFailed(true);
          return;
        }
        setData({
          leads: val(leads) ?? [],
          visits: val(visits) ?? [],
          bookings: val(bookings) ?? [],
          campaigns: val(campaigns) ?? [],
          summary: val(summary),
          audit: val(audit) ?? [],
          governanceReachable: summary.status === "fulfilled",
        });
      }
    );
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  const m = useMemo(() => {
    if (!data) return null;
    const { leads, visits, bookings } = data;
    const { from, to, prevFrom } = rangeBounds(range, [leads, visits, bookings]);
    const cur = {
      leads: inWindow(leads, from, to),
      visits: inWindow(visits, from, to),
      bookings: inWindow(bookings, from, to),
    };
    cur.qualified = cur.leads.filter((l) => QUALIFIED_PLUS.has(l.customer_state?.stage));
    let prev = null;
    if (prevFrom != null) {
      const pl = inWindow(leads, prevFrom, from - 1);
      prev = {
        leads: pl.length,
        qualified: pl.filter((l) => QUALIFIED_PLUS.has(l.customer_state?.stage)).length,
        visits: inWindow(visits, prevFrom, from - 1).length,
        bookings: inWindow(bookings, prevFrom, from - 1).length,
      };
    }

    const funnel = [
      { label: "Leads", count: cur.leads.length },
      { label: "Qualified", count: cur.qualified.length },
      { label: "Site Visits", count: cur.visits.length },
      { label: "Bookings", count: cur.bookings.length },
    ];
    const dropoff = funnel.slice(1).map((s, i) => {
      const p = funnel[i];
      return {
        key: s.label,
        label: `${p.label} → ${s.label}`,
        dropPct: p.count > 0 ? Math.max(0, (1 - s.count / p.count) * 100) : null,
        lost: p.count > 0 ? Math.max(0, p.count - s.count) : null,
      };
    });

    // Churn risk is about current state, not the selected window.
    const now = Date.now();
    const risk = leads
      .filter((l) => !CLOSED.has(l.customer_state?.stage))
      .map((l) => {
        const last = l.customer_state?.last_interaction_at ?? l.updated_at ?? l.created_at;
        const stale = Math.floor((now - new Date(last).getTime()) / DAY);
        return { lead: l, last, stale, risk: stale >= 7 ? "High" : stale >= 3 ? "Medium" : "Low" };
      })
      .sort((a, b) => b.stale - a.stale)
      .slice(0, 6);

    // Campaign performance from real lead/booking attribution.
    const leadCampaign = new Map(leads.map((l) => [l.id, l.campaign_id]));
    const campaignStats = new Map();
    cur.leads.forEach((l) => {
      const s = campaignStats.get(l.campaign_id) ?? { leads: 0, qualified: 0, bookings: 0 };
      s.leads += 1;
      if (QUALIFIED_PLUS.has(l.customer_state?.stage)) s.qualified += 1;
      campaignStats.set(l.campaign_id, s);
    });
    cur.bookings.forEach((b) => {
      const cid = leadCampaign.get(b.lead_id);
      if (!cid) return;
      const s = campaignStats.get(cid) ?? { leads: 0, qualified: 0, bookings: 0 };
      s.bookings += 1;
      campaignStats.set(cid, s);
    });
    const campaigns = data.campaigns
      .map((c) => ({ ...c, stats: campaignStats.get(c.id) ?? { leads: 0, qualified: 0, bookings: 0 } }))
      .filter((c) => c.stats.leads > 0 || c.stats.bookings > 0)
      .sort((a, b) => b.stats.leads - a.stats.leads)
      .slice(0, 5);

    const periodLabel = range === "all" ? "all time" : range === "1" ? "vs yesterday" : `vs previous ${range} days`;

    return {
      kpis: [
        { key: "leads", icon: Users, label: "Total Leads", value: cur.leads.length, change: change(cur.leads.length, prev?.leads), series: series(cur.leads, from, to), tone: "primary" },
        { key: "qualified", icon: UserCheck, label: "Qualified Leads", value: cur.qualified.length, change: change(cur.qualified.length, prev?.qualified), series: series(cur.qualified, from, to), tone: "success" },
        { key: "visits", icon: MapPin, label: "Site Visits", value: cur.visits.length, change: change(cur.visits.length, prev?.visits), series: series(cur.visits, from, to), tone: "violet" },
        { key: "bookings", icon: KeyRound, label: "Bookings", value: cur.bookings.length, change: change(cur.bookings.length, prev?.bookings), series: series(cur.bookings, from, to), tone: "warning" },
      ],
      periodLabel,
      funnel,
      dropoff,
      risk,
      campaigns,
    };
  }, [data, range]);

  const handleExport = useCallback(() => {
    if (!m) return;
    const rows = [
      ["Estate360 overview export", new Date().toLocaleString()],
      ["Range", RANGES.find((r) => r.value === range)?.label],
      [],
      ["Metric", "Value", "Change"],
      ...m.kpis.map((k) => [k.label, k.value, k.change != null ? `${(k.change * 100).toFixed(1)}%` : ""]),
      [],
      ["Churn risk — lead", "Stage", "Last activity", "Stale days", "Risk"],
      ...m.risk.map((r) => [r.lead.name, r.lead.customer_state?.stage, new Date(r.last).toLocaleString(), r.stale, r.risk]),
    ];
    downloadCsv(`estate360-overview-${new Date().toISOString().slice(0, 10)}.csv`, rows);
    notify("Overview exported as CSV");
  }, [m, range, notify]);

  return (
    <div className="page">
      <PageHeader
        eyebrow={`${greeting()}, Admin.`}
        title="Overview"
        description="Real-time snapshot of pipeline performance and governance health."
        actions={
          <>
            <SegmentedControl options={RANGES} value={range} onChange={setRange} ariaLabel="Date range" size="sm" />
            <button onClick={handleExport} disabled={!m} className="btn-secondary btn-sm h-9">
              <Download size={14} /> Export
            </button>
          </>
        }
      />

      {failed && (
        <ErrorState description="Unable to load pipeline data. Check that the Estate360 API is running." onRetry={() => setReloadKey((k) => k + 1)} />
      )}

      {!failed && !m && <OverviewSkeleton />}

      {m && (
        <motion.div key={range} variants={stagger(0.05)} initial="hidden" animate="show" className="space-y-5">
          <motion.div variants={stagger(0.06)} className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            {m.kpis.map(({ key, ...k }) => (
              <MetricCard key={key} {...k} context={k.change != null ? m.periodLabel : range === "all" ? "All time" : "No prior-period data"} />
            ))}
          </motion.div>

          <div className="grid lg:grid-cols-2 gap-5">
            <SectionCard icon={Filter} title="Lead Funnel" subtitle="Stage counts and conversion between stages">
              <FunnelChart stages={m.funnel} />
            </SectionCard>
            <SectionCard icon={TrendingDown} title="Stage Dropout Analysis" subtitle="Share that did not reach the next stage">
              <DropoffList steps={m.dropoff} />
            </SectionCard>
          </div>

          <div className="grid xl:grid-cols-3 gap-5">
            <SectionCard
              icon={Flame}
              title="Churn Risk"
              subtitle="Open leads ranked by days since last activity"
              className="xl:col-span-2"
              bodyClassName="pt-3"
              actions={
                <Link to="/leads" className="btn-ghost btn-sm">
                  All leads <ArrowRight size={13} />
                </Link>
              }
            >
              <RiskTable rows={m.risk} />
            </SectionCard>
            <GovernancePanel summary={data.summary} reachable={data.governanceReachable} />
          </div>

          <div className="grid xl:grid-cols-3 gap-5">
            <SectionCard icon={Megaphone} title="Campaign Performance" subtitle="Top campaigns by leads in this period" className="xl:col-span-2" bodyClassName="pt-3">
              <CampaignTable rows={m.campaigns} />
            </SectionCard>
            <SectionCard
              icon={Activity}
              title="Recent Governance Decisions"
              subtitle="Latest entries from the audit log"
              actions={
                <Link to="/governance/audit-log" className="btn-ghost btn-sm" aria-label="Open audit log">
                  <ArrowRight size={13} />
                </Link>
              }
            >
              <ActivityFeed entries={data.audit} />
            </SectionCard>
          </div>
        </motion.div>
      )}
    </div>
  );
}

function RiskPill({ risk }) {
  const cls = { High: "pill-danger", Medium: "pill-warning", Low: "pill-success" }[risk];
  return <span className={cls}>{risk}</span>;
}

function RiskTable({ rows }) {
  if (rows.length === 0) {
    return <EmptyInline icon={UserCheck} text="No open leads at risk — every active lead has recent activity." />;
  }
  return (
    <div className="table-wrap">
      <table className="table-e">
        <thead>
          <tr>
            <th>Lead</th>
            <th>Stage</th>
            <th>Last activity</th>
            <th className="!text-right">Stale days</th>
            <th>Risk</th>
            <th className="sr-only">Action</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ lead, last, stale, risk }) => (
            <tr key={lead.id} className="group">
              <td>
                <div className="flex items-center gap-2.5 min-w-[140px]">
                  <Avatar name={lead.name} />
                  <span className="font-medium text-gray-900 truncate">{lead.name}</span>
                </div>
              </td>
              <td>
                <StatusBadge stage={lead.customer_state?.stage} />
              </td>
              <td className="text-neutral whitespace-nowrap">{formatRelativeTime(last)}</td>
              <td className="text-right tabular-nums text-gray-900">{stale}</td>
              <td>
                <RiskPill risk={risk} />
              </td>
              <td className="text-right">
                <Link to={`/leads/${lead.id}`} className="btn-ghost btn-sm opacity-70 group-hover:opacity-100 whitespace-nowrap">
                  View lead <ArrowRight size={12} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function GovernancePanel({ summary, reachable }) {
  const status = reachable ? "online" : "offline";
  const total = summary?.total_entries ?? 0;
  const allowedRate = total > 0 ? summary.allowed_count / total : null;
  const stats = [
    { label: "Evaluations logged", value: summary?.total_entries },
    { label: "Blocked actions", value: summary?.blocked_count, tone: "text-danger" },
    { label: "Approvals pending", value: summary?.pending_human_approval_count, tone: "text-warning" },
    { label: "Escalated", value: summary?.escalated_count },
  ];
  return (
    <motion.section
      variants={{ hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0 } }}
      className="relative card overflow-hidden p-5"
    >
      <div className="absolute -top-20 -right-20 w-56 h-56 rounded-full bg-gradient-to-br from-primary/20 to-info/20 blur-3xl" aria-hidden="true" />
      <div className="relative flex items-start justify-between">
        <div className="flex items-center gap-3">
          <span className="w-8 h-8 rounded-lg bg-gradient-to-br from-primary to-info text-white flex items-center justify-center">
            <ShieldCheck size={16} />
          </span>
          <div>
            <h2 className="text-[15px] font-semibold text-gray-900">Governance Engine</h2>
            <p className={`flex items-center gap-1.5 text-xs font-medium ${reachable ? "text-success" : "text-danger"}`}>
              <StatusDot status={status} size={7} /> {reachable ? "Online" : "Offline"}
            </p>
          </div>
        </div>
        <Link to="/governance" className="btn-ghost btn-sm" aria-label="Open governance center">
          <ArrowRight size={13} />
        </Link>
      </div>

      <div className="relative mt-5 flex items-center gap-5">
        <StatusRing
          value={allowedRate}
          status={status}
          size={112}
          stroke={9}
          label={allowedRate != null ? `${Math.round(allowedRate * 100)}%` : "—"}
          sublabel="allowed"
        />
        <dl className="flex-1 space-y-2.5 text-sm min-w-0">
          {stats.map((s) => (
            <div key={s.label} className="flex items-center justify-between gap-2">
              <dt className="text-neutral truncate">{s.label}</dt>
              <dd className={`font-semibold tabular-nums ${s.tone ?? "text-gray-900"}`}>{s.value != null ? s.value.toLocaleString() : "—"}</dd>
            </div>
          ))}
        </dl>
      </div>
    </motion.section>
  );
}

function CampaignTable({ rows }) {
  if (rows.length === 0) return <EmptyInline icon={Megaphone} text="No campaign has produced leads in this period." />;
  return (
    <div className="table-wrap">
      <table className="table-e">
        <thead>
          <tr>
            <th>Campaign</th>
            <th className="!text-right">Leads</th>
            <th className="!text-right">Qualified</th>
            <th className="!text-right">Bookings</th>
            <th className="!text-right">Spend</th>
            <th className="!text-right">Cost / lead</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.id}>
              <td>
                <Link to={`/campaigns/${c.id}`} className="font-medium text-gray-900 hover:text-primary transition-colors">
                  {c.name}
                </Link>
                <p className="text-xs text-neutral">{c.channel ?? c.source_type}</p>
              </td>
              <td className="text-right tabular-nums">{c.stats.leads.toLocaleString()}</td>
              <td className="text-right tabular-nums">{c.stats.qualified.toLocaleString()}</td>
              <td className="text-right tabular-nums">{c.stats.bookings.toLocaleString()}</td>
              <td className="text-right tabular-nums text-neutral">{formatCurrencyCompact(c.actual_spend)}</td>
              <td className="text-right tabular-nums text-neutral">
                {c.actual_spend != null && c.stats.leads > 0 ? formatCurrencyCompact(c.actual_spend / c.stats.leads) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ActivityFeed({ entries }) {
  const latest = [...entries].sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp)).slice(0, 6);
  if (latest.length === 0) return <EmptyInline icon={Inbox} text="No governance decisions logged yet." />;
  return (
    <ol className="relative space-y-4 before:absolute before:left-[5px] before:top-2 before:bottom-2 before:w-px before:bg-gray-200">
      {latest.map((e) => (
        <li key={e.id} className="relative pl-6">
          <span
            className={`absolute left-0 top-1.5 w-[11px] h-[11px] rounded-full border-2 border-surface ${
              e.decision === "Allowed" ? "bg-success" : e.decision === "Blocked" ? "bg-danger" : "bg-warning"
            }`}
          />
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm text-gray-900 font-medium truncate">{e.action_type.replace(/_/g, " ")}</p>
            <DecisionBadge decision={e.decision} />
          </div>
          <p className="text-xs text-neutral mt-0.5">
            {e.proposed_by} · {formatRelativeTime(e.timestamp)}
          </p>
        </li>
      ))}
    </ol>
  );
}

function EmptyInline({ icon: Icon, text }) {
  return (
    <div className="flex flex-col items-center text-center py-8 px-4">
      <span className="w-10 h-10 rounded-xl bg-gray-100 text-gray-400 flex items-center justify-center mb-3">
        <Icon size={18} />
      </span>
      <p className="text-sm text-neutral max-w-xs">{text}</p>
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div className="space-y-5">
      <KpiSkeletonGrid />
      <div className="grid lg:grid-cols-2 gap-5">
        {[0, 1].map((i) => (
          <div key={i} className="card p-5 space-y-4">
            <Skeleton className="h-4 w-36" />
            {[0, 1, 2, 3].map((j) => (
              <div key={j} className="space-y-2">
                <Skeleton className="h-3 w-24" />
                <Skeleton className="h-2.5 w-full rounded-full" />
              </div>
            ))}
          </div>
        ))}
      </div>
      <div className="card p-5 space-y-3">
        <Skeleton className="h-4 w-28" />
        {[0, 1, 2, 3, 4].map((j) => (
          <Skeleton key={j} className="h-9 w-full" />
        ))}
      </div>
    </div>
  );
}
