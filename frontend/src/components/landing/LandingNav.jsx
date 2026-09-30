import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Menu, Moon, Sun, X } from "lucide-react";
import Logo from "../brand/Logo";
import { useTheme } from "../../theme";

const LINKS = [
  { href: "#overview", label: "Overview" },
  { href: "#platform", label: "Platform" },
  { href: "#pipeline", label: "Pipeline" },
  { href: "#governance", label: "Governance" },
  { href: "#ai", label: "AI" },
  { href: "#about", label: "About" },
];

// Floating, centred public navigation. Transparent at the top of the page,
// becomes a blurred glass bar with a soft shadow once the user scrolls.
export default function LandingNav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  const { theme, toggle } = useTheme();

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <div className="fixed top-0 inset-x-0 z-50 px-3 sm:px-4 pt-3">
      <motion.nav
        aria-label="Main"
        initial={{ y: -16, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
        className={`max-w-6xl mx-auto h-14 flex items-center gap-4 pl-4 pr-2 rounded-2xl transition-all duration-300 ${
          scrolled ? "glass shadow-lift" : "border border-transparent"
        }`}
      >
        <a href="#overview" aria-label="Estate360 home">
          <Logo size={28} textClassName="text-[15px]" />
        </a>

        <ul className="hidden lg:flex items-center gap-1 mx-auto">
          {LINKS.map((l) => (
            <li key={l.href}>
              <a href={l.href} className="px-3 h-9 inline-flex items-center rounded-lg text-[13px] font-medium text-gray-600 hover:text-gray-900 hover:bg-gray-900/[0.04] transition-colors">
                {l.label}
              </a>
            </li>
          ))}
        </ul>

        <div className="ml-auto lg:ml-0 flex items-center gap-1.5">
          <button onClick={toggle} className="icon-btn" aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
            {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
          </button>
          <Link to="/login" className="btn-ghost hidden sm:inline-flex">
            Login
          </Link>
          <Link to="/login" className="btn-primary btn-shine group hidden sm:inline-flex">
            Get Started
            <ArrowRight size={15} className="transition-transform group-hover:translate-x-1" />
          </Link>
          <button className="icon-btn lg:hidden" onClick={() => setOpen((o) => !o)} aria-label="Toggle menu" aria-expanded={open}>
            {open ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
      </motion.nav>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.18 }}
            className="lg:hidden max-w-6xl mx-auto mt-2 glass rounded-2xl shadow-lift p-2"
          >
            {LINKS.map((l) => (
              <a key={l.href} href={l.href} onClick={() => setOpen(false)} className="flex h-11 items-center px-3 rounded-xl text-sm font-medium text-gray-700 hover:bg-gray-900/[0.04]">
                {l.label}
              </a>
            ))}
            <div className="grid grid-cols-2 gap-2 p-1 pt-2 sm:hidden">
              <Link to="/login" className="btn-secondary">
                Login
              </Link>
              <Link to="/login" className="btn-primary">
                Get Started
              </Link>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
