// Campaign lifecycle status badge — governed workflow (Draft/Pending
// Approval/Approved/Rejected/Scheduled/Active/Paused/Completed/Archived).
// Same pill + dot pattern as StatusBadge.
const STATUS_STYLES = {
  draft: ["bg-gray-100 text-gray-700", "bg-gray-400"],
  pending_approval: ["bg-warning/10 text-warning", "bg-warning"],
  approved: ["bg-primary/10 text-primary", "bg-primary"],
  rejected: ["bg-danger/10 text-danger", "bg-danger"],
  scheduled: ["bg-primary/10 text-primary", "bg-primary"],
  active: ["bg-success/10 text-success", "bg-success"],
  paused: ["bg-warning/10 text-warning", "bg-warning"],
  completed: ["bg-info/10 text-info", "bg-info"],
  archived: ["bg-gray-100 text-gray-500", "bg-gray-400"],
};

export const CAMPAIGN_STATUS_LABELS = {
  pending_approval: "Pending Approval",
};

export default function CampaignStatusBadge({ status }) {
  const [style, dot] = STATUS_STYLES[status] ?? ["bg-gray-100 text-gray-700", "bg-gray-400"];
  const label = CAMPAIGN_STATUS_LABELS[status] ?? status;
  return (
    <span className={`pill capitalize ${style}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${dot} ${status === "active" ? "animate-pulse" : ""}`} />
      {label}
    </span>
  );
}
