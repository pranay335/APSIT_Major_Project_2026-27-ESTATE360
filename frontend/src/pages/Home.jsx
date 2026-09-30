import { lazy, Suspense } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";

// Shares the same three.js chunk Login.jsx already code-splits — visiting
// either page loads it once, not twice.
const ThreeBackground = lazy(() => import("../components/ThreeBackground"));

const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0 },
};
const staggerContainer = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08 } },
};

// The modules that actually exist and work end-to-end (backend-tested) —
// this page describes real capability, not aspirational marketing copy.
const FEATURES = [
  { icon: "📣", title: "Campaign Management", desc: "Parent/Child campaign hierarchy with real cost-per-lead, qualification rate, and ROI analytics." },
  { icon: "👥", title: "Lead Pipeline", desc: "Automatic deduplication, per-channel consent, and a deterministic Lead Score & Win Probability." },
  { icon: "🛡", title: "Governance Engine", desc: "DNC, calling-hours, consent, DLT, discount-threshold, and high-value-deal rules — enforced, not optional." },
  { icon: "🏠", title: "Property Matching", desc: "Structured attribute matching against real inventory — configuration, budget, and location fit." },
  { icon: "🤝", title: "Deal Pipeline", desc: "Qualified → Site Visit → Negotiation → Booked → Registered, every stage transition governed and audited." },
  { icon: "📄", title: "Quotations & Booking", desc: "Versioned quotations with discount approval workflows, real payment schedules, and a mandatory human dispatch gate." },
];

const PIPELINE_STAGES = ["Campaign", "Lead", "Qualification", "Deal", "Site Visit", "Quotation", "Booking"];

export default function Home() {
  return (
    <div className="min-h-screen bg-gray-50">
      <PublicNav />

      <section className="relative overflow-hidden bg-gradient-to-b from-blue-50/60 via-white to-gray-50">
        <Suspense fallback={null}>
          <ThreeBackground className="absolute inset-0 pointer-events-none opacity-70" />
        </Suspense>

        <motion.div
          variants={staggerContainer}
          initial="hidden"
          animate="show"
          className="relative max-w-4xl mx-auto px-6 pt-24 pb-20 text-center"
        >
          <motion.span
            variants={fadeUp}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1 rounded-full bg-blue-50 text-primary mb-5"
          >
            <span className="w-1.5 h-1.5 rounded-full bg-primary" />
            Governance-first AI-powered real estate CRM
          </motion.span>

          <motion.h1 variants={fadeUp} className="text-4xl sm:text-5xl font-semibold text-gray-900 tracking-tight">
            Every lead, deal, and decision —
            <br />
            <span className="bg-gradient-to-r from-primary to-info bg-clip-text text-transparent">governed end to end.</span>
          </motion.h1>

          <motion.p variants={fadeUp} className="text-base text-neutral mt-5 max-w-xl mx-auto">
            Estate360 runs the full pipeline from campaign to booking — with a real compliance engine
            (DNC, TRAI calling hours, consent, discount approval) enforced at every step, not bolted on after.
          </motion.p>

          <motion.div variants={fadeUp} className="mt-8 flex items-center justify-center gap-3">
            <Link
              to="/login"
              className="bg-primary text-white text-sm font-medium rounded-lg px-6 py-3 hover:bg-primary/90 shadow-md shadow-primary/20 transition-colors"
            >
              Sign in to Dashboard
            </Link>
          </motion.div>
        </motion.div>
      </section>

      <motion.section
        variants={staggerContainer}
        initial="hidden"
        whileInView="show"
        viewport={{ once: true, margin: "-80px" }}
        className="max-w-5xl mx-auto px-6 py-16"
      >
        <motion.div variants={fadeUp} className="text-center mb-10">
          <h2 className="text-2xl font-semibold text-gray-900">A real pipeline, not a demo shell</h2>
          <p className="text-sm text-neutral mt-2">Every stage below is a working module with its own governance checks.</p>
        </motion.div>

        <motion.div variants={fadeUp} className="flex flex-wrap items-center justify-center gap-2 mb-14">
          {PIPELINE_STAGES.map((stage, i) => (
            <div key={stage} className="flex items-center gap-2">
              <span className="text-xs font-medium px-3 py-1.5 rounded-full bg-white border border-gray-200 text-gray-700">
                {stage}
              </span>
              {i < PIPELINE_STAGES.length - 1 && <span className="text-gray-300">→</span>}
            </div>
          ))}
        </motion.div>

        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {FEATURES.map((f) => (
            <motion.div
              key={f.title}
              variants={fadeUp}
              whileHover={{ y: -3 }}
              className="border border-gray-200 rounded-xl p-5 bg-white hover:shadow-md transition-shadow"
            >
              <span className="w-10 h-10 rounded-lg bg-gradient-to-br from-primary to-info text-white flex items-center justify-center text-lg shadow-sm mb-3">
                {f.icon}
              </span>
              <h3 className="text-sm font-semibold text-gray-900">{f.title}</h3>
              <p className="text-sm text-neutral mt-1.5">{f.desc}</p>
            </motion.div>
          ))}
        </div>
      </motion.section>

      <footer className="border-t border-gray-200 py-8">
        <p className="text-center text-xs text-neutral">Estate360 — A. P. Shah Institute of Technology · Group 14</p>
      </footer>
    </div>
  );
}

function PublicNav() {
  return (
    <nav className="border-b border-gray-200 bg-white/80 backdrop-blur-sm px-6 py-4 flex items-center justify-between sticky top-0 z-20">
      <span className="flex items-center gap-2 font-semibold text-gray-900">
        <span className="w-7 h-7 rounded-lg bg-gradient-to-br from-primary to-info text-white flex items-center justify-center text-xs shadow-sm shadow-primary/30">
          E
        </span>
        Estate360
      </span>
      <Link
        to="/login"
        className="bg-primary text-white text-sm font-medium rounded-lg px-4 py-2 hover:bg-primary/90 transition-colors"
      >
        Login
      </Link>
    </nav>
  );
}
