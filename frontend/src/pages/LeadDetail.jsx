import { useEffect, useState } from "react";
import { Link, useLocation, useParams, useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Phone,
  Mail,
  MessageCircle,
  Globe,
  FileText,
  Footprints,
  Handshake,
  UserRound,
  Target,
  Bot,
  Building2,
  ShieldCheck,
  History,
  Sparkles,
  Check,
  X,
  Send,
  Receipt,
  BadgeIndianRupee,
  MapPin,
  CalendarDays,
  Inbox,
  AlertTriangle,
  Save,
  Play,
  ChevronRight,
  ArrowRight,
  Info,
  MoreHorizontal,
  Pencil,
  Wallet,
  Home,
  Route as RouteIcon,
} from "lucide-react";
import { Eraser, Trash2 } from "lucide-react";
import { callLeadAgain, changeLeadStage, eraseLead, getLead, getPreLeads, getScoreBreakdown, getStageHistory, updateConsent, updatePreferences, deleteLead } from "../api/leads";
import { getAuditLog } from "../api/governance";
import { getCampaign } from "../api/campaigns";
import { getCallRecords, getMatches, qualifyLeadManually, runQualificationAgent } from "../api/agentRuntime";
import { listDeals, updateDealValue } from "../api/deals";
import { acceptQuotation, approveQuotation, cancelQuotation, confirmQuotation, createQuotation, dispatchQuotation, listQuotations, prepareQuotation, quotationPdfUrl } from "../api/quotations";
import { bookManually, confirmDispatch, createBooking, getPaymentSchedule, listBookings, recordPayment } from "../api/bookings";
import { listUnits } from "../api/properties";
import { formatCurrency, formatRelativeTime, humanizeStage } from "../utils/format";
import StatusBadge from "../components/StatusBadge";
import AIConversationPanel from "../components/lead/AIConversationPanel";
import ScoreBreakdownPanel from "../components/lead/ScoreBreakdownPanel";
import NextActionPanel from "../components/lead/NextActionPanel";
import FollowUpPanel from "../components/lead/FollowUpPanel";
import OutboxPanel from "../components/lead/OutboxPanel";
import SiteVisitPanel from "../components/lead/SiteVisitPanel";
import PropertyCallNote from "../components/lead/PropertyCallNote";
import SelectedPropertyPanel from "../components/lead/SelectedPropertyPanel";
import JourneyTracker from "../components/lead/JourneyTracker";
import FixItPanel from "../components/lead/FixItPanel";
import EditContactDialog from "../components/lead/EditContactDialog";
import PdfPreview from "../components/ui/PdfPreview";
import BookingAgentPanel from "../components/lead/BookingAgentPanel";
import DecisionBadge from "../components/DecisionBadge";
import PageHeader from "../components/ui/PageHeader";
import Avatar from "../components/ui/Avatar";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import { ErrorState, InlineError, Skeleton } from "../components/ui/States";
import { StatusRing } from "../components/dashboard/GovernanceHealth";
import { EASE } from "../components/animations/motion";
import { BOOKABLE_STAGES, MANUAL_MOVES, MOVE_LABELS, QUALIFIABLE_STAGES, QUOTABLE_STAGES, STAGE_PATH, scoresUnlocked } from "../config/leadStages";

const CONFIGURATIONS = ["1BHK", "2BHK", "3BHK", "Villa", "Studio"];
const PAYMENT_PLAN_TYPES = ["DownPayment", "CLP", "Flexi"];

// Stage lists and the manual moves offered on this page come from the shared
// lifecycle definition (config/leadStages.js). The backend remains the source
// of truth and re-validates every move; the UI only ever offers moves that
// don't have a real flow of their own (booking a visit, attendance, creating
// a quotation or booking, a qualification call).

// What happened to the "you're qualified" email (backend/app/services/agent_runtime/qualified_email.py).
const QUALIFY_EMAIL_NOTES = {
  sent_matches: "Qualified. The matched properties were emailed to the lead.",
  sent_thanks: "Qualified. A thank-you email was sent; the properties follow once inventory matches.",
  "skipped:already_sent": "Qualified. The lead had already been sent this email.",
  "skipped:no_email": "Qualified, but this lead has no email address, so no email was sent.",
  blocked: "Qualified, but the email was blocked — see “Messages sent” for the reason (usually no email consent).",
  failed: "Qualified, but the email provider failed — see “Messages sent”.",
};

const CALL_OUTCOME_LABELS = {
  mock_qualification_completed: "Qualification Call Initiated",
  in_progress: "Call in progress",
  blocked_by_governance: "Blocked by Governance",
  escalated_by_governance: "Escalated by Governance",
  completed: "Call completed",
  caller_disconnected: "Caller hung up",
  agent_error: "Agent error",
  transfer_requested: "Asked for a person",
  failed: "Call failed",
};

// Property Matching's fit score: configuration 2 + budget 2 + location 1
// (backend/app/services/agent_runtime/matching.py) — shown as % of 5.
const MAX_MATCH_SCORE = 5;

// Lead Detail — UIUX_Design_V1.md §4.2. Shows Customer State, Attribution,
// Pre-Lead contact history (Database_Design_V1.md §4.3), the Deal lifecycle,
// property matches, the Qualification Agent and governance events
// concerning this lead — all of which are real today.
const CHANNEL_ICON = {
  portal: { icon: Globe, cls: "bg-success/10 text-success" },
  webform: { icon: FileText, cls: "bg-primary/10 text-primary" },
  instant_form: { icon: Sparkles, cls: "bg-info/10 text-info" },
  call: { icon: Phone, cls: "bg-info/10 text-info" },
  whatsapp: { icon: MessageCircle, cls: "bg-success/10 text-success" },
  walkin: { icon: Footprints, cls: "bg-warning/10 text-warning" },
  cp_referral: { icon: Handshake, cls: "bg-info/10 text-info" },
};

const DISPOSITION_STYLES = {
  first_contact: "pill-success",
  repeat_contact: "pill-primary",
  reengagement: "pill-warning",
};

const DISPOSITION_LABELS = {
  first_contact: "First Contact",
  repeat_contact: "Repeat Contact",
  reengagement: "Re-engagement",
};

export default function LeadDetail() {
  const { leadId } = useParams();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const [lead, setLead] = useState(null);
  const [calling, setCalling] = useState(false);
  const [callNote, setCallNote] = useState(null); // { ok, text } — what happened to the last "Call again"
  const [qualifyNote, setQualifyNote] = useState(null); // what happened after "Qualify manually", incl. the email

  async function handleCallAgain() {
    setCalling(true);
    setCallNote(null);
    try {
      const placed = await callLeadAgain(leadId);
      setCallNote({ ok: true, text: `Calling ${lead.name} now (call …${placed.call_sid.slice(-6)}). If they don't pick up, it will show in the Inbox.` });
      getLead(leadId).then(setLead).catch(() => {}); // a new lead moves to Contact Attempted on the lead map
    } catch (err) {
      // api/client.js unwraps FastAPI's {detail: {...}}, so the message sits at data.error.message
      setCallNote({ ok: false, text: err.response?.data?.error?.message ?? "Couldn't place the call." });
    } finally {
      setCalling(false);
    }
  }

  // Asked with the app's own dialog (not window.confirm, which embedded browsers can block without a word).
  const [pendingDanger, setPendingDanger] = useState(null); // "erase" | "delete" | "qualify" | "book" | "call"
  const [contactOpen, setContactOpen] = useState(false); // the "fix contact details" dialog
  const [dangerBusy, setDangerBusy] = useState(false);

  async function runDanger() {
    if (pendingDanger === "call") {
      setPendingDanger(null);
      return handleCallAgain();
    }
    if (pendingDanger === "qualify" || pendingDanger === "book") {
      const kind = pendingDanger;
      setPendingDanger(null);
      return kind === "qualify" ? doQualifyManually() : doBookManually();
    }
    setDangerBusy(true);
    try {
      if (pendingDanger === "erase") {
        await eraseLead(leadId);
        setLead(await getLead(leadId));
        setCallNote({ ok: true, text: "Personal data erased. Consent is withdrawn on every channel." });
      } else {
        await deleteLead(leadId);
        navigate("/leads");
        return;
      }
    } catch (err) {
      setCallNote({
        ok: false,
        text: err.response?.data?.error?.message ?? (pendingDanger === "erase" ? "Couldn't erase the data." : "Couldn't delete the lead."),
      });
    } finally {
      setDangerBusy(false);
      setPendingDanger(null);
    }
  }
  const handleEraseLead = () => setPendingDanger("erase");
  const handleDeleteLead = () => setPendingDanger("delete");
  const [preLeads, setPreLeads] = useState([]);
  const [auditLog, setAuditLog] = useState([]);
  const [originalCampaign, setOriginalCampaign] = useState(null);
  const [latestCampaign, setLatestCampaign] = useState(null);
  const [campaignNames, setCampaignNames] = useState({});
  const [error, setError] = useState(null);
  const [callRecords, setCallRecords] = useState([]);
  const [stageHistory, setStageHistory] = useState([]); // the stages this lead has been through, for the stepper
  const [consentUpdating, setConsentUpdating] = useState(null);
  const [agentRunning, setAgentRunning] = useState(false);
  const [aiReloadKey, setAiReloadKey] = useState(0);
  const [followUpKey, setFollowUpKey] = useState(0);
  const [agentError, setAgentError] = useState(null);
  const [matches, setMatches] = useState([]);
  const [prefsForm, setPrefsForm] = useState({ budgetMin: "", budgetMax: "", configuration: "", location: "" });
  const [prefsSaving, setPrefsSaving] = useState(false);
  const [prefsEditing, setPrefsEditing] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false); // the "⋯" menu holding Erase data and Delete
  const [prefsError, setPrefsError] = useState(null);
  const [deal, setDeal] = useState(null);
  const [dealValueInput, setDealValueInput] = useState("");
  const [dealSaving, setDealSaving] = useState(false);
  const [dealError, setDealError] = useState(null);
  const [quotations, setQuotations] = useState([]);
  const [quoteForm, setQuoteForm] = useState({ basePrice: "", discountPct: "" });
  const [quoteNote, setQuoteNote] = useState(null);
  const [pdfPreview, setPdfPreview] = useState(null); // the quotation whose PDF is open
  const [prepUnitId, setPrepUnitId] = useState("");
  const [prepDiscount, setPrepDiscount] = useState("");
  const [unitLabels, setUnitLabels] = useState({}); // unit id → "Project · Tower A · 301 · 2BHK · ₹75,00,000"
  const [quoteSaving, setQuoteSaving] = useState(false);
  const [quoteError, setQuoteError] = useState(null);
  const [booking, setBooking] = useState(null);
  const [paymentSchedule, setPaymentSchedule] = useState([]);
  const [bookingForm, setBookingForm] = useState({ paymentPlanType: "DownPayment", bookingAmountPaid: "", installmentDueDate: "", installmentAmount: "" });
  const [bookingSaving, setBookingSaving] = useState(false);
  const [bookingError, setBookingError] = useState(null);
  const [manualUnits, setManualUnits] = useState([]);
  const [manualUnitId, setManualUnitId] = useState("");

  function reloadBooking(dealId) {
    listBookings({ dealId: dealId ?? deal?.id }).then((bookings) => {
      const b = bookings[0] ?? null;
      setBooking(b);
      if (b) getPaymentSchedule(b.id).then(setPaymentSchedule).catch(() => {});
      else setPaymentSchedule([]);
    }).catch(() => {});
  }

  function handleBookManually(e) {
    e.preventDefault();
    setPendingDanger("book");
  }

  async function doBookManually() {
    setBookingSaving(true);
    setBookingError(null);
    try {
      const installments = bookingForm.installmentDueDate && bookingForm.installmentAmount
        ? [{ due_date: bookingForm.installmentDueDate, amount_due: Number(bookingForm.installmentAmount) }]
        : [];
      await bookManually({
        deal_id: deal.id, lead_id: leadId, unit_id: manualUnitId,
        payment_plan_type: bookingForm.paymentPlanType,
        booking_amount_paid: Number(bookingForm.bookingAmountPaid),
        installments,
      });
      setLead(await getLead(leadId));
      reloadBooking(deal.id);
      reloadDeal();
      reloadAuditLog();
    } catch (err) {
      setBookingError(err.response?.data?.error?.message ?? "Failed to book");
    } finally {
      setBookingSaving(false);
    }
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

  // Prepare the quotation from the unit's price and send it (or leave a draft) — the manual twin of the agent.
  async function handlePrepareQuotation(sendNow) {
    setQuoteSaving(true);
    setQuoteError(null);
    setQuoteNote(null);
    try {
      const unitId = prepUnitId || deal.units_of_interest[0] || null;
      const out = await prepareQuotation({ leadId, unitId, discountPct: prepDiscount === "" ? 0 : Number(prepDiscount), sendNow });
      setQuoteNote({
        delivered: "Quotation sent to the lead with the PDF attached.",
        held: "Confirmed — but this is a deal over ₹1 Cr, so a manager must approve before it reaches the lead (see the Inbox).",
        undelivered: "Quotation created, but it could not be delivered to the lead — see Messages sent.",
        drafted: "Draft saved — check the PDF below, then confirm to send it.",
      }[out.result] ?? "Done.");
      reloadQuotations(deal.id);
      reloadDeal();
      setFollowUpKey((k) => k + 1);
    } catch (err) {
      setQuoteError(err.response?.data?.error?.message ?? "Couldn't prepare the quotation.");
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
      reloadDeal();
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
      reloadDeal();
    } catch (err) {
      setQuoteError(err.response?.data?.error?.message ?? "Failed to dispatch quotation");
    } finally {
      setQuoteSaving(false);
    }
  }

  // The agent drafted a quotation and a person decides: confirm sends it to the
  // lead (WhatsApp + email) automatically; cancel hands the deal back to people.
  async function handleDecideDraft(quotationId, confirm) {
    setQuoteSaving(true);
    setQuoteError(null);
    try {
      await (confirm ? confirmQuotation(quotationId) : cancelQuotation(quotationId));
      reloadQuotations();
      reloadDeal();
      setFollowUpKey((k) => k + 1);
    } catch (err) {
      setQuoteError(err.response?.data?.error?.message ?? "That didn't work. Please try again.");
    } finally {
      setQuoteSaving(false);
    }
  }

  // The buyer approved the quotation we sent — the deal moves to Quotation
  // Approved, which unlocks booking.
  async function handleAcceptQuotation(quotationId) {
    setQuoteSaving(true);
    setQuoteError(null);
    try {
      await acceptQuotation(quotationId);
      reloadQuotations();
      reloadDeal();
    } catch (err) {
      setQuoteError(err.response?.data?.error?.message ?? "Failed to record the buyer's approval");
    } finally {
      setQuoteSaving(false);
    }
  }

  // A deal change is a lead stage change ("Deal.stage mirrors the lead's"),
  // so the lead is refreshed alongside it — otherwise the stage shown in the
  // header would lag behind what just happened.
  function reloadDeal() {
    listDeals({ leadId }).then((deals) => {
      const d = deals[0] ?? null;
      setDeal(d);
      setDealValueInput(d?.deal_value ?? "");
    }).catch(() => {});
    getLead(leadId).then(setLead).catch(() => {});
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

  // Manual lifecycle move. The backend routes it through the open deal when
  // there is one, so the deal and the lead can't disagree.
  async function handleAdvanceDealStage(stage) {
    setDealSaving(true);
    setDealError(null);
    try {
      setLead(await changeLeadStage(leadId, stage));
      reloadDeal();
      reloadMatches();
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
      setPrefsEditing(false);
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

  async function handleNextActionRan(res) {
    setLead(await getLead(leadId));
    reloadAuditLog();
    reloadMatches();
    reloadDeal();
    setFollowUpKey((k) => k + 1);
    if (res.conversation_id) {
      // The orchestrator opened a conversation — show it and take the person to it.
      setAiReloadKey((k) => k + 1);
      document.getElementById("ai-conversation")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  async function handleConversationFinished() {
    setLead(await getLead(leadId));
    reloadAuditLog();
    reloadMatches();
    reloadDeal();
  }

  const handleQualifyManually = () => setPendingDanger("qualify");

  async function doQualifyManually() {
    setAgentRunning(true);
    setAgentError(null);
    setQualifyNote(null);
    try {
      const done = await qualifyLeadManually(leadId);
      setQualifyNote(QUALIFY_EMAIL_NOTES[done.email] ?? "Qualified.");
      setLead(await getLead(leadId));
      reloadAuditLog();
      reloadMatches();
      reloadDeal();
    } catch (err) {
      setAgentError(err.response?.data?.error?.message ?? "Couldn't qualify the lead.");
    } finally {
      setAgentRunning(false);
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

  // A person can book any open deal by hand (the form with a unit picker below). The normal booking
  // form already covers an approved quotation that has a unit, so the manual one is for everything else.
  const manualBookable =
    !!deal && !booking && !["Booked", "Won", "Lost"].includes(deal.stage) &&
    (!BOOKABLE_STAGES.has(deal.stage) || deal.units_of_interest.length === 0);

  useEffect(() => {
    if (!deal || !QUOTABLE_STAGES.has(deal.stage)) return;
    listUnits()
      .then((all) =>
        setUnitLabels(Object.fromEntries(all.map((u) => [u.id, `${u.project_name} · ${u.tower ? `Tower ${u.tower} · ` : ""}Unit ${u.unit_number} · ${u.configuration} · ${formatCurrency(u.base_price)}`]))),
      )
      .catch(() => {});
  }, [deal?.id, deal?.stage]);

  useEffect(() => {
    if (!manualBookable) return;
    listUnits({ availabilityStatus: "Available" }).then(setManualUnits).catch(() => {});
  }, [manualBookable]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getLead(leadId), getPreLeads(leadId), getAuditLog({ leadId }), getCallRecords(leadId), getMatches(leadId), listDeals({ leadId })])
      .then(([leadData, preLeadData, auditData, callRecordData, matchData, dealData]) => {
        if (cancelled) return;
        setLead(leadData);
        setPreLeads(preLeadData);
        setAuditLog(auditData);
        setCallRecords(callRecordData);
        setMatches(matchData);
        const d = dealData[0] ?? null;
        setDeal(d);
        setDealValueInput(d?.deal_value ?? "");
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

  // Live: calls end, emails go out and visits get booked on the server without anyone pressing anything here, so the
  // stage bar, the deal and the pipeline below follow along. Only while the tab is in view; only changed data re-renders.
  useEffect(() => {
    const timer = setInterval(() => {
      if (document.hidden) return;
      getLead(leadId)
        .then((fresh) => setLead((prev) => (prev && prev.updated_at === fresh.updated_at && prev.customer_state?.stage === fresh.customer_state?.stage ? prev : fresh)))
        .catch(() => {});
      listDeals({ leadId })
        .then((deals) => {
          const next = deals[0] ?? null;
          setDeal((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
        })
        .catch(() => {});
    }, LIVE_REFRESH_MS);
    return () => clearInterval(timer);
  }, [leadId]);

  useEffect(() => {
    getStageHistory(leadId).then(setStageHistory).catch(() => {});
  }, [leadId, lead?.customer_state?.stage]);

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


  const [pendingTransition, setPendingTransition] = useState(null);
  const [tab, setTab] = useState(() => (TABS.some((t) => t.key === window.location.hash.slice(1)) ? window.location.hash.slice(1) : "pipeline"));
  // Jump to a section (a "Fix it" button or the score ring): open the tab it lives on, then scroll to it.
  function goTo(selector) {
    const wanted = ANCHOR_TAB[selector.replace("#", "")];
    if (wanted) setTab(wanted);
    setTimeout(() => document.querySelector(selector)?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
  }

  if (error) {
    return (
      <div className="page">
        <PageHeader breadcrumbs={[{ label: "Leads", to: "/leads" }, { label: "Lead" }]} title="Lead" />
        <ErrorState title="Unable to load this lead" description="It may have been removed, or the API is unavailable." />
      </div>
    );
  }
  if (!lead) return <LeadDetailSkeleton />;

  const stage = lead.customer_state.stage;

  return (
    <div className="page">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-xs text-neutral mb-4">
        <Link to="/leads" className="hover:text-gray-900 transition-colors">
          Leads
        </Link>
        <ChevronRight size={12} className="text-gray-400" />
        <span className="text-gray-700 truncate">{lead.name}</span>
      </nav>

      {/* Hero */}
      <motion.section
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: EASE }}
        className="relative card overflow-hidden mb-5"
      >
        <div className="absolute -top-24 -right-16 w-72 h-72 rounded-full bg-gradient-to-br from-primary/15 to-info/15 blur-3xl" aria-hidden="true" />
        <div className="relative p-5 sm:p-6 flex flex-col lg:flex-row lg:items-center gap-6">
          <div className="flex items-center gap-4 flex-1 min-w-0">
            <Avatar name={lead.name} size={60} />
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl sm:text-[28px] font-semibold tracking-tight text-gray-900 truncate">{lead.name}</h1>
                <StatusBadge stage={stage} />
                {lead.deduplicated && <span className="pill-violet">Deduplicated</span>}
                {deal?.stalled_since && <span className="pill-warning" title="No activity for a week">Stalled {formatRelativeTime(deal.stalled_since)}</span>}
              </div>
              <p className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-neutral">
                <span className="flex items-center gap-1.5 tabular-nums">
                  <Phone size={13} /> {lead.phone}
                </span>
                {lead.email ? (
                  <span className="flex items-center gap-1.5 truncate">
                    <Mail size={13} /> {lead.email}
                  </span>
                ) : (
                  <span className="pill-warning" title="Nothing can be emailed to this lead until an address is added">No email</span>
                )}
                <button type="button" onClick={() => setContactOpen(true)} className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
                  <Pencil size={12} /> Fix contact
                </button>
                <span className="flex items-center gap-1.5">
                  <CalendarDays size={13} /> Created {formatRelativeTime(lead.created_at)}
                </span>
              </p>
              {callNote && (
                <p role="status" className={`mt-2 text-xs ${callNote.ok ? "text-success" : "text-danger"}`}>{callNote.text}</p>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-4 lg:gap-6 shrink-0">
            <button onClick={() => setPendingDanger("call")} disabled={calling} aria-label="Call again" className="btn-primary gap-1.5 py-1.5 px-3 disabled:opacity-60">
              <Phone size={14} /> <span className="hidden sm:inline">{calling ? "Calling…" : "Call again"}</span>
            </button>
            <div className="relative">
              <button
                onClick={() => setMoreOpen((o) => !o)}
                onBlur={() => setTimeout(() => setMoreOpen(false), 150)}
                aria-label="More actions"
                aria-haspopup="menu"
                aria-expanded={moreOpen}
                className="btn-secondary py-1.5 px-2.5"
              >
                <MoreHorizontal size={16} />
              </button>
              {moreOpen && (
                <div role="menu" className="absolute right-0 mt-1 w-56 card p-1 z-20 shadow-lift">
                  <button role="menuitem" onClick={handleEraseLead} className="w-full flex items-center gap-2 px-3 py-2 text-sm text-left rounded-lg hover:bg-gray-100" title="Data-erasure request: anonymise this lead's personal data">
                    <Eraser size={14} /> Erase personal data
                  </button>
                  <button role="menuitem" onClick={handleDeleteLead} className="w-full flex items-center gap-2 px-3 py-2 text-sm text-left rounded-lg text-danger hover:bg-gray-100">
                    <Trash2 size={14} /> Delete lead
                  </button>
                </div>
              )}
            </div>
            <div className="w-px h-12 bg-gray-200 hidden sm:block" />
            {scoresUnlocked(stage) ? (
              <>
                <a href="#score-breakdown" onClick={(e) => { e.preventDefault(); goTo("#score-breakdown"); }} className="flex items-center gap-3" title="See how this score is built">
                  <StatusRing value={(lead.lead_score ?? 0) / 100} size={72} stroke={7} label={lead.lead_score ?? 0} />
                  <div>
                    <p className="text-xs text-neutral">Lead score</p>
                    <p className="text-sm font-medium text-gray-900">out of 100</p>
                  </div>
                </a>
                <div className="w-px h-12 bg-gray-200" />
                <div>
                  <p className="text-xs text-neutral">Win probability</p>
                  <p className="text-2xl font-semibold text-gray-900 tabular-nums">{lead.win_probability != null ? `${lead.win_probability}%` : "—"}</p>
                </div>
              </>
            ) : (
              <div className="max-w-[200px]">
                <p className="text-sm font-medium text-gray-900">Not scored yet</p>
                <p className="text-xs text-neutral">Score and win probability appear after the first contact.</p>
              </div>
            )}
          </div>
        </div>
        <StageStepper stage={stage} history={stageHistory} />
        <StageActions
          stage={stage}
          resumeTo={deal?.stage === "Nurturing" ? "Qualified" : "Contacted"}
          busy={dealSaving}
          error={dealError}
          onMove={handleAdvanceDealStage}
          onAskLost={() => setPendingTransition("Lost")}
        />
      </motion.section>

      <FixItPanel
        leadId={leadId}
        refreshKey={`${stage}|${deal?.stage}|${deal?.confirmed_unit_id}|${lead.updated_at}|${followUpKey}|${aiReloadKey}`}
        onOpenContact={() => setContactOpen(true)}
        onAnchor={goTo}
        onChanged={async () => {
          setLead(await getLead(leadId));
          reloadDeal();
          reloadAuditLog();
          setFollowUpKey((k) => k + 1);
          setAiReloadKey((k) => k + 1);
        }}
      />

      <Panel id="journey" icon={RouteIcon} title="Pipeline" subtitle="Where this lead is, and the button for each step. Every send and call asks first.">
        <JourneyTracker
          leadId={leadId}
          leadName={lead.name}
          leadEmail={lead.email}
          refreshKey={`${stage}|${deal?.stage}|${deal?.confirmed_unit_id}|${lead.updated_at}|${followUpKey}|${aiReloadKey}`}
          onChanged={() => {
            getLead(leadId).then(setLead).catch(() => {});
            reloadDeal();
            setFollowUpKey((k) => k + 1);
          }}
        />
      </Panel>


      <div role="tablist" aria-label="Lead sections" className="flex flex-wrap gap-1 border-b border-gray-200 mb-5">
        {TABS.map((t) => (
          <button key={t.key} role="tab" type="button" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={`px-4 py-2.5 text-sm font-medium -mb-px border-b-2 transition-colors ${tab === t.key ? "border-primary text-primary" : "border-transparent text-neutral hover:text-gray-900"}`}>
            {t.label}
          </button>
        ))}
      </div>

      {tab === "pipeline" && (
        <div className="space-y-5">
          <Panel id="matches" icon={Building2} title="Matched properties" subtitle="Real inventory ranked by how well it fits the preferences">
            {matches.length === 0 ? (
              <div className="mt-4 rounded-xl border border-dashed border-gray-200 p-6 text-center text-sm text-neutral">
                No matches yet — set at least one preference above, or start an AI conversation below.
              </div>
            ) : (
              <div className="mt-4 grid sm:grid-cols-2 xl:grid-cols-3 gap-3">
                {matches.map((m, i) => (
                  <MatchCard key={m.unit_id} m={m} index={i} chosen={deal?.confirmed_unit_id === m.unit_id} />
                ))}
              </div>
            )}
          </Panel>

          {deal && (
            <Panel
              id="selected-property" icon={Home}
              title={deal.confirmed_unit_id ? "Selected property" : "Waiting for the confirmation call to select the property"}
              subtitle={deal.confirmed_unit_id ? "The unit this lead is going forward with — the site visit, quotation and booking all use it" : "The agent calls, asks which of the matched homes they want and when to visit. Use Ring now in the pipeline above, or choose for them below."}
            >
              <SelectedPropertyPanel
                deal={deal}
                refreshKey={`${deal.stage}|${deal.confirmed_unit_id}|${deal.units_of_interest.join(",")}`}
                onChanged={() => {
                  reloadDeal();
                  reloadMatches();
                  reloadQuotations(deal.id);
                  setFollowUpKey((k) => k + 1);
                }}
              />
            </Panel>
          )}

          <div className="grid lg:grid-cols-2 gap-5 items-start">
            <Panel id="next-action" icon={ArrowRight} title="Next action" subtitle="Chosen from this lead's stage and facts; Governance checked first">
              <NextActionPanel
                leadId={leadId}
                refreshKey={`${stage}|${deal?.stage}|${deal?.units_of_interest?.length ?? 0}|${matches.length}|${lead.consent?.call?.granted}|${aiReloadKey}|${followUpKey}`}
                onRan={handleNextActionRan}
              />
            </Panel>

            <Panel id="preferences" icon={UserRound} title="Preferences" subtitle="What the lead wants — filled in by the AI conversation, or by hand here">
              {!prefsEditing && (
                <>
                  <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                    <PrefTile icon={Wallet} label="Budget" value={formatBudgetRange(lead.customer_state.budget_min, lead.customer_state.budget_max)} />
                    <PrefTile icon={Home} label="Configuration" value={lead.customer_state.configuration_preference} />
                    <PrefTile icon={MapPin} label="Location" value={lead.customer_state.location_preference} />
                  </div>
                  <div className="mt-3 flex items-center justify-between gap-3">
                    <p className="text-[11px] text-neutral">Updated automatically when an AI conversation captures them.</p>
                    <button type="button" onClick={() => setPrefsEditing(true)} className="btn-secondary btn-sm shrink-0">
                      <Pencil size={13} /> Edit
                    </button>
                  </div>
                </>
              )}
              {prefsEditing && <form onSubmit={handleSavePreferences} className="grid grid-cols-2 md:grid-cols-4 gap-2 mb-2">
                <input
                  type="number"
                  min="0"
                  placeholder="Budget min (₹)"
                  aria-label="Budget minimum"
                  className="field !h-9"
                  value={prefsForm.budgetMin}
                  onChange={(e) => setPrefsForm((f) => ({ ...f, budgetMin: e.target.value }))}
                />
                <input
                  type="number"
                  min="0"
                  placeholder="Budget max (₹)"
                  aria-label="Budget maximum"
                  className="field !h-9"
                  value={prefsForm.budgetMax}
                  onChange={(e) => setPrefsForm((f) => ({ ...f, budgetMax: e.target.value }))}
                />
                <select
                  aria-label="Configuration"
                  className="field !h-9"
                  value={prefsForm.configuration}
                  onChange={(e) => setPrefsForm((f) => ({ ...f, configuration: e.target.value }))}
                >
                  <option value="">Configuration</option>
                  {CONFIGURATIONS.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
                <input
                  placeholder="Preferred location"
                  aria-label="Preferred location"
                  className="field !h-9"
                  value={prefsForm.location}
                  onChange={(e) => setPrefsForm((f) => ({ ...f, location: e.target.value }))}
                />
                <div className="col-span-2 md:col-span-4 flex items-center justify-end gap-2">
                  <button type="button" onClick={() => setPrefsEditing(false)} className="btn-ghost btn-sm shrink-0">Cancel</button>
                  <button type="submit" disabled={prefsSaving} className="btn-primary btn-sm shrink-0">
                    {prefsSaving ? "Saving…" : "Save preferences"}
                  </button>
                </div>
              </form>}
              {prefsError && <div className="mb-3"><InlineError>{prefsError}</InlineError></div>}
            </Panel>
          </div>
        </div>
      )}
      {tab === "conversation" && (
        <div className="space-y-5">
            <Panel id="ai-conversation" icon={MessageCircle} title="AI conversation & communication timeline" subtitle="Aarav qualifies the lead in a live chat — preferences are extracted and the stage moves on the outcome. Governance runs first.">
              <AIConversationPanel
                leadId={leadId}
                eligible={QUALIFIABLE_STAGES.has(stage)}
                ineligibleReason={`Not eligible — stage is ${humanizeStage(stage)}.`}
                onFinished={handleConversationFinished}
                reloadKey={aiReloadKey}
              />
            </Panel>

            <Panel id="follow-up" icon={Send} title="Follow-ups" subtitle="Re-engaging Nurturing leads on a cadence, on agreed channels">
              <FollowUpPanel
                leadId={leadId}
                refreshKey={followUpKey}
                onChanged={async () => {
                  setLead(await getLead(leadId));
                  reloadAuditLog();
                  reloadDeal();
                  setFollowUpKey((k) => k + 1);
                }}
              />
            </Panel>

            <Panel icon={Bot} title="Qualification Agent" subtitle="Governance (DNC, calling hours, consent) is checked before every run">
              <div className="flex flex-wrap items-center gap-3 mb-4">
                <button onClick={handleRunQualificationAgent} disabled={agentRunning || !QUALIFIABLE_STAGES.has(stage)} className="btn-primary btn-shine">
                  {agentRunning ? (
                    <>
                      <span className="w-3.5 h-3.5 rounded-full border-2 border-white/40 border-t-white animate-spin" /> Running…
                    </>
                  ) : (
                    <>
                      <Play size={14} /> Run Qualification Agent
                    </>
                  )}
                </button>
                <button
                  onClick={handleQualifyManually}
                  disabled={agentRunning || !QUALIFIABLE_STAGES.has(stage)}
                  title="You have spoken to this lead and confirm they are qualified. No call is placed."
                  className="btn-secondary"
                >
                  <Check size={14} /> Qualify manually
                </button>
                {!QUALIFIABLE_STAGES.has(stage) && <span className="text-xs text-neutral">Not eligible — stage is {humanizeStage(stage)}.</span>}
              </div>
              {agentError && <div className="mb-3"><InlineError>{agentError}</InlineError></div>}
              {qualifyNote && (
                <p role="status" className={`mb-3 text-xs ${qualifyNote.includes("but") ? "text-warning" : "text-success"}`}>{qualifyNote}</p>
              )}

              {callRecords.length === 0 ? (
                <p className="text-sm text-neutral">No qualification calls run yet.</p>
              ) : (
                <ul className="divide-y divide-gray-100 -mx-1">
                  {callRecords.map((rec) => (
                    <li key={rec.id} className="px-1 py-3 text-sm">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="flex items-center gap-2 text-gray-900">
                          <Sparkles size={14} className="text-info" />
                          {CALL_OUTCOME_LABELS[rec.outcome] ?? rec.outcome}
                          {rec.duration_seconds ? <span className="text-xs text-neutral">{Math.max(1, Math.round(rec.duration_seconds))}s</span> : null}
                        </span>
                        <div className="flex items-center gap-3">
                          <DecisionBadge decision={rec.governance_decision} />
                          <span className="text-xs text-neutral">{new Date(rec.created_at).toLocaleString()}</span>
                        </div>
                      </div>
                      {rec.transcript?.length > 0 && (
                        <details className="mt-2 rounded-lg border border-gray-200">
                          <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-primary">Transcript ({rec.transcript.length} turns)</summary>
                          <ul className="space-y-1.5 px-3 pb-3 pt-1 text-xs">
                            {rec.transcript.map((t, i) => (
                              <li key={i} className="flex gap-2">
                                <span className={`shrink-0 font-semibold ${t.role === "assistant" ? "text-primary" : "text-gray-700"}`}>
                                  {t.role === "assistant" ? "Agent" : "Lead"}
                                </span>
                                <span className="text-gray-800">{t.text}</span>
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
        </div>
      )}
      {tab === "visit" && (
        <div className="space-y-5">
          {!deal && (
            <div className="card p-6 text-sm text-neutral">The visit, quotation and booking appear here once the lead is Qualified and a deal is created.</div>
          )}
            {deal && (
              <Panel id="site-visit" icon={MapPin} title="Site visit" subtitle="Offers the lead time slots, then records how the visit went">
                <PropertyCallNote leadId={leadId} refreshKey={`${stage}|${deal.stage}|${lead.updated_at}`} />
                <SiteVisitPanel
                  leadId={leadId}
                  dealId={deal.id}
                  dealStage={deal.stage}
                  dealUnitIds={deal.units_of_interest ?? []}
                  refreshKey={`${stage}|${deal.stage}|${followUpKey}|${aiReloadKey}|${lead.updated_at}`}
                  onChanged={async () => {
                    setLead(await getLead(leadId));
                    reloadDeal();
                    reloadAuditLog();
                    setFollowUpKey((k) => k + 1);
                  }}
                />
              </Panel>
            )}

            {deal && (
              <Panel id="booking-agent" icon={BadgeIndianRupee} title="Booking" subtitle="Booking form after quotation approval; you confirm, reminders follow">
                <BookingAgentPanel
                  leadId={leadId}
                  stage={stage}
                  refreshKey={`${stage}|${deal.stage}|${followUpKey}|${lead.updated_at}`}
                  onChanged={async () => {
                    setLead(await getLead(leadId));
                    reloadDeal();
                    reloadAuditLog();
                    setFollowUpKey((k) => k + 1);
                  }}
                />
              </Panel>
            )}

            {deal && (
              <Panel id="deal" icon={Handshake} title="Deal" subtitle="Created automatically when this lead reached Qualified">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
                  <div className="flex items-center gap-2">
                    <StatusBadge stage={deal.stage} />
                    {deal.units_of_interest.length > 0 && (
                      <span className="text-xs text-neutral">
                        {deal.units_of_interest.length} unit{deal.units_of_interest.length === 1 ? "" : "s"} of interest (from Property Matching)
                      </span>
                    )}
                  </div>
                  <form onSubmit={handleSaveDealValue} className="flex items-center gap-2">
                    <div className="relative">
                      <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm text-gray-400">₹</span>
                      <input
                        type="number"
                        min="0"
                        placeholder="Deal value"
                        aria-label="Deal value in rupees"
                        className="field !h-9 pl-7 w-44 tabular-nums"
                        value={dealValueInput}
                        onChange={(e) => setDealValueInput(e.target.value)}
                      />
                    </div>
                    <button type="submit" disabled={dealSaving} className="btn-secondary btn-sm h-9">
                      <Save size={13} /> Save
                    </button>
                  </form>
                </div>
                {(deal.deal_value ?? 0) > 1_00_00_000 && (
                  <p className="text-xs text-neutral mb-4 flex items-start gap-1.5">
                    <ShieldCheck size={13} className="text-primary shrink-0 mt-px" />
                    This deal is over ₹1 Cr, so sending a quotation waits for manager review (FR-GOV-008).
                  </p>
                )}

                {dealError && <div className="mb-3"><InlineError>{dealError}</InlineError></div>}

                {deal.stage === "Qualified" && (
                  <p className="mb-3 text-xs text-neutral">
                    Site visits are booked, rescheduled and marked in the <a href="#site-visit" className="text-primary hover:underline">Site visit</a> panel above.
                  </p>
                )}

                {QUOTABLE_STAGES.has(deal.stage) && (
                  <SubSection title="Quotations" icon={FileText}>
                    {(["SiteVisitCompleted", "QuotationSent"].includes(deal.stage) || (deal.stage === "Qualified" && !!deal.confirmed_unit_id && quotations.length === 0)) &&
                      !quotations.some((q) => q.awaiting_confirmation) && (
                      <div className="mb-4 rounded-xl border border-primary/30 bg-primary/5 p-4">
                        <p className="text-sm font-medium text-gray-900">
                          {deal.stage === "Qualified"
                            ? "The lead chose a home — send them their quotation"
                            : deal.stage === "SiteVisitCompleted" ? "The visit is done — send the lead their quotation" : "Send a revised quotation"}
                        </p>
                        <p className="mt-1 text-xs text-neutral">
                          Priced from the unit's list price, with GST and charges added and a PDF attached. It goes to the lead by email and WhatsApp, with a link to approve or ask for changes.
                          {deal.stage === "Qualified" && " The agent drafts this by itself once the lead chooses a home; a person confirms it in the Inbox before it is sent."}
                          {deal.stage === "SiteVisitCompleted" && " The agent only does this by itself after a positive site-head review — this works after any visit."}
                        </p>
                        <div className="mt-3 flex flex-col sm:flex-row gap-2">
                          <select aria-label="Unit to quote" className="field !h-9 sm:flex-1 min-w-0" value={prepUnitId} onChange={(e) => setPrepUnitId(e.target.value)}>
                            <option value="">
                              {deal.units_of_interest.length ? `Shortlisted: ${unitLabels[deal.units_of_interest[0]] ?? "first unit"}` : "Choose a unit…"}
                            </option>
                            {Object.entries(unitLabels).map(([id, label]) => (
                              <option key={id} value={id}>{label}</option>
                            ))}
                          </select>
                          <input
                            type="number" min="0" max="100" step="0.5" placeholder="Discount %" aria-label="Discount percent for the quotation"
                            className="field !h-9 sm:!w-32" value={prepDiscount} onChange={(e) => setPrepDiscount(e.target.value)}
                          />
                        </div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          <button onClick={() => handlePrepareQuotation(true)} disabled={quoteSaving} className="btn-primary btn-sm">
                            <Send size={13} /> {quoteSaving ? "Working…" : "Create & send to lead"}
                          </button>
                          <button onClick={() => handlePrepareQuotation(false)} disabled={quoteSaving} className="btn-secondary btn-sm">
                            Save as draft to review first
                          </button>
                        </div>
                        {quoteNote && <p role="status" className="mt-2 text-xs text-success">{quoteNote}</p>}
                      </div>
                    )}
                    {deal.units_of_interest.length === 0 ? (
                      <p className="text-xs text-neutral">No unit of interest on this Deal yet — set Preferences below so Property Matching can attach one.</p>
                    ) : (
                      <form onSubmit={handleCreateQuotation} className="flex flex-col sm:flex-row gap-2 mb-3">
                        <input
                          type="number"
                          min="0"
                          placeholder="Base price (₹)"
                          aria-label="Base price"
                          className="field !h-9 sm:!w-40"
                          value={quoteForm.basePrice}
                          onChange={(e) => setQuoteForm((f) => ({ ...f, basePrice: e.target.value }))}
                          required
                        />
                        <input
                          type="number"
                          min="0"
                          max="100"
                          placeholder="Discount %"
                          aria-label="Discount percent"
                          className="field !h-9 sm:!w-32"
                          value={quoteForm.discountPct}
                          onChange={(e) => setQuoteForm((f) => ({ ...f, discountPct: e.target.value }))}
                        />
                        <button type="submit" disabled={quoteSaving} className="btn-primary btn-sm h-9">
                          {quoteSaving ? "Creating…" : "Create quotation"}
                        </button>
                      </form>
                    )}
                    {quoteError && <div className="mb-2"><InlineError>{quoteError}</InlineError></div>}

                    {quotations.length > 0 && (
                      <ul className="space-y-2">
                        {quotations.map((q) => (
                          <li key={q.id} className="rounded-xl border border-gray-200 bg-surface px-3.5 py-3">
                            <div className="flex items-center justify-between gap-2">
                              <span className="flex items-center gap-2 text-sm">
                                <FileText size={14} className="text-primary" />
                                <span className="font-medium text-gray-900">v{q.version}</span>
                                <span className="tabular-nums text-gray-700">{formatCurrency(q.total_amount)}</span>
                                {q.discount_pct > 0 && <span className="text-xs text-neutral">({q.discount_pct}% off)</span>}
                              </span>
                              <span className="flex items-center gap-2">
                                <button onClick={() => setPdfPreview(q)} className="btn-secondary btn-sm"><FileText size={13} /> Preview PDF</button>
                                {q.awaiting_confirmation ? <span className="pill-warning">Awaiting your confirmation</span> : <span className="pill-neutral">{q.status}</span>}
                              </span>
                            </div>
                            {q.change_note && <p className="mt-1.5 text-xs text-neutral">Lead asked for: {q.change_note}</p>}
                            {q.delivered_at && <p className="mt-1.5 text-xs text-neutral">Sent to the lead {formatRelativeTime(q.delivered_at)}.</p>}
                            {q.awaiting_confirmation && (
                              <div className="mt-2.5">
                                <p className="text-xs text-neutral mb-2">Check the PDF, then confirm — it is forwarded to the lead on WhatsApp and email automatically.</p>
                                <div className="flex flex-wrap gap-2">
                                  <button onClick={() => handleDecideDraft(q.id, true)} disabled={quoteSaving} className="btn-primary btn-sm">
                                    <Send size={13} /> {q.human_approval_required && !q.approved ? "Approve discount & send" : "Confirm & send"}
                                  </button>
                                  <button onClick={() => handleDecideDraft(q.id, false)} disabled={quoteSaving} className="btn-ghost btn-sm text-danger">
                                    <X size={13} /> Cancel — I'll handle it
                                  </button>
                                </div>
                              </div>
                            )}
                            {!q.awaiting_confirmation && ((q.human_approval_required && !q.approved) || q.status === "Sent" || (q.status === "Draft" && (!q.human_approval_required || q.approved))) && (
                              <div className="flex flex-wrap items-center gap-2 mt-2.5">
                                {q.status === "Sent" && (
                                  <button onClick={() => handleAcceptQuotation(q.id)} disabled={quoteSaving} className="btn-primary btn-sm">
                                    <Check size={13} /> Mark approved by buyer
                                  </button>
                                )}
                                {q.human_approval_required && !q.approved && (
                                  <button onClick={() => handleApproveQuotation(q.id)} disabled={quoteSaving} className="btn-primary btn-sm">
                                    <ShieldCheck size={13} /> Approve discount
                                  </button>
                                )}
                                {q.status === "Draft" && (!q.human_approval_required || q.approved) && (
                                  <button onClick={() => handleDispatchQuotation(q.id)} disabled={quoteSaving} className="btn-secondary btn-sm">
                                    <Send size={13} /> Dispatch
                                  </button>
                                )}
                                {q.human_approval_required && !q.approved && (
                                  <span className="text-xs text-warning">Awaiting manager approval (FR-GOV-007)</span>
                                )}
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </SubSection>
                )}

                {BOOKABLE_STAGES.has(deal.stage) && !booking && (
                  <SubSection title="Booking" icon={BadgeIndianRupee}>
                    {deal.units_of_interest.length === 0 ? (
                      <p className="text-xs text-neutral">No unit of interest on this Deal yet.</p>
                    ) : (
                      <form onSubmit={handleCreateBooking} className="grid sm:grid-cols-2 gap-2">
                        <select
                          aria-label="Payment plan"
                          className="field !h-9"
                          value={bookingForm.paymentPlanType}
                          onChange={(e) => setBookingForm((f) => ({ ...f, paymentPlanType: e.target.value }))}
                        >
                          {PAYMENT_PLAN_TYPES.map((t) => (
                            <option key={t} value={t}>
                              {t}
                            </option>
                          ))}
                        </select>
                        <input
                          type="number"
                          min="0"
                          placeholder="Booking amount paid (₹)"
                          aria-label="Booking amount paid"
                          className="field !h-9"
                          value={bookingForm.bookingAmountPaid}
                          onChange={(e) => setBookingForm((f) => ({ ...f, bookingAmountPaid: e.target.value }))}
                          required
                        />
                        <input
                          type="date"
                          aria-label="Balance installment due date"
                          className="field !h-9"
                          value={bookingForm.installmentDueDate}
                          onChange={(e) => setBookingForm((f) => ({ ...f, installmentDueDate: e.target.value }))}
                        />
                        <input
                          type="number"
                          min="0"
                          placeholder="Balance installment (₹, optional)"
                          aria-label="Balance installment amount"
                          className="field !h-9"
                          value={bookingForm.installmentAmount}
                          onChange={(e) => setBookingForm((f) => ({ ...f, installmentAmount: e.target.value }))}
                        />
                        <div className="sm:col-span-2">
                          <button type="submit" disabled={bookingSaving} className="btn-primary btn-sm h-9">
                            {bookingSaving ? "Creating…" : "Create booking"}
                          </button>
                        </div>
                      </form>
                    )}
                  </SubSection>
                )}

                {manualBookable && (
                  <SubSection title="Book manually" icon={BadgeIndianRupee}>
                    <p className="text-xs text-neutral mb-3">
                      For a deal closed outside the system. The lead moves straight to Booked, skipping the site visit and quotation steps; the unit is taken off the market.
                    </p>
                    <form onSubmit={handleBookManually} className="grid sm:grid-cols-2 gap-2">
                      <select
                        aria-label="Unit to book"
                        className="field !h-9 sm:col-span-2"
                        value={manualUnitId}
                        onChange={(e) => setManualUnitId(e.target.value)}
                        required
                      >
                        <option value="">{manualUnits.length ? "Choose a unit…" : "No available units"}</option>
                        {manualUnits.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.project_name} · {u.tower ? `Tower ${u.tower} · ` : ""}Unit {u.unit_number} · {u.configuration} · {formatCurrency(u.base_price)}
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label="Payment plan"
                        className="field !h-9"
                        value={bookingForm.paymentPlanType}
                        onChange={(e) => setBookingForm((f) => ({ ...f, paymentPlanType: e.target.value }))}
                      >
                        {PAYMENT_PLAN_TYPES.map((t) => (
                          <option key={t} value={t}>{t}</option>
                        ))}
                      </select>
                      <input
                        type="number"
                        min="0"
                        placeholder="Booking amount paid (₹)"
                        aria-label="Booking amount paid"
                        className="field !h-9"
                        value={bookingForm.bookingAmountPaid}
                        onChange={(e) => setBookingForm((f) => ({ ...f, bookingAmountPaid: e.target.value }))}
                        required
                      />
                      <input
                        type="date"
                        aria-label="Balance installment due date"
                        className="field !h-9"
                        value={bookingForm.installmentDueDate}
                        onChange={(e) => setBookingForm((f) => ({ ...f, installmentDueDate: e.target.value }))}
                      />
                      <input
                        type="number"
                        min="0"
                        placeholder="Balance installment (₹, optional)"
                        aria-label="Balance installment amount"
                        className="field !h-9"
                        value={bookingForm.installmentAmount}
                        onChange={(e) => setBookingForm((f) => ({ ...f, installmentAmount: e.target.value }))}
                      />
                      <div className="sm:col-span-2">
                        <button type="submit" disabled={bookingSaving || !manualUnitId} className="btn-primary btn-sm h-9">
                          {bookingSaving ? "Booking…" : "Book manually"}
                        </button>
                      </div>
                    </form>
                    {bookingError && <div className="mt-2"><InlineError>{bookingError}</InlineError></div>}
                  </SubSection>
                )}

                {booking && (
                  <SubSection title={`Booking ·${booking.payment_plan_type} · ${formatCurrency(booking.booking_amount_paid)} paid`} icon={Receipt}>
                    <div className="mb-3">
                      {booking.dispatch_confirmed_by ? (
                        <span className="pill-success">
                          <Check size={12} /> Dispatch confirmed by {booking.dispatch_confirmed_by}
                        </span>
                      ) : (
                        <button onClick={handleConfirmDispatch} disabled={bookingSaving} className="btn-secondary btn-sm">
                          <ShieldCheck size={13} /> Confirm dispatch (FR-PAY-007)
                        </button>
                      )}
                    </div>
                    {paymentSchedule.length > 0 && (
                      <div className="table-wrap rounded-xl border border-gray-200">
                        <table className="table-e">
                          <thead>
                            <tr>
                              <th>#</th>
                              <th>Amount</th>
                              <th>Due</th>
                              <th>Status</th>
                              <th className="sr-only">Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {paymentSchedule.map((inst) => (
                              <tr key={inst.id}>
                                <td className="tabular-nums">{inst.installment_number}</td>
                                <td className="tabular-nums font-medium">{formatCurrency(inst.amount_due)}</td>
                                <td className="text-neutral whitespace-nowrap">
                                  {inst.due_date}
                                  {inst.trigger_event && <span className="block text-[11px]">{inst.trigger_event}</span>}
                                </td>
                                <td>
                                  <span className="flex items-center gap-1.5">
                                    <span className={inst.status === "Paid" ? "pill-success" : "pill-neutral"}>{inst.status}</span>
                                    {inst.is_overdue && <span className="pill-danger">Overdue</span>}
                                  </span>
                                </td>
                                <td className="text-right">
                                  {inst.status !== "Paid" && (
                                    <button onClick={() => handleRecordPayment(inst.id)} disabled={bookingSaving} className="btn-ghost btn-sm whitespace-nowrap">
                                      Record payment
                                    </button>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </SubSection>
                )}

                {bookingError && <div className="mb-3"><InlineError>{bookingError}</InlineError></div>}
              </Panel>
            )}
        </div>
      )}
      {tab === "messages" && (
        <div className="space-y-5">
            <Panel id="outbox" icon={Mail} title="Messages sent" subtitle="Everything sent, or blocked from sending, to this lead">
              <OutboxPanel leadId={leadId} refreshKey={`${followUpKey}-${aiReloadKey}-${lead.updated_at}`} />
            </Panel>
        </div>
      )}
      {tab === "details" && (
        <div className="grid lg:grid-cols-2 gap-5 items-start">
          <div className="space-y-5">
            <Panel id="consent" icon={ShieldCheck} title="Consent" subtitle="Granular, per channel — checked before any outreach">
              <ul className="space-y-1">
                {[
                  ["call", "Calls", Phone],
                  ["whatsapp", "WhatsApp", MessageCircle],
                  ["email", "Email", Mail],
                ].map(([channel, label, Icon]) => (
                  <li key={channel} className="flex items-center justify-between py-2">
                    <span className="flex items-center gap-2.5 text-sm text-gray-700">
                      <Icon size={15} className="text-gray-400" /> {label}
                    </span>
                    <ConsentSwitch
                      label={label}
                      granted={lead.consent[channel].granted}
                      isDefault={lead.consent[channel].method === "default_demo"}
                      updating={consentUpdating === channel}
                      onToggle={() => handleToggleConsent(channel, lead.consent[channel].granted)}
                    />
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel id="score-breakdown" collapsible icon={Target} title="Why this score" subtitle="Every point in the Lead Score and Win Probability, with the reason">
              <ScoreBreakdownPanel leadId={leadId} refreshKey={`${stage}-${lead.lead_score}-${lead.win_probability}`} />
            </Panel>
          </div>
          <div className="space-y-5">
            <Panel collapsible icon={ShieldCheck} title={`Governance events (${auditLog.length})`}>
              {auditLog.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-6 text-center">
                  <span className="w-10 h-10 rounded-xl bg-gray-100 text-gray-400 flex items-center justify-center mb-3">
                    <Inbox size={18} />
                  </span>
                  <p className="text-sm text-gray-700">No governed actions logged yet.</p>
                  <p className="text-xs text-neutral mt-1">Events appear once an action on this lead is evaluated.</p>
                </div>
              ) : (
                <ul className="space-y-3">
                  {auditLog.map((entry) => (
                    <li key={entry.id} className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-sm text-gray-900 truncate">{ACTION_LABELS[entry.action_type] ?? entry.action_type.replace(/_/g, " ")}</p>
                        {entry.decision !== "Allowed" && entry.rules_checked?.find((r) => !r.result) && (
                          <p className="text-[11px] text-danger">{entry.rules_checked.find((r) => !r.result).reason}</p>
                        )}
                        <p className="text-[11px] text-neutral">{new Date(entry.timestamp).toLocaleString()}</p>
                      </div>
                      <DecisionBadge decision={entry.decision} />
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
          </div>
        </div>
      )}

      <PdfPreview open={!!pdfPreview} url={pdfPreview ? quotationPdfUrl(pdfPreview.id) : ""} title={pdfPreview ? `Quotation ${pdfPreview.quotation_no} · v${pdfPreview.version}` : "Quotation"} onClose={() => setPdfPreview(null)} />

      <EditContactDialog
        open={contactOpen}
        lead={lead}
        onClose={() => setContactOpen(false)}
        onSaved={async (result) => {
          setLead(await getLead(leadId));
          reloadDeal();
          reloadAuditLog();
          setFollowUpKey((k) => k + 1);
          setAiReloadKey((k) => k + 1);
          setCallNote({
            ok: true,
            text: result.shortlist_email === "sent_matches"
              ? "Contact details saved. Their shortlist had never gone out, so it was emailed now."
              : "Contact details saved.",
          });
        }}
      />

      <ConfirmDialog
        open={!!pendingDanger}
        tone="danger"
        icon={AlertTriangle}
        title={{ erase: "Erase this lead's personal data?", delete: "Delete this lead?", qualify: "Mark this lead as Qualified?", book: "Book this unit now?", call: `Call ${lead.name} now?` }[pendingDanger] ?? ""}
        description={{
          erase: `${lead.name}'s name, phone, email, conversations, call transcripts and messages are anonymised and every consent is withdrawn. Deals, quotations and bookings are kept without anything that identifies them. This cannot be undone.`,
          delete: "The lead is permanently removed with its deals, conversations, calls, site visits, quotations, bookings and messages. This cannot be undone.",
          qualify: `Use this after you have spoken to ${lead.name} yourself. No call is placed; the deal is created and matching properties are attached.`,
          call: `The AI agent phones ${lead.phone} now to carry on qualifying them. It uses the same consent, Do-Not-Call and calling-hours checks as every call.`,
          book: (() => {
            const u = manualUnits.find((x) => x.id === manualUnitId);
            return `Book ${u ? `${u.project_name} unit ${u.unit_number}` : "this unit"} for ${lead.name}? The lead moves straight to Booked, skipping the remaining steps, and the unit is taken off the market.`;
          })(),
        }[pendingDanger] ?? ""}
        confirmLabel={{ erase: "Erase data", delete: "Delete lead", qualify: "Mark as Qualified", book: "Book unit", call: "Call now" }[pendingDanger] ?? "Confirm"}
        {...(["qualify", "book", "call"].includes(pendingDanger) ? { tone: "primary" } : {})}
        busy={dangerBusy}
        onCancel={() => setPendingDanger(null)}
        onConfirm={runDanger}
      />

      <ConfirmDialog
        open={!!pendingTransition}
        tone="danger"
        icon={AlertTriangle}
        title="Mark this lead as Lost?"
        description="The lead (and its deal, if any) will be closed and no further stage changes will be possible. This is recorded in the stage history."
        confirmLabel="Mark as Lost"
        busy={dealSaving}
        onCancel={() => setPendingTransition(null)}
        onConfirm={async () => {
          await handleAdvanceDealStage(pendingTransition);
          setPendingTransition(null);
        }}
      />
    </div>
  );
}

const LIVE_REFRESH_MS = 6000;

const TABS = [
  { key: "pipeline", label: "Pipeline" },
  { key: "conversation", label: "Conversation" },
  { key: "visit", label: "Visit & deal" },
  { key: "messages", label: "Messages" },
  { key: "details", label: "Details" },
];
// Which tab each linkable section lives on (the "Fix it" buttons point at these).
const ANCHOR_TAB = {
  "next-action": "pipeline", preferences: "pipeline", matches: "pipeline", "selected-property": "pipeline",
  "ai-conversation": "conversation", "follow-up": "conversation",
  "site-visit": "visit", "booking-agent": "visit", deal: "visit",
  outbox: "messages", consent: "details", "score-breakdown": "details",
};

function Panel({ id, icon: Icon, title, subtitle, children, collapsible = false }) {
  if (collapsible) {
    // Low-value panels start closed so the ones that need a person stay in view; the header still says what is inside.
    return (
      <details id={id} className="card p-5 scroll-mt-24 group">
        <summary className="flex items-start gap-3 cursor-pointer list-none [&::-webkit-details-marker]:hidden">
          <span className="w-8 h-8 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center shrink-0">
            <Icon size={16} strokeWidth={1.9} />
          </span>
          <div className="min-w-0">
            <h2 className="text-[15px] font-semibold text-gray-900 leading-8">{title}</h2>
            {subtitle && <p className="text-xs text-neutral -mt-1">{subtitle}</p>}
          </div>
          <ChevronRight size={16} className="ml-auto mt-2 shrink-0 text-gray-400 transition-transform group-open:rotate-90" aria-hidden="true" />
        </summary>
        <div className="mt-4">{children}</div>
      </details>
    );
  }
  return (
    <section id={id} className="card p-5 scroll-mt-24">
      <header className="flex items-start gap-3 mb-4">
        <span className="w-8 h-8 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center shrink-0">
          <Icon size={16} strokeWidth={1.9} />
        </span>
        <div className="min-w-0">
          <h2 className="text-[15px] font-semibold text-gray-900 leading-8">{title}</h2>
          {subtitle && <p className="text-xs text-neutral -mt-1">{subtitle}</p>}
        </div>
      </header>
      {children}
    </section>
  );
}

// ₹85 L, ₹1.2 Cr — Indian units, readable at a glance.
function inr(n) {
  if (n >= 1_00_00_000) return `₹${(n / 1_00_00_000).toFixed(2).replace(/\.?0+$/, "")} Cr`;
  if (n >= 1_00_000) return `₹${(n / 1_00_000).toFixed(2).replace(/\.?0+$/, "")} L`;
  return `₹${Math.round(n).toLocaleString("en-IN")}`;
}

function formatBudgetRange(min, max) {
  if (min == null && max == null) return null;
  if (min != null && max != null) return min === max ? inr(min) : `${inr(min)} – ${inr(max)}`;
  return max != null ? `Up to ${inr(max)}` : `From ${inr(min)}`;
}

function PrefTile({ icon: Icon, label, value }) {
  return (
    <div className="rounded-xl border border-gray-100 bg-gray-50/70 p-3.5">
      <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-neutral">
        <Icon size={13} className="text-primary" /> {label}
      </p>
      <p className={`mt-1.5 text-[15px] font-semibold tabular-nums ${value ? "text-gray-900" : "text-gray-400 font-normal"}`}>{value ?? "Not captured yet"}</p>
    </div>
  );
}

const ACTION_LABELS = {
  outbound_call: "Outbound call",
  whatsapp_send: "WhatsApp message",
  email_send: "Email",
  quotation_dispatch: "Quotation sent",
  deal_stage_change: "Deal stage change",
  site_visit_booking: "Site visit booking",
  booking_dispatch_confirmation: "Booking confirmation",
  manual_booking: "Manual booking",
  data_erasure: "Data erasure",
};

function SubSection({ title, icon: Icon, children }) {
  return (
    <div className="rounded-xl bg-gray-50/70 border border-gray-100 p-4 mb-3">
      <p className="flex items-center gap-2 text-xs font-semibold text-gray-700 mb-3">
        <Icon size={14} className="text-primary" /> {title}
      </p>
      {children}
    </div>
  );
}

// Manual lifecycle moves (Nurturing, Lost, Mark as won…).
// Everything else advances on its own from real events — a call, a match, a
// visit, a quotation, a booking.
function StageActions({ stage, resumeTo, busy, error, onMove, onAskLost }) {
  const moves = MANUAL_MOVES[stage] ?? [];
  const resume = stage === "Nurturing" ? resumeTo : null;
  if (moves.length === 0 && !resume) return null;
  return (
    <div className="border-t border-gray-100 px-5 sm:px-6 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-neutral mr-1">Actions</span>
        {resume && (
          <button onClick={() => onMove(resume)} disabled={busy} className="btn-primary btn-sm">
            Resume follow-up
          </button>
        )}
        {moves.map((target) => (
          <button
            key={target}
            onClick={() => (target === "Lost" ? onAskLost() : onMove(target))}
            disabled={busy}
            className={
              target === "Lost"
                ? "btn-secondary btn-sm hover:!text-danger hover:!border-danger/40"
                : target === "Won"
                  ? "btn-primary btn-sm"
                  : "btn-secondary btn-sm"
            }
          >
            {MOVE_LABELS[target] ?? `Move to ${humanizeStage(target)}`}
          </button>
        ))}
      </div>
      {error && (
        <div className="mt-2">
          <InlineError>{error}</InlineError>
        </div>
      )}
    </div>
  );
}

function StageStepper({ stage, history = [] }) {
  const lost = stage === "Lost";
  const nurturing = stage === "Nurturing";
  const idx = STAGE_PATH.indexOf(stage);
  // A step is done when the lead has been through that stage, not when it sits left of the current one: a lead is
  // quoted before or after its visit (both orders are legal), so position alone would draw one of them backwards.
  // Without history (an old lead) fall back to position.
  const reached = new Set(history.flatMap((e) => [e.from_stage, e.to_stage]));
  // Furthest point the lead has got to. A stage behind it that the lead never went through (booked without a visit, say)
  // is drawn as skipped, so the bar never shows a gap that looks like unfinished work.
  const furthest = Math.max(idx, ...[...reached].map((s) => STAGE_PATH.indexOf(s)));
  return (
    <div className="relative border-t border-gray-100 bg-gray-50/50 px-5 sm:px-6 py-4 overflow-x-auto">
      {lost ? (
        <p className="flex items-center gap-2 text-sm text-danger">
          <AlertTriangle size={15} /> This lead is marked Lost — it has exited the pipeline.
        </p>
      ) : nurturing ? (
        <p className="flex items-center gap-2 text-sm text-neutral">
          <Info size={15} className="text-primary shrink-0" /> This lead is being nurtured — not ready right now. Resume follow-up when they re-engage.
        </p>
      ) : (
        <ol className="flex items-center min-w-[640px]" aria-label="Pipeline progress">
          {STAGE_PATH.map((s, i) => {
            const current = i === idx;
            const done = !current && (reached.size > 0 ? reached.has(s) : i < idx);
            const skipped = !current && !done && i < furthest;
            return (
              <li key={s} className="flex items-center flex-1 last:flex-none">
                <div className="flex flex-col items-center gap-1.5">
                  <span
                    className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-semibold transition-colors ${
                      done ? "bg-primary text-white" : current ? "bg-gradient-to-br from-primary to-info text-white ring-4 ring-primary/15"
                        : skipped ? "bg-surface border border-dashed border-gray-300 text-gray-400" : "bg-surface border border-gray-300 text-gray-400"
                    }`}
                    aria-current={current ? "step" : undefined}
                    title={skipped ? `${humanizeStage(s)} was skipped` : undefined}
                  >
                    {done ? <Check size={12} strokeWidth={3} /> : skipped ? <span aria-hidden="true">–</span> : i + 1}
                  </span>
                  <span className={`text-[10px] whitespace-nowrap ${current ? "text-gray-900 font-semibold" : skipped ? "text-gray-400 italic" : "text-neutral"}`}>{humanizeStage(s)}{skipped ? " (skipped)" : ""}</span>
                </div>
                {i < STAGE_PATH.length - 1 && (
                  <span className="flex-1 h-0.5 mx-1.5 -mt-5 rounded-full bg-gray-200 overflow-hidden">
                    <motion.span
                      className="block h-full bg-primary"
                      initial={{ width: 0 }}
                      animate={{ width: done || skipped ? "100%" : "0%" }}
                      transition={{ duration: 0.4, delay: 0.1 + i * 0.06 }}
                    />
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function MatchCard({ m, index, chosen = false }) {
  const pct = Math.round((Math.min(m.match_score, MAX_MATCH_SCORE) / MAX_MATCH_SCORE) * 100);
  const r = 18;
  const c = 2 * Math.PI * r;
  return (
    <motion.article
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, delay: index * 0.06, ease: EASE }}
      className={`group relative rounded-xl border p-4 hover:shadow-lift transition-all ${chosen ? "border-success bg-success/5 ring-1 ring-success/40" : "border-gray-200 bg-surface hover:border-primary/40"}`}
    >
      <div className="flex items-start justify-between gap-2">
        {chosen ? (<span className="pill-success !text-[10px]"><Check size={10} /> Chosen by the lead</span>) : (<span className="pill-violet !text-[10px]">
          <Sparkles size={10} /> AI Match
        </span>)}
        <div className="relative w-11 h-11" title={`Fit score ${m.match_score} of ${MAX_MATCH_SCORE}`}>
          <svg viewBox="0 0 44 44" className="w-11 h-11 -rotate-90">
            <circle cx="22" cy="22" r={r} fill="none" stroke="rgb(var(--gray-100))" strokeWidth="4" />
            <motion.circle
              cx="22"
              cy="22"
              r={r}
              fill="none"
              stroke="rgb(var(--primary))"
              strokeWidth="4"
              strokeLinecap="round"
              strokeDasharray={c}
              initial={{ strokeDashoffset: c }}
              animate={{ strokeDashoffset: c * (1 - pct / 100) }}
              transition={{ duration: 0.9, delay: 0.2 + index * 0.06, ease: EASE }}
            />
          </svg>
          <span className="absolute inset-0 flex items-center justify-center text-[11px] font-semibold text-gray-900 tabular-nums">{pct}%</span>
        </div>
      </div>
      <p className="mt-2 font-semibold text-gray-900 truncate">{m.project_name}</p>
      <p className="text-xs text-neutral flex items-center gap-1 truncate">
        <MapPin size={11} /> {m.project_location}
      </p>
      <div className="mt-3 flex items-center justify-between">
        <span className="pill-neutral">{m.configuration}</span>
        <span className="text-sm font-semibold text-gray-900 tabular-nums">{formatCurrency(m.base_price)}</span>
      </div>
      <ul className="mt-3 space-y-1">
        {m.match_reasons.map((reason) => (
          <li key={reason} className="flex items-start gap-1.5 text-[11px] text-gray-600">
            <Check size={11} className="text-success mt-0.5 shrink-0" /> {reason}
          </li>
        ))}
      </ul>
    </motion.article>
  );
}

function ConsentSwitch({ label, granted, updating, onToggle, isDefault = false }) {
  return (
    <button
      role="switch"
      aria-checked={granted}
      aria-label={`${label} consent`}
      onClick={onToggle}
      disabled={updating}
      title={granted ? "Click to revoke" : "Click to grant"}
      className="flex items-center gap-2 disabled:opacity-60"
    >
      <span className={`text-xs font-medium ${granted ? "text-success" : "text-neutral"}`}>
        {updating ? "…" : granted ? "Granted" : "Not granted"}
        {granted && isDefault && !updating && <span className="ml-1 font-normal text-neutral" title="Switched on automatically (demo mode), not given by the lead">(assumed)</span>}
      </span>
      <span className={`relative w-9 h-5 rounded-full transition-colors ${granted ? "bg-success" : "bg-gray-300"}`}>
        <motion.span
          layout
          transition={{ type: "spring", stiffness: 600, damping: 35 }}
          className={`absolute top-0.5 w-4 h-4 rounded-full bg-white shadow ${granted ? "right-0.5" : "left-0.5"}`}
        />
      </span>
    </button>
  );
}

function LeadDetailSkeleton() {
  return (
    <div className="page space-y-5" aria-busy="true" aria-label="Loading lead">
      <Skeleton className="h-3 w-32" />
      <div className="card p-6 flex items-center gap-4">
        <Skeleton className="w-14 h-14 rounded-full" />
        <div className="space-y-2 flex-1">
          <Skeleton className="h-6 w-48" />
          <Skeleton className="h-3 w-72" />
        </div>
        <Skeleton className="w-16 h-16 rounded-full" />
      </div>
      <div className="grid lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 space-y-5">
          <Skeleton className="h-56 w-full rounded-2xl" />
          <Skeleton className="h-40 w-full rounded-2xl" />
        </div>
        <Skeleton className="h-72 w-full rounded-2xl" />
      </div>
    </div>
  );
}
