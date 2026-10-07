import { lazy, Suspense } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { MotionConfig, motion } from "framer-motion";
import AppShell from "./components/layout/AppShell";
import { ToastProvider } from "./components/ui/Toast";
import { pageTransition } from "./components/animations/motion";
import { isAuthenticated } from "./auth";

// Route-level code splitting — each page is its own chunk, so the landing
// page never downloads dashboard code and vice versa.
const Home = lazy(() => import("./pages/Home"));
const Login = lazy(() => import("./pages/Login"));
const Overview = lazy(() => import("./pages/Overview"));
const LeadIntakeForm = lazy(() => import("./pages/LeadIntakeForm"));
const LeadList = lazy(() => import("./pages/LeadList"));
const LeadDetail = lazy(() => import("./pages/LeadDetail"));
const GovernanceAuditLog = lazy(() => import("./pages/GovernanceAuditLog"));
const GovernanceDashboard = lazy(() => import("./pages/GovernanceDashboard"));
const CampaignList = lazy(() => import("./pages/CampaignList"));
const CampaignForm = lazy(() => import("./pages/CampaignForm"));
const CampaignDetail = lazy(() => import("./pages/CampaignDetail"));
const PropertyInventory = lazy(() => import("./pages/PropertyInventory"));
const SiteVisitList = lazy(() => import("./pages/SiteVisitList"));
const QuotationList = lazy(() => import("./pages/QuotationList"));
const Inbox = lazy(() => import("./pages/Inbox"));
const PortalPage = lazy(() => import("./pages/PortalPage"));

// Site map per UIUX_Design_V1.md §2.1 — routes are added incrementally per
// sprint (Project_Plan_V1.md), not stubbed empty ahead of need.
export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <ToastProvider>
        <BrowserRouter>
          <Suspense fallback={<RouteFallback />}>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/login" element={<Login />} />
              {/* Public: a lead opens this from a link we sent — no login. */}
              <Route path="/p/:token" element={<PortalPage />} />
              <Route path="/*" element={<AuthenticatedApp />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </ToastProvider>
    </MotionConfig>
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
      <AppShell>
        <Suspense fallback={<RouteFallback />}>
          <motion.div key={location.pathname} {...pageTransition}>
            <Routes>
              <Route path="/overview" element={<Overview />} />
              <Route path="/campaigns" element={<CampaignList />} />
              <Route path="/campaigns/new" element={<CampaignForm />} />
              <Route path="/campaigns/:campaignId" element={<CampaignDetail />} />
              <Route path="/inbox" element={<Inbox />} />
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
        </Suspense>
      </AppShell>
    </RequireAuth>
  );
}

// Thin top progress bar while a route chunk loads — never a blank screen.
function RouteFallback() {
  return (
    <div className="fixed top-0 inset-x-0 z-[60] h-0.5 overflow-hidden" role="progressbar" aria-label="Loading page">
      <div className="h-full w-1/3 bg-gradient-to-r from-primary to-info animate-[progress_1.1s_ease-in-out_infinite]" />
    </div>
  );
}
