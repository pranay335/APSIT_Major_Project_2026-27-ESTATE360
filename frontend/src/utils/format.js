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

// Compact Indian currency — ₹85L, ₹1.2Cr — for dense dashboard cells.
export function formatCurrencyCompact(value) {
  if (value == null || Number.isNaN(value)) return "—";
  if (value >= 1_00_00_000) return `₹${(value / 1_00_00_000).toFixed(value >= 10_00_00_000 ? 0 : 2).replace(/\.?0+$/, "")}Cr`;
  if (value >= 1_00_000) return `₹${(value / 1_00_000).toFixed(1).replace(/\.0$/, "")}L`;
  return formatCurrency(value);
}

// "3 min ago", "2 days ago" — for activity feeds.
export function formatRelativeTime(date) {
  if (!date) return "—";
  const d = typeof date === "string" ? new Date(date) : date;
  const seconds = Math.round((Date.now() - d.getTime()) / 1000);
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  const units = [
    ["year", 31536000],
    ["month", 2592000],
    ["week", 604800],
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) return rtf.format(-Math.round(seconds / size), unit);
  }
  return "just now";
}

// Split a CamelCase stage enum into words: "SiteVisitScheduled" → "Site Visit Scheduled".
export function humanizeStage(stage) {
  return stage ? stage.replace(/([a-z])([A-Z])/g, "$1 $2") : "—";
}

// Download rows as a CSV file (client-side, no backend involvement).
export function downloadCsv(filename, rows) {
  const escape = (v) => {
    const s = v == null ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = rows.map((r) => r.map(escape).join(",")).join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
