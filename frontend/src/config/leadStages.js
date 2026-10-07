// The lead lifecycle on the frontend — one definition shared by every page, so
// stage lists, badges, filters and "qualified" counts can't drift apart.
// Mirrors backend/app/services/lead/lifecycle.py (the backend is the source of
// truth and re-validates every move).

// The happy path, in order.
export const STAGE_PATH = [
  "New",
  "ContactAttempted",
  "Contacted",
  "Qualified",
  "SiteVisitScheduled",
  "SiteVisitCompleted",
  "QuotationSent",
  "QuotationApproved",
  "Booked",
  "Won",
];

// Every stage, including the two side exits.
export const ALL_STAGES = [...STAGE_PATH, "Nurturing", "Lost"];

// Reached Qualified at some point.
export const QUALIFIED_OR_BEYOND = new Set([
  "Qualified", "SiteVisitScheduled", "SiteVisitCompleted", "QuotationSent", "QuotationApproved", "Booked", "Won",
]);

// Nothing left to chase — excluded from churn-risk.
export const CLOSED_STAGES = new Set(["Booked", "Won", "Lost"]);

// Lead score and win probability mean nothing until someone has actually
// spoken to the lead, so they stay hidden before first contact (mirrors the
// backend's `scores_unlocked`).
export const scoresUnlocked = (stage) => stage !== "New" && stage !== "ContactAttempted";

// Stages where running the Qualification Agent makes sense.
export const QUALIFIABLE_STAGES = new Set(["New", "ContactAttempted", "Contacted", "Nurturing"]);

// A quotation can be raised after a completed visit (and re-issued, as a new
// version, while one is out); a booking needs the buyer's approval first.
export const QUOTABLE_STAGES = new Set(["SiteVisitCompleted", "QuotationSent", "QuotationApproved"]);
export const BOOKABLE_STAGES = new Set(["QuotationApproved"]);

// Manual moves offered on the Lead page. Moves that only happen through a real
// flow are deliberately absent — booking a visit (→ Site Visit Scheduled),
// attendance (→ Completed), sending a quotation (→ Quotation Sent), the buyer
// approving it (→ Quotation Approved), creating a booking (→ Booked), a
// qualification call (→ Contacted/Qualified). Resuming a Nurturing lead is
// handled separately because its target depends on whether a deal exists.
export const MANUAL_MOVES = {
  New: ["Nurturing", "Lost"],
  ContactAttempted: ["Nurturing", "Lost"],
  Contacted: ["Nurturing", "Lost"],
  Qualified: ["Nurturing", "Lost"],
  SiteVisitScheduled: ["Nurturing", "Lost"],
  SiteVisitCompleted: ["Nurturing", "Lost"],
  QuotationSent: ["Nurturing", "Lost"],
  QuotationApproved: ["Nurturing", "Lost"],
  Booked: ["Won", "Lost"],
  Nurturing: ["Lost"],
  Won: [],
  Lost: [],
};

export const MOVE_LABELS = {
  Nurturing: "Move to nurturing",
  Lost: "Mark as lost",
  Won: "Mark as won",
};
