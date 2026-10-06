import { useEffect, useRef, useState } from "react";
import { Bot, MessageSquare, PhoneOff, Send, UserRound } from "lucide-react";
import { endConversation, listConversations, sendTurn, startConversation } from "../../api/conversations";
import { InlineError } from "../ui/States";
import { formatRelativeTime, humanizeStage } from "../../utils/format";

const OUTCOME_LABELS = {
  qualified: "Qualified",
  engaged: "Engaged — not qualified yet",
  not_interested: "Not interested",
  do_not_contact: "Asked not to be contacted",
  no_response: "No response",
};

const OUTCOME_TONE = {
  qualified: "pill-success",
  engaged: "pill-primary",
  not_interested: "pill-warning",
  do_not_contact: "pill-danger",
  no_response: "pill-neutral",
};

function errMessage(err, fallback) {
  const status = err.response?.status;
  const message = err.response?.data?.detail?.error?.message ?? err.response?.data?.error?.message;
  if (status === 423) return message ?? "Governance blocked this call (DNC, calling hours or missing call consent).";
  return message ?? fallback;
}

function Bubble({ role, text }) {
  const agent = role === "agent";
  return (
    <div className={`flex gap-2 ${agent ? "" : "flex-row-reverse"}`}>
      <span className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${agent ? "bg-primary/10 text-primary" : "bg-gray-100 text-gray-600"}`}>
        {agent ? <Bot size={14} /> : <UserRound size={14} />}
      </span>
      <p className={`max-w-[80%] rounded-2xl px-3.5 py-2 text-sm leading-relaxed ${agent ? "bg-gray-100 text-gray-900 rounded-tl-sm" : "bg-primary text-white rounded-tr-sm"}`}>
        {text}
      </p>
    </div>
  );
}

function Prefs({ extracted }) {
  const rows = [
    ["Configuration", extracted.configuration_preference],
    ["Budget", extracted.budget_min || extracted.budget_max ? `${extracted.budget_min ?? "?"} – ${extracted.budget_max ?? "?"}` : null],
    ["Location", extracted.location_preference],
    ["Timeline", extracted.timeline],
  ].filter(([, v]) => v);
  if (!rows.length) return null;
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-2">
          <dt className="text-neutral">{k}</dt>
          <dd className="font-medium text-gray-900 text-right">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

// `reloadKey` is bumped by the page when something outside this panel (the
// orchestrator) opens a conversation, so it appears here without a refresh.
export default function AIConversationPanel({ leadId, eligible, ineligibleReason, onFinished, reloadKey = 0 }) {
  const [active, setActive] = useState(null);
  const [past, setPast] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const endRef = useRef(null);

  async function loadPast() {
    try {
      const all = await listConversations(leadId);
      setPast(all.filter((c) => c.status === "completed"));
      const live = all.find((c) => c.status === "active");
      if (live) setActive(live);
    } catch {
      /* the panel still works without history */
    }
  }

  useEffect(() => {
    loadPast();
  }, [leadId, reloadKey]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [active?.turns?.length]);

  async function finish(conv) {
    setActive(null);
    await loadPast();
    onFinished?.(conv);
  }

  async function handleStart() {
    setBusy(true);
    setError(null);
    try {
      setActive(await startConversation(leadId));
    } catch (err) {
      setError(errMessage(err, "Could not start the conversation"));
    } finally {
      setBusy(false);
    }
  }

  async function handleSend(e) {
    e.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true);
    setError(null);
    // Show the lead's words immediately; the agent's reply follows.
    setActive((c) => ({ ...c, turns: [...c.turns, { role: "lead", text: message, at: new Date().toISOString() }] }));
    setText("");
    try {
      const res = await sendTurn(active.id, message);
      setActive(res.conversation);
      if (res.ended) await finish(res.conversation);
    } catch (err) {
      setError(errMessage(err, "The agent could not reply. Please try again."));
      // The failed turn was not saved server-side — drop the optimistic bubble and give the text back.
      setActive((c) => ({ ...c, turns: c.turns.slice(0, -1) }));
      setText(message);
    } finally {
      setBusy(false);
    }
  }

  async function handleEnd() {
    setBusy(true);
    setError(null);
    try {
      await finish(await endConversation(active.id));
    } catch (err) {
      setError(errMessage(err, "Could not end the conversation"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      {!active && (
        <div className="flex flex-wrap items-center gap-3 mb-4">
          <button onClick={handleStart} disabled={busy || !eligible} className="btn-primary btn-shine">
            <MessageSquare size={14} /> {busy ? "Starting…" : "Start AI conversation"}
          </button>
          {!eligible && <span className="text-xs text-neutral">{ineligibleReason}</span>}
        </div>
      )}

      {error && <div className="mb-3"><InlineError>{error}</InlineError></div>}

      {active && (
        <div className="rounded-xl border border-gray-200 overflow-hidden mb-4">
          <div className="flex items-center justify-between px-4 py-2.5 bg-gray-50 border-b border-gray-200">
            <span className="text-xs font-medium text-gray-700 flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-success animate-pulse" /> Live — you are speaking as the lead
            </span>
            <button onClick={handleEnd} disabled={busy} className="btn-ghost btn-sm text-danger">
              <PhoneOff size={13} /> End
            </button>
          </div>
          <div className="p-4 space-y-3 max-h-80 overflow-y-auto">
            {active.turns.map((t, i) => <Bubble key={i} role={t.role} text={t.text} />)}
            {busy && active.turns.at(-1)?.role === "lead" && (
              <p className="text-xs text-neutral pl-9">Aarav is typing…</p>
            )}
            <div ref={endRef} />
          </div>
          <form onSubmit={handleSend} className="flex gap-2 p-3 border-t border-gray-200">
            <input
              className="field flex-1"
              placeholder="Type the lead's reply…"
              value={text}
              onChange={(e) => setText(e.target.value)}
              maxLength={1000}
              autoFocus
            />
            <button type="submit" disabled={busy || !text.trim()} className="btn-primary btn-sm shrink-0">
              <Send size={14} /> Send
            </button>
          </form>
          <div className="px-4 pb-3"><Prefs extracted={active.extracted} /></div>
        </div>
      )}

      <h3 className="eyebrow mb-2">Communication timeline</h3>
      {past.length === 0 ? (
        <p className="text-sm text-neutral">No conversations yet.</p>
      ) : (
        <ul className="space-y-2">
          {past.map((c) => (
            <li key={c.id}>
              <details className="rounded-xl border border-gray-200 group">
                <summary className="cursor-pointer list-none px-4 py-3 flex flex-wrap items-center justify-between gap-2">
                  <span className="flex items-center gap-2 text-sm font-medium text-gray-900">
                    <MessageSquare size={14} className="text-info" />
                    {c.channel === "voice" ? "Voice call" : "Chat"}
                    <span className={OUTCOME_TONE[c.outcome] ?? "pill-neutral"}>{OUTCOME_LABELS[c.outcome] ?? c.outcome}</span>
                  </span>
                  <span className="text-xs text-neutral">
                    {c.stage_before !== c.stage_after && c.stage_after
                      ? `${humanizeStage(c.stage_before)} → ${humanizeStage(c.stage_after)} · `
                      : ""}
                    {formatRelativeTime(c.ended_at ?? c.started_at)}
                  </span>
                </summary>
                <div className="px-4 pb-4 space-y-3 border-t border-gray-100 pt-3">
                  {c.summary && <p className="text-sm text-gray-700">{c.summary}</p>}
                  <Prefs extracted={c.extracted} />
                  <div className="space-y-2">
                    {c.turns.map((t, i) => <Bubble key={i} role={t.role} text={t.text} />)}
                  </div>
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
