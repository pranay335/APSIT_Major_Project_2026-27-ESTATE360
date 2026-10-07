import { LayoutDashboard, Megaphone, Users, Building2, CalendarCheck, FileText, ShieldCheck, Inbox } from "lucide-react";

// Primary app navigation — same routes as before the redesign.
export const NAV_ITEMS = [
  { to: "/overview", label: "Overview", icon: LayoutDashboard },
  { to: "/campaigns", label: "Campaigns", icon: Megaphone },
  { to: "/leads", label: "Leads", icon: Users },
  { to: "/inbox", label: "Inbox", icon: Inbox, badge: "inbox" },
  { to: "/properties", label: "Inventory", icon: Building2 },
  { to: "/site-visits", label: "Site Visits", icon: CalendarCheck },
  { to: "/quotations", label: "Quotations", icon: FileText },
  { to: "/governance", label: "Governance", icon: ShieldCheck },
];
