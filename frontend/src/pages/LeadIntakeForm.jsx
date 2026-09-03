import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { createLead } from "../api/leads";
import { listCampaigns } from "../api/campaigns";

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
    <div className="max-w-lg mx-auto p-6">
      <h1 className="text-xl font-semibold mb-4">New Lead — Web Form</h1>
      <form onSubmit={handleSubmit} className="space-y-3">
        <input
          className="w-full border rounded px-3 py-2"
          placeholder="Name"
          value={form.name}
          onChange={update("name")}
          required
        />
        <input
          className="w-full border rounded px-3 py-2"
          placeholder="Phone"
          value={form.phone}
          onChange={update("phone")}
          required
        />
        <input
          className="w-full border rounded px-3 py-2"
          placeholder="Email (optional)"
          value={form.email}
          onChange={update("email")}
        />
        <select
          className="w-full border rounded px-3 py-2"
          value={form.campaignId}
          onChange={update("campaignId")}
          required
        >
          <option value="" disabled>
            Select Campaign
          </option>
          {campaigns.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        {campaigns.length === 0 && (
          <p className="text-xs text-warning">
            No campaigns exist yet.{" "}
            <Link to="/campaigns/new" className="text-primary underline">
              Create one first
            </Link>
            .
          </p>
        )}
        <textarea
          className="w-full border rounded px-3 py-2"
          placeholder="Inquiry message"
          value={form.rawInquiry}
          onChange={update("rawInquiry")}
        />
        <button
          type="submit"
          disabled={submitting || campaigns.length === 0}
          className="bg-primary text-white rounded px-4 py-2 disabled:opacity-50"
        >
          {submitting ? "Submitting..." : "Submit Inquiry"}
        </button>
      </form>

      {error && <p className="text-danger mt-4">{error}</p>}
      {result && (
        <div className="mt-4 border rounded p-3 bg-gray-50">
          <p className="text-sm text-neutral">
            {result.deduplicated ? "Matched an existing Lead — new touchpoint logged." : "New Lead created."}
          </p>
          <pre className="text-xs mt-2 overflow-x-auto">{JSON.stringify(result, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
