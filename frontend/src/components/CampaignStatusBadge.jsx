// Campaign lifecycle status badge — governed workflow (Draft/Pending
// Approval/Approved/Rejected/Scheduled/Active/Paused/Completed/Archived).
// Same style pattern as StatusBadge.
const STATUS_STYLES = {
  draft: "bg-gray-100 text-gray-700",
  pending_approval: "bg-warning/10 text-warning",
  approved: "bg-blue-100 text-blue-700",
  rejected: "bg-danger/10 text-danger",
  scheduled: "bg-blue-100 text-blue-700",
  active: "bg-success/10 text-success",
  paused: "bg-warning/10 text-warning",
  completed: "bg-purple-100 text-purple-700",
  archived: "bg-gray-100 text-gray-500",
};

const STATUS_LABELS = {
  pending_approval: "Pending Approval",
};

export default function CampaignStatusBadge({ status }) {
  const style = STATUS_STYLES[status] ?? "bg-gray-100 text-gray-700";
  const label = STATUS_LABELS[status] ?? status;
  return (
    <span className={`inline-block text-xs font-medium px-2 py-1 rounded capitalize ${style}`}>
      {label}
    </span>
  );
}
