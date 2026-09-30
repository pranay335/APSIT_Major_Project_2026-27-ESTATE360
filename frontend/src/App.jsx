import { BrowserRouter, Routes, Route, Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import Home from "./pages/Home";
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
import PropertyInventory from "./pages/PropertyInventory";
import SiteVisitList from "./pages/SiteVisitList";
import QuotationList from "./pages/QuotationList";
import { isAuthenticated, logout } from "./auth";

// Site map per UIUX_Design_V1.md §2.1 — routes are added incrementally per
// sprint (Project_Plan_V1.md), not stubbed empty ahead of need. Kanban
// dashboard, site visits, etc. land as their backing services are
// implemented.
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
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
  const location = useLocation();
  return (
    <RequireAuth>
      <NavBar />
      <motion.div
        key={location.pathname}
        initial={{ opacity: 0, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.22, ease: "easeOut" }}
      >
        <Routes>
          <Route path="/overview" element={<Overview />} />
          <Route path="/campaigns" element={<CampaignList />} />
          <Route path="/campaigns/new" element={<CampaignForm />} />
          <Route path="/campaigns/:campaignId" element={<CampaignDetail />} />
          <Route path="/leads" element={<LeadList />} />
          <Route path="/leads/new" element={<LeadIntakeForm />} />
          <Route path="/leads/:leadId" element={<LeadDetail />} />
          <Route path="/properties" element={<PropertyInventory />} />
          <Route path="/site-visits" element={<SiteVisitList />} />
          <Route path="/quotations" element={<QuotationList />} />
          <Route path="/governance" element={<GovernanceDashboard />} />
          <Route path="/governance/audit-log" element={<GovernanceAuditLog />} />
          <Route path="*" element={<Overview />} />
        </Routes>
      </motion.div>
    </RequireAuth>
  );
}

const NAV_ITEMS = [
  { to: "/overview", label: "Overview" },
  { to: "/campaigns", label: "Campaigns" },
  { to: "/leads", label: "Leads" },
  { to: "/properties", label: "Inventory" },
  { to: "/site-visits", label: "Site Visits" },
  { to: "/quotations", label: "Quotations" },
  { to: "/governance", label: "Governance" },
];

function NavBar() {
  const location = useLocation();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate("/login", { replace: true });
  }

  return (
    <nav className="border-b bg-white/80 backdrop-blur-sm px-6 flex items-center justify-between sticky top-0 z-20">
      <div className="flex items-center gap-8">
        <span className="flex items-center gap-2 font-semibold text-gray-900 py-4">
          <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-primary to-info text-white flex items-center justify-center text-xs shadow-sm shadow-primary/30">
            E
          </span>
          Estate360
        </span>
        <div className="flex items-center gap-6 pt-4">
          {NAV_ITEMS.map((item) => {
            const active = location.pathname.startsWith(item.to);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`relative text-sm pb-4 -mb-px transition-colors ${
                  active ? "text-primary font-medium" : "text-neutral hover:text-gray-700"
                }`}
              >
                {item.label}
                {active && (
                  <motion.span
                    layoutId="nav-active-underline"
                    className="absolute left-0 right-0 -bottom-px h-0.5 bg-primary rounded-full"
                    transition={{ type: "spring", stiffness: 500, damping: 35 }}
                  />
                )}
              </Link>
            );
          })}
        </div>
      </div>
      <div className="flex items-center gap-4">
        <button className="relative w-8 h-8 rounded-full hover:bg-gray-100 flex items-center justify-center text-neutral transition-colors" title="Notifications">
          🔔
          <span className="absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full bg-primary" />
        </button>
        <button className="w-8 h-8 rounded-full hover:bg-gray-100 flex items-center justify-center text-neutral transition-colors" title="Help">
          ?
        </button>
        <button
          onClick={handleLogout}
          className="w-8 h-8 rounded-full bg-gray-200 hover:bg-gray-300 flex items-center justify-center text-xs text-neutral transition-colors"
          title="Log out"
        >
          👤
        </button>
      </div>
    </nav>
  );
}
