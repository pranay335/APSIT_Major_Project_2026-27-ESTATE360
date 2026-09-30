import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { getLead, getPreLeads, updateConsent, updatePreferences } from "../api/leads";
import { getAuditLog } from "../api/governance";
import { getCampaign } from "../api/campaigns";
import { getCallRecords, getMatches, runQualificationAgent } from "../api/agentRuntime";
import { listDeals, updateDealStage, updateDealValue } from "../api/deals";
import { bookSiteVisit, listSiteVisits, markAttendance } from "../api/siteVisits";
import { approveQuotation, createQuotation, dispatchQuotation, listQuotations } from "../api/quotations";
import { confirmDispatch, createBooking, getPaymentSchedule, listBookings, recordPayment } from "../api/bookings";
import { formatCurrency } from "../utils/format";
import StatusBadge from "../components/StatusBadge";
import DecisionBadge from "../components/DecisionBadge";

const QUALIFIABLE_STAGES = new Set(["New", "AttemptedContact", "Connected"]);
const CONFIGURATIONS = ["1BHK", "2BHK", "3BHK", "Villa", "Studio"];
const PAYMENT_PLAN_TYPES = ["DownPayment", "CLP", "Flexi"];

// Mirrors backend/app/services/deal/schemas.py:ALLOWED_DEAL_STAGE_TRANSITIONS
// — the frontend only ever offers a transition the backend will actually
// accept; the backend remains the source of truth and re-validates.
// SiteVisitScheduled/SiteVisitDone/Negotiation/Booked are deliberately
// absent as targets here — each only ever happens through its real flow
// below (booking, attendance, creating a Quotation, creating a Booking),
// never a generic "Move to" click on a stage nothing backs yet.
const ALLOWED_DEAL_STAGE_TRANSITIONS = {
  Qualified: ["Lost"],
  SiteVisitScheduled: ["Lost"],
  SiteVisitDone: ["Lost"],
  Negotiation: ["Lost"],
  Booked: ["Registered", "Lost"],
  Registered: [],
  Lost: [],
};

const QUOTABLE_STAGES = new Set(["SiteVisitDone", "Negotiation"]);
const BOOKABLE_STAGES = new Set(["Negotiation"]);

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
  const [matches, setMatches] = useState([]);
  const [prefsForm, setPrefsForm] = useState({ budgetMin: "", budgetMax: "", configuration: "", location: "" });
  const [prefsSaving, setPrefsSaving] = useState(false);
  const [prefsError, setPrefsError] = useState(null);
  const [deal, setDeal] = useState(null);
  const [dealValueInput, setDealValueInput] = useState("");
  const [dealSaving, setDealSaving] = useState(false);
  const [dealError, setDealError] = useState(null);
  const [siteVisit, setSiteVisit] = useState(null);
  const [visitDateInput, setVisitDateInput] = useState("");
  const [visitSaving, setVisitSaving] = useState(false);
  const [visitError, setVisitError] = useState(null);
  const [quotations, setQuotations] = useState([]);
  const [quoteForm, setQuoteForm] = useState({ basePrice: "", discountPct: "" });
  const [quoteSaving, setQuoteSaving] = useState(false);
  const [quoteError, setQuoteError] = useState(null);
  const [booking, setBooking] = useState(null);
  const [paymentSchedule, setPaymentSchedule] = useState([]);
  const [bookingForm, setBookingForm] = useState({ paymentPlanType: "DownPayment", bookingAmountPaid: "", installmentDueDate: "", installmentAmount: "" });
  const [bookingSaving, setBookingSaving] = useState(false);
  const [bookingError, setBookingError] = useState(null);

  function reloadBooking(dealId) {
    listBookings({ dealId: dealId ?? deal?.id }).then((bookings) => {
      const b = bookings[0] ?? null;
      setBooking(b);
      if (b) getPaymentSchedule(b.id).then(setPaymentSchedule).catch(() => {});
      else setPaymentSchedule([]);
    }).catch(() => {});
  }

  async function handleCreateBooking(e) {
    e.preventDefault();
    setBookingSaving(true);
    setBookingError(null);
    try {
      const unitId = deal.units_of_interest[0] ?? null;
      const installments = bookingForm.installmentDueDate && bookingForm.installmentAmount
        ? [{ due_date: bookingForm.installmentDueDate, amount_due: Number(bookingForm.installmentAmount) }]
        : [];
      await createBooking({
        deal_id: deal.id, lead_id: leadId, unit_id: unitId,
        payment_plan_type: bookingForm.paymentPlanType,
        booking_amount_paid: Number(bookingForm.bookingAmountPaid),
        installments,
      });
      reloadBooking(deal.id);
      reloadDeal();
    } catch (err) {
      setBookingError(err.response?.data?.error?.message ?? "Failed to create booking");
    } finally {
      setBookingSaving(false);
    }
  }

  async function handleRecordPayment(installmentId) {
    setBookingSaving(true);
    setBookingError(null);
    try {
      const installment = paymentSchedule.find((i) => i.id === installmentId);
      const updated = await recordPayment(booking.id, installmentId, { paidAmount: installment.amount_due });
      setPaymentSchedule((s) => s.map((i) => (i.id === installmentId ? updated : i)));
    } catch (err) {
      setBookingError(err.response?.data?.error?.message ?? "Failed to record payment");
    } finally {
      setBookingSaving(false);
    }
  }

  async function handleConfirmDispatch() {
    setBookingSaving(true);
    setBookingError(null);
    try {
      const updated = await confirmDispatch(booking.id, "Manager");
      setBooking(updated);
    } catch (err) {
      setBookingError(err.response?.data?.error?.message ?? "Failed to confirm dispatch");
    } finally {
      setBookingSaving(false);
    }
  }

  function reloadQuotations(dealId) {
    listQuotations({ dealId: dealId ?? deal?.id }).then(setQuotations).catch(() => {});
  }

  async function handleCreateQuotation(e) {
    e.preventDefault();
    setQuoteSaving(true);
    setQuoteError(null);
    try {
      const unitId = deal.units_of_interest[0] ?? null;
      await createQuotation({
        deal_id: deal.id, lead_id: leadId, unit_id: unitId,
        base_price: Number(quoteForm.basePrice),
        discount_pct: quoteForm.discountPct === "" ? 0 : Number(quoteForm.discountPct),
      });
      reloadQuotations(deal.id);
      reloadDeal();
    } catch (err) {
      setQuoteError(err.response?.data?.error?.message ?? "Failed to create quotation");
    } finally {
      setQuoteSaving(false);
    }
  }

  async function handleApproveQuotation(quotationId) {
    setQuoteSaving(true);
    setQuoteError(null);
    try {
      await approveQuotation(quotationId, "Manager");
      reloadQuotations();
    } catch (err) {
      setQuoteError(err.response?.data?.error?.message ?? "Failed to approve quotation");
    } finally {
      setQuoteSaving(false);
    }
  }

  async function handleDispatchQuotation(quotationId) {
    setQuoteSaving(true);
    setQuoteError(null);
    try {
      await dispatchQuotation(quotationId);
      reloadQuotations();
    } catch (err) {
      setQuoteError(err.response?.data?.error?.message ?? "Failed to dispatch quotation");
    } finally {
      setQuoteSaving(false);
    }
  }

  function reloadDeal() {
    listDeals({ leadId }).then((deals) => {
      const d = deals[0] ?? null;
      setDeal(d);
      setDealValueInput(d?.deal_value ?? "");
    }).catch(() => {});
  }

  function reloadSiteVisit() {
    listSiteVisits({ leadId }).then((visits) => setSiteVisit(visits[visits.length - 1] ?? null)).catch(() => {});
  }

  async function handleBookSiteVisit(e) {
    e.preventDefault();
    setVisitSaving(true);
    setVisitError(null);
    try {
      const unitId = deal.units_of_interest[0] ?? null;
      const visit = await bookSiteVisit({
        leadId, dealId: deal.id, unitId, scheduledAt: new Date(visitDateInput).toISOString(),
      });
      setSiteVisit(visit);
      reloadDeal();
    } catch (err) {
      setVisitError(err.response?.data?.error?.message ?? "Failed to book site visit");
    } finally {
      setVisitSaving(false);
    }
  }

  async function handleMarkAttendance(attended) {
    setVisitSaving(true);
    setVisitError(null);
    try {
      const updated = await markAttendance(siteVisit.id, attended);
      setSiteVisit(updated);
      reloadDeal();
    } catch (err) {
      setVisitError(err.response?.data?.error?.message ?? "Failed to update attendance");
    } finally {
      setVisitSaving(false);
    }
  }

  async function handleSaveDealValue(e) {
    e.preventDefault();
    setDealSaving(true);
    setDealError(null);
    try {
      const updated = await updateDealValue(deal.id, Number(dealValueInput));
      setDeal(updated);
    } catch (err) {
      setDealError(err.response?.data?.error?.message ?? "Failed to save deal value");
    } finally {
      setDealSaving(false);
    }
  }

  async function handleAdvanceDealStage(stage) {
    setDealSaving(true);
    setDealError(null);
    try {
      const updated = await updateDealStage(deal.id, { stage, actor: "Manual" });
      setDeal(updated);
    } catch (err) {
      setDealError(err.response?.data?.error?.message ?? "Failed to update deal stage");
    } finally {
      setDealSaving(false);
    }
  }

  function reloadCallRecords() {
    getCallRecords(leadId).then(setCallRecords).catch(() => {});
  }

  function reloadAuditLog() {
    getAuditLog({ leadId }).then(setAuditLog).catch(() => {});
  }

  function reloadMatches() {
    getMatches(leadId).then(setMatches).catch(() => {});
  }

  async function handleSavePreferences(e) {
    e.preventDefault();
    setPrefsSaving(true);
    setPrefsError(null);
    try {
      const updated = await updatePreferences(leadId, {
        budget_min: prefsForm.budgetMin === "" ? null : Number(prefsForm.budgetMin),
        budget_max: prefsForm.budgetMax === "" ? null : Number(prefsForm.budgetMax),
        configuration_preference: prefsForm.configuration || null,
        location_preference: prefsForm.location || null,
      });
      setLead(updated);
      reloadMatches();
    } catch (err) {
      setPrefsError(err.response?.data?.error?.message ?? "Failed to save preferences");
    } finally {
      setPrefsSaving(false);
    }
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
      reloadMatches();
      reloadDeal();
    } catch (err) {
      setAgentError(err.response?.data?.error?.message ?? "Failed to run Qualification Agent");
    } finally {
      setAgentRunning(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    Promise.all([getLead(leadId), getPreLeads(leadId), getAuditLog({ leadId }), getCallRecords(leadId), getMatches(leadId), listDeals({ leadId }), listSiteVisits({ leadId })])
      .then(([leadData, preLeadData, auditData, callRecordData, matchData, dealData, visitData]) => {
        if (cancelled) return;
        setLead(leadData);
        setPreLeads(preLeadData);
        setAuditLog(auditData);
        setCallRecords(callRecordData);
        setMatches(matchData);
        const d = dealData[0] ?? null;
        setDeal(d);
        setDealValueInput(d?.deal_value ?? "");
        setSiteVisit(visitData[visitData.length - 1] ?? null);
        setPrefsForm({
          budgetMin: leadData.customer_state.budget_min ?? "",
          budgetMax: leadData.customer_state.budget_max ?? "",
          configuration: leadData.customer_state.configuration_preference ?? "",
          location: leadData.customer_state.location_preference ?? "",
        });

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

  useEffect(() => {
    if (deal) {
      reloadQuotations(deal.id);
      reloadBooking(deal.id);
    }
  }, [deal?.id]);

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

        {deal && (
          <div className="col-span-2">
            <Card id="deal" title="Deal" icon="🤝" iconBg="bg-indigo-50 text-indigo-600">
              <p className="text-xs text-neutral mb-3">
                Created automatically when this Lead reached Qualified. Moving into Negotiation on a deal over
                ₹1 Cr is Governance-gated (FR-GOV-008) — the same rule already enforced for campaigns and calls.
              </p>
              <div className="flex items-center justify-between mb-3">
                <StatusBadge stage={deal.stage} />
                <form onSubmit={handleSaveDealValue} className="flex items-center gap-2">
                  <input
                    type="number" min="0" placeholder="Deal Value (₹)"
                    className="border rounded px-2 py-1 text-sm w-40"
                    value={dealValueInput}
                    onChange={(e) => setDealValueInput(e.target.value)}
                  />
                  <button type="submit" disabled={dealSaving} className="text-sm border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50">
                    Save
                  </button>
                </form>
              </div>

              {deal.units_of_interest.length > 0 && (
                <p className="text-sm text-neutral mb-3">
                  {deal.units_of_interest.length} unit{deal.units_of_interest.length === 1 ? "" : "s"} of interest
                  (from Property Matching)
                </p>
              )}

              {dealError && <p className="text-danger text-xs mb-3">{dealError}</p>}

              {deal.stage === "Qualified" && (
                <form onSubmit={handleBookSiteVisit} className="flex items-center gap-2 mb-3">
                  <input
                    type="datetime-local"
                    className="border rounded px-2 py-1.5 text-sm"
                    value={visitDateInput}
                    onChange={(e) => setVisitDateInput(e.target.value)}
                    required
                  />
                  <button type="submit" disabled={visitSaving || !visitDateInput} className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50">
                    {visitSaving ? "Booking..." : "Book Site Visit"}
                  </button>
                </form>
              )}

              {deal.stage === "SiteVisitScheduled" && siteVisit && (
                <div className="mb-3">
                  <p className="text-sm text-neutral mb-2">
                    Scheduled for {new Date(siteVisit.scheduled_at).toLocaleString()}
                  </p>
                  <div className="flex gap-2">
                    <button onClick={() => handleMarkAttendance(true)} disabled={visitSaving} className="text-sm bg-success text-white rounded px-3 py-1.5 disabled:opacity-50">
                      Mark Attended
                    </button>
                    <button onClick={() => handleMarkAttendance(false)} disabled={visitSaving} className="text-sm border border-gray-300 rounded px-3 py-1.5 text-gray-700 disabled:opacity-50">
                      Mark Not Attended
                    </button>
                  </div>
                </div>
              )}

              {visitError && <p className="text-danger text-xs mb-3">{visitError}</p>}

              {QUOTABLE_STAGES.has(deal.stage) && (
                <div className="mb-3 border-t border-gray-100 pt-3">
                  <p className="text-xs font-semibold text-neutral mb-2">Quotations</p>
                  {deal.units_of_interest.length === 0 ? (
                    <p className="text-xs text-neutral mb-2">
                      No unit of interest on this Deal yet — set Preferences below so Property Matching can attach one.
                    </p>
                  ) : (
                    <form onSubmit={handleCreateQuotation} className="flex items-center gap-2 mb-3">
                      <input
                        type="number" min="0" placeholder="Base Price (₹)"
                        className="border rounded px-2 py-1.5 text-sm w-36"
                        value={quoteForm.basePrice}
                        onChange={(e) => setQuoteForm((f) => ({ ...f, basePrice: e.target.value }))}
                        required
                      />
                      <input
                        type="number" min="0" max="100" placeholder="Discount %"
                        className="border rounded px-2 py-1.5 text-sm w-28"
                        value={quoteForm.discountPct}
                        onChange={(e) => setQuoteForm((f) => ({ ...f, discountPct: e.target.value }))}
                      />
                      <button type="submit" disabled={quoteSaving} className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50">
                        {quoteSaving ? "Creating..." : "Create Quotation"}
                      </button>
                    </form>
                  )}
                  {quoteError && <p className="text-danger text-xs mb-2">{quoteError}</p>}

                  {quotations.length > 0 && (
                    <ul className="divide-y divide-gray-100">
                      {quotations.map((q) => (
                        <li key={q.id} className="py-2 text-sm">
                          <div className="flex items-center justify-between">
                            <span>
                              v{q.version} · {formatCurrency(q.total_amount)}
                              {q.discount_pct > 0 && ` (${q.discount_pct}% off)`}
                            </span>
                            <span className="text-xs px-2 py-0.5 rounded-full bg-gray-100 text-gray-700">{q.status}</span>
                          </div>
                          <div className="flex items-center gap-2 mt-1">
                            {q.human_approval_required && !q.approved && (
                              <button onClick={() => handleApproveQuotation(q.id)} disabled={quoteSaving} className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50">
                                Approve Discount
                              </button>
                            )}
                            {q.status === "Draft" && (!q.human_approval_required || q.approved) && (
                              <button onClick={() => handleDispatchQuotation(q.id)} disabled={quoteSaving} className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50">
                                Dispatch
                              </button>
                            )}
                            {q.human_approval_required && !q.approved && (
                              <span className="text-xs text-warning">Awaiting manager approval (FR-GOV-007)</span>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {BOOKABLE_STAGES.has(deal.stage) && !booking && (
                <div className="mb-3 border-t border-gray-100 pt-3">
                  <p className="text-xs font-semibold text-neutral mb-2">Booking</p>
                  {deal.units_of_interest.length === 0 ? (
                    <p className="text-xs text-neutral">No unit of interest on this Deal yet.</p>
                  ) : (
                    <form onSubmit={handleCreateBooking} className="space-y-2">
                      <div className="flex items-center gap-2">
                        <select
                          className="border rounded px-2 py-1.5 text-sm"
                          value={bookingForm.paymentPlanType}
                          onChange={(e) => setBookingForm((f) => ({ ...f, paymentPlanType: e.target.value }))}
                        >
                          {PAYMENT_PLAN_TYPES.map((t) => (
                            <option key={t} value={t}>{t}</option>
                          ))}
                        </select>
                        <input
                          type="number" min="0" placeholder="Booking Amount Paid (₹)"
                          className="border rounded px-2 py-1.5 text-sm w-44"
                          value={bookingForm.bookingAmountPaid}
                          onChange={(e) => setBookingForm((f) => ({ ...f, bookingAmountPaid: e.target.value }))}
                          required
                        />
                      </div>
                      <div className="flex items-center gap-2">
                        <input
                          type="date"
                          className="border rounded px-2 py-1.5 text-sm"
                          value={bookingForm.installmentDueDate}
                          onChange={(e) => setBookingForm((f) => ({ ...f, installmentDueDate: e.target.value }))}
                        />
                        <input
                          type="number" min="0" placeholder="Balance Installment (₹, optional)"
                          className="border rounded px-2 py-1.5 text-sm w-48"
                          value={bookingForm.installmentAmount}
                          onChange={(e) => setBookingForm((f) => ({ ...f, installmentAmount: e.target.value }))}
                        />
                        <button type="submit" disabled={bookingSaving} className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50">
                          {bookingSaving ? "Creating..." : "Create Booking"}
                        </button>
                      </div>
                    </form>
                  )}
                </div>
              )}

              {booking && (
                <div className="mb-3 border-t border-gray-100 pt-3">
                  <div className="flex items-center justify-between mb-2">
                    <p className="text-xs font-semibold text-neutral">
                      Booking · {booking.payment_plan_type} · {formatCurrency(booking.booking_amount_paid)} paid
                    </p>
                    {booking.dispatch_confirmed_by ? (
                      <span className="text-xs text-success">Dispatch confirmed by {booking.dispatch_confirmed_by}</span>
                    ) : (
                      <button onClick={handleConfirmDispatch} disabled={bookingSaving} className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50">
                        Confirm Dispatch (FR-PAY-007)
                      </button>
                    )}
                  </div>
                  {paymentSchedule.length > 0 && (
                    <ul className="divide-y divide-gray-100">
                      {paymentSchedule.map((inst) => (
                        <li key={inst.id} className="py-2 text-sm flex items-center justify-between">
                          <span>
                            #{inst.installment_number} · {formatCurrency(inst.amount_due)} due {inst.due_date}
                            {inst.trigger_event && ` (${inst.trigger_event})`}
                          </span>
                          <div className="flex items-center gap-2">
                            {inst.is_overdue && <span className="text-xs text-danger">Overdue</span>}
                            <span className="text-xs px-2 py-0.5 rounded-full bg-gray-100 text-gray-700">{inst.status}</span>
                            {inst.status !== "Paid" && (
                              <button onClick={() => handleRecordPayment(inst.id)} disabled={bookingSaving} className="text-xs border border-gray-300 rounded px-2 py-1 text-gray-700 disabled:opacity-50">
                                Record Payment
                              </button>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {bookingError && <p className="text-danger text-xs mb-3">{bookingError}</p>}

              <div className="flex flex-wrap gap-2">
                {(ALLOWED_DEAL_STAGE_TRANSITIONS[deal.stage] ?? []).map((nextStage) => (
                  <button
                    key={nextStage}
                    onClick={() => handleAdvanceDealStage(nextStage)}
                    disabled={dealSaving}
                    className="text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50"
                  >
                    Move to {nextStage}
                  </button>
                ))}
                {(ALLOWED_DEAL_STAGE_TRANSITIONS[deal.stage] ?? []).length === 0 && (
                  <span className="text-xs text-neutral">This Deal is closed — no further transitions.</span>
                )}
              </div>
            </Card>
          </div>
        )}

        <div className="col-span-2">
          <Card title="Preferences & Property Matches" icon="🏠" iconBg="bg-teal-50 text-teal-600">
            <p className="text-xs text-neutral mb-3">
              Captured directly — not extracted from free text (no LLM provider configured yet). Feeds the Property
              Matching Agent, which ranks real inventory by configuration/budget/location fit.
            </p>
            <form onSubmit={handleSavePreferences} className="grid grid-cols-4 gap-2 mb-4">
              <input
                type="number" min="0" placeholder="Budget Min (₹)"
                className="border rounded px-2 py-1.5 text-sm"
                value={prefsForm.budgetMin}
                onChange={(e) => setPrefsForm((f) => ({ ...f, budgetMin: e.target.value }))}
              />
              <input
                type="number" min="0" placeholder="Budget Max (₹)"
                className="border rounded px-2 py-1.5 text-sm"
                value={prefsForm.budgetMax}
                onChange={(e) => setPrefsForm((f) => ({ ...f, budgetMax: e.target.value }))}
              />
              <select
                className="border rounded px-2 py-1.5 text-sm"
                value={prefsForm.configuration}
                onChange={(e) => setPrefsForm((f) => ({ ...f, configuration: e.target.value }))}
              >
                <option value="">Configuration</option>
                {CONFIGURATIONS.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
              <input
                placeholder="Preferred Location"
                className="border rounded px-2 py-1.5 text-sm"
                value={prefsForm.location}
                onChange={(e) => setPrefsForm((f) => ({ ...f, location: e.target.value }))}
              />
              <button
                type="submit"
                disabled={prefsSaving}
                className="col-span-4 text-sm bg-primary text-white rounded px-3 py-1.5 disabled:opacity-50 w-fit"
              >
                {prefsSaving ? "Saving..." : "Save Preferences"}
              </button>
            </form>
            {prefsError && <p className="text-danger text-xs mb-3">{prefsError}</p>}

            {matches.length === 0 ? (
              <p className="text-sm text-neutral">
                No matches yet — set at least one preference above, or run the Qualification Agent below.
              </p>
            ) : (
              <ul className="divide-y divide-gray-100">
                {matches.map((m) => (
                  <li key={m.unit_id} className="py-2.5 text-sm">
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-gray-900">
                        {m.project_name} · {m.configuration}
                      </span>
                      <span className="text-neutral">{formatCurrency(m.base_price)}</span>
                    </div>
                    <p className="text-xs text-neutral mt-0.5">{m.match_reasons.join(" · ")}</p>
                  </li>
                ))}
              </ul>
            )}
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
