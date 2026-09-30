import { useEffect, useRef, useState } from "react";
import { animate } from "framer-motion";

// Count-up animation for KPI numbers. Purely presentational — animates
// FROM the previous rendered value TO the new one, so a live data refresh
// re-animates too, not just the first mount.
export default function AnimatedNumber({ value, formatter = (n) => Math.round(n).toLocaleString() }) {
  const [display, setDisplay] = useState(value);
  const prevValue = useRef(value);

  useEffect(() => {
    const controls = animate(prevValue.current, value, {
      duration: 0.6,
      ease: "easeOut",
      onUpdate: (v) => setDisplay(v),
    });
    prevValue.current = value;
    return () => controls.stop();
  }, [value]);

  return <>{formatter(display)}</>;
}
