import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bot, Hand } from "lucide-react";
import { getAutonomyStatus } from "../../api/autonomy";

// One line telling the person who is driving this step: the agent (Autonomy on) or them.
// `auto` says what the agent does on its own; the buttons next to it are the manual way to do the same.
export default function AutoModeNote({ auto }) {
  const [enabled, setEnabled] = useState(null);

  useEffect(() => {
    getAutonomyStatus().then((s) => setEnabled(!!s.enabled)).catch(() => setEnabled(null));
  }, []);

  if (enabled === null) return null;
  return (
    <p className={`mb-3 flex items-start gap-1.5 text-xs ${enabled ? "text-success" : "text-neutral"}`}>
      {enabled ? <Bot size={13} className="mt-px shrink-0" /> : <Hand size={13} className="mt-px shrink-0" />}
      <span>
        {enabled ? <><span className="font-medium">Automatic.</span> {auto} You can also act yourself below.</> : (
          <>
            <span className="font-medium">Manual.</span> Autonomy is off, so nothing happens on its own — use the buttons below, or{" "}
            <Link to="/inbox" className="text-primary hover:underline">turn Autonomy on</Link>.
          </>
        )}
      </span>
    </p>
  );
}
