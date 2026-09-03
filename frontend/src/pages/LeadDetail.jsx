import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getLead } from "../api/leads";
import { getAuditLog } from "../api/governance";
import StatusBadge from "../components/StatusBadge";
import DecisionBadge from "../components/DecisionBadge";

// Simplified Lead Detail — UIUX_Design_V1.md §4.2. Timeline/call sections
// from the full design are added once the Voice Service (Sprint 6) exists
// to actually populate them; this shows Customer State + the governance
// events concerning this lead, both of which are real today.
export default function LeadDetail() {
  const { leadId } = useParams();
  const [lead, setLead] = useState(null);
  const [auditLog, setAuditLog] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getLead(leadId), getAuditLog({ leadId })])
      .then(([leadData, auditData]) => {
        if (!cancelled) {
          setLead(leadData);
          setAuditLog(auditData);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load lead");
      });
    return () => {
      cancelled = true;
    };
  }, [leadId]);

  if (error) return <p className="text-danger p-6">{error}</p>;
  if (!lead) return <p className="text-neutral p-6">Loading...</p>;

  return (
    <div className="max-w-3xl mx-auto p-6">
      <Link to="/leads" className="text-sm text-primary">
        ← Back to Leads
      </Link>

      <div className="flex items-center gap-3 mt-2 mb-6">
        <h1 className="text-xl font-semibold">{lead.name}</h1>
        <StatusBadge stage={lead.customer_state.stage} />
      </div>

      <div className="grid grid-cols-2 gap-6">
        <section className="border rounded p-4">
          <h2 className="text-sm font-semibold text-neutral mb-3">Customer State</h2>
          <dl className="text-sm space-y-2">
            <Row label="Phone" value={lead.phone} />
            <Row label="Email" value={lead.email ?? "—"} />
            <Row label="Lead Score" value={lead.lead_score} />
            <Row label="Win Probability" value={lead.win_probability ?? "—"} />
            <Row label="Consent (call)" value={lead.consent.call.granted ? "Granted" : "Not granted"} />
            <Row label="Consent (WhatsApp)" value={lead.consent.whatsapp.granted ? "Granted" : "Not granted"} />
            <Row label="Consent (email)" value={lead.consent.email.granted ? "Granted" : "Not granted"} />
          </dl>
        </section>

        <section className="border rounded p-4">
          <h2 className="text-sm font-semibold text-neutral mb-3">
            Governance Events{" "}
            <span className="font-normal">({auditLog.length})</span>
          </h2>
          {auditLog.length === 0 && (
            <p className="text-sm text-neutral">No governed actions logged yet for this lead.</p>
          )}
          <ul className="space-y-2">
            {auditLog.map((entry) => (
              <li key={entry.id} className="text-sm border-b pb-2 last:border-b-0">
                <div className="flex items-center justify-between">
                  <span>{entry.action_type}</span>
                  <DecisionBadge decision={entry.decision} />
                </div>
                <p className="text-xs text-neutral">{new Date(entry.timestamp).toLocaleString()}</p>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between">
      <dt className="text-neutral">{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
