import { motion } from "framer-motion";
import { ShieldCheck } from "lucide-react";
import Reveal from "../animations/Reveal";
import GovernanceFlow from "../governance/GovernanceFlow";
import { GOVERNANCE_RULES } from "./data";
import { EASE } from "../animations/motion";

// Governance is the differentiator, so it gets the one deep-navy band on
// the page — the same look in light and dark mode.
export default function GovernanceSection() {
  return (
    <section id="governance" className="relative scroll-mt-20 px-3 sm:px-4">
      <div className="relative max-w-7xl mx-auto overflow-hidden rounded-[28px] bg-[#0B1120] text-white py-20 sm:py-28">
        <div className="absolute inset-0 bg-[linear-gradient(rgb(255_255_255/0.03)_1px,transparent_1px),linear-gradient(90deg,rgb(255_255_255/0.03)_1px,transparent_1px)] bg-[size:44px_44px] [mask-image:radial-gradient(ellipse_at_center,black,transparent_75%)]" aria-hidden="true" />
        <div className="absolute -top-32 left-1/4 w-[520px] h-[360px] rounded-full bg-blue-600/20 blur-[120px]" aria-hidden="true" />
        <div className="absolute -bottom-40 right-0 w-[480px] h-[360px] rounded-full bg-violet-600/20 blur-[120px]" aria-hidden="true" />

        <div className="relative max-w-6xl mx-auto px-5 sm:px-8">
          <div className="grid lg:grid-cols-[1fr_1.1fr] gap-12 lg:gap-16 items-start">
            <Reveal>
              <span className="inline-flex items-center gap-2 h-7 px-3 rounded-full bg-white/[0.06] border border-white/10 text-xs font-medium text-blue-200">
                <ShieldCheck size={13} /> Governance engine
              </span>
              <h2 className="mt-5 text-3xl sm:text-[44px] leading-[1.1] font-semibold tracking-[-0.03em]">
                Every sensitive action passes through{" "}
                <span className="bg-gradient-to-r from-blue-300 via-indigo-300 to-violet-300 bg-clip-text text-transparent">enforceable rules.</span>
              </h2>
              <p className="mt-5 text-base sm:text-lg text-slate-400 leading-relaxed">
                Hard rules are deterministic — no LLM in the decision path. The same input always produces the same
                decision, and every decision is written to an audit log with its full rule trace.
              </p>

              <ul className="mt-8 grid sm:grid-cols-2 gap-3">
                {GOVERNANCE_RULES.map((r, i) => (
                  <motion.li
                    key={r.name}
                    initial={{ opacity: 0, y: 10 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true }}
                    transition={{ duration: 0.4, delay: 0.1 + i * 0.05, ease: EASE }}
                    className="rounded-xl bg-white/[0.04] border border-white/10 p-3.5 hover:bg-white/[0.07] transition-colors"
                  >
                    <p className="flex items-center gap-2 text-sm font-medium">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shadow-[0_0_8px_rgb(52_211_153/0.8)]" />
                      {r.name}
                    </p>
                    <p className="text-xs text-slate-400 mt-1 leading-relaxed">{r.detail}</p>
                  </motion.li>
                ))}
              </ul>
            </Reveal>

            <Reveal delay={0.15} className="lg:pt-4">
              <GovernanceFlow vertical tone="dark" />
            </Reveal>
          </div>
        </div>
      </div>
    </section>
  );
}
