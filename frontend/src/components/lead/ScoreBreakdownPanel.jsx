import { useEffect, useState } from "react";
import { getScoreBreakdown } from "../../api/leads";
import { ErrorState, Skeleton } from "../ui/States";

function Factors({ title, total, suffix, factors }) {
  return (
    <div>
      <div className="flex items-baseline justify-between mb-2">
        <h3 className="eyebrow">{title}</h3>
        <span className="text-lg font-semibold text-gray-900 tabular-nums">
          {total}
          {suffix}
        </span>
      </div>
      <ul className="divide-y divide-gray-100">
        {factors.map((f) => {
          const negative = f.points < 0;
          const zero = f.points === 0;
          return (
            <li key={f.key} className="py-2.5">
              <div className="flex items-center justify-between gap-3 text-sm">
                <span className="font-medium text-gray-900">{f.label}</span>
                <span className={`tabular-nums font-semibold ${negative ? "text-danger" : zero ? "text-neutral" : "text-success"}`}>
                  {f.points > 0 ? "+" : ""}
                  {f.points}
                  {f.max ? <span className="text-neutral font-normal"> / {f.max}</span> : null}
                </span>
              </div>
              {f.max ? (
                <div className="mt-1.5 h-1 rounded-full bg-gray-100 overflow-hidden">
                  <div className="h-full rounded-full bg-primary/70" style={{ width: `${Math.max(0, Math.min(100, (f.points / f.max) * 100))}%` }} />
                </div>
              ) : null}
              <p className="mt-1 text-xs text-neutral">{f.detail}</p>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

// `refreshKey` changes whenever the lead's stage/scores change, so the
// breakdown re-fetches after a conversation, a stage move, a visit, etc.
export default function ScoreBreakdownPanel({ leadId, refreshKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getScoreBreakdown(leadId)
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setError(false);
        }
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [leadId, refreshKey]);

  if (error) return <ErrorState title="Couldn't load the score breakdown" description="Try refreshing the page." />;
  if (!data) return <Skeleton className="h-40" />;
  if (!data.unlocked) {
    return (
      <div className="rounded-xl border border-dashed border-gray-200 p-6 text-center text-sm text-neutral">
        {data.hidden_reason}
      </div>
    );
  }
  return (
    <div className="grid md:grid-cols-2 gap-8">
      <Factors title="Lead score" total={data.lead_score} suffix=" / 100" factors={data.lead_factors} />
      <Factors title="Win probability" total={data.win_probability} suffix="%" factors={data.win_factors} />
    </div>
  );
}
