import { humanizeStage } from "../utils/format";

// Status Badge component — UIUX_Design_V1.md §3.4. One pill style with a
// colored dot; color groups the pipeline phase (early → visit → closing).
const STAGE_STYLES = {
  New: ["bg-gray-100 text-gray-700", "bg-gray-400"],
  AttemptedContact: ["bg-gray-100 text-gray-700", "bg-gray-500"],
  Connected: ["bg-primary/10 text-primary", "bg-primary"],
  Qualified: ["bg-primary/10 text-primary", "bg-primary"],
  SiteVisitScheduled: ["bg-info/10 text-info", "bg-info"],
  SiteVisitDone: ["bg-info/10 text-info", "bg-info"],
  Negotiation: ["bg-warning/10 text-warning", "bg-warning"],
  Booked: ["bg-success/10 text-success", "bg-success"],
  Registered: ["bg-success/10 text-success", "bg-success"],
  Lost: ["bg-danger/10 text-danger", "bg-danger"],
};

export default function StatusBadge({ stage }) {
  const [style, dot] = STAGE_STYLES[stage] ?? ["bg-gray-100 text-gray-700", "bg-gray-400"];
  return (
    <span className={`pill ${style}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${dot}`} />
      {humanizeStage(stage)}
    </span>
  );
}
