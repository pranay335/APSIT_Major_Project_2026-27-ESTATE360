import { motion } from "framer-motion";
import { Megaphone, Users, ShieldCheck, Building2, Handshake, FileCheck2, Check } from "lucide-react";
import Reveal from "../animations/Reveal";
import { EASE } from "../animations/motion";

// The modules that actually exist and work end-to-end (backend-tested) —
// this section describes real capability, not aspirational marketing copy.
const FEATURES = [
  { icon: Megaphone, title: "Campaign Management", desc: "Parent/child campaign hierarchy with real cost-per-lead, qualification rate, and ROI analytics.", Viz: BarsViz },
  { icon: Users, title: "Lead Pipeline", desc: "Automatic deduplication, per-channel consent, and a deterministic Lead Score & Win Probability.", Viz: FunnelViz },
  { icon: ShieldCheck, title: "Governance Engine", desc: "DNC, calling-hours, consent, DLT, discount-threshold, and high-value-deal rules — enforced, not optional.", Viz: ShieldViz },
  { icon: Building2, title: "Property Matching", desc: "Structured attribute matching against real inventory — configuration, budget, and location fit.", Viz: PropertyViz },
  { icon: Handshake, title: "Deal Pipeline", desc: "Qualified → Site Visit → Quotation Sent → Quotation Approved → Booked → Won, every stage transition governed and audited.", Viz: TimelineViz },
  { icon: FileCheck2, title: "Quotations & Booking", desc: "Versioned quotations with discount approval workflows, real payment schedules, and a mandatory human dispatch gate.", Viz: DocumentViz },
];

export default function FeatureGrid() {
  return (
    <section id="platform" className="relative py-24 sm:py-32 scroll-mt-20">
      <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-gray-200 to-transparent" aria-hidden="true" />
      <div className="max-w-6xl mx-auto px-5 sm:px-6">
        <Reveal className="max-w-2xl">
          <p className="eyebrow text-primary">Platform</p>
          <h2 className="mt-3 text-3xl sm:text-[44px] leading-[1.1] font-semibold tracking-[-0.03em] text-gray-900">
            One system for the entire sales lifecycle.
          </h2>
          <p className="mt-4 text-base sm:text-lg text-neutral">
            Six working modules, one data model, one governance layer — from first touch to registered booking.
          </p>
        </Reveal>

        <div className="mt-14 grid sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5">
          {FEATURES.map((f, i) => (
            <motion.article
              key={f.title}
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-60px" }}
              transition={{ duration: 0.55, delay: (i % 3) * 0.08, ease: EASE }}
              className="group relative card p-6 flex flex-col transition-all duration-300 hover:-translate-y-1 hover:border-primary/30 hover:shadow-lift"
            >
              <div className="absolute inset-0 rounded-2xl opacity-0 group-hover:opacity-100 transition-opacity duration-300 bg-[radial-gradient(400px_160px_at_50%_0%,rgb(var(--primary)/0.07),transparent)] pointer-events-none" aria-hidden="true" />
              <span className="relative w-10 h-10 rounded-xl flex items-center justify-center bg-gray-100 text-gray-700 transition-colors duration-300 group-hover:bg-gradient-to-br group-hover:from-primary group-hover:to-info group-hover:text-white">
                <f.icon size={19} strokeWidth={1.8} />
              </span>
              <h3 className="relative mt-5 text-[17px] font-semibold text-gray-900">{f.title}</h3>
              <p className="relative mt-2 text-sm leading-relaxed text-neutral flex-1">{f.desc}</p>
              <div className="relative mt-6 h-24 rounded-xl bg-gray-50 border border-gray-100 overflow-hidden flex items-center justify-center">
                <f.Viz />
              </div>
            </motion.article>
          ))}
        </div>
      </div>
    </section>
  );
}

// --- Micro visualizations (pure CSS/SVG, animate on card hover) -----------

function BarsViz() {
  const bars = [38, 55, 44, 70, 62, 88];
  return (
    <div className="flex items-end gap-2 h-16" aria-hidden="true">
      {bars.map((h, i) => (
        <span
          key={i}
          className="w-3.5 rounded-t-md bg-gradient-to-t from-primary/70 to-info/70 origin-bottom transition-transform duration-500 scale-y-[0.55] group-hover:scale-y-100"
          style={{ height: `${h}%`, transitionDelay: `${i * 45}ms` }}
        />
      ))}
    </div>
  );
}

function FunnelViz() {
  const rows = [100, 72, 46, 24];
  return (
    <div className="w-40 flex flex-col items-center gap-1.5" aria-hidden="true">
      {rows.map((w, i) => (
        <span
          key={i}
          className="h-3 rounded-full bg-primary/20 group-hover:bg-primary/60 transition-all duration-500"
          style={{ width: `${w}%`, transitionDelay: `${i * 70}ms`, opacity: 1 - i * 0.12 }}
        />
      ))}
    </div>
  );
}

function ShieldViz() {
  return (
    <div className="relative flex items-center justify-center" aria-hidden="true">
      <span className="absolute w-12 h-12 rounded-full border-2 border-success/40 opacity-0 group-hover:opacity-100 group-hover:animate-pulse-ring" />
      <span className="absolute w-16 h-16 rounded-full border border-success/20" />
      <span className="relative w-10 h-10 rounded-full bg-success/10 text-success flex items-center justify-center">
        <ShieldCheck size={20} strokeWidth={1.8} />
      </span>
      <span className="absolute left-full ml-4 pill-success opacity-60 group-hover:opacity-100 transition-opacity">Online</span>
    </div>
  );
}

function PropertyViz() {
  return (
    <div className="flex items-end gap-2" aria-hidden="true">
      {[0, 1, 2].map((i) => (
        <div
          key={i}
          className={`w-14 rounded-lg bg-surface border border-gray-200 p-1.5 transition-all duration-300 ${
            i === 1 ? "group-hover:-translate-y-2 group-hover:border-primary/50 group-hover:shadow-glow" : "opacity-70"
          }`}
        >
          <div className={`h-7 rounded-md ${i === 1 ? "bg-gradient-to-br from-primary/40 to-info/40" : "bg-gray-100"}`} />
          <div className="h-1.5 w-8 rounded-full bg-gray-200 mt-1.5" />
          <div className="h-1.5 w-5 rounded-full bg-gray-100 mt-1" />
        </div>
      ))}
    </div>
  );
}

function TimelineViz() {
  const stages = 5;
  return (
    <div className="relative w-48 h-6 flex items-center" aria-hidden="true">
      <span className="absolute inset-x-0 h-0.5 bg-gray-200 rounded-full" />
      <span className="absolute left-0 h-0.5 w-[25%] group-hover:w-[75%] bg-gradient-to-r from-primary to-info rounded-full transition-all duration-700" />
      <div className="relative w-full flex justify-between">
        {Array.from({ length: stages }).map((_, i) => (
          <span
            key={i}
            className={`w-3 h-3 rounded-full border-2 transition-colors duration-300 ${
              i <= 1 ? "bg-primary border-primary" : i <= 3 ? "bg-surface border-gray-300 group-hover:bg-primary group-hover:border-primary" : "bg-surface border-gray-300"
            }`}
            style={{ transitionDelay: `${i * 120}ms` }}
          />
        ))}
      </div>
    </div>
  );
}

function DocumentViz() {
  return (
    <div className="relative" aria-hidden="true">
      <div className="w-16 h-20 rounded-lg bg-surface border border-gray-200 p-2 space-y-1.5 shadow-xs">
        <div className="h-1.5 w-8 rounded-full bg-gray-300" />
        <div className="h-1 w-full rounded-full bg-gray-100" />
        <div className="h-1 w-full rounded-full bg-gray-100" />
        <div className="h-1 w-3/4 rounded-full bg-gray-100" />
        <div className="h-1.5 w-6 rounded-full bg-primary/30 mt-2" />
      </div>
      <span className="absolute -right-3 -bottom-2 w-8 h-8 rounded-full bg-success text-white flex items-center justify-center shadow-md scale-0 group-hover:scale-100 transition-transform duration-300 ease-out">
        <Check size={16} strokeWidth={2.5} />
      </span>
    </div>
  );
}
