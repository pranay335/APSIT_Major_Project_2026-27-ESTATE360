import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { getLead, getPreLeads } from "../api/leads";
import { getAuditLog } from "../api/governance";
import { getCampaign } from "../api/campaigns";
import StatusBadge from "../components/StatusBadge";
import DecisionBadge from "../components/DecisionBadge";

// Simplified Lead Detail — UIUX_Design_V1.md §4.2. Timeline/call sections
// from the full design are added once the Voice Service (Sprint 6) exists
// to actually populate them; this shows Customer State, Pre-Lead contact
// history (Database_Design_V1.md §4.3), and governance events concerning
// this lead — all of which are real today.
export default function LeadDetail() {
  const { leadId } = useParams();
  const { hash } = useLocation();
  const [lead, setLead] = useState(null);
  const [preLeads, setPreLeads] = useState([]);
  const [auditLog, setAuditLog] = useState([]);
  const [originalCampaign, setOriginalCampaign] = useState(null);
  const [latestCampaign, setLatestCampaign] = useState(null);
  const [campaignNames, setCampaignNames] = useState({});
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getLead(leadId), getPreLeads(leadId), getAuditLog({ leadId })])
      .then(([leadData, preLeadData, auditData]) => {
        if (cancelled) return;
        setLead(leadData);
        setPreLeads(preLeadData);
        setAuditLog(auditData);

        getCampaign(leadData.original_campaign_id).then((c) => {
          if (!cancelled) setOriginalCampaign(c);
        }).catch(() => {});

        if (leadData.latest_campaign_id === leadData.original_campaign_id) {
          setLatestCampaign(null);
        } else {
          getCampaign(leadData.latest_campaign_id).then((c) => {
            if (!cancelled) setLatestCampaign(c);
          }).catch(() => {});
        }

        const uniqueCampaignIds = [...new Set(preLeadData.map((pl) => pl.campaign_id))];
        Promise.all(uniqueCampaignIds.map((id) => getCampaign(id).then((c) => [id, c.name]).catch(() => [id, null])))
          .then((pairs) => {
            if (!cancelled) setCampaignNames(Object.fromEntries(pairs));
          });
      })
      .catch((err) => {
        if (!cancelled) setError(err.response?.data?.error?.message ?? "Failed to load lead");
      });
    return () => {
      cancelled = true;
    };
  }, [leadId]);

  useEffect(() => {
    if (!lead || !hash) return;
    document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [lead, hash]);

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
          <h2 className="text-sm font-semibold text-neutral mb-3">Attribution</h2>
          <dl className="text-sm space-y-2">
            <div className="flex justify-between">
              <dt className="text-neutral">First Touch (Original)</dt>
              <dd>
                {originalCampaign ? (
                  <Link to={`/campaigns/${originalCampaign.id}`} className="text-primary">
                    {originalCampaign.name}
                  </Link>
                ) : (
                  "—"
                )}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-neutral">Latest Touch</dt>
              <dd>
                {latestCampaign ? (
                  <Link to={`/campaigns/${latestCampaign.id}`} className="text-primary">
                    {latestCampaign.name}
                  </Link>
                ) : (
                  <span className="text-xs text-neutral">Same as first touch</span>
                )}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-neutral">Pre-Lead Touchpoints</dt>
              <dd>{lead.pre_lead_count}</dd>
            </div>
          </dl>
        </section>

        <section id="contact-history" className="border rounded p-4 col-span-2">
          <h2 className="text-sm font-semibold text-neutral mb-3">
            Contact History{" "}
            <span className="font-normal">({preLeads.length})</span>
          </h2>
          {preLeads.length === 0 && <p className="text-sm text-neutral">No touchpoints logged yet.</p>}
          <ul className="space-y-2">
            {preLeads.map((pl) => (
              <li key={pl.id} className="text-sm border-b pb-2 last:border-b-0">
                <div className="flex items-center justify-between">
                  <span className="capitalize">{pl.channel.replace("_", " ")}</span>
                  <span className="text-xs text-neutral capitalize">{pl.disposition.replace("_", " ")}</span>
                </div>
                <p className="text-xs text-primary mt-1">
                  {campaignNames[pl.campaign_id] ? (
                    <Link to={`/campaigns/${pl.campaign_id}`}>{campaignNames[pl.campaign_id]}</Link>
                  ) : (
                    "—"
                  )}
                </p>
                {pl.raw_inquiry && <p className="text-xs text-neutral mt-1">"{pl.raw_inquiry}"</p>}
                <p className="text-xs text-neutral">{new Date(pl.contacted_at).toLocaleString()}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="border rounded p-4 col-span-2">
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
