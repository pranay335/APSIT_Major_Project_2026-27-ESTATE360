import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { getLead, getPreLeads, updateConsent } from "../api/leads";
import { getAuditLog } from "../api/governance";
import { getCampaign } from "../api/campaigns";
import { getCallRecords, runQualificationAgent } from "../api/agentRuntime";
import StatusBadge from "../components/StatusBadge";
import DecisionBadge from "../components/DecisionBadge";

const QUALIFIABLE_STAGES = new Set(["New", "AttemptedContact", "Connected"]);

const CALL_OUTCOME_LABELS = {
  mock_qualification_completed: "Qualification Completed (mocked)",
  blocked_by_governance: "Blocked by Governance",
  escalated_by_governance: "Escalated by Governance",
};

// Lead Detail — UIUX_Design_V1.md §4.2. Timeline/call sections from the
// full design are added once the Voice Service (Sprint 6) exists to
// actually populate them; this shows Customer State, Attribution,
// Pre-Lead contact history (Database_Design_V1.md §4.3), and governance
// events concerning this lead — all of which are real today.
const CHANNEL_ICON = {
  portal: { icon: "🌐", bg: "bg-emerald-100" },
  webform: { icon: "📝", bg: "bg-blue-100" },
  call: { icon: "📞", bg: "bg-purple-100" },
  whatsapp: { icon: "💬", bg: "bg-green-100" },
  walkin: { icon: "🚶", bg: "bg-amber-100" },
  cp_referral: { icon: "🤝", bg: "bg-pink-100" },
};

const DISPOSITION_STYLES = {
  first_contact: "bg-success/10 text-success",
  repeat_contact: "bg-blue-100 text-blue-700",
  reengagement: "bg-warning/10 text-warning",
};

const DISPOSITION_LABELS = {
  first_contact: "First Contact",
  repeat_contact: "Repeat Contact",
  reengagement: "Re-engagement",
};

const AVATAR_COLORS = [
  "bg-blue-100 text-blue-700", "bg-emerald-100 text-emerald-700", "bg-rose-100 text-rose-700",
  "bg-amber-100 text-amber-700", "bg-purple-100 text-purple-700", "bg-cyan-100 text-cyan-700",
];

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
  const [callRecords, setCallRecords] = useState([]);
  const [consentUpdating, setConsentUpdating] = useState(null);
  const [agentRunning, setAgentRunning] = useState(false);
  const [agentError, setAgentError] = useState(null);

  function reloadCallRecords() {
    getCallRecords(leadId).then(setCallRecords).catch(() => {});
  }

  function reloadAuditLog() {
    getAuditLog({ leadId }).then(setAuditLog).catch(() => {});
  }

  async function handleToggleConsent(channel, currentlyGranted) {
    setConsentUpdating(channel);
    try {
      const updated = await updateConsent(leadId, { channel, granted: !currentlyGranted });
      setLead(updated);
    } catch (err) {
      setAgentError(err.response?.data?.error?.message ?? "Failed to update consent");
    } finally {
      setConsentUpdating(null);
    }
  }

  async function handleRunQualificationAgent() {
    setAgentRunning(true);
    setAgentError(null);
    try {
      await runQualificationAgent(leadId);
      const refreshed = await getLead(leadId);
      setLead(refreshed);
      reloadCallRecords();
      reloadAuditLog();
    } catch (err) {
      setAgentError(err.response?.data?.error?.message ?? "Failed to run Qualification Agent");
    } finally {
      setAgentRunning(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    Promise.all([getLead(leadId), getPreLeads(leadId), getAuditLog({ leadId }), getCallRecords(leadId)])
      .then(([leadData, preLeadData, auditData, callRecordData]) => {
        if (cancelled) return;
        setLead(leadData);
        setPreLeads(preLeadData);
        setAuditLog(auditData);
        setCallRecords(callRecordData);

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

  const avatarColor = AVATAR_COLORS[hashCode(lead.name) % AVATAR_COLORS.length];

  return (
    <div className="max-w-4xl mx-auto px-6 py-6">
      <Link to="/leads" className="text-sm text-primary">
        ← Back to Leads
      </Link>

      <div className="flex items-center gap-3 mt-3 mb-6">
        <span className={`w-14 h-14 rounded-full flex items-center justify-center text-base font-semibold shrink-0 ${avatarColor}`}>
          {initials(lead.name)}
        </span>
        <h1 className="text-2xl font-semibold text-gray-900">{lead.name}</h1>
        <StatusBadge stage={lead.customer_state.stage} />
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Card title="Customer State" icon="👤" iconBg="bg-blue-50 text-primary">
          <dl className="text-sm divide-y divide-gray-100">
            <Row icon="📞" label="Phone" value={lead.phone} />
            <Row icon="✉" label="Email" value={lead.email ?? "—"} />
            <Row icon="★" label="Lead Score" value={lead.lead_score} />
            <Row icon="📶" label="Win Probability" value={lead.win_probability != null ? `${lead.win_probability}%` : "—"} />
            <Row
              icon="📞"
              label="Consent (call)"
              value={
                <ConsentToggle
                  granted={lead.consent.call.granted}
                  updating={consentUpdating === "call"}
                  onToggle={() => handleToggleConsent("call", lead.consent.call.granted)}
                />
              }
            />
            <Row
              icon="💬"
              label="Consent (WhatsApp)"
              value={
                <ConsentToggle
                  granted={lead.consent.whatsapp.granted}
                  updating={consentUpdating === "whatsapp"}
                  onToggle={() => handleToggleConsent("whatsapp", lead.consent.whatsapp.granted)}
                />
              }
            />
            <Row
              icon="✉"
              label="Consent (email)"
              value={
                <ConsentToggle
                  granted={lead.consent.email.granted}
                  updating={consentUpdating === "email"}
                  onToggle={() => handleToggleConsent("email", lead.consent.email.granted)}
                />
              }
            />
          </dl>
        </Card>

        <Card title="Attribution" icon="◎" iconBg="bg-purple-50 text-purple-600">
          <div className="text-sm divide-y divide-gray-100">
            <div className="flex justify-between items-center py-2.5">
              <span className="text-neutral">First Touch (Original)</span>
              {originalCampaign ? (
                <Link to={`/campaigns/${originalCampaign.id}`} className="text-primary font-medium">
                  {originalCampaign.name}
                </Link>
              ) : (
                <span>—</span>
              )}
            </div>
            <div className="flex justify-between items-center py-2.5">
              <span className="text-neutral">Latest Touch</span>
              {latestCampaign ? (
                <Link to={`/campaigns/${latestCampaign.id}`} className="text-primary font-medium">
                  {latestCampaign.name}
                </Link>
              ) : (
                <span className="text-neutral">Same as first touch</span>
              )}
            </div>
            <div className="flex justify-between items-center py-2.5">
              <span className="text-neutral">Pre-Lead Touchpoints</span>
              <span className="font-medium">{lead.pre_lead_count}</span>
            </div>
          </div>
        </Card>

        <div className="col-span-2">
          <Card id="contact-history" title={`Contact History (${preLeads.length})`} icon="💬" iconBg="bg-emerald-50 text-emerald-600">
            {preLeads.length === 0 && <p className="text-sm text-neutral">No touchpoints logged yet.</p>}
            <ul className="space-y-3">
              {preLeads.map((pl) => {
                const channelStyle = CHANNEL_ICON[pl.channel] ?? { icon: "•", bg: "bg-gray-100" };
                return (
                  <li key={pl.id} className="flex items-start gap-3">
                    <span className={`w-9 h-9 rounded-full flex items-center justify-center text-sm shrink-0 ${channelStyle.bg}`}>
                      {channelStyle.icon}
                    </span>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between">
                        <span className="capitalize font-medium text-gray-900">{pl.channel.replace("_", " ")}</span>
                        <span
                          className={`text-xs font-medium px-2 py-0.5 rounded-full ${DISPOSITION_STYLES[pl.disposition] ?? "bg-gray-100 text-gray-700"}`}
                        >
                          {DISPOSITION_LABELS[pl.disposition] ?? pl.disposition}
                        </span>
                      </div>
                      <p className="text-sm text-primary mt-0.5">
                        {campaignNames[pl.campaign_id] ? (
                          <Link to={`/campaigns/${pl.campaign_id}`}>{campaignNames[pl.campaign_id]}</Link>
                        ) : (
                          "—"
                        )}
                      </p>
                      {pl.raw_inquiry && <p className="text-sm text-neutral mt-1">"{pl.raw_inquiry}"</p>}
                      <p className="text-xs text-neutral mt-1">{new Date(pl.contacted_at).toLocaleString()}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          </Card>
        </div>

        <div className="col-span-2">
          <Card title="Qualification Agent" icon="🤖" iconBg="bg-indigo-50 text-indigo-600">
            <p className="text-xs text-neutral mb-3">
              Mocked call — no real telephony/voice pipeline yet — but the Governance check (DNC, calling hours,
              consent) is real and mandatory before every run.
            </p>
            <div className="flex items-center gap-3 mb-4">
              <button
                onClick={handleRunQualificationAgent}
                disabled={agentRunning || !QUALIFIABLE_STAGES.has(lead.customer_state.stage)}
                className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50"
              >
                {agentRunning ? "Running..." : "Run Qualification Agent (Mock)"}
              </button>
              {!QUALIFIABLE_STAGES.has(lead.customer_state.stage) && (
                <span className="text-xs text-neutral">
                  Not eligible — stage is {lead.customer_state.stage}.
                </span>
              )}
            </div>
            {agentError && <p className="text-danger text-xs mb-3">{agentError}</p>}

            {callRecords.length === 0 ? (
              <p className="text-sm text-neutral">No qualification calls run yet.</p>
            ) : (
              <ul className="divide-y divide-gray-100">
                {callRecords.map((rec) => (
                  <li key={rec.id} className="py-2.5 text-sm flex items-center justify-between">
                    <span>{CALL_OUTCOME_LABELS[rec.outcome] ?? rec.outcome}</span>
                    <div className="flex items-center gap-3">
                      <DecisionBadge decision={rec.governance_decision} />
                      <span className="text-xs text-neutral">{new Date(rec.created_at).toLocaleString()}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="col-span-2">
          <Card title={`Governance Events (${auditLog.length})`} icon="🛡" iconBg="bg-amber-50 text-amber-600">
            {auditLog.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-10 text-center">
                <span className="text-4xl mb-3">📭</span>
                <p className="text-sm text-gray-700">No governed actions logged yet for this lead.</p>
                <p className="text-xs text-neutral mt-1">Governance events and actions will appear here once available.</p>
              </div>
            ) : (
              <ul className="divide-y divide-gray-100">
                {auditLog.map((entry) => (
                  <li key={entry.id} className="py-2.5 text-sm flex items-center justify-between">
                    <span>{entry.action_type}</span>
                    <div className="flex items-center gap-3">
                      <DecisionBadge decision={entry.decision} />
                      <span className="text-xs text-neutral">{new Date(entry.timestamp).toLocaleString()}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function Card({ id, title, icon, iconBg, children }) {
  return (
    <section id={id} className="border border-gray-200 rounded-xl p-5 bg-white h-full">
      <h2 className="flex items-center gap-2.5 text-sm font-semibold text-gray-900 mb-4">
        <span className={`w-8 h-8 rounded-lg flex items-center justify-center text-sm ${iconBg}`}>{icon}</span>
        {title}
      </h2>
      {children}
    </section>
  );
}

function Row({ icon, label, value }) {
  return (
    <div className="flex items-center justify-between py-2.5">
      <dt className="flex items-center gap-2 text-neutral">
        <span className="text-xs w-4 text-center">{icon}</span>
        {label}
      </dt>
      <dd>{value}</dd>
    </div>
  );
}

function ConsentToggle({ granted, updating, onToggle }) {
  return (
    <button
      onClick={onToggle}
      disabled={updating}
      className={`text-xs font-medium px-2 py-0.5 rounded-full disabled:opacity-50 ${
        granted ? "bg-success/10 text-success" : "bg-danger/10 text-danger"
      }`}
      title={granted ? "Click to revoke" : "Click to grant"}
    >
      {updating ? "..." : granted ? "Granted" : "Not granted"}
    </button>
  );
}

function initials(name) {
  return name
    .split(" ")
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

function hashCode(str) {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    hash = (hash << 5) - hash + str.charCodeAt(i);
    hash |= 0;
  }
  return Math.abs(hash);
}
