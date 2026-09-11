// Data-driven campaign health indicator — replaces a hardcoded "On Track"
// label. Sourced from GET /campaigns/{id}/health, which rolls up the same
// TargetMetric statuses shown in Targets & Progress, so this can never
// contradict that section.
const HEALTH_STYLES = {
  no_target_set: "bg-gray-100 text-gray-600",
  on_track: "bg-info/10 text-info",
  ahead_of_target: "bg-success/10 text-success",
  behind_target: "bg-warning/10 text-warning",
  at_risk: "bg-danger/10 text-danger",
};

const HEALTH_LABELS = {
  no_target_set: "No Target Set",
  on_track: "On Track",
  ahead_of_target: "Ahead of Target",
  behind_target: "Behind Target",
  at_risk: "At Risk",
};

const HEALTH_ICONS = {
  no_target_set: "○",
  on_track: "●",
  ahead_of_target: "▲",
  behind_target: "⚠",
  at_risk: "⚠",
};

export default function CampaignHealthBadge({ health }) {
  if (!health) return null;
  const style = HEALTH_STYLES[health.status] ?? "bg-gray-100 text-gray-600";
  const label = HEALTH_LABELS[health.status] ?? health.status;
  const icon = HEALTH_ICONS[health.status] ?? "●";

  return (
    <span
      className={`inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-full whitespace-nowrap ${style}`}
    >
      <span className="text-[10px]">{icon}</span>
      {label}
    </span>
  );
}
