import { BrowserRouter, Routes, Route, Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import Overview from "./pages/Overview";
import Login from "./pages/Login";
import LeadIntakeForm from "./pages/LeadIntakeForm";
import LeadList from "./pages/LeadList";
import LeadDetail from "./pages/LeadDetail";
import GovernanceAuditLog from "./pages/GovernanceAuditLog";
import GovernanceDashboard from "./pages/GovernanceDashboard";
import CampaignList from "./pages/CampaignList";
import CampaignForm from "./pages/CampaignForm";
import CampaignDetail from "./pages/CampaignDetail";
import { isAuthenticated, logout } from "./auth";

// Site map per UIUX_Design_V1.md §2.1 — routes are added incrementally per
// sprint (Project_Plan_V1.md), not stubbed empty ahead of need. Kanban
// dashboard, site visits, etc. land as their backing services are
// implemented.
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/*" element={<AuthenticatedApp />} />
      </Routes>
    </BrowserRouter>
  );
}

function RequireAuth({ children }) {
  const location = useLocation();
  if (!isAuthenticated()) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return children;
}

function AuthenticatedApp() {
  return (
    <RequireAuth>
      <NavBar />
      <Routes>
        <Route path="/overview" element={<Overview />} />
        <Route path="/campaigns" element={<CampaignList />} />
        <Route path="/campaigns/new" element={<CampaignForm />} />
        <Route path="/campaigns/:campaignId" element={<CampaignDetail />} />
        <Route path="/leads" element={<LeadList />} />
        <Route path="/leads/new" element={<LeadIntakeForm />} />
        <Route path="/leads/:leadId" element={<LeadDetail />} />
        <Route path="/governance" element={<GovernanceDashboard />} />
        <Route path="/governance/audit-log" element={<GovernanceAuditLog />} />
        <Route path="*" element={<Overview />} />
      </Routes>
    </RequireAuth>
  );
}

function NavBar() {
  const location = useLocation();
  const navigate = useNavigate();
  const linkClass = (path) =>
    `text-sm pb-4 -mb-px border-b-2 ${
      location.pathname.startsWith(path)
        ? "text-primary font-medium border-primary"
        : "text-neutral border-transparent hover:text-gray-700"
    }`;

  function handleLogout() {
    logout();
    navigate("/login", { replace: true });
  }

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
          <Link to="/overview" className={linkClass("/overview")}>
            Overview
          </Link>
          <Link to="/campaigns" className={linkClass("/campaigns")}>
            Campaigns
          </Link>
          <Link to="/leads" className={linkClass("/leads")}>
            Leads
          </Link>
          <Link to="/governance" className={linkClass("/governance")}>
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
        <button
          onClick={handleLogout}
          className="w-8 h-8 rounded-full bg-gray-200 hover:bg-gray-300 flex items-center justify-center text-xs text-neutral"
          title="Log out"
        >
          👤
        </button>
      </div>
    </nav>
  );
}
