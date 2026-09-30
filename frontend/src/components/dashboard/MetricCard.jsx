import { motion } from "framer-motion";
import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import AnimatedNumber from "../AnimatedNumber";
import Sparkline from "./Sparkline";
import { fadeUp } from "../animations/motion";

const TONES = {
  primary: { chip: "bg-primary/10 text-primary", line: "rgb(var(--primary))" },
  success: { chip: "bg-success/10 text-success", line: "rgb(var(--success))" },
  violet: { chip: "bg-info/10 text-info", line: "rgb(var(--violet))" },
  warning: { chip: "bg-warning/10 text-warning", line: "rgb(var(--warning))" },
};

// KPI tile: icon, label, animated real value, period-over-period change and
// a sparkline. `change` is a fraction (0.124 = +12.4%) or null when there is
// no comparable previous period — never a made-up number.
export default function MetricCard({ icon: Icon, label, value, change, context, series, tone = "primary" }) {
  const t = TONES[tone];
  const hasChange = change != null && Number.isFinite(change);
  const up = hasChange && change > 0;
  const flat = hasChange && change === 0;
  return (
    <motion.div variants={fadeUp} whileHover={{ y: -3 }} transition={{ type: "spring", stiffness: 400, damping: 30 }} className="card card-hover p-5">
      <div className="flex items-start justify-between">
        <span className={`w-9 h-9 rounded-xl flex items-center justify-center ${t.chip}`}>
          <Icon size={17} strokeWidth={1.9} />
        </span>
        <Sparkline data={series} color={t.line} />
      </div>
      <p className="mt-4 text-[13px] text-neutral">{label}</p>
      <div className="mt-1 flex items-baseline gap-2.5">
        <p className="text-[30px] leading-none font-semibold tracking-tight text-gray-900">
          <AnimatedNumber value={value} />
        </p>
        {hasChange && (
          <span
            className={`inline-flex items-center gap-0.5 text-xs font-medium ${
              flat ? "text-neutral" : up ? "text-success" : "text-danger"
            }`}
          >
            {flat ? <Minus size={13} /> : up ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
            {Math.abs(change * 100).toFixed(1)}%
          </span>
        )}
      </div>
      <p className="mt-2 text-xs text-neutral">{context}</p>
    </motion.div>
  );
}
