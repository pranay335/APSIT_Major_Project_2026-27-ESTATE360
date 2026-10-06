import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  Plus,
  Search,
  Download,
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
  ChevronLeft,
  ChevronRight,
  MoreHorizontal,
  Phone,
  MessageCircle,
  Mail,
  Users,
  X,
  Eye,
  History,
} from "lucide-react";
import { listLeads } from "../api/leads";
import { getCampaign, listCampaigns } from "../api/campaigns";
import StatusBadge from "../components/StatusBadge";
import PageHeader from "../components/ui/PageHeader";
import Avatar from "../components/ui/Avatar";
import { useToast } from "../components/ui/Toast";
import { EmptyState, ErrorState, TableSkeleton } from "../components/ui/States";
import { downloadCsv, formatRelativeTime, humanizeStage } from "../utils/format";
import { ALL_STAGES, CLOSED_STAGES, scoresUnlocked } from "../config/leadStages";

const STAGES = ALL_STAGES;
const CLOSED = CLOSED_STAGES;
const PAGE_SIZE = 14;
const DAY = 86_400_000;

// Table-first Lead list — a lighter precursor to the full Kanban view
// (UIUX_Design_V1.md §4.1). Supports ?campaign=<id> so Campaign Detail's
// "View All Leads" can link here pre-filtered (Feature 2), plus search,
// stage and campaign filters, score sorting, CSV export and pagination.
export default function LeadList() {
  const [searchParams, setSearchParams] = useSearchParams();
  const campaignId = searchParams.get("campaign");
  const { notify } = useToast();
  const [leads, setLeads] = useState([]);
  const [campaignName, setCampaignName] = useState(null);
  const [campaigns, setCampaigns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState("");
  const [stageFilter, setStageFilter] = useState("");
  const [scoreSort, setScoreSort] = useState(null); // "asc" | "desc" | null
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    listCampaigns({}).then(setCampaigns).catch(() => {});
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listLeads({ campaignId, stage: stageFilter || undefined })
      .then((data) => {
        if (!cancelled) setLeads(data);
      })
      .catch(() => {
        if (!cancelled) setError("Unable to load leads.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    if (campaignId) {
      getCampaign(campaignId)
        .then((c) => {
          if (!cancelled) setCampaignName(c.name);
        })
        .catch(() => {});
    } else {
      setCampaignName(null);
    }
    return () => {
      cancelled = true;
    };
  }, [campaignId, stageFilter, reloadKey]);

  useEffect(() => {
    setPage(1);
  }, [search, stageFilter, campaignId]);

  const campaignNames = useMemo(() => new Map(campaigns.map((c) => [c.id, c.name])), [campaigns]);

  const searchLower = search.trim().toLowerCase();
  const filtered = useMemo(() => {
    let rows = leads.filter(
      (l) => !searchLower || l.name.toLowerCase().includes(searchLower) || l.phone.includes(searchLower) || l.email?.toLowerCase().includes(searchLower)
    );
    if (scoreSort) {
      // Hidden scores sort as lowest.
      const val = (l) => (scoresUnlocked(l.customer_state.stage) ? l.lead_score : -1);
      rows = [...rows].sort((a, b) => (scoreSort === "asc" ? val(a) - val(b) : val(b) - val(a)));
    }
    return rows;
  }, [leads, searchLower, scoreSort]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const pageRows = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  function toggleScoreSort() {
    setScoreSort((s) => (s === "desc" ? "asc" : "desc"));
  }

  function setCampaignFilter(id) {
    const next = new URLSearchParams(searchParams);
    id ? next.set("campaign", id) : next.delete("campaign");
    setSearchParams(next);
  }

  function exportCsv() {
    const header = ["Name", "Phone", "Email", "Campaign", "Stage", "Lead Score", "Win Probability", "Pre-Leads"];
    const rows = filtered.map((l) => [
      l.name,
      l.phone,
      l.email ?? "",
      campaignNames.get(l.campaign_id) ?? l.campaign_id,
      l.customer_state.stage,
      scoresUnlocked(l.customer_state.stage) ? l.lead_score : "",
      scoresUnlocked(l.customer_state.stage) ? (l.win_probability ?? "") : "",
      l.pre_lead_count ?? 0,
    ]);
    downloadCsv("leads.csv", [header, ...rows]);
    notify(`Exported ${rows.length} lead${rows.length === 1 ? "" : "s"}`);
  }

  const SortIcon = scoreSort === "asc" ? ArrowUp : scoreSort === "desc" ? ArrowDown : ArrowUpDown;

  return (
    <div className="page">
      <PageHeader
        eyebrow="Pipeline"
        title="Leads"
        description="Manage and qualify your sales pipeline."
        actions={
          <>
            <button onClick={exportCsv} disabled={filtered.length === 0} className="btn-secondary">
              <Download size={15} /> Export
            </button>
            <Link to="/leads/new" className="btn-primary btn-shine">
              <Plus size={16} /> New lead
            </Link>
          </>
        }
      />

      <div className="card p-3 mb-4 space-y-3">
        <div className="flex flex-col lg:flex-row gap-3">
          <div className="relative flex-1">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
            <input className="field pl-9" placeholder="Search by name, phone or email…" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search leads" />
          </div>
          <div className="grid grid-cols-2 gap-3 lg:flex">
            <select className="field lg:!w-48" value={stageFilter} onChange={(e) => setStageFilter(e.target.value)} aria-label="Filter by stage">
              <option value="">All stages</option>
              {STAGES.map((s) => (
                <option key={s} value={s}>
                  {humanizeStage(s)}
                </option>
              ))}
            </select>
            <select className="field lg:!w-56" value={campaignId ?? ""} onChange={(e) => setCampaignFilter(e.target.value)} aria-label="Filter by campaign">
              <option value="">All campaigns</option>
              {campaigns.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        </div>
        {(campaignId || stageFilter) && (
          <div className="flex flex-wrap items-center gap-2">
            {campaignId && (
              <ActiveFilter label={`Campaign: ${campaignName ?? campaignId}`} onClear={() => setCampaignFilter("")} />
            )}
            {stageFilter && <ActiveFilter label={`Stage: ${humanizeStage(stageFilter)}`} onClear={() => setStageFilter("")} />}
          </div>
        )}
      </div>

      {loading && <TableSkeleton rows={8} cols={6} />}
      {!loading && error && <ErrorState description={error} onRetry={() => setReloadKey((k) => k + 1)} />}

      {!loading && !error && filtered.length === 0 && (
        <EmptyState
          icon={Users}
          title={leads.length === 0 ? `No leads${campaignId ? " for this campaign" : " yet"}` : "No leads match your search"}
          description={leads.length === 0 ? "New inquiries appear here as soon as they're captured." : "Try a different name, phone number or filter."}
          action={
            leads.length === 0 && (
              <Link to="/leads/new" className="btn-primary">
                <Plus size={16} /> New lead
              </Link>
            )
          }
        />
      )}

      {!loading && !error && filtered.length > 0 && (
        <div className="card overflow-hidden">
          {/* Desktop table */}
          <div className="table-wrap hidden md:block">
            <table className="table-e">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Contact</th>
                  <th>Campaign</th>
                  <th>Stage</th>
                  <th>
                    <button onClick={toggleScoreSort} className="inline-flex items-center gap-1 uppercase hover:text-gray-900" aria-label="Sort by lead score">
                      Score <SortIcon size={12} />
                    </button>
                  </th>
                  <th>Last activity</th>
                  <th>Risk</th>
                  <th>Touchpoints</th>
                  <th className="w-10" aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {pageRows.map((lead) => (
                  <tr key={lead.id} className="group">
                    <td>
                      <Link to={`/leads/${lead.id}`} className="flex items-center gap-3 min-w-[160px]">
                        <Avatar name={lead.name} size={32} />
                        <span className="font-medium text-gray-900 group-hover:text-primary transition-colors">{lead.name}</span>
                      </Link>
                    </td>
                    <td>
                      <p className="text-gray-700 tabular-nums whitespace-nowrap">{lead.phone}</p>
                      <ConsentIcons consent={lead.consent} />
                    </td>
                    <td className="text-neutral max-w-[180px] truncate">{campaignNames.get(lead.campaign_id) ?? "—"}</td>
                    <td>
                      <StatusBadge stage={lead.customer_state.stage} />
                    </td>
                    <td>
                      <ScoreMeter score={lead.lead_score} locked={!scoresUnlocked(lead.customer_state.stage)} />
                    </td>
                    <td className="text-neutral whitespace-nowrap">{formatRelativeTime(lastActivity(lead))}</td>
                    <td>
                      <RiskPill lead={lead} />
                    </td>
                    <td>
                      <Link to={`/leads/${lead.id}#contact-history`} className="text-sm text-primary font-medium whitespace-nowrap hover:underline" title="View tagged Pre-Leads for this lead">
                        {lead.pre_lead_count ?? 0}
                      </Link>
                    </td>
                    <td>
                      <RowMenu leadId={lead.id} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mobile cards */}
          <ul className="md:hidden divide-y divide-gray-100">
            {pageRows.map((lead) => (
              <li key={lead.id}>
                <Link to={`/leads/${lead.id}`} className="flex items-start gap-3 p-4 hover:bg-gray-50">
                  <Avatar name={lead.name} size={36} />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between gap-2">
                      <p className="font-medium text-gray-900 truncate">{lead.name}</p>
                      <RiskPill lead={lead} />
                    </div>
                    <p className="text-xs text-neutral mt-0.5">{lead.phone}</p>
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <StatusBadge stage={lead.customer_state.stage} />
                      <ScoreMeter score={lead.lead_score} locked={!scoresUnlocked(lead.customer_state.stage)} />
                    </div>
                  </div>
                </Link>
              </li>
            ))}
          </ul>

          <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-4 py-3 border-t border-gray-100">
            <p className="text-xs text-neutral">
              Showing {(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, filtered.length)} of {filtered.length} leads
            </p>
            <Pagination page={page} totalPages={totalPages} onChange={setPage} />
          </div>
        </div>
      )}
    </div>
  );
}

function lastActivity(lead) {
  return lead.customer_state?.last_interaction_at ?? lead.updated_at ?? lead.created_at;
}

function RiskPill({ lead }) {
  if (CLOSED.has(lead.customer_state.stage)) return <span className="text-xs text-gray-400">—</span>;
  const stale = Math.floor((Date.now() - new Date(lastActivity(lead)).getTime()) / DAY);
  const [cls, label] = stale >= 7 ? ["pill-danger", "High"] : stale >= 3 ? ["pill-warning", "Medium"] : ["pill-success", "Low"];
  return (
    <span className={cls} title={`${stale} day${stale === 1 ? "" : "s"} since last activity`}>
      {label}
    </span>
  );
}

// Lead score is 0–100 (deterministic scoring in the lead service).
export function ScoreMeter({ score, locked = false }) {
  if (locked) {
    return (
      <span className="text-xs text-neutral min-w-[92px] inline-block" title="Scores appear after the first contact">
        Not scored yet
      </span>
    );
  }
  const pct = Math.max(0, Math.min(100, score ?? 0));
  const color = pct >= 70 ? "bg-success" : pct >= 40 ? "bg-primary" : "bg-gray-400";
  return (
    <div className="flex items-center gap-2 min-w-[92px]" title={`Lead score ${pct} / 100`}>
      <div className="w-14 h-1.5 rounded-full bg-gray-100 overflow-hidden">
        <motion.div className={`h-full rounded-full ${color}`} initial={{ width: 0 }} animate={{ width: `${pct}%` }} transition={{ duration: 0.6 }} />
      </div>
      <span className="text-xs font-semibold text-gray-900 tabular-nums">{pct}</span>
    </div>
  );
}

function ConsentIcons({ consent }) {
  const channels = [
    ["call", Phone],
    ["whatsapp", MessageCircle],
    ["email", Mail],
  ];
  return (
    <div className="flex items-center gap-1 mt-1" aria-label="Consent status">
      {channels.map(([ch, Icon]) => {
        const granted = consent?.[ch]?.granted;
        return (
          <span key={ch} title={`${ch}: ${granted ? "consent granted" : "no consent"}`} className={granted ? "text-success" : "text-gray-300"}>
            <Icon size={11} strokeWidth={2.2} />
          </span>
        );
      })}
    </div>
  );
}

function ActiveFilter({ label, onClear }) {
  return (
    <span className="inline-flex items-center gap-1 h-7 pl-3 pr-1 rounded-full bg-primary/10 text-primary text-xs font-medium">
      {label}
      <button onClick={onClear} className="w-5 h-5 rounded-full hover:bg-primary/15 flex items-center justify-center" aria-label={`Clear ${label}`}>
        <X size={12} />
      </button>
    </span>
  );
}

function RowMenu({ leadId }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return;
    const close = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen((o) => !o)} className="icon-btn w-8 h-8" aria-label="Lead actions" aria-haspopup="menu" aria-expanded={open}>
        <MoreHorizontal size={16} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            role="menu"
            initial={{ opacity: 0, y: -4, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.14 }}
            className="absolute right-0 top-9 w-44 card shadow-lift p-1 z-20"
          >
            <Link role="menuitem" to={`/leads/${leadId}`} className="flex items-center gap-2 px-3 h-9 rounded-lg text-sm text-gray-700 hover:bg-gray-100">
              <Eye size={14} className="text-gray-400" /> View details
            </Link>
            <Link role="menuitem" to={`/leads/${leadId}#contact-history`} className="flex items-center gap-2 px-3 h-9 rounded-lg text-sm text-gray-700 hover:bg-gray-100">
              <History size={14} className="text-gray-400" /> Contact history
            </Link>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function Pagination({ page, totalPages, onChange }) {
  // Compact window: first, last, and neighbours of the current page.
  const pages = Array.from({ length: totalPages }, (_, i) => i + 1).filter((p) => p === 1 || p === totalPages || Math.abs(p - page) <= 1);
  return (
    <nav className="flex items-center gap-1" aria-label="Pagination">
      <button onClick={() => onChange(Math.max(1, page - 1))} disabled={page === 1} className="icon-btn w-8 h-8 disabled:opacity-40" aria-label="Previous page">
        <ChevronLeft size={16} />
      </button>
      {pages.map((p, i) => (
        <span key={p} className="flex items-center">
          {i > 0 && p - pages[i - 1] > 1 && <span className="px-1 text-gray-400 text-xs">…</span>}
          <button
            onClick={() => onChange(p)}
            aria-current={p === page ? "page" : undefined}
            className={`min-w-8 h-8 px-2 rounded-lg text-sm tabular-nums transition-colors ${
              p === page ? "bg-primary text-white shadow-sm" : "text-gray-600 hover:bg-gray-100"
            }`}
          >
            {p}
          </button>
        </span>
      ))}
      <button onClick={() => onChange(Math.min(totalPages, page + 1))} disabled={page === totalPages} className="icon-btn w-8 h-8 disabled:opacity-40" aria-label="Next page">
        <ChevronRight size={16} />
      </button>
    </nav>
  );
}
