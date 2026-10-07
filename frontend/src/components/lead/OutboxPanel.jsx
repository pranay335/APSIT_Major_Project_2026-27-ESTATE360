import { useEffect, useState } from "react";
import { Mail, MessageCircle } from "lucide-react";
import { listOutbox } from "../../api/outbox";
import { formatRelativeTime } from "../../utils/format";

const STATUS = {
  sent: ["pill-success", "Delivered"],
  simulated: ["pill-primary", "Simulated"],
  blocked: ["pill-danger", "Blocked"],
  failed: ["pill-warning", "Failed"],
};

// Messages the system sent (or was stopped from sending) to this lead.
// `refreshKey` changes whenever the page knows something may have been sent.
export default function OutboxPanel({ leadId, refreshKey }) {
  const [items, setItems] = useState(null);

  useEffect(() => {
    let cancelled = false;
    listOutbox(leadId)
      .then((d) => !cancelled && setItems(d))
      .catch(() => !cancelled && setItems([]));
    return () => {
      cancelled = true;
    };
  }, [leadId, refreshKey]);

  if (!items) return <p className="text-sm text-neutral">Loading…</p>;
  if (items.length === 0) return <p className="text-sm text-neutral">Nothing has been sent to this lead yet.</p>;

  return (
    <ul className="space-y-2">
      {items.map((m) => {
        const [cls, label] = STATUS[m.status] ?? ["pill-neutral", m.status];
        const Icon = m.channel === "email" ? Mail : MessageCircle;
        return (
          <li key={m.id}>
            <details className="rounded-xl border border-gray-200">
              <summary className="cursor-pointer list-none px-4 py-3 flex flex-wrap items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-sm">
                  <Icon size={14} className="text-gray-500" />
                  <span className="font-medium text-gray-900">{m.channel === "email" ? "Email" : "WhatsApp"}</span>
                  {m.subject && <span className="text-neutral truncate max-w-[16rem]">· {m.subject}</span>}
                  <span className={cls}>{label}</span>
                </span>
                <span className="text-xs text-neutral">{formatRelativeTime(m.sent_at ?? m.created_at)}</span>
              </summary>
              <div className="px-4 pb-4 pt-3 border-t border-gray-100">
                <p className="text-xs text-neutral mb-2">To {m.to ?? "—"} · via {m.provider}</p>
                <p className="whitespace-pre-wrap text-sm text-gray-800">{m.body}</p>
                {m.error && <p className="mt-2 text-xs text-danger">{m.error}</p>}
              </div>
            </details>
          </li>
        );
      })}
    </ul>
  );
}
