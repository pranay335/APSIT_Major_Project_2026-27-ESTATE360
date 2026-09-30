import { motion } from "framer-motion";
import { Bot, Sparkles, Gauge, Building2 } from "lucide-react";
import Reveal from "../animations/Reveal";
import { EASE } from "../animations/motion";

// Only AI capability the backend actually ships: the Qualification Agent,
// structured property matching, and scoring. Agents PROPOSE; the
// Governance Engine decides.
const CAPABILITIES = [
  {
    icon: Bot,
    title: "Qualification Agent",
    desc: "Runs a qualification call for a lead — only after governance allows it — and records the outcome, next-best action, and matched units.",
  },
  {
    icon: Building2,
    title: "Property matching",
    desc: "Ranks real inventory units against each lead's configuration, budget, and location preferences.",
  },
  {
    icon: Gauge,
    title: "Lead score & win probability",
    desc: "Deterministic, explainable scoring that updates as the lead moves through the pipeline.",
  },
];

export default function AISection() {
  return (
    <section id="ai" className="relative py-24 sm:py-32 scroll-mt-20">
      <div className="max-w-6xl mx-auto px-5 sm:px-6 grid lg:grid-cols-2 gap-12 lg:gap-16 items-center">
        <Reveal>
          <p className="eyebrow text-primary">AI, with guardrails</p>
          <h2 className="mt-3 text-3xl sm:text-[44px] leading-[1.1] font-semibold tracking-[-0.03em] text-gray-900">
            Agents propose.
            <br />
            <span className="gradient-text">Governance decides.</span>
          </h2>
          <p className="mt-4 text-base sm:text-lg text-neutral leading-relaxed">
            AI does the repetitive work — qualifying, matching, scoring — but never acts on a customer directly.
            Every outbound action an agent proposes is checked by the Governance Engine first.
          </p>
          <ul className="mt-8 space-y-4">
            {CAPABILITIES.map((c, i) => (
              <motion.li
                key={c.title}
                initial={{ opacity: 0, x: -10 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.45, delay: i * 0.08, ease: EASE }}
                className="flex gap-4"
              >
                <span className="shrink-0 w-10 h-10 rounded-xl bg-primary/10 text-primary flex items-center justify-center">
                  <c.icon size={18} strokeWidth={1.9} />
                </span>
                <div>
                  <p className="text-sm font-semibold text-gray-900">{c.title}</p>
                  <p className="text-sm text-neutral mt-0.5 leading-relaxed">{c.desc}</p>
                </div>
              </motion.li>
            ))}
          </ul>
        </Reveal>

        <Reveal delay={0.1}>
          <AgentTrace />
        </Reveal>
      </div>
    </section>
  );
}

// Illustrative trace of the propose → check → act loop (no customer data).
function AgentTrace() {
  const rows = [
    { who: "Qualification Agent", what: "proposes outbound call", tone: "text-gray-900" },
    { who: "Governance", what: "dnc_check · passed", tone: "text-success" },
    { who: "Governance", what: "calling_hours · passed", tone: "text-success" },
    { who: "Governance", what: "consent_check (call) · passed", tone: "text-success" },
    { who: "Decision", what: "Allowed — logged to audit trail", tone: "text-primary" },
  ];
  return (
    <div className="relative">
      <div className="absolute -inset-4 rounded-[28px] bg-gradient-to-br from-primary/15 via-transparent to-info/15 blur-2xl" aria-hidden="true" />
      <div className="relative card shadow-lift overflow-hidden">
        <div className="flex items-center gap-2 px-4 h-11 border-b border-gray-100 bg-gray-50/60">
          <span className="w-2.5 h-2.5 rounded-full bg-gray-300" />
          <span className="w-2.5 h-2.5 rounded-full bg-gray-300" />
          <span className="w-2.5 h-2.5 rounded-full bg-gray-300" />
          <span className="ml-3 text-xs text-neutral flex items-center gap-1.5">
            <Sparkles size={12} className="text-primary" /> agent run · rule trace
          </span>
        </div>
        <ol className="p-4 space-y-1 font-mono text-[12.5px]">
          {rows.map((r, i) => (
            <motion.li
              key={i}
              initial={{ opacity: 0, y: 6 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.35, delay: 0.3 + i * 0.22 }}
              className="flex gap-3 px-2 py-1.5 rounded-lg hover:bg-gray-50"
            >
              <span className="text-gray-400 tabular-nums">{String(i + 1).padStart(2, "0")}</span>
              <span className="text-neutral w-40 shrink-0 truncate">{r.who}</span>
              <span className={r.tone}>{r.what}</span>
            </motion.li>
          ))}
        </ol>
      </div>
    </div>
  );
}
