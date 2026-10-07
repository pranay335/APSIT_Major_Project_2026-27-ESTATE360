import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";

// One header for every in-app page — same type scale, spacing, and action
// placement everywhere (design system §36).
export default function PageHeader({ eyebrow, title, description, actions, breadcrumbs }) {
  return (
    <header className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between mb-6 sm:mb-8">
      <div className="min-w-0">
        {breadcrumbs?.length > 0 && (
          <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-xs text-neutral mb-2">
            {breadcrumbs.map((b, i) => (
              <span key={b.label} className="flex items-center gap-1">
                {i > 0 && <ChevronRight size={12} className="text-gray-400" />}
                {b.to ? (
                  <Link to={b.to} className="hover:text-gray-900 transition-colors">
                    {b.label}
                  </Link>
                ) : (
                  <span className="text-gray-700">{b.label}</span>
                )}
              </span>
            ))}
          </nav>
        )}
        {eyebrow && <p className="eyebrow mb-1.5">{eyebrow}</p>}
        <h1 className="text-[28px] sm:text-[32px] leading-tight font-semibold text-gray-900">{title}</h1>
        {description && <p className="text-sm sm:text-[15px] text-neutral mt-1.5 max-w-2xl">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </header>
  );
}
