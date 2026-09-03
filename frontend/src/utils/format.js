// Shared formatters for Campaign analytics — never render NaN/Infinity/undefined
// (spec §13/§27): a missing metric always renders as "—", never a fabricated 0.
export function formatCurrency(value) {
  if (value == null || Number.isNaN(value)) return "—";
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

export function formatPercent(value, { fromFraction = true } = {}) {
  if (value == null || Number.isNaN(value)) return "—";
  const pct = fromFraction ? value * 100 : value;
  return `${pct.toFixed(0)}%`;
}

export function formatNumber(value) {
  if (value == null || Number.isNaN(value)) return "—";
  return value.toLocaleString("en-IN");
}
