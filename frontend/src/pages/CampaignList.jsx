import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { Plus, Search, Megaphone, Layers, Activity, Wallet, X } from "lucide-react";
import { listCampaigns } from "../api/campaigns";
import ParentCampaignCard, { SOURCE_TYPE_META } from "../components/ParentCampaignCard";
import { CAMPAIGN_STATUS_LABELS } from "../components/CampaignStatusBadge";
import PageHeader from "../components/ui/PageHeader";
import SegmentedControl from "../components/ui/SegmentedControl";
import OptimizationPanel from "../components/campaign/OptimizationPanel";
import { EmptyState, ErrorState, Skeleton } from "../components/ui/States";
import AnimatedNumber from "../components/AnimatedNumber";
import { fadeUp, stagger } from "../components/animations/motion";
import { formatCurrencyCompact } from "../utils/format";

const STATUSES = [
  "draft", "pending_approval", "approved", "rejected",
  "scheduled", "active", "paused", "completed", "archived",
];

// Campaign & Lead Source Management — Vision_Document_V2.md §8.1,
// UIUX_Design_V1.md site map (/campaigns). Shows Parent campaigns with
// their Child campaigns nested, mirroring the hierarchy from
// Vision_Document_V2.md §5.1. Supports status/source/search filtering (spec §17).
export default function CampaignList() {
  const [parents, setParents] = useState([]);
  const [children, setChildren] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [search, setSearch] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [view, setView] = useState("campaigns"); // "campaigns" | "optimization"

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    Promise.all([
      listCampaigns({ type: "parent", status: statusFilter || undefined }),
      listCampaigns({ type: "child", status: statusFilter || undefined }),
    ])
      .then(([parentData, childData]) => {
        if (!cancelled) {
          setParents(parentData);
          setChildren(childData);
        }
      })
      .catch(() => {
        if (!cancelled) setError("Unable to load campaign data.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [statusFilter, reloadKey]);

  const searchLower = search.trim().toLowerCase();
  const matchesSearch = (c) => !searchLower || c.name.toLowerCase().includes(searchLower);

  const visibleParents = parents.filter(
    (p) =>
      (!sourceFilter || p.source_type === sourceFilter) &&
      (matchesSearch(p) || children.some((c) => c.parent_id === p.id && matchesSearch(c)))
  );

  const stats = useMemo(() => {
    const all = [...parents, ...children];
    return {
      parents: parents.length,
      children: children.length,
      active: all.filter((c) => c.status === "active").length,
      budget: children.reduce((s, c) => s + (c.budget ?? 0), 0),
      spend: children.reduce((s, c) => s + (c.actual_spend ?? 0), 0),
    };
  }, [parents, children]);

  const filtersActive = statusFilter || sourceFilter || search;

  return (
    <div className="page">
      <PageHeader
        eyebrow="Acquisition"
        title="Campaigns"
        description="Track acquisition performance across every channel."
        actions={
          <>
            <SegmentedControl
              options={[
                { value: "campaigns", label: "Campaigns" },
                { value: "optimization", label: "Optimization" },
              ]}
              value={view}
              onChange={setView}
              ariaLabel="Campaigns view"
              size="sm"
            />
            <Link to="/campaigns/new" className="btn-primary btn-shine">
              <Plus size={16} /> Create campaign
            </Link>
          </>
        }
      />

      {view === "optimization" ? (
        <OptimizationPanel />
      ) : (
        <>
      {!error && (
        <motion.div variants={stagger(0.05)} initial="hidden" animate="show" className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
          <StatTile icon={Layers} label="Parent campaigns" value={stats.parents} loading={loading} />
          <StatTile icon={Megaphone} label="Child campaigns" value={stats.children} loading={loading} />
          <StatTile icon={Activity} label="Active now" value={stats.active} loading={loading} tone="text-success" />
          <StatTile
            icon={Wallet}
            label="Budget · spent"
            loading={loading}
            text={stats.budget > 0 ? `${formatCurrencyCompact(stats.budget)} · ${formatCurrencyCompact(stats.spend)}` : "—"}
          />
        </motion.div>
      )}

      <div className="card p-3 mb-5 space-y-3">
        <div className="flex flex-col md:flex-row gap-3">
          <div className="relative flex-1">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
            <input className="field pl-9" placeholder="Search campaigns…" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search campaigns" />
          </div>
          <select className="field md:!w-52" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Filter by status">
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {CAMPAIGN_STATUS_LABELS[s] ?? s.charAt(0).toUpperCase() + s.slice(1)}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-neutral mr-1">Source</span>
          <FilterChip active={!sourceFilter} onClick={() => setSourceFilter("")}>
            All
          </FilterChip>
          {Object.entries(SOURCE_TYPE_META).map(([key, meta]) => (
            <FilterChip key={key} active={sourceFilter === key} onClick={() => setSourceFilter(sourceFilter === key ? "" : key)}>
              <meta.icon size={12} /> {meta.label}
            </FilterChip>
          ))}
          {filtersActive && (
            <button
              onClick={() => {
                setStatusFilter("");
                setSourceFilter("");
                setSearch("");
              }}
              className="ml-auto btn-ghost btn-sm"
            >
              <X size={13} /> Clear filters
            </button>
          )}
        </div>
      </div>

      {loading && (
        <div className="space-y-4">
          {[0, 1, 2].map((i) => (
            <div key={i} className="card p-5 flex gap-4">
              <Skeleton className="w-11 h-11 rounded-xl" />
              <div className="flex-1 space-y-2">
                <Skeleton className="h-4 w-1/3" />
                <Skeleton className="h-3 w-1/2" />
              </div>
            </div>
          ))}
        </div>
      )}
      {!loading && error && <ErrorState description={error} onRetry={() => setReloadKey((k) => k + 1)} />}
      {!loading && !error && parents.length === 0 && (
        <EmptyState
          icon={Megaphone}
          title="No campaigns found"
          description={statusFilter ? "No campaigns have this status." : "Create a Parent Campaign to start tracking acquisition."}
          action={
            <Link to="/campaigns/new" className="btn-primary">
              <Plus size={16} /> Create campaign
            </Link>
          }
        />
      )}
      {!loading && !error && parents.length > 0 && visibleParents.length === 0 && (
        <EmptyState icon={Search} title="No campaigns match your filters" description="Try a different search term or clear the filters." />
      )}

      {!loading && !error && (
        <motion.div variants={stagger(0.05)} initial="hidden" animate="show" className="space-y-4">
          {visibleParents.map((parent) => (
            <motion.div key={parent.id} variants={fadeUp}>
              <ParentCampaignCard parent={parent} children={children} matchesSearch={matchesSearch} />
            </motion.div>
          ))}
        </motion.div>
      )}
        </>
      )}
    </div>
  );
}

function FilterChip({ active, onClick, children }) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      className={`inline-flex items-center gap-1.5 h-7 px-3 rounded-full text-xs font-medium border transition-colors ${
        active ? "bg-primary/10 border-primary/30 text-primary" : "bg-surface border-gray-200 text-gray-600 hover:border-gray-300"
      }`}
    >
      {children}
    </button>
  );
}

function StatTile({ icon: Icon, label, value, text, loading, tone = "text-gray-900" }) {
  return (
    <motion.div variants={fadeUp} className="card p-4">
      <p className="flex items-center gap-1.5 text-xs text-neutral">
        <Icon size={13} /> {label}
      </p>
      {loading ? (
        <Skeleton className="h-6 w-16 mt-2" />
      ) : (
        <p className={`mt-1.5 text-xl font-semibold ${tone} truncate`}>{text ?? <AnimatedNumber value={value} />}</p>
      )}
    </motion.div>
  );
}
