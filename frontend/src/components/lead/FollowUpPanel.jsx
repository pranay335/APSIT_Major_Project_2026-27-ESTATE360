import { useEffect, useState } from "react";
import { Check, Mail, MessageCircle, Pencil, Phone, Send, Sparkles, Trash2 } from "lucide-react";
import AutoModeNote from "./AutoModeNote";
import {
  discardFollowUp,
  draftFollowUp,
  editFollowUp,
  sendFollowUpNow,
  getFollowUpPlan,
  listFollowUps,
  markFollowUpSent,
  recordFollowUpResponse,
} from "../../api/followUps";
import { InlineError, Skeleton } from "../ui/States";
import { formatRelativeTime } from "../../utils/format";

const CHANNEL = {
  whatsapp: { label: "WhatsApp", icon: MessageCircle },
  email: { label: "Email", icon: Mail },
  call: { label: "Call script", icon: Phone },
};

const RESPONSES = [
  { outcome: "interested", label: "Replied — interested" },
  { outcome: "no_response", label: "No response" },
  { outcome: "not_interested", label: "Not interested" },
  { outcome: "opt_out", label: "Asked us to stop" },
];

const RESPONSE_LABEL = Object.fromEntries(RESPONSES.map((r) => [r.outcome, r.label]));

function errMessage(err, fallback) {
  return err.response?.data?.error?.message ?? fallback;
}

function ChannelTag({ channel }) {
  const c = CHANNEL[channel] ?? { label: channel, icon: Send };
  const Icon = c.icon;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-gray-700">
      <Icon size={13} /> {c.label}
    </span>
  );
}

// `refreshKey` is bumped by the page when the orchestrator drafts one, so it
// shows up here immediately. `onChanged` tells the page the lead may have moved.
export default function FollowUpPanel({ leadId, refreshKey, onChanged }) {
  const [plan, setPlan] = useState(null);
  const [items, setItems] = useState(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState(null); // id of the draft being rewritten
  const [draftText, setDraftText] = useState("");
  const [draftSubject, setDraftSubject] = useState("");

  async function load() {
    try {
      const [p, list] = await Promise.all([getFollowUpPlan(leadId), listFollowUps(leadId)]);
      setPlan(p);
      setItems(list);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }

  useEffect(() => {
    load();
  }, [leadId, refreshKey]);

  async function act(key, fn, { changed = false } = {}) {
    setBusy(key);
    setError(null);
    try {
      await fn();
      await load();
      if (changed) onChanged?.();
    } catch (err) {
      setError(errMessage(err, "That didn't work. Please try again."));
    } finally {
      setBusy(null);
    }
  }

  if (failed) return <InlineError>Couldn't load follow-ups. Try refreshing the page.</InlineError>;
  if (!plan || !items) return <Skeleton className="h-24" />;

  const pending = items.find((i) => i.status === "draft");
  const awaitingResponse = items.find((i) => i.status === "sent" && !i.response_outcome);
  const canDraft = plan.eligible && !plan.exhausted && !pending && !plan.blocked_reason && !awaitingResponse;

  return (
    <div>
      <AutoModeNote auto="When a follow-up is due, the agent writes it and sends it on a channel the lead agreed to." />
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-gray-900">{plan.summary}</p>
          {plan.eligible && (
            <p className="mt-1 text-xs text-neutral">
              {plan.touches_sent} of {plan.max_touches} follow-ups sent
              {plan.channel ? ` · next by ${CHANNEL[plan.channel]?.label ?? plan.channel}` : ""}
            </p>
          )}
        </div>
        {canDraft && (
          <button
            onClick={() => act("draft", () => draftFollowUp(leadId, !plan.due))}
            disabled={busy === "draft"}
            className={plan.due ? "btn-primary btn-sm" : "btn-secondary btn-sm"}
          >
            <Sparkles size={13} /> {busy === "draft" ? "Drafting…" : plan.due ? "Draft follow-up" : "Draft now (early)"}
          </button>
        )}
      </div>

      {error && <div className="mt-3"><InlineError>{error}</InlineError></div>}

      {pending && (
        <div className="mt-4 rounded-xl border border-primary/30 bg-primary/5 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <ChannelTag channel={pending.channel} />
            <span className="text-[11px] text-neutral">
              Follow-up #{pending.sequence} · {pending.source === "llm" ? "AI-written" : "Template"} · not sent yet
            </span>
          </div>
          {editing === pending.id ? (
            <div className="mt-2 space-y-2">
              {pending.channel === "email" && (
                <input className="field !h-9 w-full" aria-label="Subject" value={draftSubject} onChange={(e) => setDraftSubject(e.target.value)} maxLength={200} />
              )}
              <textarea className="field w-full min-h-[110px] py-2" aria-label="Message" value={draftText} onChange={(e) => setDraftText(e.target.value)} maxLength={2000} />
              <div className="flex gap-2">
                <button
                  onClick={() => act("save", async () => { await editFollowUp(pending.id, { message: draftText, subject: draftSubject }); setEditing(null); })}
                  disabled={busy !== null || !draftText.trim()}
                  className="btn-primary btn-sm"
                >
                  {busy === "save" ? "Saving…" : "Save changes"}
                </button>
                <button onClick={() => setEditing(null)} className="btn-ghost btn-sm">Cancel</button>
              </div>
            </div>
          ) : (
            <>
              {pending.subject && <p className="mt-2 text-sm font-medium text-gray-900">Subject: {pending.subject}</p>}
              <p className="mt-2 whitespace-pre-wrap text-sm text-gray-800">{pending.message}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {pending.channel !== "call" && (
                  <button
                    onClick={() => act("sendnow", () => sendFollowUpNow(pending.id), { changed: true })}
                    disabled={busy !== null}
                    className="btn-primary btn-sm"
                  >
                    <Send size={13} /> {busy === "sendnow" ? "Sending…" : "Send now"}
                  </button>
                )}
                <button
                  onClick={() => { setEditing(pending.id); setDraftText(pending.message); setDraftSubject(pending.subject ?? ""); }}
                  disabled={busy !== null}
                  className="btn-secondary btn-sm"
                >
                  <Pencil size={13} /> Edit
                </button>
                <button
                  onClick={() => act("send", () => markFollowUpSent(pending.id), { changed: true })}
                  disabled={busy !== null}
                  className={pending.channel === "call" ? "btn-primary btn-sm" : "btn-ghost btn-sm"}
                  title="Use this if you sent it yourself, outside the system"
                >
                  <Check size={13} /> {busy === "send" ? "Checking…" : pending.channel === "call" ? "I made this call" : "I sent it myself"}
                </button>
                <button onClick={() => act("discard", () => discardFollowUp(pending.id))} disabled={busy !== null} className="btn-ghost btn-sm text-danger">
                  <Trash2 size={13} /> Discard
                </button>
              </div>
              <p className="mt-2 text-[11px] text-neutral">
                "Send now" delivers it from here and records it in Messages sent. Either way, governance is checked first.
              </p>
            </>
          )}
        </div>
      )}

      {awaitingResponse && (
        <div className="mt-4 rounded-xl border border-gray-200 p-4">
          <p className="text-sm font-medium text-gray-900">How did the lead respond to follow-up #{awaitingResponse.sequence}?</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {RESPONSES.map((r) => (
              <button
                key={r.outcome}
                onClick={() => act(r.outcome, () => recordFollowUpResponse(awaitingResponse.id, r.outcome), { changed: true })}
                disabled={busy !== null}
                className={r.outcome === "opt_out" ? "btn-ghost btn-sm text-danger" : "btn-secondary btn-sm"}
              >
                {r.label}
              </button>
            ))}
          </div>
          <p className="mt-2 text-[11px] text-neutral">
            "Replied — interested" puts the lead back in the pipeline. "Asked us to stop" turns off that channel and closes the lead.
          </p>
        </div>
      )}

      <h3 className="eyebrow mt-5 mb-2">History</h3>
      {items.length === 0 ? (
        <p className="text-sm text-neutral">No follow-ups yet.</p>
      ) : (
        <ul className="space-y-2">
          {items.map((i) => (
            <li key={i.id}>
              <details className="rounded-xl border border-gray-200">
                <summary className="cursor-pointer list-none px-4 py-3 flex flex-wrap items-center justify-between gap-2">
                  <span className="flex items-center gap-2 text-sm">
                    <ChannelTag channel={i.channel} />
                    <span className="text-gray-900">#{i.sequence}</span>
                    <span
                      className={
                        i.status === "sent" ? "pill-success" : i.status === "draft" ? "pill-primary" : "pill-neutral"
                      }
                    >
                      {i.status === "sent" ? "Sent" : i.status === "draft" ? "Draft" : "Discarded"}
                    </span>
                    {i.response_outcome && <span className="pill-neutral">{RESPONSE_LABEL[i.response_outcome]}</span>}
                  </span>
                  <span className="text-xs text-neutral">{formatRelativeTime(i.sent_at ?? i.created_at)}</span>
                </summary>
                <div className="px-4 pb-4 pt-3 border-t border-gray-100">
                  {i.subject && <p className="text-sm font-medium text-gray-900">Subject: {i.subject}</p>}
                  <p className="mt-1 whitespace-pre-wrap text-sm text-gray-800">{i.message}</p>
                  <p className="mt-2 text-[11px] text-neutral">{i.reason}</p>
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
