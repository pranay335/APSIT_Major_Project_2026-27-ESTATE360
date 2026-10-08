import { useEffect, useState } from "react";
import { Check, Send, X } from "lucide-react";
import AutoModeNote from "./AutoModeNote";
import { cancelBookingRequest, confirmBookingRequest, listBookingRequests, sendBookingForm } from "../../api/bookings";
import { InlineError, Skeleton } from "../ui/States";
import { formatCurrency } from "../../utils/format";

const STATUS = {
  pending: "Booking form sent — waiting for the lead",
  submitted: "The lead completed the form — waiting for your confirmation",
  confirmed: "Booking confirmed and sent to the lead",
  cancelled: "Cancelled — handled by a person",
  closed: "No answer from the lead — see the Inbox",
};

// The booking the agent is arranging. Payments themselves are tracked in the Deal panel's
// booking section; reminders go out automatically and reported payments wait in the Inbox.
// `stage` is the lead's stage: the form can be sent by hand once a quotation is approved.
export default function BookingAgentPanel({ leadId, stage, refreshKey, onChanged }) {
  const [items, setItems] = useState(undefined);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);

  async function load() {
    try {
      setItems(await listBookingRequests(leadId));
    } catch {
      setItems([]);
    }
  }

  useEffect(() => {
    load();
  }, [leadId, refreshKey]);

  async function decide(fn, key, okNote = null) {
    setBusy(key);
    setError(null);
    setNote(null);
    try {
      await fn();
      setNote(okNote);
      await load();
      onChanged?.();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "That didn't work. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  if (items === undefined) return <Skeleton className="h-16" />;

  const r = items[0];
  const canSendForm = stage === "QuotationApproved" && (!r || r.status !== "submitted");
  const sendButton = canSendForm && (
    <button
      onClick={() => decide(() => sendBookingForm(leadId), "send", "Booking form sent to the lead.")}
      disabled={busy !== null}
      className={r?.status === "pending" ? "btn-secondary btn-sm" : "btn-primary btn-sm"}
    >
      <Send size={13} /> {busy === "send" ? "Sending…" : r?.status === "pending" ? "Resend form" : "Send booking form"}
    </button>
  );

  return (
    <div>
      <AutoModeNote auto="Once the lead approves a quotation, the booking form goes out and is re-sent if they don't answer; payment reminders follow the booking." />
      {!r ? (
        <p className="text-sm text-neutral">
          {stage === "QuotationApproved"
            ? "The lead approved a quotation — no booking form has gone out yet."
            : "No booking started yet. It begins once the lead approves a quotation."}
        </p>
      ) : (
        <>
          <p className="text-sm font-medium text-gray-900">{STATUS[r.status] ?? r.status}</p>
          {r.status === "pending" && <p className="mt-1 text-xs text-neutral">Sent {r.sends}×. Total {formatCurrency(r.total)}.</p>}
          {r.plan && (
            <div className="mt-3 rounded-xl border border-gray-200 p-3 text-sm">
              <p className="text-neutral text-xs mb-1">{r.plan_label}</p>
              <p>Booking amount <span className="font-medium tabular-nums">{formatCurrency(r.booking_amount)}</span>{r.payment_ref ? <span className="text-xs text-neutral"> · reference {r.payment_ref}</span> : null}</p>
              <ul className="mt-2 divide-y divide-gray-100">
                {r.schedule.map((s) => (
                  <li key={s.label} className="flex justify-between py-1.5 text-xs">
                    <span>{s.label}</span>
                    <span className="tabular-nums">{formatCurrency(s.amount)} · {new Date(s.due_date).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {r.status === "submitted" && (
            <div className="mt-3 flex flex-wrap gap-2">
              <button onClick={() => decide(() => confirmBookingRequest(r.id), "confirm")} disabled={busy !== null} className="btn-primary btn-sm">
                <Check size={13} /> {busy === "confirm" ? "Confirming…" : "Confirm booking"}
              </button>
              <button onClick={() => decide(() => cancelBookingRequest(r.id), "cancel")} disabled={busy !== null} className="btn-ghost btn-sm text-danger">
                <X size={13} /> Cancel — I'll handle it
              </button>
              <p className="basis-full text-[11px] text-neutral">Confirming creates the booking, verifies the booking-amount payment, and sends the confirmation and schedule to the lead.</p>
            </div>
          )}
        </>
      )}
      {sendButton && <div className="mt-3 flex flex-wrap items-center gap-2">{sendButton}</div>}
      {stage !== "Booked" && !r?.booking_id && (
        <p className="mt-3 text-[11px] text-neutral">
          Closed this deal yourself? Record it under <a href="#deal" className="text-primary hover:underline">Deal → Book manually</a>.
        </p>
      )}
      {note && <p role="status" className="mt-2 text-xs text-success">{note}</p>}
      {error && <div className="mt-3"><InlineError>{error}</InlineError></div>}
    </div>
  );
}
