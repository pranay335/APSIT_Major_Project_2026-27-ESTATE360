import { useEffect, useState } from "react";
import { AlertTriangle, Check, CircleDashed, Clock, Loader2, Mail, MinusCircle, Phone, Receipt, MapPin, Home, FileCheck2 } from "lucide-react";
import { getJourney, ringAboutShortlist } from "../../api/leads";
import ConfirmDialog from "../ui/ConfirmDialog";
import { formatCurrency, formatRelativeTime } from "../../utils/format";

// The buying journey of one lead, drawn from the server's /journey view:
//   shortlist emailed -> home chosen -> confirmation call -> estimate quotation -> site visit -> final quotation
// so a person can see where the lead is, how they chose their home (email link, call or a person) and what is
// holding them up, without reading the outbox and the call log.
const STEP_ICON = { shortlist: Mail, selection: Home, call: Phone, quotation: Receipt, visit: MapPin, final: FileCheck2 };

const STATUS = {
  done: { ring: "bg-success text-white", text: "text-success", label: "Done", Icon: Check },
  active: { ring: "bg-info text-white ring-4 ring-info/20", text: "text-info", label: "In progress", Icon: Loader2 },
  waiting: { ring: "bg-warning/90 text-white", text: "text-warning", label: "Waiting", Icon: Clock },
  pending: { ring: "bg-surface border border-gray-300 text-gray-400", text: "text-neutral", label: "Not yet", Icon: CircleDashed },
  skipped: { ring: "bg-surface border border-dashed border-gray-300 text-gray-400", text: "text-neutral", label: "Skipped", Icon: MinusCircle },
  failed: { ring: "bg-danger text-white", text: "text-danger", label: "Needs attention", Icon: AlertTriangle },
};

export default function JourneyTracker({ leadId, refreshKey, onChanged }) {
  const [journey, setJourney] = useState(null);
  const [failed, setFailed] = useState(false);
  const [ringing, setRinging] = useState(false);
  const [note, setNote] = useState(null); // { ok, text }
  const [confirming, setConfirming] = useState(false); // asking before the phone rings

  useEffect(() => {
    let cancelled = false;
    getJourney(leadId)
      .then((j) => { if (!cancelled) { setJourney(j); setFailed(false); } })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [leadId, refreshKey]);

  async function ring() {
    setConfirming(false);
    setRinging(true);
    setNote(null);
    try {
      await ringAboutShortlist(leadId);
      setNote({ ok: true, text: "Calling the lead now to ask which home they want. It will show here as soon as they answer." });
      const j = await getJourney(leadId);
      setJourney(j);
      onChanged?.();
    } catch (err) {
      setNote({ ok: false, text: err.response?.data?.error?.message ?? "Couldn't place the call." });
    } finally {
      setRinging(false);
    }
  }

  if (failed && !journey) {
    return <p className="text-sm text-neutral" role="status">The buying journey couldn't be loaded.</p>;
  }
  if (!journey) return <div className="h-24 rounded-xl bg-gray-50 animate-pulse" aria-hidden="true" />;

  const byKey = Object.fromEntries(journey.steps.map((s) => [s.key, s]));
  const canRing =
    journey.stage === "Qualified" && journey.has_deal && byKey.selection?.status !== "done" &&
    ["pending", "failed", "skipped"].includes(byKey.call?.status) && byKey.shortlist?.status !== "pending";

  return (
    <div>
      <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6" aria-label="Buying journey">
        {journey.steps.map((step, i) => {
          const st = STATUS[step.status] ?? STATUS.pending;
          const Icon = STEP_ICON[step.key];
          const current = journey.current === step.key;
          return (
            <li
              key={step.key}
              className={`rounded-xl border p-3 ${current ? "border-primary/40 bg-primary/5" : "border-gray-200 bg-surface"}`}
              aria-current={current ? "step" : undefined}
            >
              <div className="flex items-center gap-2">
                <span className={`w-7 h-7 shrink-0 rounded-full flex items-center justify-center ${st.ring}`}>
                  <st.Icon size={13} strokeWidth={2.5} className={step.status === "active" ? "animate-spin" : undefined} />
                </span>
                <span className="text-[11px] font-semibold text-gray-500">{i + 1}</span>
                <span className="text-sm font-semibold text-gray-900 leading-tight flex items-center gap-1">
                  <Icon size={13} className="text-gray-400 shrink-0" />
                  {step.label}
                </span>
              </div>
              <p className={`mt-2 text-[11px] font-medium ${st.text}`}>{st.label}{step.at ? ` · ${formatRelativeTime(step.at)}` : ""}</p>
              {step.detail && <p className="mt-1 text-xs text-gray-700 leading-snug">{step.detail}</p>}
              {(step.key === "quotation" || step.key === "final") && step.total ? (
                <p className="mt-1 text-xs font-medium text-gray-900">{formatCurrency(step.total)}</p>
              ) : null}
            </li>
          );
        })}
      </ol>
      {(canRing || note) && (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          {canRing && (
            <button type="button" onClick={() => setConfirming(true)} disabled={ringing} className="btn-primary btn-sm inline-flex items-center gap-2">
              {ringing ? <Loader2 size={14} className="animate-spin" /> : <Phone size={14} />}
              {ringing ? "Calling…" : "Ring them now to confirm their home"}
            </button>
          )}
          {note && (
            <p role="status" className={`text-xs ${note.ok ? "text-success" : "text-danger"}`}>{note.text}</p>
          )}
        </div>
      )}
      <ConfirmDialog
        open={confirming}
        title="Ring the lead now?"
        description="The AI agent phones the lead to ask which of the emailed homes they want. It uses the same consent, Do-Not-Call and calling-hours checks as every call."
        confirmLabel="Ring now"
        onConfirm={ring}
        onCancel={() => setConfirming(false)}
      />
    </div>
  );
}
