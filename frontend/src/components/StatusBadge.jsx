// Status Badge component — UIUX_Design_V1.md §3.4. One color-coded style
// with a small stage icon, label text changes per customerState.stage.
const STAGE_STYLES = {
  New: "bg-gray-100 text-gray-700",
  AttemptedContact: "bg-gray-100 text-gray-700",
  Connected: "bg-blue-100 text-blue-700",
  Qualified: "bg-blue-100 text-blue-700",
  SiteVisitScheduled: "bg-purple-100 text-purple-700",
  SiteVisitDone: "bg-purple-100 text-purple-700",
  Negotiation: "bg-warning/10 text-warning",
  Booked: "bg-success/10 text-success",
  Registered: "bg-success/10 text-success",
  Lost: "bg-danger/10 text-danger",
};

const STAGE_ICONS = {
  New: "○",
  AttemptedContact: "📞",
  Connected: "🔗",
  Qualified: "🎯",
  SiteVisitScheduled: "📅",
  SiteVisitDone: "✓",
  Negotiation: "⚠",
  Booked: "📋",
  Registered: "👤",
  Lost: "✕",
};

export default function StatusBadge({ stage }) {
  const style = STAGE_STYLES[stage] ?? "bg-gray-100 text-gray-700";
  const icon = STAGE_ICONS[stage];
  return (
    <span className={`inline-flex items-center gap-1 text-xs font-medium px-2 py-1 rounded ${style}`}>
      {icon && <span className="text-[10px]">{icon}</span>}
      {stage}
    </span>
  );
}
