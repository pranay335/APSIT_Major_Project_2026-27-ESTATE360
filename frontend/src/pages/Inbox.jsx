import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bot, CheckCheck, FileText, Inbox as InboxIcon, Play, UserRound } from "lucide-react";
import PageHeader from "../components/ui/PageHeader";
import { EmptyState, ErrorState, InlineError, Skeleton } from "../components/ui/States";
import { dismissInboxItem, listInbox, resolveInboxItem } from "../api/inbox";
import { quotationPdfUrl } from "../api/quotations";
import { getAutonomyStatus, runAutonomyTick, setAutonomy } from "../api/autonomy";
import { formatRelativeTime } from "../utils/format";

const ACTION_LABELS = {
  follow_up_sent: "follow-ups sent",
  follow_up_escalated: "escalated",
  follow_up_error: "follow-up errors",
  match_properties: "properties matched",
  visit_invited: "visit invitations sent",
  visit_reinvited: "visit invitations re-sent",
  visit_reminded: "visit reminders sent",
  visit_feedback_reminded: "feedback reminders sent",
  visit_evaluated: "visits completed",
  visit_escalated: "visit items escalated",
  quotation_drafted: "quotations drafted (waiting for you)",
  quotation_unit_requested: "flat questions sent",
  quotation_delivered: "quotations forwarded",
  quotation_chased: "quotation reminders sent",
  quotation_escalated: "quotation items escalated",
  engagement_nudged: "details requests sent",
  engagement_renudged: "details requests re-sent",
  engagement_nurtured: "silent leads moved to Nurturing",
  engagement_escalated: "lead items escalated",
  booking_form_sent: "booking forms sent",
  booking_form_resent: "booking forms re-sent",
  booking_reminded: "payment reminders sent",
  booking_escalated: "booking items escalated",
};

// Plain-English name for each kind of inbox item (raw type keys never reach the screen).
const TYPE_LABELS = {
  call_human_requested: "Caller wants a person",
  call_failed: "Call broke down",
  deal_stalled: "Deal gone quiet",
  followups_exhausted: "Follow-ups used up",
  lead_unresponsive: "Lead unresponsive",
  no_matching_inventory: "No matching property",
  quotation_confirm: "Confirm quotation",
  quotation_high_value: "High-value approval",
  quotation_undeliverable: "Quotation not delivered",
  quotation_discount_request: "Discount request",
  quotation_needs_human: "Quotation needs you",
  quotation_no_response: "Quotation unanswered",
  visit_not_scheduling: "Visit not scheduled",
  visit_overdue: "Visit overdue",
  visit_reviews_conflict: "Visit reviews disagree",
  booking_confirm: "Confirm booking",
  payment_verify: "Verify payment",
  booking_complete: "Booking complete?",
  payment_overdue: "Payment overdue",
  booking_needs_human: "Booking needs you",
};

function typeLabel(type) {
  return TYPE_LABELS[type] ?? type.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

const VIEWS = [["open", "Needs you"], ["resolved", "Handled"], ["dismissed", "Dismissed"]];

function describeActions(actions) {
  const entries = Object.entries(actions ?? {});
  if (!entries.length) return "nothing needed doing";
  return entries.map(([k, n]) => `${n} ${ACTION_LABELS[k] ?? k.replace(/_/g, " ")}`).join(", ");
}

function errMessage(err, fallback) {
  // api/client.js unwraps FastAPI's {detail: {...}}, so the message sits at data.error.message
  return err.response?.data?.error?.message ?? err.response?.data?.detail?.error?.message ?? fallback;
}

function AutonomyCard({ status, onChange }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [lastTick, setLastTick] = useState(null);

  async function toggle() {
    setBusy(true);
    setError(null);
    try {
      await setAutonomy(!status.enabled);
      await onChange();
    } catch (err) {
      setError(errMessage(err, "Couldn't change the switch."));
    } finally {
      setBusy(false);
    }
  }

  async function runNow() {
    setBusy(true);
    setError(null);
    try {
      setLastTick(await runAutonomyTick());
      await onChange();
    } catch (err) {
      setError(errMessage(err, "The run failed."));
    } finally {
      setBusy(false);
    }
  }

  const last = lastTick?.ran ? lastTick : status.last_run;
  return (
    <section className="card p-5 mb-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <span className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${status.enabled ? "bg-success/10 text-success" : "bg-gray-100 text-gray-500"}`}>
            <Bot size={18} />
          </span>
          <div className="min-w-0">
            <h2 className="text-[15px] font-semibold text-gray-900">
              Autonomy is {status.enabled ? "ON" : "OFF"}
            </h2>
            <p className="text-xs text-neutral mt-0.5 max-w-xl">
              {status.enabled
                ? `Every ${status.interval_seconds}s the system looks at each open lead and acts on its own — sending due follow-ups, matching properties — within governance rules. Anything it won't decide lands below.`
                : "Nothing happens automatically. Turn it on to let the system follow up and match properties by itself; this switch stops everything instantly."}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button onClick={runNow} disabled={busy} className="btn-secondary btn-sm">
            <Play size={13} /> Run now
          </button>
          <button
            role="switch"
            aria-checked={status.enabled}
            aria-label="Autonomy"
            onClick={toggle}
            disabled={busy}
            className="flex items-center gap-2 disabled:opacity-60"
          >
            <span className={`relative w-11 h-6 rounded-full transition-colors ${status.enabled ? "bg-success" : "bg-gray-300"}`}>
              <span className={`absolute top-0.5 w-5 h-5 rounded-full bg-white shadow transition-all ${status.enabled ? "left-[22px]" : "left-0.5"}`} />
            </span>
          </button>
        </div>
      </div>
      {error && <div className="mt-3"><InlineError>{error}</InlineError></div>}
      <p className="mt-3 text-xs text-neutral">
        {last
          ? `Last action run ${formatRelativeTime(last.started_at)}: ${last.examined} lead(s) looked at — ${describeActions(last.actions)}${last.errors?.length ? ` · ${last.errors.length} error(s)` : ""}.`
          : "No autonomous action has run yet."}
        {status.last_tick_at && ` Last check ${formatRelativeTime(status.last_tick_at)}.`}
      </p>
    </section>
  );
}

function ItemCard({ item, onChanged }) {
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [note, setNote] = useState("");
  const [noting, setNoting] = useState(false);
  const open = item.status === "open";

  async function act(key, fn) {
    setBusy(key);
    setError(null);
    try {
      await fn();
      await onChanged();
    } catch (err) {
      setError(errMessage(err, "That didn't work. Please try again."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <li className="card p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-medium text-gray-900">
            <span className="pill-neutral mr-2 align-middle">{typeLabel(item.type)}</span>
            {item.title}
          </p>
          <p className="mt-1 text-sm text-neutral max-w-2xl">{item.reason}</p>
          <p className="mt-2 text-xs text-neutral flex flex-wrap items-center gap-x-3 gap-y-1">
            {item.lead_id && (
              <Link to={`/leads/${item.lead_id}`} className="inline-flex items-center gap-1 text-primary hover:underline">
                <UserRound size={12} /> {item.lead_name ?? "View lead"}
              </Link>
            )}
            {item.ref_type === "quotation" && (
              <a href={quotationPdfUrl(item.ref_id)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                <FileText size={12} /> View PDF
              </a>
            )}
            <span>{formatRelativeTime(item.created_at)}</span>
            {!open && <span className="pill-neutral">{item.status === "dismissed" ? "Dismissed" : "Handled"}{item.resolved_by ? ` by ${item.resolved_by}` : ""}</span>}
          </p>
          {!open && item.resolution && <p className="mt-1 text-xs text-gray-700">{item.resolution}</p>}
          {!open && item.resolution_note && <p className="mt-1 text-xs text-gray-700">Note: {item.resolution_note}</p>}
          {open && (
            noting ? (
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={500}
                placeholder="Note with your decision (optional)"
                aria-label="Note with your decision"
                className="mt-3 w-full max-w-md rounded-lg border border-gray-200 px-3 py-1.5 text-sm"
              />
            ) : (
              <button onClick={() => setNoting(true)} className="mt-3 text-xs text-primary hover:underline">
                Add a note
              </button>
            )
          )}
        </div>
        {open && (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {item.options.map((o) => (
              <button
                key={o.key}
                disabled={busy !== null}
                onClick={() => act(o.key, () => resolveInboxItem(item.id, o.key, note))}
                className={o.style === "primary" ? "btn-primary btn-sm" : o.style === "danger" ? "btn-ghost btn-sm text-danger" : "btn-secondary btn-sm"}
              >
                {busy === o.key ? "Working…" : o.label}
              </button>
            ))}
            <button disabled={busy !== null} onClick={() => act("dismiss", () => dismissInboxItem(item.id))} className="btn-ghost btn-sm text-neutral">
              Dismiss
            </button>
          </div>
        )}
      </div>
      {error && <div className="mt-3"><InlineError>{error}</InlineError></div>}
    </li>
  );
}

export default function Inbox() {
  const [view, setView] = useState("open");
  const [items, setItems] = useState(null);
  const [status, setStatus] = useState(null);
  const [failed, setFailed] = useState(false);
  const [kind, setKind] = useState("all");
  const [turningOn, setTurningOn] = useState(false);

  const load = useCallback(async () => {
    try {
      const [list, st] = await Promise.all([listInbox(view), getAutonomyStatus()]);
      setItems(list);
      setStatus(st);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [view]);

  useEffect(() => {
    setItems(null);
    setKind("all");
    load();
  }, [load]);

  async function turnAutonomyOn() {
    setTurningOn(true);
    try {
      await setAutonomy(true);
      await load();
    } finally {
      setTurningOn(false);
    }
  }

  // Counts per kind for the filter chips; a chip for a kind that has since emptied disappears.
  const counts = (items ?? []).reduce((acc, i) => ({ ...acc, [i.type]: (acc[i.type] ?? 0) + 1 }), {});
  const activeKind = kind === "all" || counts[kind] ? kind : "all"; // the chosen kind may have just emptied
  const shown = (items ?? []).filter((i) => activeKind === "all" || i.type === activeKind);
  const autonomyOff = status && !status.enabled;

  // Keep it live while the page is open.
  useEffect(() => {
    const id = setInterval(load, 15000);
    return () => clearInterval(id);
  }, [load]);

  return (
    <div className="page">
      <PageHeader
        eyebrow="Autonomy"
        title="Inbox"
        description="Everything the system won't decide on its own — and the switch that controls how much it does by itself."
        actions={
          <div className="flex rounded-xl border border-gray-200 p-0.5 text-sm">
            {VIEWS.map(([v, label]) => (
              <button key={v} onClick={() => setView(v)} className={`px-3 h-8 rounded-lg font-medium ${view === v ? "bg-primary/10 text-primary" : "text-neutral hover:text-gray-900"}`}>
                {label}
              </button>
            ))}
          </div>
        }
      />

      {status && <AutonomyCard status={status} onChange={load} />}

      {failed ? (
        <ErrorState title="Couldn't load the inbox" description="The API may be unavailable." onRetry={load} />
      ) : !items ? (
        <Skeleton className="h-28" />
      ) : items.length === 0 ? (
        view === "open" ? (
          <EmptyState
            icon={CheckCheck}
            title="Nothing needs you"
            description={
              autonomyOff
                ? "Autonomy is off, so follow-up, visit and payment items only appear once it's on. Calls that need a person and quotation or booking requests from leads show up here either way."
                : "The system has no open decisions waiting for a person."
            }
            action={
              autonomyOff ? (
                <button onClick={turnAutonomyOn} disabled={turningOn} className="btn-primary btn-sm">
                  <Bot size={13} /> {turningOn ? "Turning on…" : "Turn autonomy on"}
                </button>
              ) : null
            }
          />
        ) : (
          <EmptyState
            icon={InboxIcon}
            title={view === "resolved" ? "Nothing handled yet" : "Nothing dismissed"}
            description={view === "resolved" ? "Items you resolve will appear here." : "Items you dismiss will appear here."}
          />
        )
      ) : (
        <>
          {Object.keys(counts).length > 1 && (
            <div className="flex flex-wrap gap-2 mb-4" role="group" aria-label="Filter by kind">
              {[["all", "All", items.length], ...Object.entries(counts).map(([t, n]) => [t, typeLabel(t), n])].map(([t, label, n]) => (
                <button
                  key={t}
                  onClick={() => setKind(t)}
                  aria-pressed={activeKind === t}
                  className={`px-3 h-8 rounded-full text-xs font-medium border ${activeKind === t ? "bg-primary/10 text-primary border-primary/30" : "text-neutral border-gray-200 hover:text-gray-900"}`}
                >
                  {label} · {n}
                </button>
              ))}
            </div>
          )}
          <ul className="space-y-3">
            {shown.map((i) => <ItemCard key={i.id} item={i} onChanged={load} />)}
          </ul>
        </>
      )}
    </div>
  );
}
