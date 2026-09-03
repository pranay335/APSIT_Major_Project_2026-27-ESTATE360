// Feature 7/8 — governed lifecycle timeline. Every entry here is a real
// event from the campaign document / audit log; a step not yet reached is
// simply absent from the list (no placeholder/fabricated future steps).
export default function CampaignTimelineView({ timeline }) {
  if (!timeline || timeline.events.length === 0) {
    return <p className="text-sm text-neutral">No lifecycle events recorded yet.</p>;
  }

  return (
    <ol className="space-y-3">
      {timeline.events.map((event, i) => (
        <li key={`${event.event}-${event.occurred_at}`} className="flex gap-3 text-sm">
          <span className={i === timeline.events.length - 1 ? "text-primary" : "text-success"}>
            {i === timeline.events.length - 1 ? "●" : "✓"}
          </span>
          <div>
            <p className="font-medium">{event.event}</p>
            <p className="text-xs text-neutral">
              {event.occurred_at ? new Date(event.occurred_at).toLocaleString() : "—"}
              {event.actor ? ` · ${event.actor}` : ""}
            </p>
            {event.comment && <p className="text-xs text-neutral mt-0.5">"{event.comment}"</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}
