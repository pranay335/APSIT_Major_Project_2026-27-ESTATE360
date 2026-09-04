import { BrowserRouter, Routes, Route, Link, useLocation } from "react-router-dom";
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
        <Route path="/campaigns" element={<CampaignList />} />
        <Route path="/campaigns/new" element={<CampaignForm />} />
        <Route path="/campaigns/:campaignId" element={<CampaignDetail />} />
        <Route path="/leads" element={<LeadList />} />
        <Route path="/leads/new" element={<LeadIntakeForm />} />
        <Route path="/leads/:leadId" element={<LeadDetail />} />
        <Route path="/governance/audit-log" element={<GovernanceAuditLog />} />
        <Route path="*" element={<LeadList />} />
      </Routes>
    </BrowserRouter>
  );
}

function NavBar() {
  const location = useLocation();
  const linkClass = (path) =>
    `text-sm pb-4 -mb-px border-b-2 ${
      location.pathname.startsWith(path)
        ? "text-primary font-medium border-primary"
        : "text-neutral border-transparent hover:text-gray-700"
    }`;

  return (
    <nav className="border-b bg-white px-6 flex items-center justify-between">
      <div className="flex items-center gap-8">
        <span className="flex items-center gap-2 font-semibold text-gray-900 py-4">
          <span className="w-7 h-7 rounded-lg bg-primary text-white flex items-center justify-center text-xs">
            E
          </span>
          Estate360
        </span>
        <div className="flex items-center gap-6 pt-4">
          <Link to="/campaigns" className={linkClass("/campaigns")}>
            Campaigns
          </Link>
          <Link to="/leads" className={linkClass("/leads")}>
            Leads
          </Link>
          <Link to="/governance/audit-log" className={linkClass("/governance")}>
            Governance
          </Link>
        </div>
      </div>
      <div className="flex items-center gap-4">
        <button className="relative w-8 h-8 rounded-full hover:bg-gray-100 flex items-center justify-center text-neutral" title="Notifications">
          🔔
          <span className="absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full bg-primary" />
        </button>
        <button className="w-8 h-8 rounded-full hover:bg-gray-100 flex items-center justify-center text-neutral" title="Help">
          ?
        </button>
        <span className="w-8 h-8 rounded-full bg-gray-200 flex items-center justify-center text-xs text-neutral">
          👤
        </span>
      </div>
    </nav>
  );
}
