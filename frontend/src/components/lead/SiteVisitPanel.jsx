import { useEffect, useState } from "react";
import { CalendarCheck, CalendarClock, Star } from "lucide-react";
import { listSiteVisits, listVisitInvitations, submitSiteHeadReview } from "../../api/siteVisits";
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
  needs_decision: ["pill-danger", "Needs a decision — see Inbox"],
  completed: ["pill-success", "Completed"],
  no_show: ["pill-neutral", "No-show"],
};
const OUTCOME_LABEL = { positive: "Positive", neutral: "Lukewarm", negative: "Negative", revisit: "Wants another visit", conflict: "Reviews disagree" };
const INTENT_LABEL = { yes: "likely to move forward", maybe: "unsure", no: "unlikely to move forward" };

const fmt = (iso) => new Date(iso).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

function Stars({ n }) {
  return (
    <span className="inline-flex" aria-label={`${n} of 5`}>
      {[1, 2, 3, 4, 5].map((i) => <Star key={i} size={13} className={i <= n ? "fill-warning text-warning" : "text-gray-300"} />)}
    </span>
  );
}

function ReviewForm({ visit, units, onSubmitted }) {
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
      setError(err.response?.data?.detail?.error?.message ?? "Couldn't save the review.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-4 rounded-xl border border-gray-200 p-4 space-y-3">
      <p className="text-sm font-medium text-gray-900">Site head's review</p>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="How the visit went">
        {HEAD_OUTCOMES.map((o) => (
          <button
            type="button"
            key={o.value}
            role="radio"
            aria-checked={outcome === o.value}
            onClick={() => setOutcome(o.value)}
            className={`px-3 h-8 rounded-lg text-sm border transition-colors ${outcome === o.value ? "border-primary bg-primary/10 text-primary font-medium" : "border-gray-200 text-gray-700 hover:border-gray-300"}`}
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
      <div className="flex items-center justify-between gap-3">
        <p className="text-[11px] text-neutral">Saving this asks the lead for their feedback. The stage moves once both views are in.</p>
        <button type="submit" disabled={busy} className="btn-primary btn-sm shrink-0">{busy ? "Saving…" : "Save review"}</button>
      </div>
    </form>
  );
}

// `refreshKey` changes when the lead/deal moves, so the panel re-reads the visit.
export default function SiteVisitPanel({ leadId, dealUnitIds = [], refreshKey, onChanged }) {
  const [visit, setVisit] = useState(undefined);
  const [invitation, setInvitation] = useState(null);
  const [unitLabels, setUnitLabels] = useState({});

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
  const [pillClass, pillText] = STATUS[visit?.status] ?? ["pill-neutral", ""];
  const canReview = visit && visit.status === "scheduled" && visit.attended !== false && !visit.site_head_review;

  async function afterChange() {
    await load();
    onChanged?.();
  }

  return (
    <div>
      {invitation && (
        <div className="mb-4 rounded-xl border border-primary/30 bg-primary/5 p-4 text-sm">
          <p className="flex items-center gap-2 font-medium text-gray-900"><CalendarClock size={15} /> Time options sent to the lead</p>
          <p className="mt-1 text-xs text-neutral">
            {invitation.is_reschedule ? "New times for the visit" : "Waiting for them to choose"} — sent {invitation.sends}×{invitation.last_sent_at ? `, last ${formatRelativeTime(invitation.last_sent_at)}` : ""}. Offered:{" "}
            {invitation.slots.map((s) => fmt(s)).join(" · ")}
          </p>
        </div>
      )}

      {!visit ? (
        <p className="text-sm text-neutral">
          {invitation ? "No visit is booked yet." : "No site visit yet. When the lead is Qualified and has a shortlisted flat, the system offers them time slots automatically (turn Autonomy on in the Inbox, or use the Next action card)."}
        </p>
      ) : (
        <div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-2 text-sm text-gray-900">
              <CalendarCheck size={15} className="text-primary" />
              <span className="font-medium">{fmt(visit.scheduled_at)}</span>
              <span className={pillClass}>{pillText}</span>
            </p>
            {visit.evaluation?.decided_at && <span className="text-xs text-neutral">Decided {formatRelativeTime(visit.evaluation.decided_at)}</span>}
          </div>

          {canReview && <ReviewForm visit={visit} units={units} onSubmitted={afterChange} />}

          {(visit.site_head_review || visit.lead_feedback) && (
            <div className="mt-4 grid sm:grid-cols-2 gap-3">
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
              <div className="mt-4 rounded-xl border border-gray-200 bg-gray-50/60 p-4">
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
