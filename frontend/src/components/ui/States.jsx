import { AlertTriangle, RotateCw } from "lucide-react";

// Empty / error / loading states shared by every page — never a bare
// "Loading..." or a blank screen (design system §26-28).

export function EmptyState({ icon: Icon, title, description, action, className = "" }) {
  return (
    <div className={`card flex flex-col items-center text-center px-6 py-14 ${className}`}>
      <div className="relative mb-5">
        <div className="absolute inset-0 rounded-2xl bg-primary/20 blur-xl" aria-hidden="true" />
        <div className="relative w-14 h-14 rounded-2xl bg-gradient-to-br from-gray-50 to-gray-100 border border-gray-200 flex items-center justify-center text-primary">
          {Icon && <Icon size={24} strokeWidth={1.75} />}
        </div>
      </div>
      <p className="text-base font-semibold text-gray-900">{title}</p>
      {description && <p className="text-sm text-neutral mt-1.5 max-w-sm">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorState({ title = "Something went wrong", description, onRetry, className = "" }) {
  return (
    <div role="alert" className={`card flex flex-col items-center text-center px-6 py-12 ${className}`}>
      <div className="w-12 h-12 rounded-2xl bg-danger/10 text-danger flex items-center justify-center mb-4">
        <AlertTriangle size={22} strokeWidth={1.75} />
      </div>
      <p className="text-base font-semibold text-gray-900">{title}</p>
      {description && <p className="text-sm text-neutral mt-1.5 max-w-sm">{description}</p>}
      {onRetry && (
        <button onClick={onRetry} className="btn-secondary mt-5">
          <RotateCw size={14} /> Retry
        </button>
      )}
    </div>
  );
}

// Inline, compact error for a single section rather than the whole page.
export function InlineError({ children }) {
  return (
    <p role="alert" className="flex items-center gap-2 text-sm text-danger bg-danger/5 border border-danger/15 rounded-xl px-3 py-2">
      <AlertTriangle size={14} className="shrink-0" />
      {children}
    </p>
  );
}

export function Skeleton({ className = "" }) {
  return <div className={`skeleton ${className}`} aria-hidden="true" />;
}

export function KpiSkeletonGrid({ count = 4 }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4" aria-busy="true" aria-label="Loading metrics">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="card p-5">
          <Skeleton className="h-8 w-8 rounded-xl" />
          <Skeleton className="h-3 w-24 mt-4" />
          <Skeleton className="h-7 w-20 mt-2" />
          <Skeleton className="h-3 w-32 mt-3" />
        </div>
      ))}
    </div>
  );
}

export function TableSkeleton({ rows = 6, cols = 5 }) {
  return (
    <div className="card overflow-hidden" aria-busy="true" aria-label="Loading table">
      <div className="px-4 py-3 border-b border-gray-200 bg-gray-50/60 flex gap-6">
        {Array.from({ length: cols }).map((_, i) => (
          <Skeleton key={i} className="h-3 w-20" />
        ))}
      </div>
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="px-4 py-3.5 border-b border-gray-100 last:border-0 flex gap-6 items-center">
          {Array.from({ length: cols }).map((_, c) => (
            <Skeleton key={c} className={`h-3.5 ${c === 0 ? "w-36" : "w-20"}`} />
          ))}
        </div>
      ))}
    </div>
  );
}

// Detail page: breadcrumb, header card, tab strip, content blocks.
export function DetailPageSkeleton() {
  return (
    <div className="page space-y-5" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-3 w-40" />
      <div className="card p-6 flex items-center gap-4">
        <Skeleton className="w-12 h-12 rounded-2xl" />
        <div className="space-y-2 flex-1">
          <Skeleton className="h-6 w-56" />
          <Skeleton className="h-3 w-80 max-w-full" />
        </div>
      </div>
      <div className="flex gap-4 border-b border-gray-200 pb-3">
        {[0, 1, 2, 3, 4].map((i) => (
          <Skeleton key={i} className="h-4 w-20" />
        ))}
      </div>
      <KpiSkeletonGrid />
      <Skeleton className="h-48 w-full rounded-2xl" />
    </div>
  );
}

export function CardGridSkeleton({ count = 6, className = "grid sm:grid-cols-2 lg:grid-cols-3 gap-4" }) {
  return (
    <div className={className} aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="card p-5">
          <Skeleton className="h-28 w-full rounded-xl" />
          <Skeleton className="h-4 w-2/3 mt-4" />
          <Skeleton className="h-3 w-1/2 mt-2" />
          <Skeleton className="h-3 w-3/4 mt-4" />
        </div>
      ))}
    </div>
  );
}
