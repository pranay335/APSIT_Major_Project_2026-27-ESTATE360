import FunnelChart from "./dashboard/FunnelChart";

// Feature 4 — funnel with absolute counts + stage-to-stage conversion %.
// A zero denominator renders "—", never a misleading 0%. Uses the same
// FunnelChart as the Overview dashboard so both read identically.
export default function ConversionFunnel({ funnel }) {
  if (!funnel) return null;
  return <FunnelChart stages={funnel.stages.map((s) => ({ label: s.label, count: s.count, conversion: s.conversion_from_previous ?? null }))} />;
}
