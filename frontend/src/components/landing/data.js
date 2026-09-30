import { Megaphone, UserRound, Target, Handshake, MapPin, FileText, KeyRound } from "lucide-react";

// Pipeline stages as the product actually models them.
export const PIPELINE_STAGES = [
  { label: "Campaign", icon: Megaphone, desc: "Parent/child hierarchy, budgets, UTM attribution" },
  { label: "Lead", icon: UserRound, desc: "Deduplicated intake with per-channel consent" },
  { label: "Qualification", icon: Target, desc: "AI qualification call, score & win probability" },
  { label: "Deal", icon: Handshake, desc: "Created automatically once a lead qualifies" },
  { label: "Site Visit", icon: MapPin, desc: "Scheduled, attended, feedback captured" },
  { label: "Quotation", icon: FileText, desc: "Versioned, discount-approval gated" },
  { label: "Booking", icon: KeyRound, desc: "Payment schedule + human dispatch gate" },
];

// The hard rules the Governance Engine actually enforces
// (backend/app/services/governance/rules.py).
export const GOVERNANCE_RULES = [
  { name: "DNC Protection", detail: "No call to a number on the DNC registry — no override path." },
  { name: "Calling Hours", detail: "TRAI window, 09:00–21:00 IST, evaluated in real IST." },
  { name: "Consent Validation", detail: "Granular per channel — call, WhatsApp, email." },
  { name: "DLT Templates", detail: "Only DLT-registered WhatsApp/SMS templates dispatch." },
  { name: "Discount Approval", detail: "Above-threshold discounts escalate to a manager." },
  { name: "High-Value Deal", detail: "Deals over ₹1 Cr require manager review." },
];
