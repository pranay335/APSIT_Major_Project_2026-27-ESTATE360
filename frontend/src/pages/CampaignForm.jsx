import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { createCampaign, listCampaigns } from "../api/campaigns";

const SOURCE_TYPES = ["digital", "portal", "offline", "referral"];

// Create Parent or Child Campaign — Vision_Document_V2.md §8.1, SRS
// FR-CAM-001/002. A Child requires an existing Parent (enforced both here
// for a good UX and on the backend as the real gate).
export default function CampaignForm() {
  const navigate = useNavigate();
  const [type, setType] = useState("parent");
  const [parents, setParents] = useState([]);
  const [form, setForm] = useState({
    parentId: "",
    name: "",
    sourceType: "digital",
    startDate: new Date().toISOString().slice(0, 10),
    endDate: "",
    budget: "",
    expectedLeadsTarget: "",
  });
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    listCampaigns({ type: "parent" }).then(setParents).catch(() => {});
  }, []);

  function update(field) {
    return (e) => setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const campaign = await createCampaign({
        type,
        parent_id: type === "child" ? form.parentId : null,
        name: form.name,
        source_type: form.sourceType,
        start_date: form.startDate,
        end_date: form.endDate || null,
        budget: form.budget ? Number(form.budget) : null,
        expected_leads_target: form.expectedLeadsTarget ? Number(form.expectedLeadsTarget) : null,
      });
      navigate(type === "child" ? `/campaigns/${campaign.id}` : "/campaigns");
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="max-w-lg mx-auto p-6">
      <h1 className="text-xl font-semibold mb-4">New Campaign</h1>

      <div className="flex gap-2 mb-4">
        <button
          type="button"
          className={`text-sm px-3 py-1 rounded border ${type === "parent" ? "bg-primary text-white border-primary" : "text-neutral"}`}
          onClick={() => setType("parent")}
        >
          Parent Campaign
        </button>
        <button
          type="button"
          className={`text-sm px-3 py-1 rounded border ${type === "child" ? "bg-primary text-white border-primary" : "text-neutral"}`}
          onClick={() => setType("child")}
        >
          Child Campaign
        </button>
      </div>

      <form onSubmit={handleSubmit} className="space-y-3">
        {type === "child" && (
          <select
            className="w-full border rounded px-3 py-2"
            value={form.parentId}
            onChange={update("parentId")}
            required
          >
            <option value="" disabled>
              Select Parent Campaign
            </option>
            {parents.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        )}

        {type === "child" && parents.length === 0 && (
          <p className="text-xs text-warning">
            No Parent Campaigns exist yet — create one first before adding a Child Campaign.
          </p>
        )}

        <input
          className="w-full border rounded px-3 py-2"
          placeholder="Name (e.g. Instagram Ads)"
          value={form.name}
          onChange={update("name")}
          required
        />

        <select className="w-full border rounded px-3 py-2" value={form.sourceType} onChange={update("sourceType")}>
          {SOURCE_TYPES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>

        <div className="flex gap-3">
          <label className="flex-1 text-sm">
            Start date
            <input
              type="date"
              className="w-full border rounded px-3 py-2 mt-1"
              value={form.startDate}
              onChange={update("startDate")}
              required
            />
          </label>
          <label className="flex-1 text-sm">
            End date (optional)
            <input
              type="date"
              className="w-full border rounded px-3 py-2 mt-1"
              value={form.endDate}
              onChange={update("endDate")}
            />
          </label>
        </div>

        <div className="flex gap-3">
          <input
            type="number"
            className="flex-1 border rounded px-3 py-2"
            placeholder="Budget (₹, optional)"
            value={form.budget}
            onChange={update("budget")}
          />
          <input
            type="number"
            className="flex-1 border rounded px-3 py-2"
            placeholder="Expected leads target (optional)"
            value={form.expectedLeadsTarget}
            onChange={update("expectedLeadsTarget")}
          />
        </div>

        <button
          type="submit"
          disabled={submitting || (type === "child" && parents.length === 0)}
          className="bg-primary text-white rounded px-4 py-2 disabled:opacity-50"
        >
          {submitting ? "Creating..." : "Create Campaign"}
        </button>
      </form>

      {error && <p className="text-danger mt-4 text-sm">{error}</p>}
    </div>
  );
}
