import { useId } from "react";

// Estate360 mark — a geometric "E" built from three floors on a spine,
// inside a rounded tile. Pure SVG so it stays crisp at every size.
export function LogoMark({ size = 28, className = "" }) {
  const id = useId();
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" className={className} aria-hidden="true">
      <defs>
        <linearGradient id={`${id}-g`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#2563EB" />
          <stop offset="0.55" stopColor="#4F46E5" />
          <stop offset="1" stopColor="#7C3AED" />
        </linearGradient>
        <linearGradient id={`${id}-s`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="0.28" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#${id}-g)`} />
      <rect x="0.5" y="0.5" width="31" height="15" rx="8.5" fill={`url(#${id}-s)`} />
      <path
        d="M11 9.5h10M11 16h7.5M11 22.5h10M11 9.5v13"
        stroke="#fff"
        strokeWidth="2.6"
        strokeLinecap="round"
        fill="none"
      />
    </svg>
  );
}

export default function Logo({ size = 28, className = "", textClassName = "" }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <LogoMark size={size} />
      <span className={`font-semibold tracking-tight text-gray-900 ${textClassName}`}>
        Estate<span className="text-primary">360</span>
      </span>
    </span>
  );
}
