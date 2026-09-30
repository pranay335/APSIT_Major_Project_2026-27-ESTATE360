// Initials avatar with a stable hue per name, so the same person always
// gets the same color across pages.
export default function Avatar({ name, size = 28 }) {
  const initials = (name || "?")
    .split(" ")
    .filter(Boolean)
    .map((p) => p[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
  const hue = [...(name || "")].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) % 360, 200);
  return (
    <span
      className="shrink-0 rounded-full flex items-center justify-center font-semibold text-white"
      style={{
        width: size,
        height: size,
        fontSize: Math.max(10, Math.round(size * 0.38)),
        background: `linear-gradient(135deg, hsl(${hue} 65% 55%), hsl(${(hue + 40) % 360} 65% 45%))`,
      }}
      aria-hidden="true"
    >
      {initials}
    </span>
  );
}
