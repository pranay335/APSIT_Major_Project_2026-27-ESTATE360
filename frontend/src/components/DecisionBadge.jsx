// Governance decision badge — Allowed/Blocked/Escalated, per
// GovernanceAuditLog.decision (Database_Design_V1.md §4.11).
const DECISION_STYLES = {
  Allowed: "bg-success/10 text-success",
  Blocked: "bg-danger/10 text-danger",
  Escalated: "bg-warning/10 text-warning",
};

export default function DecisionBadge({ decision }) {
  const style = DECISION_STYLES[decision] ?? "bg-gray-100 text-gray-700";
  return (
    <span className={`inline-block text-xs font-medium px-2 py-1 rounded ${style}`}>
      {decision}
    </span>
  );
}
