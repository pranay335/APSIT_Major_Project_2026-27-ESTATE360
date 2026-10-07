import { useId } from "react";
import { motion } from "framer-motion";

// Pill-style tab group with a sliding active indicator (framer layoutId).
export default function SegmentedControl({ options, value, onChange, ariaLabel, size = "md" }) {
  const layoutId = useId();
  const pad = size === "sm" ? "px-2.5 h-7 text-xs" : "px-3 h-8 text-[13px]";
  return (
    <div role="tablist" aria-label={ariaLabel} className="inline-flex items-center p-1 rounded-xl bg-gray-100 border border-gray-200/70">
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(opt.value)}
            className={`relative ${pad} rounded-lg font-medium transition-colors ${
              active ? "text-gray-900" : "text-neutral hover:text-gray-800"
            }`}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                className="absolute inset-0 rounded-lg bg-surface shadow-xs border border-gray-200/70"
                transition={{ type: "spring", stiffness: 500, damping: 38 }}
              />
            )}
            <span className="relative">{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}
