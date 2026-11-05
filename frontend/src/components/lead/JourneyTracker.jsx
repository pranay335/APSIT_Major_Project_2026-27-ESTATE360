import { useEffect, useState } from "react";
import { AlertTriangle, Check, CircleDashed, Clock, Loader2, Mail, MinusCircle, Phone, Receipt, MapPin, Home, FileCheck2, FileText } from "lucide-react";
import { getJourney, ringAboutShortlist, sendJourneyEmail } from "../../api/leads";
import { confirmQuotation, prepareQuotation, quotationPdfUrl } from "../../api/quotations";
import { concludeVisitForLead, offerTimes } from "../../api/siteVisits";
import { runNextAction } from "../../api/orchestrator";
import ConfirmDialog from "../ui/ConfirmDialog";
import PdfPreview from "../ui/PdfPreview";
import { useToast } from "../ui/Toast";
import { formatCurrency, formatRelativeTime } from "../../utils/format";

// The pipeline of one lead, drawn from the server's /journey view: one card per step, each with the button that
// drives it.
//   1 shortlist email -> 2 their choice -> 3 confirmation call -> 4 negotiable quotation -> 5 site visit -> 6 final quotation
// Every button that sends something or rings a phone asks first and says who it goes to; the server still applies
// consent, Do-Not-Call and calling-hours checks.
const STEP_ICON = { shortlist: Mail, selection: Home, call: Phone, quotation: Receipt, visit: MapPin, final: FileCheck2 };

const STATUS = {
  done: { ring: "bg-success text-white", text: "text-success", label: "Done", Icon: Check },
  active: { ring: "bg-info text-white ring-4 ring-info/20", text: "text-info", label: "In progress", Icon: Loader2 },
  waiting: { ring: "bg-warning/90 text-white", text: "text-warning", label: "Waiting", Icon: Clock },
  pending: { ring: "bg-surface border border-gray-300 text-gray-400", text: "text-neutral", label: "Not yet", Icon: CircleDashed },
  skipped: { ring: "bg-surface border border-dashed border-gray-300 text-gray-400", text: "text-neutral", label: "Skipped", Icon: MinusCircle },
  failed: { ring: "bg-danger text-white", text: "text-danger", label: "Needs attention", Icon: AlertTriangle },
};

// The button(s) for one step, given the whole journey. `ask` is what the confirm dialog says; `run` does it.
function actionsFor(step, journey, name, email) {
  const by = Object.fromEntries(journey.steps.map((s) => [s.key, s]));
  const open = journey.has_deal && journey.stage !== "Lost";
  const who = name || "the lead";
  const whoMail = `${who}${email ? ` (${email})` : ""}`;
  switch (step.key) {
    case "shortlist":
      if (!open) return [];
      return [{
        key: "shortlist", icon: Mail, label: step.status === "done" ? "Resend email" : "Send email", primary: step.status !== "done",
        title: step.status === "done" ? "Resend the shortlist email?" : "Send the shortlist email?",
        ask: `${whoMail} is emailed their matched homes with a button to choose one. Email consent is checked first.`,
        run: (id) => sendJourneyEmail(id, "shortlist"), done: "Shortlist email sent.",
      }];
    case "selection":
      if (step.status !== "done") return [];
      return [{
        key: "selection", icon: Mail, label: "Resend email", primary: false,
        title: "Resend the chosen-home email?", ask: `${whoMail} is emailed the home they chose and the visit time they asked for.`,
        run: (id) => sendJourneyEmail(id, "selection"), done: "Chosen-home email sent.",
      }];
    case "call":
      if (!open || by.selection?.status === "done" && step.status === "skipped") return [];   // a live or cut-off call can always be redone
      return [{
        key: "call", icon: Phone, label: step.status === "pending" || step.status === "skipped" ? "Ring now" : "Call again", primary: by.selection?.status !== "done",
        title: "Ring the lead now?",
        ask: `The AI agent phones ${who} to ask which of the emailed homes they want and when they would like to visit. It uses the same consent, Do-Not-Call and calling-hours checks as every call.`,
        run: (id) => ringAboutShortlist(id), done: "Calling now. The step updates when they answer.",
      }];
    case "quotation":
    case "final":
      if (step.status === "waiting" && step.quotation_id) {
        return [{
          key: step.key, icon: FileCheck2, label: "Review & send", primary: true,
          title: `Confirm and send the ${step.key === "final" ? "final" : "negotiable"} quotation?`,
          ask: `The quotation PDF goes to ${who} by email${step.total ? ` (total ${formatCurrency(step.total)})` : ""}.`,
          run: () => confirmQuotation(step.quotation_id), done: "Quotation sent.",
        }];
      }
      if (step.key === "final" && step.status === "waiting" && !step.quotation_id) {
        return [{
          key: "final-make", icon: FileCheck2, label: "Create & send final quotation", primary: true,
          title: "Create and send the final quotation?", ask: `The final quotation PDF for the home ${who} chose goes to ${whoMail} now. You can also make it by hand in Visit & deal.`,
          run: (id) => prepareQuotation({ leadId: id, sendNow: true }), done: "Final quotation sent.",
        }];
      }
      if (step.key === "quotation" && step.status === "pending" && by.selection?.status === "done") {
        return [{
          key: "draft", icon: Receipt, label: "Draft now", primary: false,
          title: "Draft the negotiable quotation now?", ask: "The agent drafts the negotiable quotation and holds it for you to confirm. Nothing is sent to the lead yet.",
          run: (id) => runNextAction(id), done: "Negotiable quotation drafted. Review it to send.",
        }];
      }
      return [];
    case "visit":
      if (step.status === "pending" && by.quotation?.status === "done") {
        return [{
          key: "visit", icon: MapPin, label: "Send time options", primary: true,
          title: "Send visit times?", ask: `${who} is sent three visit times to choose from.`,
          run: (id) => offerTimes(id), done: "Visit times sent.",
        }];
      }
      if (step.status === "active") {
        return [{
          key: "visit", icon: MapPin, label: "Resend time options", primary: false,
          title: "Send fresh visit times?", ask: `${who} gets a new set of three times; the earlier set is replaced.`,
          run: (id) => offerTimes(id), done: "Visit times sent.",
        }];
      }
      return [];
    default:
      return [];
  }
}

// "5 Nov, 2:09 pm". The server sends UTC without a zone suffix, so it is read as UTC.
function clock(at) {
  if (!at) return null;
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(at) ? at : `${at}Z`);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true });
}

const MAIL_STATE = { sent: ["Sent", "text-success"], simulated: ["Simulated", "text-warning"], blocked: ["Blocked", "text-danger"], failed: ["Failed", "text-danger"] };

export default function JourneyTracker({ leadId, leadName, leadEmail, refreshKey, onChanged }) {
  const [journey, setJourney] = useState(null);
  const [failed, setFailed] = useState(false);
  const [pending, setPending] = useState(null); // the action waiting for a yes
  const [busy, setBusy] = useState(null);
  const [concluding, setConcluding] = useState(false); // the "how did the visit go" dialog is open
  const [pdf, setPdf] = useState(null); // { id, title } of the quotation being viewed
  const { notify } = useToast();

  const load = () => getJourney(leadId).then((j) => { setJourney(j); setFailed(false); }).catch(() => setFailed(true));
  useEffect(() => {
    let cancelled = false;
    getJourney(leadId)
      .then((j) => { if (!cancelled) { setJourney(j); setFailed(false); } })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [leadId, refreshKey]);

  // Live: the call ends, the emails go out, the visit gets booked: follow along without a page refresh. When the
  // pipeline moved, tell the page so the stage bar and the rest of the lead catch up.
  useEffect(() => {
    const timer = setInterval(() => {
      if (document.hidden) return;
      getJourney(leadId)
        .then((next) => {
          setJourney((prev) => {
            if (JSON.stringify(prev) === JSON.stringify(next)) return prev;
            if (prev) onChanged?.();
            return next;
          });
        })
        .catch(() => {});
    }, 6000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leadId]);

  async function run(action) {
    setPending(null);
    setBusy(action.key);
    try {
      await action.run(leadId);
      notify(action.done, { tone: "success" });
    } catch (err) {
      const data = err.response?.data;
      notify(data?.error?.message ?? data?.detail?.error?.message ?? "That didn't work.", { tone: "error" });
    } finally {
      setBusy(null);
      load();
      onChanged?.();
    }
  }

  if (failed && !journey) return <p className="text-sm text-neutral" role="status">The pipeline couldn't be loaded.</p>;
  if (!journey) return <div className="h-40 rounded-xl bg-gray-50 animate-pulse" aria-hidden="true" />;

  return (
    <div>
      <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6" aria-label="Pipeline">
        {journey.steps.map((step, i) => {
          const st = STATUS[step.status] ?? STATUS.pending;
          const Icon = STEP_ICON[step.key];
          const current = journey.current === step.key;
          const actions = actionsFor(step, journey, leadName, leadEmail);
          return (
            <li
              key={step.key}
              className={`rounded-xl border p-3 flex flex-col ${current ? "border-primary/40 bg-primary/5" : "border-gray-200 bg-surface"}`}
              aria-current={current ? "step" : undefined}
            >
              <div className="flex items-center gap-2">
                <span className={`w-7 h-7 shrink-0 rounded-full flex items-center justify-center ${st.ring}`}>
                  <st.Icon size={13} strokeWidth={2.5} className={step.status === "active" ? "animate-spin" : undefined} />
                </span>
                <span className="text-sm font-semibold text-gray-900 leading-tight flex items-center gap-1">
                  <Icon size={13} className="text-gray-400 shrink-0" />
                  {i + 1}. {step.label}
                </span>
              </div>
              <p className={`mt-2 text-[11px] font-medium ${st.text}`}>{st.label}{step.at ? ` · ${clock(step.at)}` : ""}</p>
              {step.at && <p className="text-[11px] text-neutral">{formatRelativeTime(step.at)}</p>}
              {step.key === "selection" && step.status === "done" ? (
                <div className="mt-1 text-xs text-gray-700 leading-snug flex-1 space-y-0.5">
                  <p className="font-semibold text-gray-900">{step.project}{step.location ? ` · ${step.location}` : ""}</p>
                  <p>{[step.configuration, step.carpet_area ? `${step.carpet_area} sq ft` : null, step.unit_number ? `Unit ${step.unit_number}` : null,
                    step.tower ? `Tower ${step.tower}` : null, step.floor != null ? `Floor ${step.floor}` : null].filter(Boolean).join(" · ")}</p>
                  {step.price ? <p className="font-medium text-gray-900">{formatCurrency(step.price)}</p> : null}
                  <p className="text-neutral">Chosen via {{ call: "the confirmation call", email: "the email link", manual: "a team member" }[step.source] ?? step.source}</p>
                  <p className={step.preferred_visit ? "text-gray-900" : "text-neutral"}>
                    {step.preferred_visit ? `Visit asked for: ${step.preferred_visit}` : "No visit time given yet"}
                  </p>
                </div>
              ) : step.detail && <p className="mt-1 text-xs text-gray-700 leading-snug flex-1">{step.detail}</p>}
              {(step.key === "quotation" || step.key === "final") && step.total ? (
                <p className="mt-1 text-xs font-medium text-gray-900">{formatCurrency(step.total)}</p>
              ) : null}
              {step.emails?.length > 0 && (
                <ul className="mt-2 space-y-1 border-t border-gray-100 pt-2" aria-label="Emails sent">
                  {step.emails.map((m, k) => {
                    const [word, tone] = MAIL_STATE[m.status] ?? [m.status, "text-neutral"];
                    return (
                      <li key={k} className="text-[11px] leading-snug">
                        <p className="flex items-start gap-1 text-gray-800">
                          <Mail size={11} className="mt-0.5 shrink-0 text-gray-400" />
                          <span className="min-w-0 break-words">{m.subject}</span>
                        </p>
                        <p className="pl-4 text-neutral">
                          <span className={tone}>{word}</span>{m.channel && m.channel !== "email" ? ` by ${m.channel}` : ""} · {clock(m.at)}
                        </p>
                      </li>
                    );
                  })}
                </ul>
              )}
              {step.key === "visit" && journey.has_deal && !step.concluded && (
                <button type="button" onClick={() => setConcluding(true)} disabled={busy !== null}
                  className="mt-3 btn-primary btn-sm inline-flex items-center gap-1.5 self-start disabled:opacity-60">
                  <Check size={13} /> Conclude visit
                </button>
              )}
              {step.quotation_id && (
                <button
                  type="button"
                  onClick={() => setPdf({ id: step.quotation_id, title: `${step.label} · v${step.version ?? 1}` })}
                  className="mt-3 btn-secondary btn-sm inline-flex items-center gap-1.5 self-start"
                >
                  <FileText size={13} /> View PDF
                </button>
              )}
              {actions.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {actions.map((a) => (
                    <button
                      key={a.key}
                      type="button"
                      onClick={() => setPending(a)}
                      disabled={busy !== null}
                      className={`${a.primary ? "btn-primary" : "btn-secondary"} btn-sm inline-flex items-center gap-1.5 disabled:opacity-60`}
                    >
                      {busy === a.key ? <Loader2 size={13} className="animate-spin" /> : <a.icon size={13} />}
                      {a.label}
                    </button>
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {concluding && (
        <div className="fixed inset-0 z-[80] flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-labelledby="conclude-title">
          <div className="absolute inset-0 bg-gray-950/40" onClick={() => setConcluding(false)} aria-hidden="true" />
          <div className="relative w-full max-w-md card shadow-2xl p-6">
            <h3 id="conclude-title" className="text-base font-semibold text-gray-900">Conclude the site visit</h3>
            <p className="mt-1 text-sm text-neutral">
              How did it go? This closes the visit and moves the deal on. Nothing is sent to {leadName || "the lead"} by this; after a good visit the final quotation follows.
            </p>
            <div className="mt-4 grid gap-2">
              {[["positive", "It went well", "btn-primary"], ["revisit", "They want another visit", "btn-secondary"], ["negative", "It did not go well", "btn-secondary"]].map(([key, text, cls]) => (
                <button
                  key={key}
                  type="button"
                  className={`${cls} justify-center`}
                  onClick={() => { setConcluding(false); run({ key: "conclude", run: (id) => concludeVisitForLead(id, key), done: "Visit concluded." }); }}
                >
                  {text}
                </button>
              ))}
            </div>
            <button type="button" className="btn-ghost btn-sm mt-3" onClick={() => setConcluding(false)}>Cancel</button>
          </div>
        </div>
      )}
      <PdfPreview open={!!pdf} url={pdf ? quotationPdfUrl(pdf.id) : ""} title={pdf?.title ?? "Quotation"} onClose={() => setPdf(null)} />
      <ConfirmDialog
        open={!!pending}
        title={pending?.title ?? ""}
        description={pending?.ask ?? ""}
        confirmLabel={pending?.label ?? "Confirm"}
        onConfirm={() => run(pending)}
        onCancel={() => setPending(null)}
      />
    </div>
  );
}
