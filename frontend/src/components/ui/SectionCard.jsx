import { motion } from "framer-motion";
import { fadeUp } from "../animations/motion";

// Standard dashboard panel: icon + title + optional subtitle and actions.
export default function SectionCard({ icon: Icon, title, subtitle, actions, children, className = "", bodyClassName = "p-5 pt-4" }) {
  return (
    <motion.section variants={fadeUp} className={`card overflow-hidden ${className}`}>
      <header className="flex items-start justify-between gap-3 px-5 pt-5">
        <div className="flex items-start gap-3 min-w-0">
          {Icon && (
            <span className="shrink-0 w-8 h-8 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center">
              <Icon size={16} strokeWidth={1.9} />
            </span>
          )}
          <div className="min-w-0">
            <h2 className="text-[15px] font-semibold text-gray-900 leading-8">{title}</h2>
            {subtitle && <p className="text-xs text-neutral -mt-1">{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="shrink-0 flex items-center gap-2">{actions}</div>}
      </header>
      <div className={bodyClassName}>{children}</div>
    </motion.section>
  );
}
