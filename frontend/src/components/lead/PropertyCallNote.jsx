import { useEffect, useState } from "react";
import { Phone } from "lucide-react";
import { getPropertyCall } from "../../api/leads";
import { formatRelativeTime } from "../../utils/format";

const OUTCOME = {
  selected: "They confirmed their home on the call — the quotation follows.",
  selected_by_email: "They chose their home from the email before the call was needed.",
  selected_by_manual: "A team member chose their home.",
  human_requested: "They asked to speak to a person — it is in your Inbox.",
  not_interested: "They said they are not interested — moved to Nurturing.",
  opt_out: "They asked not to be called again — consent withdrawn.",
  busy: "It wasn't a good time — the AI will try again.",
  unclear: "The AI couldn't make out their choice — it will try again.",
  hung_up: "The call ended before they confirmed a home — the AI will try again.",
  no_slots: "The matched homes were taken while on the call — a person is needed.",
};

// After the shortlist email the AI rings the lead, presents up to three homes and confirms which one they want.
// One line saying how that is going; nothing when it never started (calls off, or they chose from the email).
export default function PropertyCallNote({ leadId, refreshKey }) {
  const [state, setState] = useState(null);

  useEffect(() => {
    getPropertyCall(leadId).then(setState).catch(() => setState(null));
  }, [leadId, refreshKey]);

  if (!state) return null;
  const tone = state.status === "done" && String(state.outcome).startsWith("selected") ? "text-success" : "text-gray-700";
  let text;
  if (state.status === "fallback") {
    text = `Couldn't settle it by phone${state.reason ? ` (${state.reason})` : ""} — the lead can still choose from the email link.`;
  } else if (state.status === "done") {
    text = OUTCOME[state.outcome] ?? "The call dealt with it.";
  } else {
    text = `Call ${state.attempts} of ${state.max_attempts} placed${state.last_call_at ? ` ${formatRelativeTime(state.last_call_at)}` : ""}. ${
      state.outcome ? OUTCOME[state.outcome] ?? "" : `The AI presents the matched homes and confirms which one they want; if nobody answers it tries again in ${state.retry_after_hours ?? 4} hours.`
    }`;
  }
  return (
    <p className={`mb-3 flex items-start gap-1.5 text-xs ${tone}`} role="status">
      <Phone size={13} className="mt-px shrink-0" />
      <span><span className="font-medium">Property call.</span> {text}</span>
    </p>
  );
}
