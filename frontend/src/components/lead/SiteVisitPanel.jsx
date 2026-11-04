import { useEffect, useState } from "react";
import { CalendarCheck, CalendarClock, CalendarPlus, Check, ClipboardCheck, MessageSquareText, Send, Star, X } from "lucide-react";
import AutoModeNote from "./AutoModeNote";
import {
  bookSiteVisit, decideNow, decideVisit, enterLeadFeedback, listSiteVisits, listVisitInvitations, markAttendance, offerNewTimes,
  offerTimes, requestFeedback, rescheduleSiteVisit, submitSiteHeadReview,
} from "../../api/siteVisits";
import { listUnits } from "../../api/properties";
import { InlineError, Skeleton } from "../ui/States";
import { formatRelativeTime } from "../../utils/format";

const HEAD_OUTCOMES = [
  { value: "loved", label: "Lead loved it" },
  { value: "went_well", label: "Went well" },
  { value: "neutral", label: "Lukewarm" },
  { value: "may_revisit", label: "May visit again" },
  { value: "didnt_go_well", label: "Didn't go well" },
];
const HEAD_LABEL = Object.fromEntries(HEAD_OUTCOMES.map((o) => [o.value, o.label]));

const STATUS = {
  scheduled: ["pill-primary", "Scheduled"],
  awaiting_lead: ["pill-warning", "Waiting for the lead's feedback"],
  needs_decision: ["pill-danger", "Needs your decision"],
  completed: ["pill-success", "Completed"],
  no_show: ["pill-neutral", "No-show"],
};
const OUTCOME_LABEL = { positive: "Positive", neutral: "Lukewarm", negative: "Negative", revisit: "Wants another visit", conflict: "Reviews disagree" };
const INTENT_LABEL = { yes: "likely to move forward", maybe: "unsure", no: "unlikely to move forward" };
const STEPS = ["Fix a time", "Visit & review", "Lead's feedback", "Quotation"];

const fmt = (iso) => new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const errText = (err, fallback = "That didn't work. Please try again.") => err.response?.data?.error?.message ?? fallback;

function Stars({ n }) {
  return (
    <span className="inline-flex" aria-label={`${n} of 5`}>
      {[1, 2, 3, 4, 5].map((i) => <Star key={i} size={13} className={i <= n ? "fill-warning text-warning" : "text-gray-300"} />)}
    </span>
  );
}

// Where the visit is in its life: 0 fix a time · 1 visit & review · 2 lead's feedback · 3 quotation.
function Stepper({ step }) {
  return (
    <ol className="mb-4 flex items-center gap-2 text-[11px]" aria-label="Site visit progress">
      {STEPS.map((label, i) => (
        <li key={label} className="flex items-center gap-2 flex-1 last:flex-none">
          <span className={`flex items-center gap-1.5 whitespace-nowrap ${i === step ? "font-semibold text-gray-900" : i < step ? "text-primary" : "text-neutral"}`}>
            <span className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-semibold ${i < step ? "bg-primary text-white" : i === step ? "bg-gradient-to-br from-primary to-info text-white ring-4 ring-primary/15" : "border border-gray-300 text-gray-400"}`}>
              {i < step ? <Check size={11} strokeWidth={3} /> : i + 1}
            </span>
            <span className="hidden sm:inline">{label}</span>
          </span>
          {i < STEPS.length - 1 && <span className={`h-0.5 flex-1 rounded-full ${i < step ? "bg-primary" : "bg-gray-200"}`} />}
        </li>
      ))}
    </ol>
  );
}

// The one thing to do now, big and obvious. `tone` tints it: primary (act), warning (waiting), success (done).
function NextStepCard({ tone = "primary", title, text, children }) {
  const cls = { primary: "border-primary/50 bg-primary/5", warning: "border-warning/50 bg-warning/5", success: "border-success/50 bg-success/5" }[tone];
  return (
    <div className={`rounded-xl border-2 p-4 ${cls}`}>
      <p className="text-[15px] font-semibold text-gray-900">{title}</p>
      {text && <p className="mt-1 text-sm text-gray-600">{text}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

function ReviewForm({ visit, units, onSubmitted, onCancel }) {
  const [outcome, setOutcome] = useState("");
  const [liked, setLiked] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function submit(e) {
    e.preventDefault();
    if (!outcome) return setError("Choose how the visit went.");
    setBusy(true);
    setError(null);
    try {
      await submitSiteHeadReview(visit.id, { outcome, likedUnitId: liked, notes });
      await onSubmitted();
    } catch (err) {
      setError(errText(err, "Couldn't save the review."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-4 rounded-xl border border-gray-200 p-4 space-y-3">
      <p className="text-sm font-semibold text-gray-900">How did the visit go?</p>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="How the visit went">
        {HEAD_OUTCOMES.map((o) => (
          <button
            type="button" key={o.value} role="radio" aria-checked={outcome === o.value} onClick={() => setOutcome(o.value)}
            className={`px-3 h-9 rounded-lg text-sm border transition-colors ${outcome === o.value ? "border-primary bg-primary/10 text-primary font-medium" : "border-gray-200 text-gray-700 hover:border-gray-300"}`}
          >
            {o.label}
          </button>
        ))}
      </div>
      {units.length > 0 && (
        <select className="field !h-9 w-full" aria-label="Flat the lead liked" value={liked} onChange={(e) => setLiked(e.target.value)}>
          <option value="">Which flat did they like most? (optional)</option>
          {units.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
        </select>
      )}
      <textarea className="field w-full min-h-[72px] py-2" placeholder="Notes — how did the lead react? Any objections?" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1500} />
      {error && <InlineError>{error}</InlineError>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[11px] text-neutral">Saving this asks the lead for their feedback. The stage moves once both views are in.</p>
        <span className="flex gap-2">
          <button type="button" onClick={onCancel} className="btn-ghost btn-sm">Cancel</button>
          <button type="submit" disabled={busy} className="btn-primary">{busy ? "Saving…" : "Save review"}</button>
        </span>
      </div>
    </form>
  );
}

// Staff type in what the lead told them (e.g. on a call) — the same record the lead's own link creates.
function LeadFeedbackForm({ visit, units, onSubmitted, onCancel }) {
  const [rating, setRating] = useState(0);
  const [intent, setIntent] = useState("");
  const [liked, setLiked] = useState("");
  const [comments, setComments] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function submit(e) {
    e.preventDefault();
    if (!rating || !intent) return setError("Give a star rating and say whether they're likely to move forward.");
    setBusy(true);
    setError(null);
    try {
      await enterLeadFeedback(visit.id, { rating, intent, likedUnitId: liked, comments });
      await onSubmitted();
    } catch (err) {
      setError(errText(err, "Couldn't save the feedback."));
    } finally {
      setBusy(false);
    }
  }

  const choice = (active) => `px-3 h-9 rounded-lg text-sm border transition-colors ${active ? "border-primary bg-primary/10 text-primary font-medium" : "border-gray-200 text-gray-700 hover:border-gray-300"}`;
  return (
    <form onSubmit={submit} className="mt-4 rounded-xl border border-gray-200 p-4 space-y-3">
      <p className="text-sm font-semibold text-gray-900">The lead's feedback, in their words</p>
      <div className="flex items-center gap-1" role="radiogroup" aria-label="Rating">
        {[1, 2, 3, 4, 5].map((n) => (
          <button type="button" key={n} role="radio" aria-checked={rating === n} aria-label={`${n} star${n > 1 ? "s" : ""}`} onClick={() => setRating(n)} className="p-1">
            <Star size={24} className={n <= rating ? "fill-warning text-warning" : "text-gray-300"} />
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Likely to move forward">
        {[["yes", "Yes, interested"], ["maybe", "Maybe"], ["no", "Not for them"]].map(([v, l]) => (
          <button type="button" key={v} role="radio" aria-checked={intent === v} onClick={() => setIntent(v)} className={choice(intent === v)}>{l}</button>
        ))}
      </div>
      {units.length > 0 && (
        <select className="field !h-9 w-full" aria-label="Flat the lead liked" value={liked} onChange={(e) => setLiked(e.target.value)}>
          <option value="">Which home did they like most? (optional)</option>
          {units.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
        </select>
      )}
      <textarea className="field w-full min-h-[64px] py-2" placeholder="Anything else they said? (optional)" value={comments} onChange={(e) => setComments(e.target.value)} maxLength={1500} />
      {error && <InlineError>{error}</InlineError>}
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className="btn-ghost btn-sm">Cancel</button>
        <button type="submit" disabled={busy} className="btn-primary">{busy ? "Saving…" : "Save their feedback"}</button>
      </div>
    </form>
  );
}

// `refreshKey` changes when the lead/deal moves, so the panel re-reads the visit.
export default function SiteVisitPanel({ leadId, dealId, dealStage, dealUnitIds = [], refreshKey, onChanged }) {
  const [visit, setVisit] = useState(undefined);
  const [invitation, setInvitation] = useState(null);
  const [unitLabels, setUnitLabels] = useState({});
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);
  const [form, setForm] = useState(null); // "pick" | "review" | "feedback" — the form open under the next-step card
  const [when, setWhen] = useState("");

  async function load() {
    try {
      const [visits, invites] = await Promise.all([listSiteVisits({ leadId }), listVisitInvitations(leadId)]);
      setVisit(visits[visits.length - 1] ?? null);
      setInvitation(invites.find((i) => i.status === "pending") ?? null);
    } catch {
      setVisit(null);
    }
  }

  useEffect(() => {
    load();
  }, [leadId, refreshKey]);

  useEffect(() => {
    listUnits()
      .then((units) =>
        setUnitLabels(Object.fromEntries(units.map((u) => [u.id, `${u.project_name} · ${u.tower ? u.tower + " " : ""}${u.unit_number} · ${u.configuration}`]))),
      )
      .catch(() => {});
  }, []);

  if (visit === undefined) return <Skeleton className="h-20" />;

  const units = dealUnitIds.map((id) => ({ id, label: unitLabels[id] ?? "Unit" }));
  const labelFor = (id) => unitLabels[id] ?? "a flat";
  const status = visit?.status;
  const [pillClass, pillText] = STATUS[status] ?? ["pill-neutral", ""];
  // Offered once the quotation is out (the normal order) - or at Qualified, by hand, when someone wants it sooner.
  const canBook = !visit && ["Qualified", "QuotationSent"].includes(dealStage);

  async function afterChange() {
    setForm(null);
    await load();
    onChanged?.();
  }

  async function run(key, fn, okNote) {
    setBusy(key);
    setError(null);
    setNote(null);
    try {
      await fn();
      setWhen("");
      setNote(okNote);
      await afterChange();
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(null);
    }
  }

  const iso = () => new Date(when).toISOString();
  const pickTime = () =>
    visit
      ? run("pick", () => rescheduleSiteVisit(visit.id, iso()), "Visit moved to the new time. The lead has been emailed.")
      : run("pick", () => bookSiteVisit({ leadId, dealId, unitId: dealUnitIds[0] ?? null, scheduledAt: iso() }), "Site visit booked. The lead has been emailed the details.");
  const sendOptions = (label) =>
    <button onClick={() => run("offer", () => (visit ? offerNewTimes(visit.id) : offerTimes(leadId)), "Time options sent to the lead.")} disabled={busy !== null} className="btn-primary">
      <Send size={15} /> {busy === "offer" ? "Sending…" : label}
    </button>;
  const pickButton = (label) =>
    <button onClick={() => setForm(form === "pick" ? null : "pick")} disabled={busy !== null} className="btn-secondary">
      <CalendarPlus size={15} /> {label}
    </button>;

  // ---- which step, and what to do about it -------------------------------------------------
  const step = !visit || status === "no_show" ? 0 : status === "scheduled" ? 1 : status === "completed" ? 3 : 2;

  let card = null;
  if (!visit) {
    card = canBook ? (
      invitation ? (
        <NextStepCard tone="warning" title="Waiting for the lead to choose a time" text={`Options were sent ${invitation.last_sent_at ? formatRelativeTime(invitation.last_sent_at) : "to the lead"}. You can also fix a time yourself.`}>
          {pickButton("Pick a time myself")}
          {sendOptions("Send new time options")}
        </NextStepCard>
      ) : (
        <NextStepCard title="Fix a time for the site visit" text="Offer the lead a few slots and let them choose, or book a time yourself. They get an email with the date, the map and your contact.">
          {sendOptions("Send time options")}
          {pickButton("Pick a time myself")}
        </NextStepCard>
      )
    ) : (
      <p className="text-sm text-neutral">No site visit yet.</p>
    );
  } else if (status === "no_show") {
    card = (
      <NextStepCard tone="warning" title="The lead didn't turn up" text="Offer them new times, or move the visit to a time you agree with them.">
        {sendOptions("Offer new times")}
        {pickButton("Move to a time I choose")}
      </NextStepCard>
    );
  } else if (status === "scheduled") {
    card = (
      <NextStepCard title={`Visit on ${fmt(visit.scheduled_at)}`} text="After the visit, record how it went — that asks the lead for their feedback. If they didn't come, say so.">
        <button onClick={() => setForm(form === "review" ? null : "review")} disabled={busy !== null} className="btn-primary">
          <ClipboardCheck size={15} /> Record how it went
        </button>
        {pickButton("Reschedule")}
        <button onClick={() => run("noshow", () => markAttendance(visit.id, false), "Marked as a no-show.")} disabled={busy !== null} className="btn-secondary text-danger">
          <X size={15} /> {busy === "noshow" ? "Saving…" : "Didn't turn up"}
        </button>
        <button onClick={() => run("attended", () => markAttendance(visit.id, true), "Marked as attended — the deal moved to Site Visit Completed.")} disabled={busy !== null} className="btn-ghost btn-sm" title="Skip the review and just mark the visit as done">
          Skip review — just mark attended
        </button>
      </NextStepCard>
    );
  } else if (status === "awaiting_lead") {
    const asked = visit.feedback_requested_at;
    card = (
      <NextStepCard tone="warning" title="Waiting for the lead's feedback" text={asked ? `Asked ${formatRelativeTime(asked)}. The system decides on the site head's review alone after 2 days — or you can move it along now.` : "The lead hasn't been asked yet."}>
        <button onClick={() => setForm(form === "feedback" ? null : "feedback")} disabled={busy !== null} className="btn-primary">
          <MessageSquareText size={15} /> Enter their feedback
        </button>
        <button onClick={() => run("resend", () => requestFeedback(visit.id), "Feedback request sent to the lead again.")} disabled={busy !== null} className="btn-secondary">
          <Send size={15} /> {busy === "resend" ? "Sending…" : "Ask again"}
        </button>
        <button onClick={() => run("decide", () => decideNow(visit.id), "Decided on the site head's review.")} disabled={busy !== null} className="btn-secondary">
          <Check size={15} /> {busy === "decide" ? "Deciding…" : "Continue without it"}
        </button>
      </NextStepCard>
    );
  } else if (status === "needs_decision") {
    card = (
      <NextStepCard tone="warning" title="The reviews were lukewarm or disagree — your call" text={visit.evaluation_draft?.reason}>
        <button onClick={() => run("positive", () => decideVisit(visit.id, "positive"), "Going ahead — prepare the quotation below.")} disabled={busy !== null} className="btn-primary">
          <Check size={15} /> Go ahead with a quotation
        </button>
        <button onClick={() => run("second", () => decideVisit(visit.id, "second_visit"), "New times will be offered for a second visit.")} disabled={busy !== null} className="btn-secondary">
          <CalendarClock size={15} /> Offer a second visit
        </button>
        <button onClick={() => run("nurture", () => decideVisit(visit.id, "nurture"), "Moved to Nurturing.")} disabled={busy !== null} className="btn-secondary">
          Move to Nurturing
        </button>
      </NextStepCard>
    );
  } else if (status === "completed") {
    const ev = visit.evaluation;
    card = (
      <NextStepCard tone="success" title={`Visit complete — ${OUTCOME_LABEL[ev?.outcome] ?? "done"}`} text={dealStage === "SiteVisitCompleted" ? "Next: send the lead their quotation (if one is not already with them)." : undefined}>
        {dealStage === "SiteVisitCompleted" && (
          <a href="#deal" className="btn-primary">Send the quotation →</a>
        )}
      </NextStepCard>
    );
  }

  return (
    <div>
      <AutoModeNote auto="Time options are sent to the lead, re-sent if they don't answer, reminders go out before the visit, and the lead is asked for feedback after it." />
      <Stepper step={step} />

      {invitation && visit && (
        <div className="mb-3 rounded-xl border border-primary/30 bg-primary/5 p-3 text-sm">
          <p className="flex items-center gap-2 font-medium text-gray-900"><CalendarClock size={15} /> New time options sent to the lead</p>
          <p className="mt-1 text-xs text-neutral">Offered: {invitation.slots.map((s) => fmt(s)).join(" · ")}</p>
        </div>
      )}

      {card}

      {note && <p role="status" className="mt-3 text-sm text-success">{note}</p>}
      {error && <div className="mt-3"><InlineError>{error}</InlineError></div>}

      {form === "pick" && (
        <form onSubmit={(e) => { e.preventDefault(); pickTime(); }} className="mt-3 flex flex-col sm:flex-row sm:items-center gap-2">
          <input type="datetime-local" aria-label="Site visit date and time" className="field !h-10 sm:!w-64" value={when} onChange={(e) => setWhen(e.target.value)} required />
          <button type="submit" disabled={busy !== null || !when} className="btn-primary">
            {busy === "pick" ? "Saving…" : visit ? "Move visit" : "Book visit"}
          </button>
          <button type="button" onClick={() => setForm(null)} className="btn-ghost btn-sm">Cancel</button>
        </form>
      )}
      {form === "review" && visit && <ReviewForm visit={visit} units={units} onSubmitted={afterChange} onCancel={() => setForm(null)} />}
      {form === "feedback" && visit && <LeadFeedbackForm visit={visit} units={units} onSubmitted={afterChange} onCancel={() => setForm(null)} />}

      {visit && (
        <div className="mt-4">
          <p className="flex flex-wrap items-center gap-2 text-sm text-gray-900">
            <CalendarCheck size={15} className="text-primary" />
            <span className="font-medium">{fmt(visit.scheduled_at)}</span>
            <span className={pillClass}>{pillText}</span>
            {visit.evaluation?.decided_at && <span className="text-xs text-neutral">Decided {formatRelativeTime(visit.evaluation.decided_at)}</span>}
          </p>

          {(visit.site_head_review || visit.lead_feedback) && (
            <div className="mt-3 grid sm:grid-cols-2 gap-3">
              {visit.site_head_review && (
                <div className="rounded-xl border border-gray-200 p-3 text-sm">
                  <p className="eyebrow mb-1">Site head</p>
                  <p className="font-medium text-gray-900">{HEAD_LABEL[visit.site_head_review.outcome]}</p>
                  {visit.site_head_review.liked_unit_id && <p className="text-xs text-neutral mt-1">Liked: {labelFor(visit.site_head_review.liked_unit_id)}</p>}
                  {visit.site_head_review.notes && <p className="mt-1 text-gray-700">{visit.site_head_review.notes}</p>}
                </div>
              )}
              <div className="rounded-xl border border-gray-200 p-3 text-sm">
                <p className="eyebrow mb-1">Lead's feedback</p>
                {visit.lead_feedback ? (
                  <>
                    <p className="flex items-center gap-2"><Stars n={visit.lead_feedback.rating} /> <span className="text-xs text-neutral">{INTENT_LABEL[visit.lead_feedback.intent]}</span></p>
                    {visit.lead_feedback.liked_unit_id && <p className="text-xs text-neutral mt-1">Liked: {labelFor(visit.lead_feedback.liked_unit_id)}</p>}
                    {visit.lead_feedback.comments && <p className="mt-1 text-gray-700">{visit.lead_feedback.comments}</p>}
                  </>
                ) : (
                  <p className="text-neutral">{visit.feedback_requested_at ? `Requested ${formatRelativeTime(visit.feedback_requested_at)} — not received yet.` : "Not requested yet."}</p>
                )}
              </div>
            </div>
          )}

          {(visit.evaluation || visit.evaluation_draft) && (() => {
            const ev = visit.evaluation ?? visit.evaluation_draft;
            return (
              <div className="mt-3 rounded-xl border border-gray-200 bg-gray-50/60 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium text-gray-900">Visit summary</p>
                  <span className={ev.outcome === "positive" ? "pill-success" : ev.outcome === "negative" ? "pill-danger" : "pill-warning"}>{OUTCOME_LABEL[ev.outcome] ?? ev.outcome}</span>
                  <span className="text-[11px] text-neutral">{ev.method === "both" ? "from both views" : ev.method === "human" ? "decided by a person" : "from the site head's review alone"}</span>
                </div>
                <p className="mt-2 text-sm text-gray-800">{ev.summary}</p>
                {ev.unit_conflict && <p className="mt-2 text-xs text-warning">The site head and the lead picked different flats — the lead's choice is used, and the quotation step will confirm it with them.</p>}
              </div>
            );
          })()}
        </div>
      )}
    </div>
  );
}
