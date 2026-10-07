import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  ShieldCheck,
  PhoneOff,
  Clock,
  BadgeCheck,
  MessageSquareText,
  Percent,
  Landmark,
  ScrollText,
  ArrowRight,
  Activity,
  XCircle,
  Hourglass,
  GitBranch,
} from "lucide-react";
import { getAuditLog, getGovernanceSummary } from "../api/governance";
import PageHeader from "../components/ui/PageHeader";
import SectionCard from "../components/ui/SectionCard";
import AnimatedNumber from "../components/AnimatedNumber";
import GovernanceFlow from "../components/governance/GovernanceFlow";
import { StatusDot, StatusRing } from "../components/dashboard/GovernanceHealth";
import DecisionBadge from "../components/DecisionBadge";
import { EmptyState, ErrorState, KpiSkeletonGrid, Skeleton } from "../components/ui/States";
import { fadeUp, stagger } from "../components/animations/motion";
import { formatRelativeTime } from "../utils/format";

// Governance Control Center — a compliance-officer landing page, distinct
// from the row-level Audit Log (GovernanceAuditLog.jsx). Totals come from
// GET /governance/summary (full log); per-rule pass/fail detail comes from
// the latest audit-log page. Nothing here is mocked.

// The six hard rules in backend/app/services/governance/rules.py.
const RULES = [
  { key: "dnc_check", name: "DNC Protection", desc: "Blocks calls to numbers on the DNC registry. No override path.", icon: PhoneOff },
  { key: "consent_check", name: "Consent Validation", desc: "Granular per-channel consent: call, WhatsApp, email.", icon: BadgeCheck },
  { key: "calling_hours", name: "Calling Hours", desc: "TRAI window 09:00–21:00, evaluated in real IST.", icon: Clock },
  { key: "dlt_template_check", name: "DLT Templates", desc: "Only DLT-registered WhatsApp/SMS templates dispatch.", icon: MessageSquareText },
  { key: "discount_threshold", name: "Discount Approval", desc: "Discounts above threshold escalate to a manager.", icon: Percent },
  { key: "high_value_deal_gate", name: "High-Value Deal", desc: "Deals above ₹1 Cr require manager review.", icon: Landmark },
];

export default function GovernanceDashboard() {
  const [summary, setSummary] = useState(null);
  const [entries, setEntries] = useState([]);
  const [error, setError] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    getGovernanceSummary()
      .then((data) => {
        if (!cancelled) setSummary(data);
      })
      .catch(() => {
        if (!cancelled) setError("Unable to reach the Governance Engine.");
      });
    getAuditLog()
      .then((data) => {
        if (!cancelled) setEntries(data);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  // Per-rule evaluated / passed / failed across the fetched audit page.
  const ruleStats = useMemo(() => {
    const stats = Object.fromEntries(RULES.map((r) => [r.key, { evaluated: 0, passed: 0, failed: 0 }]));
    entries.forEach((e) =>
      e.rules_checked.forEach((rc) => {
        const s = stats[rc.rule];
        if (!s) return;
        s.evaluated += 1;
        rc.result ? (s.passed += 1) : (s.failed += 1);
      })
    );
    return stats;
  }, [entries]);

  const failuresAllTime = useMemo(
    () => Object.fromEntries((summary?.rule_failure_counts ?? []).map((r) => [r.rule, r.failure_count])),
    [summary]
  );

  const header = (
    <PageHeader
      eyebrow="Compliance"
      title="Governance Center"
      description="Every sensitive action passes through enforceable rules — deterministic, with no LLM in the decision path."
      actions={
        <Link to="/governance/audit-log" className="btn-primary">
          <ScrollText size={15} /> View audit log
        </Link>
      }
    />
  );

  if (error) {
    return (
      <div className="page">
        {header}
        <ErrorState title="Governance Engine unreachable" description={error} onRetry={() => setReloadKey((k) => k + 1)} />
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="page space-y-5">
        {header}
        <KpiSkeletonGrid />
        <Skeleton className="h-40 w-full rounded-2xl" />
      </div>
    );
  }

  const total = summary.total_entries;
  const allowedRate = total > 0 ? summary.allowed_count / total : null;
  const latest = entries.slice(0, 6);

  return (
    <div className="page">
      {header}

      {total === 0 ? (
        <EmptyState
          icon={ShieldCheck}
          title="No governance events logged yet"
          description="Entries appear here once a lead, campaign, or deal action is evaluated by the Governance Engine."
        />
      ) : (
        <motion.div variants={stagger(0.05)} initial="hidden" animate="show" className="space-y-5">
          {/* Status hero */}
          <motion.section variants={fadeUp} className="relative overflow-hidden rounded-2xl bg-[#0B1120] text-white p-6 sm:p-8">
            <div className="absolute inset-0 bg-[linear-gradient(rgb(255_255_255/0.03)_1px,transparent_1px),linear-gradient(90deg,rgb(255_255_255/0.03)_1px,transparent_1px)] bg-[size:36px_36px] [mask-image:radial-gradient(ellipse_at_20%_50%,black,transparent_70%)]" aria-hidden="true" />
            <div className="absolute -top-24 -left-10 w-80 h-80 rounded-full bg-blue-600/25 blur-[100px]" aria-hidden="true" />
            <div className="absolute -bottom-24 right-10 w-80 h-80 rounded-full bg-violet-600/20 blur-[100px]" aria-hidden="true" />
            <div className="relative flex flex-col lg:flex-row lg:items-center gap-8">
              <div className="flex items-center gap-6">
                <div className="[&_circle:first-of-type]:!stroke-white/10 [&_span.text-gray-900]:!text-white">
                  <StatusRing value={allowedRate} status="online" size={132} stroke={10} label={`${Math.round((allowedRate ?? 0) * 100)}%`} sublabel="allowed" />
                </div>
                <div>
                  <p className="flex items-center gap-2 text-sm font-medium text-emerald-400">
                    <StatusDot status="online" /> System online
                  </p>
                  <p className="mt-2 text-2xl font-semibold tracking-tight">All six hard rules active</p>
                  <p className="text-sm text-slate-400 mt-1 max-w-sm">
                    {total.toLocaleString()} actions evaluated. Every decision is logged with its full rule trace.
                  </p>
                </div>
              </div>
              <dl className="lg:ml-auto grid grid-cols-2 sm:grid-cols-4 gap-3 w-full lg:w-auto">
                <HeroStat icon={Activity} label="Rules evaluated" value={total} />
                <HeroStat icon={XCircle} label="Actions blocked" value={summary.blocked_count} tone="text-rose-300" />
                <HeroStat icon={Hourglass} label="Approvals pending" value={summary.pending_human_approval_count} tone="text-amber-300" />
                <HeroStat icon={GitBranch} label="Escalated" value={summary.escalated_count} tone="text-violet-300" />
              </dl>
            </div>
          </motion.section>

          {/* Flow */}
          <SectionCard icon={GitBranch} title="Decision flow" subtitle="How every proposed action is evaluated">
            <GovernanceFlow
              stats={{
                action: <span className="pill-neutral">{total.toLocaleString()} proposed</span>,
                decision: (
                  <span className="flex flex-wrap gap-1">
                    <span className="pill-success">{summary.allowed_count.toLocaleString()}</span>
                    <span className="pill-danger">{summary.blocked_count.toLocaleString()}</span>
                    <span className="pill-warning">{summary.escalated_count.toLocaleString()}</span>
                  </span>
                ),
                audit: <span className="pill-primary">{total.toLocaleString()} logged</span>,
              }}
            />
          </SectionCard>

          {/* Rule monitor */}
          <motion.section variants={fadeUp}>
            <div className="flex items-end justify-between mb-3">
              <div>
                <h2 className="text-lg font-semibold text-gray-900">Rule monitor</h2>
                <p className="text-xs text-neutral">
                  Evaluated / passed / blocked across the latest {entries.length} decisions · failures all-time from the full log
                </p>
              </div>
            </div>
            <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">
              {RULES.map((rule) => (
                <RuleCard key={rule.key} rule={rule} stats={ruleStats[rule.key]} failuresAllTime={failuresAllTime[rule.key] ?? 0} />
              ))}
            </div>
          </motion.section>

          {/* Latest decisions */}
          <SectionCard
            icon={ScrollText}
            title="Latest decisions"
            subtitle="Most recent audit-log entries"
            bodyClassName="pt-3"
            actions={
              <Link to="/governance/audit-log" className="btn-ghost btn-sm">
                Full audit log <ArrowRight size={13} />
              </Link>
            }
          >
            {latest.length === 0 ? (
              <p className="px-5 pb-5 text-sm text-neutral">No entries returned.</p>
            ) : (
              <div className="table-wrap">
                <table className="table-e">
                  <thead>
                    <tr>
                      <th>Timestamp</th>
                      <th>Actor</th>
                      <th>Action</th>
                      <th>Rule</th>
                      <th>Decision</th>
                    </tr>
                  </thead>
                  <tbody>
                    {latest.map((e) => {
                      const failed = e.rules_checked.find((r) => !r.result);
                      return (
                        <tr key={e.id}>
                          <td className="text-neutral whitespace-nowrap">{formatRelativeTime(e.timestamp)}</td>
                          <td className="text-gray-900">{e.proposed_by}</td>
                          <td className="font-mono text-xs text-gray-700">{e.action_type}</td>
                          <td className="text-xs text-neutral">{failed ? failed.rule : `${e.rules_checked.length} passed`}</td>
                          <td>
                            <DecisionBadge decision={e.decision} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>
        </motion.div>
      )}
    </div>
  );
}

function HeroStat({ icon: Icon, label, value, tone = "text-white" }) {
  return (
    <div className="rounded-xl bg-white/[0.05] border border-white/10 px-4 py-3 min-w-0">
      <dt className="flex items-center gap-1.5 text-[11px] text-slate-400 truncate">
        <Icon size={12} /> {label}
      </dt>
      <dd className={`mt-1 text-2xl font-semibold ${tone}`}>
        <AnimatedNumber value={value} />
      </dd>
    </div>
  );
}

function RuleCard({ rule, stats, failuresAllTime }) {
  const Icon = rule.icon;
  const passRate = stats.evaluated > 0 ? stats.passed / stats.evaluated : null;
  return (
    <motion.article whileHover={{ y: -3 }} transition={{ type: "spring", stiffness: 400, damping: 30 }} className="card card-hover p-5">
      <div className="flex items-start justify-between gap-3">
        <span className="w-9 h-9 rounded-xl bg-primary/10 text-primary flex items-center justify-center">
          <Icon size={17} strokeWidth={1.9} />
        </span>
        <span className="pill-success">
          <StatusDot status="online" size={6} /> Active
        </span>
      </div>
      <h3 className="mt-4 text-[15px] font-semibold text-gray-900">{rule.name}</h3>
      <p className="text-xs text-neutral mt-1 leading-relaxed min-h-[32px]">{rule.desc}</p>
      <p className="mt-2 font-mono text-[11px] text-gray-400">{rule.key}</p>

      <div className="mt-4 h-1.5 rounded-full bg-gray-100 overflow-hidden flex">
        {stats.evaluated > 0 && (
          <>
            <motion.span className="h-full bg-success" initial={{ width: 0 }} animate={{ width: `${(stats.passed / stats.evaluated) * 100}%` }} transition={{ duration: 0.8 }} />
            <motion.span className="h-full bg-danger/80" initial={{ width: 0 }} animate={{ width: `${(stats.failed / stats.evaluated) * 100}%` }} transition={{ duration: 0.8, delay: 0.1 }} />
          </>
        )}
      </div>
      <dl className="mt-3 grid grid-cols-4 gap-2 text-center">
        <RuleStat label="Evaluated" value={stats.evaluated} />
        <RuleStat label="Passed" value={stats.passed} tone="text-success" />
        <RuleStat label="Blocked" value={stats.failed} tone={stats.failed ? "text-danger" : "text-gray-900"} />
        <RuleStat label="All-time fails" value={failuresAllTime} />
      </dl>
      {passRate != null && <p className="sr-only">Pass rate {Math.round(passRate * 100)}%</p>}
    </motion.article>
  );
}

function RuleStat({ label, value, tone = "text-gray-900" }) {
  return (
    <div className="min-w-0 flex flex-col-reverse">
      <dt className="text-[10px] text-neutral leading-tight">{label}</dt>
      <dd className={`text-base font-semibold tabular-nums ${tone}`}>{value.toLocaleString()}</dd>
    </div>
  );
}
