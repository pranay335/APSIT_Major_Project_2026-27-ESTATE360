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

function describeActions(actions) {
  const entries = Object.entries(actions ?? {});
  if (!entries.length) return "nothing needed doing";
  return entries.map(([k, n]) => `${n} ${ACTION_LABELS[k] ?? k.replace(/_/g, " ")}`).join(", ");
}

function errMessage(err, fallback) {
  return err.response?.data?.detail?.error?.message ?? fallback;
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
          <p className="font-medium text-gray-900">{item.title}</p>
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
        </div>
        {open && (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {item.options.map((o) => (
              <button
                key={o.key}
                disabled={busy !== null}
                onClick={() => act(o.key, () => resolveInboxItem(item.id, o.key))}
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
    load();
  }, [load]);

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
            {[["open", "Needs you"], ["resolved", "Handled"]].map(([v, label]) => (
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
        <EmptyState
          icon={view === "open" ? CheckCheck : InboxIcon}
          title={view === "open" ? "Nothing needs you" : "Nothing handled yet"}
          description={view === "open" ? "The system has no open decisions waiting for a person." : "Items you resolve will appear here."}
        />
      ) : (
        <ul className="space-y-3">
          {items.map((i) => <ItemCard key={i.id} item={i} onChanged={load} />)}
        </ul>
      )}
    </div>
  );
}
