import { useEffect, useRef, useState } from "react";
import { animate, useInView, useReducedMotion } from "framer-motion";

// Count-up for KPI numbers, driven by the real value passed in. Counts
// 0 → value the first time it scrolls into view, then animates FROM the
// previous value TO the new one on data refresh. Reduced-motion users get
// the final number immediately.
export default function AnimatedNumber({ value, formatter = (n) => Math.round(n).toLocaleString(), duration = 0.9 }) {
  const reduceMotion = useReducedMotion();
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: "-40px" });
  const [display, setDisplay] = useState(reduceMotion ? value : 0);
  const prevValue = useRef(reduceMotion ? value : 0);

  useEffect(() => {
    if (!inView) return;
    if (reduceMotion) {
      setDisplay(value);
      prevValue.current = value;
      return;
    }
    const controls = animate(prevValue.current, value, {
      duration,
      ease: [0.16, 1, 0.3, 1],
      onUpdate: (v) => setDisplay(v),
    });
    prevValue.current = value;
    return () => controls.stop();
  }, [value, inView, reduceMotion, duration]);

  return (
    <span ref={ref} className="tabular-nums">
      {formatter(display)}
    </span>
  );
}
