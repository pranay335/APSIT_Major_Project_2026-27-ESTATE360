import { useId } from "react";
import { motion } from "framer-motion";

// Underline tabs with a sliding indicator. `tabs`: [{ id, label, icon }].
export default function Tabs({ tabs, value, onChange, ariaLabel }) {
  const layoutId = useId();
  return (
    <div role="tablist" aria-label={ariaLabel} className="flex items-center gap-1 border-b border-gray-200 mb-5 overflow-x-auto overflow-y-hidden -mx-4 px-4 sm:mx-0 sm:px-0">
      {tabs.map((t) => {
        const active = t.id === value;
        const Icon = t.icon;
        return (
          <button
            key={t.id}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(t.id)}
            className={`relative flex items-center gap-1.5 text-sm px-3 py-3 whitespace-nowrap transition-colors ${
              active ? "text-gray-900 font-medium" : "text-neutral hover:text-gray-800"
            }`}
          >
            {Icon && <Icon size={15} className={active ? "text-primary" : ""} strokeWidth={1.9} />}
            {t.label}
            {active && (
              <motion.span
                layoutId={layoutId}
                className="absolute left-2 right-2 bottom-0 h-0.5 rounded-full bg-gradient-to-r from-primary to-info"
                transition={{ type: "spring", stiffness: 500, damping: 38 }}
              />
            )}
          </button>
        );
      })}
    </div>
  );
}
