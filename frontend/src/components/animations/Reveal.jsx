import { motion } from "framer-motion";
import { EASE } from "./motion";

// Fade + rise once when scrolled into view. framer-motion honours the OS
// reduced-motion setting via MotionConfig in App.jsx.
export default function Reveal({ children, delay = 0, y = 18, className = "", as = "div" }) {
  const Component = motion[as];
  return (
    <Component
      className={className}
      initial={{ opacity: 0, y }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-80px" }}
      transition={{ duration: 0.6, delay, ease: EASE }}
    >
      {children}
    </Component>
  );
}
