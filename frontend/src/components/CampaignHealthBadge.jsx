import { Circle, CircleDot, TrendingUp, AlertTriangle, AlertOctagon } from "lucide-react";

// Data-driven campaign health indicator — replaces a hardcoded "On Track"
// label. Sourced from GET /campaigns/{id}/health, which rolls up the same
// TargetMetric statuses shown in Targets & Progress, so this can never
// contradict that section.
const HEALTH = {
  no_target_set: ["pill-neutral", "No Target Set", Circle],
  on_track: ["pill-violet", "On Track", CircleDot],
  ahead_of_target: ["pill-success", "Ahead of Target", TrendingUp],
  behind_target: ["pill-warning", "Behind Target", AlertTriangle],
  at_risk: ["pill-danger", "At Risk", AlertOctagon],
};

export default function CampaignHealthBadge({ health }) {
  if (!health) return null;
  const [style, label, Icon] = HEALTH[health.status] ?? ["pill-neutral", health.status, Circle];
  return (
    <span className={style}>
      <Icon size={12} strokeWidth={2.2} />
      {label}
    </span>
  );
}
