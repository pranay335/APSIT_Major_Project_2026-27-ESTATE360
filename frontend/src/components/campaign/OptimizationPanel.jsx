import { Fragment, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { ArrowRight, ChevronRight, Info, RefreshCw, Sparkles, TrendingDown, TrendingUp, CircleDashed, Minus } from "lucide-react";
import { getCampaignOptimization } from "../../api/campaigns";
import { EmptyState, ErrorState, Skeleton } from "../ui/States";
import { formatCurrency, formatPercent, formatRelativeTime } from "../../utils/format";
import { EASE } from "../animations/motion";

// Campaign Optimization Agent view. Everything shown is computed by the
// backend from real campaign data with a fixed, documented formula — the
// "How is this calculated?" section renders that formula as returned by the
// API, so the UI can never drift from what the backend actually does.
const CLASS_META = {
  performing_well: { label: "Performing well", pill: "pill-success", icon: TrendingUp },
  average: { label: "Average", pill: "pill-neutral", icon: Minus },
  underperforming: { label: "Underperforming", pill: "pill-warning", icon: TrendingDown },
  insufficient_data: { label: "Insufficient data", pill: "pill-neutral", icon: CircleDashed },
};

function fmtMetric(key, value) {
  if (value == null) return "—";
  if (key === "cost_per_qualified_lead") return formatCurrency(value);
  return formatPercent(value); // rates and ROI are fractions
}

export default function OptimizationPanel() {
  const [report, setReport] = useState(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    getCampaignOptimization()
      .then(setReport)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  if (loading && !report) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Analysing campaigns">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-20 rounded-2xl" />
          ))}
        </div>
        <Skeleton className="h-40 w-full rounded-2xl" />
        <Skeleton className="h-64 w-full rounded-2xl" />
      </div>
    );
  }
  if (error) return <ErrorState description="Unable to run the optimization analysis." onRetry={load} />;
  if (!report) return null;

  const { campaigns, recommendations, counts, warnings, methodology, benchmarks } = report;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="flex items-center gap-2 text-sm text-neutral">
          <Sparkles size={15} className="text-info" />
          Rule-based analysis of real campaign data — not AI-generated. Updated {formatRelativeTime(report.generated_at)}.
        </p>
        <button onClick={load} disabled={loading} className="btn-secondary btn-sm">
          <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Re-run analysis
        </button>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {Object.entries(CLASS_META).map(([key, meta]) => (
          <div key={key} className="card p-4">
            <p className="flex items-center gap-1.5 text-xs text-neutral">
              <meta.icon size={13} /> {meta.label}
            </p>
            <p className="mt-1.5 text-2xl font-semibold text-gray-900 tabular-nums">{counts[key] ?? 0}</p>
          </div>
        ))}
      </div>

      <section className="card p-5">
        <h2 className="text-[15px] font-semibold text-gray-900">Budget reallocation recommendations</h2>
        <p className="text-xs text-neutral mt-0.5 mb-4">Advisory only — a person decides whether to apply them.</p>
        {recommendations.length === 0 ? (
          <p className="text-sm text-neutral rounded-xl border border-dashed border-gray-200 px-4 py-6 text-center">
            {counts.underperforming > 0
              ? "No reallocation to suggest — the underperforming campaigns have no meaningful unspent budget to move."
              : "No campaign is currently underperforming, so no budget needs to move."}
          </p>
        ) : (
          <ul className="space-y-3">
            {recommendations.map((r, i) => (
              <motion.li
                key={r.from_campaign_id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.3, delay: i * 0.05, ease: EASE }}
                className="rounded-xl border border-warning/25 bg-warning/[0.05] p-4"
              >
                <p className="text-sm text-gray-800 leading-relaxed">{r.message}</p>
                {r.targets.length > 0 && (
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                    <span className="pill-warning">{r.from_name}</span>
                    <ArrowRight size={13} className="text-gray-400" />
                    {r.targets.map((t) => (
                      <span key={t.campaign_id} className="pill-success">
                        {t.name} · +{formatCurrency(t.amount)}
                      </span>
                    ))}
                  </div>
                )}
              </motion.li>
            ))}
          </ul>
        )}
      </section>

      <section className="card overflow-hidden">
        <div className="px-5 pt-5 pb-3">
          <h2 className="text-[15px] font-semibold text-gray-900">Campaign performance</h2>
          <p className="text-xs text-neutral mt-0.5">Select a campaign to see exactly why it scored the way it did.</p>
        </div>
        {campaigns.length === 0 ? (
          <EmptyState icon={Sparkles} title="No campaigns to analyse" description="Create child campaigns and capture leads to get an analysis." className="!border-0 !shadow-none" />
        ) : (
          <div className="table-wrap">
            <table className="table-e">
              <thead>
                <tr>
                  <th className="w-8" aria-label="Expand" />
                  <th>Campaign</th>
                  <th className="!text-right">Leads</th>
                  <th className="!text-right">Qualified</th>
                  <th className="!text-right">Bookings</th>
                  <th className="!text-right">Spend / Budget</th>
                  <th className="!text-right">Cost / qualified</th>
                  <th>Score</th>
                  <th>Verdict</th>
                </tr>
              </thead>
              <tbody>
                {campaigns.map((c) => {
                  const meta = CLASS_META[c.classification];
                  const open = expanded === c.campaign_id;
                  return (
                    <Fragment key={c.campaign_id}>
                      <tr
                        className={`cursor-pointer ${open ? "!bg-primary/[0.04]" : ""}`}
                        onClick={() => setExpanded(open ? null : c.campaign_id)}
                        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setExpanded(open ? null : c.campaign_id))}
                        tabIndex={0}
                        aria-expanded={open}
                      >
                        <td className="!pr-0">
                          <ChevronRight size={15} className={`text-gray-400 transition-transform ${open ? "rotate-90 text-primary" : ""}`} />
                        </td>
                        <td>
                          <Link to={`/campaigns/${c.campaign_id}`} onClick={(e) => e.stopPropagation()} className="font-medium text-gray-900 hover:text-primary">
                            {c.name}
                          </Link>
                          <p className="text-xs text-neutral">
                            {c.parent_name ?? "—"} · <span className="capitalize">{c.status.replace("_", " ")}</span>
                          </p>
                        </td>
                        <td className="text-right tabular-nums">{c.leads}</td>
                        <td className="text-right tabular-nums">{c.qualified_leads}</td>
                        <td className="text-right tabular-nums">{c.bookings}</td>
                        <td className="text-right tabular-nums text-neutral whitespace-nowrap">
                          {c.actual_spend ? formatCurrency(c.actual_spend) : "—"} / {c.budget != null ? formatCurrency(c.budget) : "—"}
                        </td>
                        <td className="text-right tabular-nums">{c.cost_per_qualified_lead != null ? formatCurrency(c.cost_per_qualified_lead) : "—"}</td>
                        <td>
                          {c.efficiency_score != null ? (
                            <div className="flex items-center gap-2 min-w-[96px]">
                              <div className="w-14 h-1.5 rounded-full bg-gray-100 overflow-hidden">
                                <div
                                  className={`h-full rounded-full ${c.efficiency_score >= 60 ? "bg-success" : c.efficiency_score <= 40 ? "bg-warning" : "bg-primary"}`}
                                  style={{ width: `${c.efficiency_score}%` }}
                                />
                              </div>
                              <span className="text-xs font-semibold tabular-nums">{c.efficiency_score.toFixed(0)}</span>
                            </div>
                          ) : (
                            <span className="text-gray-400">—</span>
                          )}
                        </td>
                        <td>
                          <span className={meta.pill}>
                            <meta.icon size={12} /> {meta.label}
                          </span>
                        </td>
                      </tr>
                      {open && (
                        <tr className="!bg-gray-50/70 hover:!bg-gray-50/70">
                          <td colSpan={9} className="!p-0">
                            <div className="px-6 py-4 space-y-4">
                              <div>
                                <p className="eyebrow mb-2">Why</p>
                                <ul className="space-y-1.5">
                                  {c.reasons.map((r) => (
                                    <li key={r} className="text-sm text-gray-700 flex items-start gap-2">
                                      <span className="mt-2 w-1 h-1 rounded-full bg-gray-400 shrink-0" /> {r}
                                    </li>
                                  ))}
                                </ul>
                              </div>
                              {c.metrics.length > 0 && (
                                <div className="table-wrap rounded-xl border border-gray-200 bg-surface">
                                  <table className="table-e">
                                    <thead>
                                      <tr>
                                        <th>Metric</th>
                                        <th className="!text-right">This campaign</th>
                                        <th className="!text-right">Portfolio median</th>
                                        <th className="!text-right">Weight</th>
                                        <th className="!text-right">Component score</th>
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {c.metrics.map((m) => (
                                        <tr key={m.key}>
                                          <td>{m.label}</td>
                                          <td className="text-right tabular-nums">{fmtMetric(m.key, m.value)}</td>
                                          <td className="text-right tabular-nums text-neutral">{fmtMetric(m.key, m.benchmark)}</td>
                                          <td className="text-right tabular-nums text-neutral">{Math.round(m.weight * 100)}%</td>
                                          <td className="text-right tabular-nums font-medium">{m.component_score != null ? m.component_score.toFixed(0) : "n/a"}</td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </div>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {warnings.length > 0 && (
        <ul className="space-y-2">
          {warnings.map((w) => (
            <li key={w} className="flex items-start gap-2 text-xs text-neutral rounded-xl border border-gray-200 bg-surface px-3 py-2.5">
              <Info size={14} className="shrink-0 mt-0.5 text-primary" /> {w}
            </li>
          ))}
        </ul>
      )}

      <details className="card p-5 group">
        <summary className="cursor-pointer select-none text-[15px] font-semibold text-gray-900 flex items-center gap-2">
          <Info size={15} className="text-primary" /> How is this calculated?
        </summary>
        <div className="mt-4 grid md:grid-cols-2 gap-6 text-sm text-gray-700">
          <div>
            <p className="eyebrow mb-2">Scoring</p>
            <ul className="space-y-1.5 list-disc pl-4">
              {methodology.metrics.map((m) => (
                <li key={m.key}>
                  {m.label} — {Math.round(m.weight * 100)}% weight ({m.better} is better)
                  {benchmarks[m.key] != null && <span className="text-neutral"> · median now {fmtMetric(m.key, benchmarks[m.key])}</span>}
                </li>
              ))}
              {methodology.scoring.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          </div>
          <div>
            <p className="eyebrow mb-2">Reallocation</p>
            <ul className="space-y-1.5 list-disc pl-4">
              {methodology.reallocation.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          </div>
        </div>
      </details>
    </div>
  );
}
