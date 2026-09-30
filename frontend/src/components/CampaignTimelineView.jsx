import { Check } from "lucide-react";

// Feature 7/8 — governed lifecycle timeline. Every entry here is a real
// event from the campaign document / audit log; a step not yet reached is
// simply absent from the list (no placeholder/fabricated future steps).
export default function CampaignTimelineView({ timeline }) {
  if (!timeline || timeline.events.length === 0) {
    return <p className="text-sm text-neutral">No lifecycle events recorded yet.</p>;
  }

  return (
    <ol className="relative space-y-5 before:absolute before:left-[11px] before:top-2 before:bottom-2 before:w-px before:bg-gray-200">
      {timeline.events.map((event, i) => {
        const latest = i === timeline.events.length - 1;
        return (
          <li key={`${event.event}-${event.occurred_at}`} className="relative flex gap-3 text-sm">
            <span
              className={`relative z-10 w-6 h-6 rounded-full flex items-center justify-center shrink-0 ring-4 ring-surface ${
                latest ? "bg-gradient-to-br from-primary to-info text-white" : "bg-success/15 text-success"
              }`}
            >
              {latest ? <span className="w-2 h-2 rounded-full bg-white" /> : <Check size={12} strokeWidth={3} />}
            </span>
            <div className="pt-0.5">
              <p className="font-medium text-gray-900">{event.event}</p>
              <p className="text-xs text-neutral mt-0.5">
                {event.occurred_at ? new Date(event.occurred_at).toLocaleString() : "—"}
                {event.actor ? ` · ${event.actor}` : ""}
              </p>
              {event.comment && <p className="text-xs text-gray-600 mt-1.5 rounded-lg bg-gray-50 border border-gray-100 px-2.5 py-1.5">“{event.comment}”</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
