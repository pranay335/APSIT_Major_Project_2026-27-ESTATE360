import { motion } from "framer-motion";
import StatusBadge from "../components/StatusBadge";
import AnimatedNumber from "../components/AnimatedNumber";

const fadeUp = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0 },
};

const staggerContainer = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06 } },
};

// Standalone page. Does NOT touch App.jsx or any teammate's files besides
// this one route registration. All data is mock — replace each section's
// `mock*` constant with a real API call when the backend endpoint is ready.
const mockKPIs = {
  totalLeads: 1284,
  qualifiedLeads: 412,
  siteVisits: 156,
  bookings: 38,
};

const mockFunnelStages = [
  { label: "Leads", count: 1284 },
  { label: "Qualified", count: 412 },
  { label: "Site Visits", count: 156 },
  { label: "Bookings", count: 38 },
];

const mockChurnRisk = [
  { name: "Rohit Sharma", stage: "SiteVisitScheduled", daysStale: 12, risk: "High" },
  { name: "Anjali Mehta", stage: "Connected", daysStale: 9, risk: "High" },
  { name: "Vikram Rao", stage: "Qualified", daysStale: 6, risk: "Medium" },
  { name: "Sneha Iyer", stage: "AttemptedContact", daysStale: 4, risk: "Medium" },
  { name: "Karan Malhotra", stage: "New", daysStale: 3, risk: "Low" },
];

const mockDropout = [
  { stage: "Leads → Qualified", dropoutPct: 68 },
  { stage: "Qualified → Site Visit", dropoutPct: 62 },
  { stage: "Site Visit → Booking", dropoutPct: 76 },
];

const mockCampaigns = [
  { name: "Instagram Ads", leads: 420, bookings: 14, roi: 3.2 },
  { name: "99acres", leads: 310, bookings: 9, roi: 2.1 },
  { name: "MagicBricks", leads: 275, bookings: 8, roi: 1.9 },
  { name: "Google Search", leads: 190, bookings: 5, roi: 1.4 },
  { name: "Referral Program", leads: 89, bookings: 2, roi: 0.8 },
];

const mockGovernance = {
  status: "Online",
  safeMode: false,
  approvalsPending: 7,
  hardRulesBlockedToday: 3,
};

const mockActivity = [
  { time: "2 min ago", text: "Lead 'Priya Nair' moved to Qualified" },
  { time: "14 min ago", text: "Site visit scheduled for 'Arjun Kapoor'" },
  { time: "38 min ago", text: "Governance blocked outbound call outside TRAI hours" },
  { time: "1 hr ago", text: "Campaign 'Instagram Ads' budget updated" },
  { time: "2 hr ago", text: "Booking confirmed for 'Meera Pillai'" },
];

export default function Overview() {
  return (
    <motion.div
      variants={staggerContainer}
      initial="hidden"
      animate="show"
      className="max-w-6xl mx-auto px-6 py-8 space-y-6"
    >
      <motion.div variants={fadeUp} className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">Admin Overview</h1>
          <p className="text-sm text-neutral mt-1">A real-time snapshot of leads, campaigns, and governance health.</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full bg-success/10 text-success">
            <motion.span
              className="w-1.5 h-1.5 rounded-full bg-success"
              animate={{ opacity: [1, 0.4, 1] }}
              transition={{ duration: 2, repeat: Infinity, ease: "easeInOut" }}
            />
            Governance {mockGovernance.status}
          </span>
          <span className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full bg-blue-50 text-primary">
            {mockGovernance.approvalsPending} Approvals Pending
          </span>
        </div>
      </motion.div>

      <motion.div variants={staggerContainer} className="grid grid-cols-4 gap-4">
        <KPICard icon="👥" label="Total Leads" value={mockKPIs.totalLeads} gradient="from-blue-500 to-primary" />
        <KPICard icon="✓" label="Qualified Leads" value={mockKPIs.qualifiedLeads} gradient="from-emerald-500 to-success" />
        <KPICard icon="🏠" label="Site Visits" value={mockKPIs.siteVisits} gradient="from-purple-500 to-info" />
        <KPICard icon="📅" label="Bookings" value={mockKPIs.bookings} gradient="from-amber-500 to-warning" />
      </motion.div>

      <div className="grid grid-cols-2 gap-4">
        <motion.section variants={fadeUp} className="border border-gray-200 rounded-xl p-5 bg-white hover:shadow-md transition-shadow">
          <SectionHeader icon="📊" title="Lead Funnel" />
          <div className="space-y-3 mt-4">
            {mockFunnelStages.map((stage, i) => {
              const prev = i > 0 ? mockFunnelStages[i - 1].count : stage.count;
              const pct = Math.round((stage.count / mockFunnelStages[0].count) * 100);
              return (
                <div key={stage.label}>
                  <div className="flex items-center justify-between text-sm mb-1">
                    <span className="text-gray-700">{stage.label}</span>
                    <span className="font-medium text-gray-900">{stage.count.toLocaleString()}</span>
                  </div>
                  <div className="w-full bg-gray-100 rounded-full h-2">
                    <div className="bg-primary h-2 rounded-full" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </motion.section>

        <motion.section variants={fadeUp} className="border border-gray-200 rounded-xl p-5 bg-white hover:shadow-md transition-shadow">
          <SectionHeader icon="⚠" title="Stage Dropout Analysis" />
          <div className="space-y-3 mt-4">
            {mockDropout.map((d) => (
              <div key={d.stage} className="flex items-center justify-between text-sm">
                <span className="text-gray-700">{d.stage}</span>
                <span className="font-medium text-warning">{d.dropoutPct}% drop-off</span>
              </div>
            ))}
          </div>
        </motion.section>
      </div>

      <div className="grid grid-cols-3 gap-4">
        <motion.section variants={fadeUp} className="border border-gray-200 rounded-xl p-5 bg-white col-span-2 hover:shadow-md transition-shadow">
          <SectionHeader icon="🔥" title="Churn Risk" />
          <table className="w-full text-sm mt-4 border-collapse">
            <thead>
              <tr className="text-left text-neutral border-b border-gray-100">
                <th className="py-2 font-medium">Lead</th>
                <th className="py-2 font-medium">Stage</th>
                <th className="py-2 font-medium">Stale (days)</th>
                <th className="py-2 font-medium">Risk</th>
              </tr>
            </thead>
            <tbody>
              {mockChurnRisk.map((lead) => (
                <tr key={lead.name} className="border-b border-gray-50 last:border-b-0">
                  <td className="py-2.5 text-gray-900">{lead.name}</td>
                  <td className="py-2.5">
                    <StatusBadge stage={lead.stage} />
                  </td>
                  <td className="py-2.5 text-neutral">{lead.daysStale}</td>
                  <td className="py-2.5">
                    <RiskBadge risk={lead.risk} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </motion.section>

        <motion.section variants={fadeUp} className="border border-gray-200 rounded-xl p-5 bg-white hover:shadow-md transition-shadow">
          <SectionHeader icon="🛡" title="Governance Engine Health" />
          <div className="space-y-3 mt-4 text-sm">
            <div className="flex items-center justify-between">
              <span className="text-neutral">Status</span>
              <span className="font-medium text-success">{mockGovernance.status}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-neutral">Safe Mode</span>
              <span className="font-medium text-gray-900">{mockGovernance.safeMode ? "Active" : "Inactive"}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-neutral">Approvals Pending</span>
              <span className="font-medium text-gray-900">{mockGovernance.approvalsPending}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-neutral">Hard Rules Blocked Today</span>
              <span className="font-medium text-danger">{mockGovernance.hardRulesBlockedToday}</span>
            </div>
          </div>
        </motion.section>
      </div>

      <motion.section variants={fadeUp} className="border border-gray-200 rounded-xl p-5 bg-white hover:shadow-md transition-shadow">
        <SectionHeader icon="📣" title="Campaign Performance" />
        <table className="w-full text-sm mt-4 border-collapse">
          <thead>
            <tr className="text-left text-neutral border-b border-gray-100">
              <th className="py-2 font-medium">Campaign</th>
              <th className="py-2 font-medium">Leads</th>
              <th className="py-2 font-medium">Bookings</th>
              <th className="py-2 font-medium">ROI</th>
            </tr>
          </thead>
          <tbody>
            {mockCampaigns.map((c) => (
              <tr key={c.name} className="border-b border-gray-50 last:border-b-0">
                <td className="py-2.5 text-gray-900 font-medium">{c.name}</td>
                <td className="py-2.5 text-neutral">{c.leads.toLocaleString()}</td>
                <td className="py-2.5 text-neutral">{c.bookings}</td>
                <td className="py-2.5">
                  <ROIBadge roi={c.roi} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </motion.section>

      <motion.section variants={fadeUp} className="border border-gray-200 rounded-xl p-5 bg-white hover:shadow-md transition-shadow">
        <SectionHeader icon="🕐" title="Live Activity Feed" />
        <ul className="space-y-3 mt-4">
          {mockActivity.map((a, i) => (
            <li key={i} className="flex items-start gap-3 text-sm">
              <ActivityDot />
              <div>
                <p className="text-gray-900">{a.text}</p>
                <p className="text-xs text-neutral mt-0.5">{a.time}</p>
              </div>
            </li>
          ))}
        </ul>
      </motion.section>
    </motion.div>
  );
}

function KPICard({ icon, label, value, gradient }) {
  return (
    <motion.div
      variants={fadeUp}
      whileHover={{ y: -2 }}
      className="border border-gray-200 rounded-xl p-4 bg-white flex items-center gap-3 hover:shadow-md transition-shadow"
    >
      <span className={`w-10 h-10 rounded-lg bg-gradient-to-br ${gradient} text-white flex items-center justify-center text-lg shrink-0 shadow-sm`}>
        {icon}
      </span>
      <div>
        <p className="text-xs text-neutral">{label}</p>
        <p className="text-xl font-semibold text-gray-900">
          <AnimatedNumber value={value} />
        </p>
      </div>
    </motion.div>
  );
}

function RiskBadge({ risk }) {
  const styles = {
    High: "bg-danger/10 text-danger",
    Medium: "bg-warning/10 text-warning",
    Low: "bg-success/10 text-success",
  };
  return (
    <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${styles[risk] ?? "bg-gray-100 text-gray-700"}`}>
      {risk}
    </span>
  );
}

function ROIBadge({ roi }) {
  const positive = roi >= 1.5;
  return (
    <span className={`text-xs font-medium ${positive ? "text-success" : "text-warning"}`}>
      {roi.toFixed(1)}x
    </span>
  );
}

function ActivityDot() {
  return <span className="w-2 h-2 rounded-full bg-primary mt-1.5 shrink-0" />;
}

function SectionHeader({ icon, title }) {
  return (
    <h2 className="flex items-center gap-2 text-sm font-semibold text-gray-900">
      <span className="text-primary text-xs">{icon}</span>
      {title}
    </h2>
  );
}
