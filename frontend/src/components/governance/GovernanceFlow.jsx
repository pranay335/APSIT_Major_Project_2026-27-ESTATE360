import { Fragment } from "react";
import { motion } from "framer-motion";
import { Zap, ListChecks, Scale, GitBranch, ScrollText } from "lucide-react";
import { EASE } from "../animations/motion";

// ACTION → RULE CHECK → POLICY EVALUATION → DECISION → AUDIT LOG.
// Mirrors how backend/app/services/governance/service.py actually decides:
// deterministic hard rules first, thresholds escalate, every decision logged.
const STEPS = [
  { key: "action", label: "Action", sub: "Agent or user proposes", icon: Zap },
  { key: "rules", label: "Rule check", sub: "DNC · hours · consent · DLT", icon: ListChecks },
  { key: "policy", label: "Policy evaluation", sub: "Discount & deal thresholds", icon: Scale },
  { key: "decision", label: "Decision", sub: "Allowed · Blocked · Escalated", icon: GitBranch },
  { key: "audit", label: "Audit log", sub: "Immutable rule trace", icon: ScrollText },
];

// `stats` (optional) maps a step key to a small real figure shown under it.
export default function GovernanceFlow({ stats = {}, vertical = false, tone = "default" }) {
  const onDark = tone === "dark";
  return (
    <ol className={`flex ${vertical ? "flex-col" : "flex-col md:flex-row md:items-stretch"} gap-0`}>
      {STEPS.map((step, i) => {
        const Icon = step.icon;
        const isDecision = step.key === "decision";
        return (
          <Fragment key={step.key}>
            <motion.li
              initial={{ opacity: 0, y: 10 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-40px" }}
              transition={{ duration: 0.45, delay: i * 0.1, ease: EASE }}
              className={`flex-1 min-w-0 rounded-2xl p-4 flex ${vertical ? "items-center gap-4" : "items-center gap-4 md:flex-col md:items-start md:gap-3"} ${
                onDark ? "bg-white/[0.04] border border-white/10" : "bg-surface border border-gray-200 shadow-xs"
              }`}
            >
              <span
                className={`shrink-0 w-10 h-10 rounded-xl flex items-center justify-center ${
                  isDecision ? "bg-gradient-to-br from-primary to-info text-white shadow-glow" : onDark ? "bg-white/10 text-blue-200" : "bg-primary/10 text-primary"
                }`}
              >
                <Icon size={18} strokeWidth={1.9} />
              </span>
              <div className="min-w-0">
                <p className={`text-[11px] font-medium tabular-nums ${onDark ? "text-slate-400" : "text-neutral"}`}>Step {i + 1}</p>
                <p className={`text-sm font-semibold ${onDark ? "text-white" : "text-gray-900"}`}>{step.label}</p>
                <p className={`text-xs mt-0.5 ${onDark ? "text-slate-400" : "text-neutral"}`}>{step.sub}</p>
                {stats[step.key] != null && <div className="mt-2">{stats[step.key]}</div>}
              </div>
            </motion.li>
            {i < STEPS.length - 1 && (
              <li aria-hidden="true" className={`flex items-center justify-center ${vertical ? "h-6" : "h-6 md:h-auto md:w-6"}`}>
                <span className={`${vertical ? "flow-y w-[2px] h-full" : "flow-y w-[2px] h-full md:flow-x md:h-[2px] md:w-full"} rounded-full ${onDark ? "!bg-white/10" : ""}`} />
              </li>
            )}
          </Fragment>
        );
      })}
    </ol>
  );
}
