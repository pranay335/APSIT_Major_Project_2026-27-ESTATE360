import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { Search, CornerDownLeft, UserPlus, Megaphone,ScrollText, Moon, Sun, LogOut, ArrowRight } from "lucide-react";
import { NAV_ITEMS } from "./navItems";

// Ctrl/⌘+K command palette — jump to any page or run a common action.
// Every command maps to a route or behaviour that already exists.
export default function CommandPalette({ open, onClose, theme, onToggleTheme, onLogout }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef(null);

  const commands = useMemo(
    () => [
      ...NAV_ITEMS.map((n) => ({ id: n.to, group: "Navigate", label: n.label, icon: n.icon, run: () => navigate(n.to) })),
      { id: "new-lead", group: "Actions", label: "Create lead", icon: UserPlus, run: () => navigate("/leads/new") },
      { id: "new-campaign", group: "Actions", label: "Create campaign", icon: Megaphone, run: () => navigate("/campaigns/new") },
      { id: "audit", group: "Actions", label: "Open governance audit log", icon: ScrollText, run: () => navigate("/governance/audit-log") },
      {
        id: "theme",
        group: "Preferences",
        label: theme === "dark" ? "Switch to light mode" : "Switch to dark mode",
        icon: theme === "dark" ? Sun : Moon,
        run: onToggleTheme,
      },
      { id: "logout", group: "Preferences", label: "Log out", icon: LogOut, run: onLogout },
    ],
    [navigate, theme, onToggleTheme, onLogout]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? commands.filter((c) => c.label.toLowerCase().includes(q)) : commands;
  }, [commands, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  useEffect(() => setActive(0), [query]);

  function runCommand(cmd) {
    onClose();
    cmd.run();
  }

  function onKeyDown(e) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, filtered.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter" && filtered[active]) {
      e.preventDefault();
      runCommand(filtered[active]);
    } else if (e.key === "Escape") {
      onClose();
    }
  }

  let lastGroup = null;

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-[90] flex items-start justify-center px-4 pt-[12vh]"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.15 }}
        >
          <div className="absolute inset-0 bg-gray-950/30 backdrop-blur-[2px]" onClick={onClose} aria-hidden="true" />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Command palette"
            initial={{ opacity: 0, scale: 0.96, y: -6 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97 }}
            transition={{ type: "spring", stiffness: 480, damping: 36 }}
            className="relative w-full max-w-lg card shadow-2xl overflow-hidden"
            onKeyDown={onKeyDown}
          >
            <div className="flex items-center gap-3 px-4 border-b border-gray-200">
              <Search size={16} className="text-gray-400 shrink-0" />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search pages and actions…"
                className="flex-1 h-12 text-sm !border-0 !shadow-none !bg-transparent !rounded-none px-0"
                aria-label="Search commands"
              />
              <span className="kbd">Esc</span>
            </div>
            <ul className="max-h-80 overflow-y-auto p-2" role="listbox">
              {filtered.length === 0 && <li className="px-3 py-8 text-center text-sm text-neutral">No results for “{query}”</li>}
              {filtered.map((cmd, i) => {
                const showGroup = cmd.group !== lastGroup;
                lastGroup = cmd.group;
                const Icon = cmd.icon;
                return (
                  <li key={cmd.id}>
                    {showGroup && <p className="eyebrow px-3 pt-3 pb-1.5">{cmd.group}</p>}
                    <button
                      role="option"
                      aria-selected={i === active}
                      onMouseEnter={() => setActive(i)}
                      onClick={() => runCommand(cmd)}
                      className={`w-full flex items-center gap-3 px-3 h-10 rounded-lg text-sm text-left transition-colors ${
                        i === active ? "bg-primary/10 text-gray-900" : "text-gray-700"
                      }`}
                    >
                      <Icon size={16} className={i === active ? "text-primary" : "text-gray-400"} />
                      <span className="flex-1">{cmd.label}</span>
                      {i === active &&
                        (cmd.group === "Navigate" ? (
                          <ArrowRight size={14} className="text-primary" />
                        ) : (
                          <CornerDownLeft size={14} className="text-primary" />
                        ))}
                    </button>
                  </li>
                );
              })}
            </ul>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
