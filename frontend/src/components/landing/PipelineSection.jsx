import { useRef, useState } from "react";
import { motion, useMotionValueEvent, useScroll, useSpring } from "framer-motion";
import { PIPELINE_STAGES } from "./data";
import { EASE } from "../animations/motion";
import Reveal from "../animations/Reveal";

// "A real pipeline. Not a demo shell." — the connector illuminates
// progressively as the section scrolls through the viewport, and each stage
// lights up once the line reaches it.
export default function PipelineSection() {
  const ref = useRef(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start 75%", "end 55%"] });
  const progress = useSpring(scrollYProgress, { stiffness: 120, damping: 30, mass: 0.4 });
  const [lit, setLit] = useState(0);

  useMotionValueEvent(progress, "change", (v) => {
    setLit(Math.round(Math.min(Math.max(v, 0), 1) * (PIPELINE_STAGES.length - 1)) + (v > 0.02 ? 1 : 0));
  });

  return (
    <section id="pipeline" className="relative py-24 sm:py-32 scroll-mt-20">
      <div className="max-w-6xl mx-auto px-5 sm:px-6">
        <Reveal className="text-center max-w-2xl mx-auto">
          <p className="eyebrow text-primary">The pipeline</p>
          <h2 className="mt-3 text-3xl sm:text-[44px] leading-[1.1] font-semibold tracking-[-0.03em] text-gray-900">
            A real pipeline.
            <br />
            <span className="text-neutral">Not a demo shell.</span>
          </h2>
          <p className="mt-4 text-base sm:text-lg text-neutral">Every stage is connected, measurable, and governed.</p>
        </Reveal>

        <div ref={ref} className="relative mt-16 sm:mt-20">
          {/* Horizontal connector (desktop) */}
          <div className="hidden lg:block absolute left-[7%] right-[7%] top-7 h-px bg-gray-200" aria-hidden="true" />
          <motion.div
            className="hidden lg:block absolute left-[7%] right-[7%] top-7 h-[2px] -mt-px origin-left bg-gradient-to-r from-primary via-accent to-info shadow-[0_0_12px_rgb(79_70_229/0.5)]"
            style={{ scaleX: progress }}
            aria-hidden="true"
          />
          {/* Vertical connector (mobile/tablet) */}
          <div className="lg:hidden absolute left-7 top-7 bottom-7 w-px bg-gray-200" aria-hidden="true" />
          <motion.div
            className="lg:hidden absolute left-7 top-7 bottom-7 w-[2px] -ml-px origin-top bg-gradient-to-b from-primary via-accent to-info"
            style={{ scaleY: progress }}
            aria-hidden="true"
          />

          <ol className="relative grid lg:grid-cols-7 gap-6 lg:gap-3">
            {PIPELINE_STAGES.map((stage, i) => {
              const Icon = stage.icon;
              const on = i < lit;
              return (
                <motion.li
                  key={stage.label}
                  initial={{ opacity: 0, y: 16 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true, margin: "-60px" }}
                  transition={{ duration: 0.5, delay: i * 0.07, ease: EASE }}
                  className="flex lg:flex-col items-start lg:items-center gap-4 lg:gap-0 lg:text-center"
                >
                  <span
                    className={`relative z-10 shrink-0 w-14 h-14 rounded-2xl flex items-center justify-center border transition-all duration-500 ${
                      on
                        ? "bg-gradient-to-br from-primary to-info text-white border-transparent shadow-glow"
                        : "bg-surface text-gray-400 border-gray-200 shadow-xs"
                    }`}
                  >
                    <Icon size={22} strokeWidth={1.8} />
                  </span>
                  <div className="lg:mt-4 pt-1 lg:pt-0">
                    <p className="text-[11px] font-medium text-neutral tabular-nums">0{i + 1}</p>
                    <p className={`text-sm font-semibold transition-colors duration-500 ${on ? "text-gray-900" : "text-gray-500"}`}>{stage.label}</p>
                    <p className="text-xs text-neutral mt-1 leading-relaxed lg:px-1">{stage.desc}</p>
                  </div>
                </motion.li>
              );
            })}
          </ol>
        </div>
      </div>
    </section>
  );
}
