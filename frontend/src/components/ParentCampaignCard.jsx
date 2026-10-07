import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown, ChevronRight, Globe, Handshake, MapPin, Megaphone, CalendarDays, Building2 } from "lucide-react";
import { getCampaignHealth } from "../api/campaigns";
import CampaignStatusBadge from "./CampaignStatusBadge";
import CampaignHealthBadge from "./CampaignHealthBadge";
import { formatCurrency } from "../utils/format";

// Parent Campaign summary card — name/status, a data-driven health
// indicator, and its child campaigns underneath (collapsible). Detailed KPIs
// live on the Parent Campaign Detail page, not duplicated here on the list.
export const SOURCE_TYPE_META = {
  digital: { icon: Megaphone, label: "Digital", cls: "bg-primary/10 text-primary" },
  portal: { icon: Globe, label: "Portal", cls: "bg-success/10 text-success" },
  offline: { icon: MapPin, label: "Offline", cls: "bg-warning/10 text-warning" },
  referral: { icon: Handshake, label: "Referral", cls: "bg-info/10 text-info" },
};

export default function ParentCampaignCard({ parent, children, matchesSearch }) {
  const [health, setHealth] = useState(null);
  const [open, setOpen] = useState(true);

  useEffect(() => {
    let cancelled = false;
    getCampaignHealth(parent.id)
      .then((h) => {
        if (!cancelled) setHealth(h);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [parent.id]);

  const childCampaigns = children.filter((c) => c.parent_id === parent.id);
  const visibleChildren = childCampaigns.filter((c) => matchesSearch(c));
  const meta = SOURCE_TYPE_META[parent.source_type] ?? SOURCE_TYPE_META.digital;
  const Icon = meta.icon;
  const totalBudget = childCampaigns.reduce((sum, c) => sum + (c.budget ?? 0), 0);
  const totalSpend = childCampaigns.reduce((sum, c) => sum + (c.actual_spend ?? 0), 0);
  const spendPct = totalBudget > 0 ? Math.min(100, (totalSpend / totalBudget) * 100) : null;

  return (
    <div className="card card-hover overflow-hidden">
      <div className="p-5 flex flex-col sm:flex-row sm:items-start gap-4">
        <span className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 ${meta.cls}`}>
          <Icon size={20} strokeWidth={1.8} />
        </span>
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/campaigns/${parent.id}`} className="text-base font-semibold text-gray-900 hover:text-primary transition-colors">
              {parent.name}
            </Link>
            <CampaignStatusBadge status={parent.status} />
            <CampaignHealthBadge health={health} />
          </div>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral">
            <span className="capitalize">{meta.label}</span>
            <span className="flex items-center gap-1">
              <CalendarDays size={12} /> Started {parent.start_date}
            </span>
            {parent.project_name && (
              <span className="flex items-center gap-1">
                <Building2 size={12} /> {parent.project_name}
              </span>
            )}
          </p>
        </div>
        <div className="flex items-center gap-6 sm:text-right shrink-0">
          <div>
            <p className="text-[11px] text-neutral">Child budget</p>
            <p className="text-sm font-semibold text-gray-900 tabular-nums">{totalBudget > 0 ? formatCurrency(totalBudget) : "—"}</p>
            {spendPct != null && (
              <div className="mt-1.5 w-28 h-1 rounded-full bg-gray-100 overflow-hidden sm:ml-auto" title={`${spendPct.toFixed(0)}% spent`}>
                <div className="h-full bg-gradient-to-r from-primary to-info" style={{ width: `${spendPct}%` }} />
              </div>
            )}
          </div>
          <button
            onClick={() => setOpen((o) => !o)}
            className="btn-ghost btn-sm"
            aria-expanded={open}
            aria-label={open ? "Collapse child campaigns" : "Expand child campaigns"}
          >
            {childCampaigns.length} child{childCampaigns.length === 1 ? "" : "ren"}
            <ChevronDown size={14} className={`transition-transform ${open ? "rotate-180" : ""}`} />
          </button>
        </div>
      </div>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="overflow-hidden"
          >
            <div className="border-t border-gray-100 bg-gray-50/40">
              {visibleChildren.map((child) => (
                <Link
                  key={child.id}
                  to={`/campaigns/${child.id}`}
                  className="group flex items-center justify-between gap-3 text-sm px-5 py-3 border-b border-gray-100 last:border-b-0 hover:bg-surface transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <span className="w-1.5 h-1.5 rounded-full bg-gray-300 group-hover:bg-primary transition-colors shrink-0" />
                    <span className="font-medium text-gray-800 group-hover:text-primary truncate transition-colors">{child.name}</span>
                    <CampaignStatusBadge status={child.status} />
                    {child.channel && <span className="hidden md:inline text-xs text-neutral">{child.channel}</span>}
                  </div>
                  <div className="flex items-center gap-4 text-xs text-neutral shrink-0">
                    <span className="hidden sm:inline tabular-nums">{child.budget != null ? `Budget ${formatCurrency(child.budget)}` : "No budget set"}</span>
                    {child.actual_spend != null && <span className="hidden lg:inline tabular-nums">Spent {formatCurrency(child.actual_spend)}</span>}
                    <ChevronRight size={14} className="text-gray-300 group-hover:text-primary group-hover:translate-x-0.5 transition-all" />
                  </div>
                </Link>
              ))}
              {childCampaigns.length === 0 && <p className="text-xs text-neutral px-5 py-3">No child campaigns yet.</p>}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
