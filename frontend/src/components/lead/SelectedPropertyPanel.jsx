import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRightLeft, Building2, Check, ExternalLink, Layers, MapPin, Ruler } from "lucide-react";
import { confirmUnit } from "../../api/deals";
import { listUnits } from "../../api/properties";
import { InlineError } from "../ui/States";
import { formatCurrency, formatRelativeTime } from "../../utils/format";

const STATUS_PILL = { Available: "pill-success", Reserved: "pill-warning", OnHold: "pill-warning", Booked: "pill-danger" };
const LOCKED_STAGES = new Set(["Booked", "Won", "Lost"]);
// How the home came to be chosen (deal.confirmed_unit_source): the lead tapped the email link, the AI took their answer
// on the confirmation call, or a person set it.
const CHOICE_SOURCE = { email: "the email link", call: "the confirmation call", manual: "a team member" };

function Fact({ icon: Icon, label, value }) {
  return (
    <div className="rounded-xl border border-gray-100 bg-gray-50/70 p-3">
      <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-neutral">
        <Icon size={13} className="text-primary" /> {label}
      </p>
      <p className="mt-1 text-[15px] font-semibold text-gray-900 tabular-nums">{value ?? "—"}</p>
    </div>
  );
}

// The one property this lead's deal is about. The site visit, the quotation and the booking all use it, so changing it
// here changes it everywhere. Shown once the deal has a shortlist (after property matching).
export default function SelectedPropertyPanel({ deal, refreshKey, onChanged }) {
  const [units, setUnits] = useState(null);
  const [picking, setPicking] = useState(false);
  const [choice, setChoice] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [note, setNote] = useState(null);

  useEffect(() => {
    listUnits().then(setUnits).catch(() => setUnits([]));
  }, [refreshKey, deal.id]);

  const selectedId = deal.confirmed_unit_id ?? deal.units_of_interest[0] ?? null;
  const unit = units?.find((u) => u.id === selectedId);
  const shortlist = (units ?? []).filter((u) => deal.units_of_interest.includes(u.id));
  const others = (units ?? []).filter((u) => !deal.units_of_interest.includes(u.id) && u.availability_status === "Available");
  const locked = LOCKED_STAGES.has(deal.stage);
  const label = (u) => `${u.project_name} · ${u.tower ? `Tower ${u.tower} · ` : ""}${u.floor != null ? `Floor ${u.floor} · ` : ""}Unit ${u.unit_number} · ${u.configuration} · ${formatCurrency(u.base_price)}`;

  // The person confirms the property: saved like the lead's own choice from the email, the lead gets the "you chose
  // your home" email, and the quotation comes next (the site visit is offered after it).
  async function confirm() {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const out = await confirmUnit(deal.id);
      const mail = out.selection_email ?? "";
      setNote(
        mail === "sent" ? "Property confirmed — the lead has been emailed their choice. The quotation comes next, then the site visit."
        : mail === "skipped:already_sent" ? "Property confirmed. The lead had already been emailed this choice."
        : mail === "skipped:no_email" ? "Property confirmed. The lead has no email address, so nothing was emailed. The quotation comes next."
        : mail === "blocked" ? "Property confirmed, but the email was blocked — see “Messages sent” (usually no email consent)."
        : "Property confirmed. The quotation comes next, then the site visit.",
      );
      onChanged?.();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Couldn't confirm the property.");
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const out = await confirmUnit(deal.id, choice);
      setNote(
        out.quotation_stale
          ? "Property changed. The quotation already sent was for the previous unit — prepare a new one under Deal → Quotations."
          : "Property changed. The quotation, site visit and booking will use it.",
      );
      setPicking(false);
      setChoice("");
      onChanged?.();
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Couldn't change the property.");
    } finally {
      setBusy(false);
    }
  }

  if (!units) return <p className="text-sm text-neutral">Loading…</p>;

  return (
    <div>
      {unit ? (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-lg font-semibold text-gray-900">{unit.project_name}</p>
              <p className="flex items-center gap-1 text-sm text-neutral"><MapPin size={13} /> {unit.project_location}</p>
            </div>
            <div className="flex items-center gap-2">
              <span className={STATUS_PILL[unit.availability_status] ?? "pill-neutral"} title="Live status from the inventory">
                {unit.availability_status === "OnHold" ? "On hold" : unit.availability_status} in inventory
              </span>
              <Link to="/properties" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
                Open inventory <ExternalLink size={11} />
              </Link>
            </div>
          </div>
          <div className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-3">
            <Fact icon={Building2} label="Tower" value={unit.tower} />
            <Fact icon={Layers} label="Floor" value={unit.floor} />
            <Fact icon={Building2} label="Room / unit no." value={unit.unit_number} />
            <Fact icon={Ruler} label="Config · area" value={`${unit.configuration} · ${unit.carpet_area} sq ft`} />
          </div>
          <p className="mt-3 text-sm text-gray-700">
            List price <span className="font-semibold tabular-nums">{formatCurrency(unit.base_price)}</span>
            {unit.facing ? <> · facing {unit.facing}</> : null}
            {deal.confirmed_unit_id ? (
              <>
                <span className="ml-2 pill-success"><Check size={11} /> Confirmed</span>
                {deal.confirmed_unit_source && (
                  <span className="ml-2 text-xs text-neutral">
                    chosen via {CHOICE_SOURCE[deal.confirmed_unit_source] ?? deal.confirmed_unit_source}
                    {deal.confirmed_unit_at ? ` · ${formatRelativeTime(deal.confirmed_unit_at)}` : ""}
                  </span>
                )}
              </>
            ) : <span className="ml-2 pill-neutral">Top match — not confirmed yet</span>}
          </p>
          {deal.preferred_visit_text && (
            <p className="mt-1 text-sm text-gray-700">
              Visit requested for <span className="font-semibold">{deal.preferred_visit_text}</span>
              <span className="ml-2 text-xs text-neutral">
                asked {deal.preferred_visit_source === "call" ? "on the call" : "by the lead"} · booked automatically once the negotiable quotation is out
              </span>
            </p>
          )}
        </>
      ) : (
        <p className="text-sm text-neutral">Not selected yet. The confirmation call will ask which of the matched homes they want; you can also choose for them.</p>
      )}

      <p className="mt-3 text-xs text-neutral">
        Used for: the site-visit email (venue and map), the quotation and PDF, and the booking — it is mapped to this unit in the inventory.
      </p>

      {!locked && (
        <div className="mt-4">
          {!picking ? (
            <div className="flex flex-wrap items-center gap-2">
              {unit && !deal.confirmed_unit_id && (
                <button onClick={confirm} disabled={busy} className="btn-primary">
                  <Check size={15} /> {busy ? "Confirming…" : "Confirm this property"}
                </button>
              )}
              <button onClick={() => { setPicking(true); setChoice(""); setNote(null); }} disabled={busy} className="btn-secondary">
                <ArrowRightLeft size={15} /> {unit ? "Change property" : "Select a property"}
              </button>
              {unit && !deal.confirmed_unit_id && deal.stage === "Qualified" && (
                <span className="text-xs text-neutral">Confirming emails the lead their choice. The quotation comes next, then the site visit.</span>
              )}
            </div>
          ) : (
            <div className="rounded-xl border border-gray-200 p-4 space-y-3">
              <p className="text-sm font-semibold text-gray-900">Choose the property for this lead</p>
              <select className="field !h-10 w-full" aria-label="Property" value={choice} onChange={(e) => setChoice(e.target.value)}>
                <option value="">Select a unit…</option>
                {shortlist.length > 0 && (
                  <optgroup label="Matched for this lead">
                    {shortlist.map((u) => (
                      <option key={u.id} value={u.id} disabled={u.id === selectedId || ["Booked"].includes(u.availability_status)}>
                        {label(u)}{u.id === selectedId ? " (current)" : u.availability_status !== "Available" ? ` — ${u.availability_status}` : ""}
                      </option>
                    ))}
                  </optgroup>
                )}
                {others.length > 0 && (
                  <optgroup label="Other available units">
                    {others.map((u) => <option key={u.id} value={u.id}>{label(u)}</option>)}
                  </optgroup>
                )}
              </select>
              <div className="flex flex-wrap gap-2">
                <button onClick={save} disabled={busy || !choice} className="btn-primary">{busy ? "Saving…" : "Use this property"}</button>
                <button onClick={() => setPicking(false)} className="btn-ghost">Cancel</button>
              </div>
              <p className="text-[11px] text-neutral">A visit not yet held and any time options already sent switch to the new property. A quotation already sent keeps the old one until you prepare a new quotation.</p>
            </div>
          )}
        </div>
      )}
      {locked && <p className="mt-3 text-xs text-neutral">The deal is {deal.stage}, so the property can no longer be changed.</p>}
      {note && <p role="status" className="mt-3 text-sm text-success">{note}</p>}
      {error && <div className="mt-3"><InlineError>{error}</InlineError></div>}
    </div>
  );
}
