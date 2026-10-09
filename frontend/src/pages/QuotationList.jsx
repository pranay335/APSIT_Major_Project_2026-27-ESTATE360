import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { FileText, ShieldCheck, Send, CheckCircle2, Clock3, CalendarDays, Building2, UserRound, BadgePercent } from "lucide-react";
import { acceptQuotation, approveQuotation, dispatchQuotation, listQuotations, quotationPdfUrl } from "../api/quotations";
import { getLead } from "../api/leads";
import { listUnits } from "../api/properties";
import PageHeader from "../components/ui/PageHeader";
import SegmentedControl from "../components/ui/SegmentedControl";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import PdfPreview from "../components/ui/PdfPreview";
import { useToast } from "../components/ui/Toast";
import { CardGridSkeleton, EmptyState, ErrorState, InlineError } from "../components/ui/States";
import { EASE } from "../components/animations/motion";
import { formatCurrency, formatCurrencyCompact } from "../utils/format";

// Quotation management — API_Specification_V1.md §9. Quotations are
// created from the Deal card on Lead Detail (the point in the workflow
// where a price is actually being negotiated); this page is the
// operational list for tracking approvals and dispatch across leads.
const STATUS_FILTERS = [
  { value: "", label: "All" },
  { value: "Draft", label: "Draft" },
  { value: "Sent", label: "Sent" },
  { value: "Accepted", label: "Accepted" },
  { value: "Expired", label: "Expired" },
];

const STATUS_STYLES = {
  Draft: "pill-neutral",
  Sent: "pill-primary",
  Accepted: "pill-success",
  Expired: "pill-danger",
};

export default function QuotationList() {
  const { notify } = useToast();
  const [quotations, setQuotations] = useState([]);
  const [leadNames, setLeadNames] = useState({});
  const [unitsById, setUnitsById] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [actioningId, setActioningId] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [confirm, setConfirm] = useState(null); // { kind: "approve"|"dispatch", q }
  const [preview, setPreview] = useState(null); // the quotation whose PDF is open

  function reload() {
    setLoading(true);
    listQuotations({ status: statusFilter || undefined })
      .then(async (data) => {
        setQuotations(data);
        setError(null);

        const uniqueLeadIds = [...new Set(data.map((q) => q.lead_id))];
        const pairs = await Promise.all(uniqueLeadIds.map((id) => getLead(id).then((l) => [id, l.name]).catch(() => [id, null])));
        setLeadNames(Object.fromEntries(pairs));
      })
      .catch(() => setError("Unable to load quotations."))
      .finally(() => setLoading(false));
  }

  useEffect(reload, [statusFilter]);

  useEffect(() => {
    listUnits()
      .then((units) => setUnitsById(Object.fromEntries(units.map((u) => [u.id, u]))))
      .catch(() => {});
  }, []);

  async function handleApprove(quotationId) {
    setActioningId(quotationId);
    setActionError(null);
    try {
      const updated = await approveQuotation(quotationId, "Manager");
      setQuotations((qs) => qs.map((q) => (q.id === quotationId ? updated : q)));
      notify("Quotation approved");
    } catch (err) {
      setActionError(err.response?.data?.error?.message ?? "Failed to approve quotation");
    } finally {
      setActioningId(null);
      setConfirm(null);
    }
  }

  async function handleAccept(quotationId) {
    setActioningId(quotationId);
    setActionError(null);
    try {
      const updated = await acceptQuotation(quotationId);
      setQuotations((qs) => qs.map((q) => (q.id === quotationId ? updated : q)));
      notify("Quotation approved by the buyer");
    } catch (err) {
      setActionError(err.response?.data?.error?.message ?? "Failed to record the buyer's approval");
    } finally {
      setActioningId(null);
      setConfirm(null);
    }
  }

  async function handleDispatch(quotationId) {
    setActioningId(quotationId);
    setActionError(null);
    try {
      const updated = await dispatchQuotation(quotationId);
      setQuotations((qs) => qs.map((q) => (q.id === quotationId ? updated : q)));
      notify("Quotation dispatched to the buyer");
    } catch (err) {
      setActionError(err.response?.data?.error?.message ?? "Failed to dispatch quotation");
    } finally {
      setActioningId(null);
      setConfirm(null);
    }
  }

  const stats = useMemo(
    () => ({
      total: quotations.length,
      pending: quotations.filter((q) => q.human_approval_required && !q.approved).length,
      value: quotations.reduce((s, q) => s + (q.total_amount ?? 0), 0),
    }),
    [quotations]
  );

  return (
    <div className="page">
      <PageHeader
        eyebrow="Closing"
        title="Quotations"
        description="Created from a deal's negotiation stage — track approvals and dispatch across every lead."
        actions={<SegmentedControl options={STATUS_FILTERS} value={statusFilter} onChange={setStatusFilter} ariaLabel="Filter by status" size="sm" />}
      />

      {!loading && !error && quotations.length > 0 && (
        <div className="flex flex-wrap gap-x-8 gap-y-2 mb-5 text-sm">
          <p className="text-neutral">
            <span className="font-semibold text-gray-900 tabular-nums">{stats.total}</span> quotation{stats.total === 1 ? "" : "s"}
          </p>
          <p className="text-neutral">
            <span className="font-semibold text-warning tabular-nums">{stats.pending}</span> awaiting approval
          </p>
          <p className="text-neutral">
            <span className="font-semibold text-gray-900 tabular-nums">{formatCurrencyCompact(stats.value)}</span> total quoted
          </p>
        </div>
      )}

      {actionError && (
        <div className="mb-4">
          <InlineError>{actionError}</InlineError>
        </div>
      )}

      {loading && <CardGridSkeleton count={6} />}
      {!loading && error && <ErrorState description={error} onRetry={reload} />}
      {!loading && !error && quotations.length === 0 && (
        <EmptyState icon={FileText} title="No quotations found" description={statusFilter ? `No quotations are currently ${statusFilter.toLowerCase()}.` : "Quotations are created from a deal in the negotiation stage."} />
      )}

      {!loading && !error && quotations.length > 0 && (
        <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">
          {quotations.map((q, i) => (
            <QuotationCard
              key={q.id}
              q={q}
              index={i}
              leadName={leadNames[q.lead_id]}
              unit={unitsById[q.unit_id]}
              busy={actioningId === q.id}
              onApprove={() => setConfirm({ kind: "approve", q })}
              onDispatch={() => setConfirm({ kind: "dispatch", q })}
              onAccept={() => setConfirm({ kind: "accept", q })}
              onPreview={() => setPreview(q)}
            />
          ))}
        </div>
      )}

      <PdfPreview open={!!preview} url={preview ? quotationPdfUrl(preview.id) : ""} title={preview ? `Quotation ${preview.quotation_no} · v${preview.version}` : "Quotation"} onClose={() => setPreview(null)} />

      <ConfirmDialog
        open={!!confirm}
        icon={confirm?.kind === "approve" ? ShieldCheck : confirm?.kind === "accept" ? CheckCircle2 : Send}
        title={
          confirm?.kind === "approve"
            ? "Approve this quotation?"
            : confirm?.kind === "accept"
              ? "Mark as approved by the buyer?"
              : "Dispatch this quotation?"
        }
        description={
          confirm?.kind === "approve"
            ? `The ${confirm.q.discount_pct}% discount exceeds the auto-approval threshold. Approving records a manager sign-off in the audit trail.`
            : confirm?.kind === "accept"
              ? `Records that ${leadNames[confirm.q.lead_id] ?? "the buyer"} approved v${confirm.q.version} (${formatCurrency(confirm.q.total_amount)}). The deal moves to Quotation Approved, which unlocks booking.`
              : confirm
                ? `This sends v${confirm.q.version} (${formatCurrency(confirm.q.total_amount)}) to ${leadNames[confirm.q.lead_id] ?? "the buyer"}.`
                : ""
        }
        confirmLabel={confirm?.kind === "approve" ? "Approve" : confirm?.kind === "accept" ? "Mark approved" : "Dispatch"}
        busy={!!actioningId}
        onCancel={() => setConfirm(null)}
        onConfirm={() =>
          confirm.kind === "approve"
            ? handleApprove(confirm.q.id)
            : confirm.kind === "accept"
              ? handleAccept(confirm.q.id)
              : handleDispatch(confirm.q.id)
        }
      />
    </div>
  );
}

function QuotationCard({ q, index, leadName, unit, busy, onApprove, onDispatch, onAccept, onPreview }) {
  const needsApproval = q.human_approval_required && !q.approved;
  const canDispatch = q.status === "Draft" && (!q.human_approval_required || q.approved);
  const canAccept = q.status === "Sent";
  return (
    <motion.article
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, delay: Math.min(index, 8) * 0.04, ease: EASE }}
      className="group card card-hover hover:-translate-y-0.5 p-5 flex flex-col"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <span className="relative w-10 h-12 rounded-lg bg-gradient-to-b from-gray-50 to-gray-100 border border-gray-200 flex items-center justify-center text-primary shrink-0 transition-transform group-hover:-rotate-3">
            <FileText size={18} strokeWidth={1.8} />
            <span className="absolute -bottom-1 -right-1 text-[9px] font-semibold px-1 rounded bg-primary text-white">v{q.version}</span>
          </span>
          <div className="min-w-0">
            <p className="font-mono text-[11px] text-neutral truncate">{q.quotation_no || `Q-${q.id.slice(-6).toUpperCase()}`}</p>
            <Link to={`/leads/${q.lead_id}#deal`} className="flex items-center gap-1.5 text-sm font-semibold text-gray-900 hover:text-primary transition-colors truncate">
              <UserRound size={13} className="text-gray-400 shrink-0" />
              {leadName ?? q.lead_id}
            </Link>
          </div>
        </div>
        {q.awaiting_confirmation ? <span className="pill-warning">Awaiting confirmation</span> : <span className={STATUS_STYLES[q.status] ?? "pill-neutral"}>{q.status}</span>}
      </div>

      <p className="mt-3 flex items-center gap-1.5 text-xs text-neutral truncate">
        <Building2 size={12} className="shrink-0" />
        {unit ? `${unit.project_name} · ${unit.tower ? `Tower ${unit.tower} · ` : ""}${unit.floor != null ? `Floor ${unit.floor} · ` : ""}Unit ${unit.unit_number}` : "Unit details unavailable"}
      </p>
      <p className="mt-1 text-[11px] text-neutral">
        {q.delivered_at
          ? `Sent to the lead${q.delivery_channels?.length ? ` by ${q.delivery_channels.join(" & ")}` : ""} · ${new Date(q.delivered_at).toLocaleString()}`
          : q.status === "Draft" ? "Not sent to the lead yet" : "Not delivered to the lead yet"}
      </p>

      <div className="mt-4 pt-4 border-t border-dashed border-gray-200 grid grid-cols-2 gap-3">
        <div>
          <p className="text-[11px] text-neutral">Total amount</p>
          <p className="text-lg font-semibold text-gray-900 tabular-nums">{formatCurrency(q.total_amount)}</p>
        </div>
        <div>
          <p className="text-[11px] text-neutral">Discount</p>
          <p className="text-lg font-semibold tabular-nums flex items-center gap-1 text-gray-900">
            {q.discount_pct > 0 ? (
              <>
                <BadgePercent size={15} className="text-info" /> {q.discount_pct}%
              </>
            ) : (
              "—"
            )}
          </p>
          {q.discount_applied_amount > 0 && <p className="text-[11px] text-neutral tabular-nums">−{formatCurrency(q.discount_applied_amount)}</p>}
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between gap-2 text-xs">
        {q.human_approval_required ? (
          q.approved ? (
            <span className="flex items-center gap-1 text-success font-medium">
              <CheckCircle2 size={13} /> Approved
            </span>
          ) : (
            <span className="flex items-center gap-1 text-warning font-medium" title="FR-GOV-007 — discount above auto-approval threshold">
              <Clock3 size={13} /> Pending approval
            </span>
          )
        ) : (
          <span className="text-neutral">Approval not required</span>
        )}
        <span className="flex items-center gap-1 text-neutral">
          <CalendarDays size={12} /> {new Date(q.created_at).toLocaleDateString()}
        </span>
      </div>

      <div className="mt-4">
        <button onClick={onPreview} className="btn-secondary btn-sm w-full">
          <FileText size={13} /> Preview PDF
        </button>
      </div>

      {(needsApproval || canDispatch || canAccept) && (
        <div className="mt-3 flex gap-2">
          {canAccept && (
            <button onClick={onAccept} disabled={busy} className="btn-primary btn-sm flex-1">
              <CheckCircle2 size={13} /> Mark approved by buyer
            </button>
          )}
          {needsApproval && (
            <button onClick={onApprove} disabled={busy} className="btn-primary btn-sm flex-1">
              <ShieldCheck size={13} /> Approve
            </button>
          )}
          {canDispatch && (
            <button onClick={onDispatch} disabled={busy} className="btn-secondary btn-sm flex-1">
              <Send size={13} /> Dispatch
            </button>
          )}
        </div>
      )}
    </motion.article>
  );
}
