import { useEffect, useState } from "react";
import { ArrowRight, Check, ShieldAlert, Sparkles, UserRound, X } from "lucide-react";
import { getNextAction, runNextAction } from "../../api/orchestrator";
import { ErrorState, InlineError, Skeleton } from "../ui/States";

const ACTION_LABELS = {
  qualify: "Qualify the lead",
  match_properties: "Match properties",
  schedule_site_visit: "Schedule a site visit",
  record_visit_outcome: "Record the visit outcome",
  send_quotation: "Send a quotation",
  confirm_quotation: "Confirm the quotation",
  escalate_to_manager: "Get manager approval",
  await_buyer_approval: "Wait for the buyer's approval",
  confirm_booking: "Confirm the booking",
  create_booking: "Create the booking",
  collect_payment: "Collect payments",
  follow_up: "Draft a follow-up",
  review_follow_up_draft: "Review the follow-up draft",
  no_action: "Nothing to do",
};

// Where on the page the person goes to do a manual action.
const ACTION_TARGETS = {
  qualify: "#ai-conversation",
  follow_up: "#follow-up",
  review_follow_up_draft: "#follow-up",
  schedule_site_visit: "#deal",
  record_visit_outcome: "#deal",
  send_quotation: "#deal",
  confirm_quotation: "/inbox",
  escalate_to_manager: "#deal",
  await_buyer_approval: "#deal",
  confirm_booking: "/inbox",
  create_booking: "#deal",
  collect_payment: "#deal",
};

const STATUS_TONE = {
  executed: "pill-success",
  needs_human: "pill-primary",
  blocked: "pill-danger",
  not_available: "pill-warning",
  nothing_to_do: "pill-neutral",
};

const STATUS_LABEL = {
  executed: "Done",
  needs_human: "Needs a person",
  blocked: "Blocked",
  not_available: "Agent not built yet",
  nothing_to_do: "Nothing to do",
};

// `refreshKey` changes when the lead moves on (stage, deal, consent…), so the
// recommendation always matches what's on screen. `onRan` lets the page reload
// its data and open any conversation the orchestrator started.
export default function NextActionPanel({ leadId, refreshKey, onRan }) {
  const [decision, setDecision] = useState(null);
  const [result, setResult] = useState(null);
  const [loadError, setLoadError] = useState(false);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    getNextAction(leadId)
      .then((d) => {
        if (!cancelled) {
          setDecision(d);
          setLoadError(false);
        }
      })
      .catch(() => {
        if (!cancelled) setLoadError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [leadId, refreshKey]);

  async function handleRun() {
    setRunning(true);
    setRunError(null);
    try {
      const res = await runNextAction(leadId);
      setResult(res);
      setDecision(res.decision);
      onRan?.(res);
    } catch (err) {
      setRunError(err.response?.data?.error?.message ?? "Couldn't run the next action");
    } finally {
      setRunning(false);
    }
  }

  if (loadError) return <ErrorState title="Couldn't load the next action" description="Try refreshing the page." />;
  if (!decision) return <Skeleton className="h-32" />;

  const label = ACTION_LABELS[decision.action] ?? decision.action;
  const target = ACTION_TARGETS[decision.action];
  const doneIdle = decision.action === "no_action";

  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="eyebrow">Recommended</p>
          <p className="mt-1 text-lg font-semibold text-gray-900">{label}</p>
          <p className="mt-1 text-sm text-neutral max-w-xl">{decision.reason}</p>
          <p className="mt-2 flex items-center gap-1.5 text-xs text-neutral">
            {decision.agent === "Sales team" ? <UserRound size={13} /> : <Sparkles size={13} />}
            Owner: <span className="font-medium text-gray-900">{decision.agent}</span>
          </p>
        </div>

        {!doneIdle && (
          <div className="shrink-0 flex flex-col items-end gap-2">
            {decision.auto_executable ? (
              <button onClick={handleRun} disabled={running} className="btn-primary btn-shine">
                {running ? "Running…" : "Run this action"} <ArrowRight size={14} />
              </button>
            ) : target ? (
              <a href={target} className="btn-secondary btn-sm">
                Go to it <ArrowRight size={13} />
              </a>
            ) : null}
            {!decision.auto_executable && decision.agent_available && decision.governance_ok && (
              <span className="text-[11px] text-neutral">A person does this step</span>
            )}
          </div>
        )}
      </div>

      {decision.governance.length > 0 && (
        <div className="mt-4">
          <p className="eyebrow mb-2 flex items-center gap-1.5">
            <ShieldAlert size={12} /> Governance check (preview)
          </p>
          <ul className="grid sm:grid-cols-3 gap-2">
            {decision.governance.map((c) => (
              <li
                key={c.rule}
                className={`rounded-lg border px-3 py-2 text-xs ${c.passed ? "border-success/30 bg-success/5" : "border-danger/30 bg-danger/5"}`}
              >
                <span className={`flex items-center gap-1 font-medium ${c.passed ? "text-success" : "text-danger"}`}>
                  {c.passed ? <Check size={12} /> : <X size={12} />} {c.rule.replace(/_/g, " ")}
                </span>
                <span className="block mt-0.5 text-neutral">{c.reason}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {!decision.agent_available && (
        <p className="mt-4 text-xs text-neutral">The {decision.agent} hasn't been built yet, so this is a recommendation only.</p>
      )}

      {runError && <div className="mt-3"><InlineError>{runError}</InlineError></div>}
      {result && (
        <div className="mt-4 rounded-xl border border-gray-200 p-3 flex flex-wrap items-center gap-2 text-sm">
          <span className={STATUS_TONE[result.status] ?? "pill-neutral"}>{STATUS_LABEL[result.status] ?? result.status}</span>
          <span className="text-gray-700">{result.message}</span>
        </div>
      )}
    </div>
  );
}
