import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, Info, Loader2, Wrench, XCircle } from "lucide-react";
import { getRecovery, runRecoveryFix } from "../../api/leads";
import ConfirmDialog from "../ui/ConfirmDialog";
import { useToast } from "../ui/Toast";

// "Fix it": what is wrong with this lead right now, and what to press. Drawn from GET /leads/{id}/recovery, which
// only offers actions that already exist (each keeps its own consent / Do-Not-Call / calling-hours checks). Hidden
// when nothing is wrong, so a healthy lead's page stays calm. Anything that sends a message or places a call asks
// first and says who it will go to.
const SEVERITY = {
  danger: { box: "border-danger/30 bg-danger/5", icon: XCircle, tone: "text-danger" },
  warning: { box: "border-warning/40 bg-warning/5", icon: AlertTriangle, tone: "text-warning" },
  info: { box: "border-info/30 bg-info/5", icon: Info, tone: "text-info" },
};

export default function FixItPanel({ leadId, refreshKey, onChanged, onOpenContact, onAnchor }) {
  const [recovery, setRecovery] = useState(null);
  const [pending, setPending] = useState(null); // { fix, problem } waiting for the person to confirm
  const [busyKey, setBusyKey] = useState(null);
  const { notify } = useToast();

  const [reload, setReload] = useState(0);
  useEffect(() => {
    let cancelled = false;
    getRecovery(leadId)
      .then((r) => { if (!cancelled) setRecovery(r); })
      .catch(() => { if (!cancelled) setRecovery(null); }); // a failed check must never block the page
    return () => { cancelled = true; };
  }, [leadId, refreshKey, reload]);

  async function run(fix) {
    setBusyKey(fix.key);
    try {
      await runRecoveryFix(fix);
      notify(`${fix.label}: done.`, { tone: "success" });
      onChanged?.();
      setReload((n) => n + 1);
    } catch (err) {
      notify(err.response?.data?.error?.message ?? `${fix.label} didn't work.`, { tone: "error" });
      setReload((n) => n + 1);
    } finally {
      setBusyKey(null);
      setPending(null);
    }
  }

  function press(fix, problem) {
    if (fix.kind === "dialog") return onOpenContact?.();
    if (fix.kind === "anchor") {
      if (onAnchor) onAnchor(fix.anchor);
      else document.querySelector(fix.anchor)?.scrollIntoView({ behavior: "smooth", block: "start" });
      return undefined;
    }
    if (fix.confirm) return setPending({ fix, problem });
    return run(fix);
  }

  if (!recovery || recovery.healthy || !recovery.problems.length) return null;
  const top = recovery.problems[0];

  return (
    <section id="fix-it" className="card p-5 scroll-mt-24 border-l-4 border-l-warning" aria-label="Needs attention">
      <header className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div className="flex items-center gap-3">
          <span className="w-8 h-8 rounded-lg bg-warning/15 text-warning flex items-center justify-center shrink-0">
            <Wrench size={16} strokeWidth={1.9} />
          </span>
          <div>
            <h2 className="text-[15px] font-semibold text-gray-900 leading-5">Needs attention</h2>
            <p className="text-xs text-neutral">
              {recovery.problems.length} thing{recovery.problems.length !== 1 ? "s" : ""} to look at. Each fix uses the same checks as the automatic flow.
            </p>
          </div>
        </div>
      </header>

      <ul className="space-y-3">
        {recovery.problems.map((problem) => {
          const sev = SEVERITY[problem.severity] ?? SEVERITY.info;
          const Icon = sev.icon;
          return (
            <li key={problem.code} className={`rounded-xl border p-4 ${sev.box}`}>
              <div className="flex items-start gap-3">
                <Icon size={16} className={`mt-0.5 shrink-0 ${sev.tone}`} />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-gray-900">{problem.title}</p>
                  <p className="mt-0.5 text-xs text-gray-700 leading-relaxed">{problem.detail}</p>
                  {problem.fixes.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {problem.fixes.map((fix, i) => {
                        const primary = problem === top && i === 0;
                        const cls = `${primary ? "btn-primary" : "btn-secondary"} btn-sm inline-flex items-center gap-1.5`;
                        if (fix.kind === "link") {
                          return <Link key={fix.key} to={fix.route} className={cls}>{fix.label} <ArrowRight size={13} /></Link>;
                        }
                        return (
                          <button key={fix.key} type="button" className={cls} disabled={busyKey !== null} onClick={() => press(fix, problem)}>
                            {busyKey === fix.key && <Loader2 size={13} className="animate-spin" />}
                            {fix.label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ul>

      <ConfirmDialog
        open={!!pending}
        title={pending?.fix.label ?? ""}
        description={pending?.fix.confirm_text}
        confirmLabel={pending?.fix.label ?? "Confirm"}
        busy={busyKey !== null}
        onConfirm={() => pending && run(pending.fix)}
        onCancel={() => setPending(null)}
      />
    </section>
  );
}
