import { Lightbulb, Sparkles } from "lucide-react";

// Feature 10 — Estate360 Intelligence. No LLM integration exists in this
// codebase; ai_available is always false, so this is never presented as
// AI-generated — only deterministic rule-based comparisons over real data.
export default function IntelligenceCard({ intelligence }) {
  if (!intelligence) return null;

  if (intelligence.insights.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-gray-200 px-4 py-3.5 text-sm text-neutral">
        <p className="font-medium text-gray-700 mb-1 flex items-center gap-1.5">
          <Sparkles size={14} className="text-info" /> Estate360 Intelligence — coming soon
        </p>
        <p className="text-xs">Not enough comparable data yet to generate insights for this campaign. Rule-based insights appear here as leads accumulate.</p>
      </div>
    );
  }

  return (
    <div>
      <p className="text-xs text-neutral mb-2">Rule-based insights from real campaign data (not AI-generated).</p>
      <ul className="space-y-2">
        {intelligence.insights.map((insight) => (
          <li key={insight.code} className="flex items-start gap-2.5 text-sm rounded-xl bg-primary/[0.04] border border-primary/10 px-3 py-2.5">
            <Lightbulb size={15} className="text-primary shrink-0 mt-0.5" />
            <span className="text-gray-800">{insight.message}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
