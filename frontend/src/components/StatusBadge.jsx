// Status Badge component — UIUX_Design_V1.md §3.4. One color-coded style,
// label text changes per customerState.stage.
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

export default function StatusBadge({ stage }) {
  const style = STAGE_STYLES[stage] ?? "bg-gray-100 text-gray-700";
  return (
    <span className={`inline-block text-xs font-medium px-2 py-1 rounded ${style}`}>
      {stage}
    </span>
  );
}
