import { BrowserRouter, Routes, Route, Link, useLocation } from "react-router-dom";
import Overview from "./pages/Overview";
import LeadIntakeForm from "./pages/LeadIntakeForm";
import LeadList from "./pages/LeadList";
import LeadDetail from "./pages/LeadDetail";
import GovernanceAuditLog from "./pages/GovernanceAuditLog";
import CampaignList from "./pages/CampaignList";
import CampaignForm from "./pages/CampaignForm";
import CampaignDetail from "./pages/CampaignDetail";

// Site map per UIUX_Design_V1.md §2.1 — routes are added incrementally per
// sprint (Project_Plan_V1.md), not stubbed empty ahead of need. Kanban
// dashboard, site visits, etc. land as their backing services are
// implemented.
export default function App() {
  return (
    <BrowserRouter>
      <NavBar />
      <Routes>
        <Route path="/overview" element={<Overview />} />
        <Route path="/campaigns" element={<CampaignList />} />
        <Route path="/campaigns/new" element={<CampaignForm />} />
        <Route path="/campaigns/:campaignId" element={<CampaignDetail />} />
        <Route path="/leads" element={<LeadList />} />
        <Route path="/leads/new" element={<LeadIntakeForm />} />
        <Route path="/leads/:leadId" element={<LeadDetail />} />
        <Route path="/governance/audit-log" element={<GovernanceAuditLog />} />
        <Route path="*" element={<Overview />} />
      </Routes>
    </BrowserRouter>
  );
}

function NavBar() {
  const location = useLocation();
  const linkClass = (path) =>
    `text-sm ${location.pathname.startsWith(path) ? "text-primary font-medium" : "text-neutral"}`;

  return (
    <nav className="border-b px-6 py-3 flex items-center gap-6">
      <span className="font-semibold">NEXUS</span>
      <Link to="/overview" className={linkClass("/overview")}>
        Overview
      </Link>
      <Link to="/campaigns" className={linkClass("/campaigns")}>
        Campaigns
      </Link>
      <Link to="/leads" className={linkClass("/leads")}>
        Leads
      </Link>
      <Link to="/governance/audit-log" className={linkClass("/governance")}>
        Governance
      </Link>
    </nav>
  );
}
