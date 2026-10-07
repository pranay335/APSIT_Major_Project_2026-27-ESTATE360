import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { Search, Moon, Sun, Menu, X, LogOut, ChevronDown, Keyboard } from "lucide-react";
import Logo from "../brand/Logo";
import CommandPalette from "./CommandPalette";
import { NAV_ITEMS } from "./navItems";
import { logout } from "../../auth";
import { useTheme } from "../../theme";
import { getInboxCount } from "../../api/inbox";

// Authenticated application shell — sticky top navigation, mobile drawer,
// and the Ctrl/⌘+K command palette. Wraps every in-app page.
export default function AppShell({ children }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { theme, toggle } = useTheme();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const [inboxCount, setInboxCount] = useState(0);

  // How many items need a person — shown as a badge on the Inbox link.
  useEffect(() => {
    let cancelled = false;
    const load = () => getInboxCount().then((n) => !cancelled && setInboxCount(n)).catch(() => {});
    load();
    const id = setInterval(load, 20000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [location.pathname]);

  const handleLogout = useCallback(() => {
    logout();
    navigate("/login", { replace: true });
  }, [navigate]);

  useEffect(() => {
    function onKey(e) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    }
    function onScroll() {
      setScrolled(window.scrollY > 4);
    }
    window.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onScroll);
    };
  }, []);

  useEffect(() => setDrawerOpen(false), [location.pathname]);

  const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

  return (
    <div className="min-h-screen flex flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[100] btn-secondary">
        Skip to content
      </a>

      <header
        className={`sticky top-0 z-40 transition-[background-color,box-shadow,border-color] duration-200 border-b ${
          scrolled ? "glass !border-x-0 !border-t-0 shadow-xs" : "bg-canvas/60 backdrop-blur-sm border-transparent"
        }`}
      >
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center gap-4">
          <button className="icon-btn lg:hidden -ml-2" onClick={() => setDrawerOpen(true)} aria-label="Open navigation">
            <Menu size={18} />
          </button>

          <Link to="/overview" className="shrink-0" aria-label="Estate360 overview">
            <Logo size={28} textClassName="text-[15px] hidden sm:inline" />
          </Link>

          <nav aria-label="Primary" className="hidden lg:flex items-center gap-0.5 ml-4">
            {NAV_ITEMS.map((item) => {
              const active = location.pathname.startsWith(item.to);
              const Icon = item.icon;
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  aria-current={active ? "page" : undefined}
                  className={`relative flex items-center gap-1.5 h-9 px-2.5 xl:px-3 rounded-lg text-[13px] font-medium whitespace-nowrap transition-colors ${
                    active ? "text-gray-900" : "text-neutral hover:text-gray-900"
                  }`}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-active-pill"
                      className="absolute inset-0 rounded-lg bg-surface border border-gray-200 shadow-xs"
                      transition={{ type: "spring", stiffness: 500, damping: 38 }}
                    />
                  )}
                  <Icon size={15} className={`relative hidden 2xl:block ${active ? "text-primary" : ""}`} strokeWidth={1.9} />
                  <span className="relative">{item.label}</span>
                  {item.badge === "inbox" && inboxCount > 0 && (
                    <span className="relative min-w-[18px] h-[18px] px-1 rounded-full bg-danger text-white text-[10px] font-semibold flex items-center justify-center">{inboxCount}</span>
                  )}
                </Link>
              );
            })}
          </nav>

          <div className="ml-auto flex items-center gap-1.5">
            <button
              onClick={() => setPaletteOpen(true)}
              className="hidden md:flex items-center gap-2 h-9 pl-3 pr-2 w-44 2xl:w-60 rounded-xl border border-gray-200 bg-surface/80 text-sm text-gray-400 hover:border-gray-300 transition-colors"
              aria-label="Search (Ctrl+K)"
            >
              <Search size={15} />
              <span className="flex-1 text-left">Search…</span>
              <span className="kbd">{isMac ? "⌘" : "Ctrl"}</span>
              <span className="kbd">K</span>
            </button>
            <button onClick={() => setPaletteOpen(true)} className="icon-btn md:hidden" aria-label="Search">
              <Search size={17} />
            </button>
            <button onClick={toggle} className="icon-btn" aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
              <AnimatePresence mode="wait" initial={false}>
                <motion.span
                  key={theme}
                  initial={{ rotate: -60, opacity: 0 }}
                  animate={{ rotate: 0, opacity: 1 }}
                  exit={{ rotate: 60, opacity: 0 }}
                  transition={{ duration: 0.18 }}
                  className="flex"
                >
                  {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
                </motion.span>
              </AnimatePresence>
            </button>
            <UserMenu onLogout={handleLogout} onShortcuts={() => setPaletteOpen(true)} />
          </div>
        </div>
      </header>

      <MobileDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} onLogout={handleLogout} inboxCount={inboxCount} />

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        theme={theme}
        onToggleTheme={toggle}
        onLogout={handleLogout}
      />

      <main id="main" className="flex-1">
        {children}
      </main>
    </div>
  );
}

function UserMenu({ onLogout, onShortcuts }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return;
    function onDown(e) {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false);
    }
    function onKey(e) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className="relative ml-1" ref={ref}>
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 h-9 pl-1 pr-2 rounded-xl hover:bg-gray-100 transition-colors"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Account menu"
      >
        <span className="w-7 h-7 rounded-full bg-gradient-to-br from-primary to-info text-white text-xs font-semibold flex items-center justify-center">
          A
        </span>
        <ChevronDown size={14} className={`text-gray-400 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            role="menu"
            initial={{ opacity: 0, y: -6, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.16 }}
            className="absolute right-0 mt-2 w-56 card shadow-lift p-1.5 origin-top-right"
          >
            <div className="px-3 py-2.5 border-b border-gray-100 mb-1">
              <p className="text-sm font-medium text-gray-900">Admin</p>
              <p className="text-xs text-neutral">Estate360 workspace</p>
            </div>
            <button
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onShortcuts();
              }}
              className="w-full flex items-center gap-2.5 px-3 h-9 rounded-lg text-sm text-gray-700 hover:bg-gray-100"
            >
              <Keyboard size={15} className="text-gray-400" /> Command palette
              <span className="ml-auto kbd">K</span>
            </button>
            <button
              role="menuitem"
              onClick={onLogout}
              className="w-full flex items-center gap-2.5 px-3 h-9 rounded-lg text-sm text-gray-700 hover:bg-danger/10 hover:text-danger"
            >
              <LogOut size={15} /> Log out
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function MobileDrawer({ open, onClose, onLogout, inboxCount = 0 }) {
  const location = useLocation();
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <div className="absolute inset-0 bg-gray-950/30 backdrop-blur-[2px]" onClick={onClose} aria-hidden="true" />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label="Navigation"
            initial={{ x: "-100%" }}
            animate={{ x: 0 }}
            exit={{ x: "-100%" }}
            transition={{ type: "spring", stiffness: 420, damping: 40 }}
            className="absolute left-0 top-0 bottom-0 w-72 max-w-[85vw] bg-surface border-r border-gray-200 flex flex-col"
          >
            <div className="h-16 px-4 flex items-center justify-between border-b border-gray-100">
              <Logo size={28} textClassName="text-[15px]" />
              <button className="icon-btn" onClick={onClose} aria-label="Close navigation">
                <X size={18} />
              </button>
            </div>
            <nav className="flex-1 p-3 space-y-0.5 overflow-y-auto">
              {NAV_ITEMS.map((item) => {
                const active = location.pathname.startsWith(item.to);
                const Icon = item.icon;
                return (
                  <Link
                    key={item.to}
                    to={item.to}
                    className={`flex items-center gap-3 h-11 px-3 rounded-xl text-sm font-medium transition-colors ${
                      active ? "bg-primary/10 text-primary" : "text-gray-700 hover:bg-gray-100"
                    }`}
                  >
                    <Icon size={17} strokeWidth={1.9} />
                    {item.label}
                    {item.badge === "inbox" && inboxCount > 0 && (
                      <span className="ml-auto min-w-[20px] h-5 px-1.5 rounded-full bg-danger text-white text-[11px] font-semibold flex items-center justify-center">{inboxCount}</span>
                    )}
                  </Link>
                );
              })}
            </nav>
            <div className="p-3 border-t border-gray-100">
              <button onClick={onLogout} className="w-full flex items-center gap-3 h-11 px-3 rounded-xl text-sm text-gray-700 hover:bg-danger/10 hover:text-danger">
                <LogOut size={17} /> Log out
              </button>
            </div>
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
