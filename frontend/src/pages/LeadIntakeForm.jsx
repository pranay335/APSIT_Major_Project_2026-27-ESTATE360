import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, CheckCircle2, GitMerge, ShieldCheck, UserPlus } from "lucide-react";
import { createLead } from "../api/leads";
import { listCampaigns } from "../api/campaigns";
import PageHeader from "../components/ui/PageHeader";
import { InlineError } from "../components/ui/States";

// First real vertical slice of the CRM Dashboard (UIUX_Design_V1.md §2.1).
// Simulates the "web form" inbound channel from Use_Cases_V1.md UC-01.
export default function LeadIntakeForm() {
  const [form, setForm] = useState({
    name: "",
    phone: "",
    email: "",
    campaignId: "",
    rawInquiry: "",
  });
  const [campaigns, setCampaigns] = useState([]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    // FR-CAM-003: campaign_id must reference a real Child Campaign, so this
    // is a dropdown of real campaigns, not free text (which the backend
    // would now reject with 400 invalid_campaign).
    listCampaigns({ type: "child" }).then(setCampaigns).catch(() => {});
  }, []);

  function update(field) {
    return (e) => setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const lead = await createLead({
        name: form.name,
        phone: form.phone,
        email: form.email || null,
        campaign_id: form.campaignId,
        channel: "webform",
        raw_inquiry: form.rawInquiry || null,
      });
      setResult(lead);
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="page max-w-3xl">
      <PageHeader
        breadcrumbs={[{ label: "Leads", to: "/leads" }, { label: "New lead" }]}
        title="New lead"
        description="Capture an inbound web-form inquiry. Duplicates are detected automatically and logged as a new touchpoint."
      />

      <div className="grid md:grid-cols-[1fr_240px] gap-5 items-start">
        <form onSubmit={handleSubmit} className="card p-5 sm:p-6 space-y-4">
          <div className="grid sm:grid-cols-2 gap-4">
            <Field label="Full name">
              <input className="field" value={form.name} onChange={update("name")} autoComplete="off" required />
            </Field>
            <Field label="Phone">
              <input className="field tabular-nums" type="tel" value={form.phone} onChange={update("phone")} placeholder="+91…" required />
            </Field>
          </div>
          <Field label="Email (optional)">
            <input className="field" type="email" value={form.email} onChange={update("email")} />
          </Field>
          <Field label="Campaign">
            <select className="field" value={form.campaignId} onChange={update("campaignId")} required>
              <option value="" disabled>
                Select campaign
              </option>
              {campaigns.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          {campaigns.length === 0 && (
            <p className="text-xs text-warning">
              No campaigns exist yet.{" "}
              <Link to="/campaigns/new" className="text-primary underline">
                Create one first
              </Link>
              .
            </p>
          )}
          <Field label="Inquiry message">
            <textarea className="w-full px-3 py-2.5 text-sm border min-h-[96px]" value={form.rawInquiry} onChange={update("rawInquiry")} placeholder="What is the buyer looking for?" />
          </Field>

          {error && <InlineError>{error}</InlineError>}

          <div className="flex justify-end pt-1">
            <button type="submit" disabled={submitting || campaigns.length === 0} className="btn-primary btn-shine">
              <UserPlus size={15} /> {submitting ? "Submitting…" : "Submit inquiry"}
            </button>
          </div>
        </form>

        <aside className="card p-5 text-sm space-y-3">
          <p className="flex items-center gap-2 font-medium text-gray-900">
            <ShieldCheck size={15} className="text-primary" /> What happens next
          </p>
          <ul className="space-y-2 text-xs text-neutral leading-relaxed">
            <li>Phone/email are checked against existing leads for deduplication.</li>
            <li>The inquiry is attributed to the selected campaign as a touchpoint.</li>
            <li>Any outreach is gated by consent, DNC and calling-hours rules.</li>
          </ul>
        </aside>
      </div>

      <AnimatePresence>
        {result && (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className={`mt-5 card p-5 border ${result.deduplicated ? "!border-info/30" : "!border-success/30"}`}
          >
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className={`w-10 h-10 rounded-xl flex items-center justify-center ${result.deduplicated ? "bg-info/10 text-info" : "bg-success/10 text-success"}`}>
                  {result.deduplicated ? <GitMerge size={18} /> : <CheckCircle2 size={18} />}
                </span>
                <div>
                  <p className="font-medium text-gray-900">{result.deduplicated ? "Matched an existing lead — new touchpoint logged." : "New lead created."}</p>
                  <p className="text-xs text-neutral">
                    {result.name} · score {result.lead_score} · {result.pre_lead_count} touchpoint{result.pre_lead_count === 1 ? "" : "s"}
                  </p>
                </div>
              </div>
              <Link to={`/leads/${result.id}`} className="btn-secondary btn-sm">
                Open lead <ArrowRight size={13} />
              </Link>
            </div>
            <details className="mt-4">
              <summary className="text-xs text-neutral cursor-pointer select-none">Raw API response</summary>
              <pre className="text-xs mt-2 p-3 rounded-lg bg-gray-50 border border-gray-100 overflow-x-auto">{JSON.stringify(result, null, 2)}</pre>
            </details>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="field-label">{label}</span>
      {children}
    </label>
  );
}
