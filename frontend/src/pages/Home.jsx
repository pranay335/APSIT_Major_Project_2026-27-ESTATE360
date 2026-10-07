import { Link } from "react-router-dom";
import { ArrowRight, Bot, ShieldCheck, LayoutGrid, BarChart3, Workflow } from "lucide-react";
import LandingNav from "../components/landing/LandingNav";
import Hero from "../components/landing/Hero";
import PipelineSection from "../components/landing/PipelineSection";
import FeatureGrid from "../components/landing/FeatureGrid";
import GovernanceSection from "../components/landing/GovernanceSection";
import AISection from "../components/landing/AISection";
import Reveal from "../components/animations/Reveal";
import Logo from "../components/brand/Logo";

const TRUST_PILLS = [
  { label: "AI", icon: Bot },
  { label: "Governance", icon: ShieldCheck },
  { label: "CRM", icon: LayoutGrid },
  { label: "Analytics", icon: BarChart3 },
  { label: "Automation", icon: Workflow },
];

// Public landing page — the only route that loads three.js (lazily, from
// the hero). Everything below the fold animates on scroll, once.
export default function Home() {
  return (
    <div className="min-h-screen overflow-x-hidden">
      <LandingNav />
      <main>
        <Hero />

        <section aria-label="Capabilities" className="border-y border-gray-200/70 bg-surface/50 backdrop-blur-sm">
          <div className="max-w-6xl mx-auto px-5 sm:px-6 py-6 flex flex-col md:flex-row items-center gap-4 md:gap-8">
            <p className="text-sm text-neutral shrink-0">Built for modern real-estate operations</p>
            <ul className="flex flex-wrap justify-center md:justify-start gap-2">
              {TRUST_PILLS.map(({ label, icon: Icon }) => (
                <li key={label} className="inline-flex items-center gap-1.5 h-8 px-3 rounded-full border border-gray-200 bg-surface text-xs font-medium text-gray-700">
                  <Icon size={13} className="text-primary" /> {label}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <PipelineSection />
        <FeatureGrid />
        <GovernanceSection />
        <AISection />

        <section id="about" className="relative py-24 sm:py-28 scroll-mt-20">
          <Reveal className="max-w-6xl mx-auto px-5 sm:px-6">
            <div className="relative overflow-hidden card px-6 sm:px-12 py-14 sm:py-16 text-center">
              <div className="absolute inset-0 bg-grid [mask-image:radial-gradient(ellipse_at_center,black,transparent_70%)]" aria-hidden="true" />
              <div className="absolute -top-24 left-1/2 -translate-x-1/2 w-[560px] h-[260px] rounded-full bg-primary/15 blur-[90px]" aria-hidden="true" />
              <div className="relative">
                <p className="eyebrow text-primary">About Estate360</p>
                <h2 className="mt-3 text-3xl sm:text-4xl font-semibold tracking-[-0.03em] text-gray-900 max-w-2xl mx-auto">
                  Governed growth for real-estate sales teams.
                </h2>
                <p className="mt-4 text-base text-neutral max-w-xl mx-auto leading-relaxed">
                  Estate360 is a major project by Group 14 at A. P. Shah Institute of Technology — a working CRM
                  where compliance is part of the architecture, not a checklist.
                </p>
                <div className="mt-8 flex flex-col sm:flex-row gap-3 justify-center">
                  <Link to="/login" className="btn-primary btn-shine btn-lg group">
                    Explore Estate360
                    <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
                  </Link>
                  <a href="#pipeline" className="btn-secondary btn-lg">
                    See the pipeline
                  </a>
                </div>
              </div>
            </div>
          </Reveal>
        </section>
      </main>

      <footer className="border-t border-gray-200/70">
        <div className="max-w-6xl mx-auto px-5 sm:px-6 py-8 flex flex-col sm:flex-row items-center justify-between gap-3">
          <Logo size={24} textClassName="text-sm" />
          <p className="text-xs text-neutral text-center">Estate360 — A. P. Shah Institute of Technology · Group 14</p>
        </div>
      </footer>
    </div>
  );
}
