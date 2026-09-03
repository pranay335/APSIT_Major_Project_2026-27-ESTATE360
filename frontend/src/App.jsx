import { BrowserRouter, Routes, Route, Link } from "react-router-dom";
import LeadIntakeForm from "./pages/LeadIntakeForm";

// Site map per UIUX_Design_V1.md §2.1 — routes are added incrementally per
// sprint (Project_Plan_V1.md), not stubbed empty ahead of need.
export default function App() {
  return (
    <BrowserRouter>
      <nav className="border-b px-6 py-3">
        <Link to="/leads/new" className="font-semibold">
          NEXUS
        </Link>
      </nav>
      <Routes>
        <Route path="/leads/new" element={<LeadIntakeForm />} />
        <Route path="*" element={<LeadIntakeForm />} />
      </Routes>
    </BrowserRouter>
  );
}
