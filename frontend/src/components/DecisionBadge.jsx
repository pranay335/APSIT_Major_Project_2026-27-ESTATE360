import { CheckCircle2, Clock3, XCircle } from "lucide-react";

// Governance decision badge — Allowed/Blocked/Escalated, per
// GovernanceAuditLog.decision (Database_Design_V1.md §4.11).
const DECISION_STYLES = {
  Allowed: ["pill-success", CheckCircle2],
  Blocked: ["pill-danger", XCircle],
  Escalated: ["pill-warning", Clock3],
};

export default function DecisionBadge({ decision }) {
  const [style, Icon] = DECISION_STYLES[decision] ?? ["pill-neutral", null];
  return (
    <span className={style}>
      {Icon && <Icon size={12} strokeWidth={2.2} />}
      {decision}
    </span>
  );
}
