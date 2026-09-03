import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { createCampaign, listCampaigns } from "../api/campaigns";

const SOURCE_TYPES = ["digital", "portal", "offline", "referral"];

// Create Parent or Child Campaign — Vision_Document_V2.md §8.1, SRS
// FR-CAM-001/002. A Child requires an existing Parent (enforced both here
// for a good UX and on the backend as the real gate). Sectioned per the
// production Campaign spec: Basic Info / Channel / Duration / Budget &
// Targets / Attribution (UTM).
export default function CampaignForm() {
  const navigate = useNavigate();
  const [type, setType] = useState("parent");
  const [parents, setParents] = useState([]);
  const [form, setForm] = useState({
    parentId: "",
    name: "",
    description: "",
    projectName: "",
    sourceType: "digital",
    channel: "",
    source: "",
    medium: "",
    startDate: new Date().toISOString().slice(0, 10),
    endDate: "",
    budget: "",
    expectedLeadsTarget: "",
    expectedQualifiedLeads: "",
    expectedSiteVisits: "",
    expectedBookings: "",
    expectedRevenue: "",
    campaignOwner: "",
    utmSource: "",
    utmMedium: "",
    utmCampaign: "",
    utmContent: "",
    utmTerm: "",
  });
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    listCampaigns({ type: "parent" }).then(setParents).catch(() => {});
  }, []);

  function update(field) {
    return (e) => setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  function num(value) {
    return value === "" ? null : Number(value);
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
        description: form.description || null,
        project_name: form.projectName || null,
        source_type: form.sourceType,
        channel: form.channel || null,
        source: form.source || null,
        medium: form.medium || null,
        start_date: form.startDate,
        end_date: form.endDate || null,
        budget: num(form.budget),
        expected_leads_target: num(form.expectedLeadsTarget),
        expected_qualified_leads: num(form.expectedQualifiedLeads),
        expected_site_visits: num(form.expectedSiteVisits),
        expected_bookings: num(form.expectedBookings),
        expected_revenue: num(form.expectedRevenue),
        campaign_owner: form.campaignOwner || null,
        utm_source: form.utmSource || null,
        utm_medium: form.utmMedium || null,
        utm_campaign: form.utmCampaign || null,
        utm_content: form.utmContent || null,
        utm_term: form.utmTerm || null,
      });
      navigate(type === "child" ? `/campaigns/${campaign.id}` : "/campaigns");
    } catch (err) {
      setError(err.response?.data?.error?.message ?? "Something went wrong");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="max-w-2xl mx-auto p-6">
      <h1 className="text-xl font-semibold mb-4">New Campaign</h1>

      <div className="flex gap-2 mb-6">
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

      <form onSubmit={handleSubmit} className="space-y-6">
        <Section title="Basic Information">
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
            placeholder="Campaign Name (e.g. Instagram Ads)"
            value={form.name}
            onChange={update("name")}
            required
          />
          <textarea
            className="w-full border rounded px-3 py-2"
            placeholder="Description (optional)"
            rows={2}
            value={form.description}
            onChange={update("description")}
          />
          <input
            className="w-full border rounded px-3 py-2"
            placeholder="Project (e.g. NEXUS Heights — Thane, optional)"
            value={form.projectName}
            onChange={update("projectName")}
          />
        </Section>

        <Section title="Channel">
          <select className="w-full border rounded px-3 py-2" value={form.sourceType} onChange={update("sourceType")}>
            {SOURCE_TYPES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <div className="flex gap-3">
            <input
              className="flex-1 border rounded px-3 py-2"
              placeholder="Channel (e.g. Digital Media)"
              value={form.channel}
              onChange={update("channel")}
            />
            <input
              className="flex-1 border rounded px-3 py-2"
              placeholder="Source (e.g. Instagram)"
              value={form.source}
              onChange={update("source")}
            />
            <input
              className="flex-1 border rounded px-3 py-2"
              placeholder="Medium (e.g. Paid Social)"
              value={form.medium}
              onChange={update("medium")}
            />
          </div>
        </Section>

        <Section title="Duration">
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
        </Section>

        <Section title="Budget & Targets">
          <div className="grid grid-cols-2 gap-3">
            <input type="number" min="0" className="border rounded px-3 py-2" placeholder="Budget (₹)" value={form.budget} onChange={update("budget")} />
            <input type="number" min="0" className="border rounded px-3 py-2" placeholder="Expected Leads" value={form.expectedLeadsTarget} onChange={update("expectedLeadsTarget")} />
            <input type="number" min="0" className="border rounded px-3 py-2" placeholder="Expected Qualified Leads" value={form.expectedQualifiedLeads} onChange={update("expectedQualifiedLeads")} />
            <input type="number" min="0" className="border rounded px-3 py-2" placeholder="Expected Site Visits" value={form.expectedSiteVisits} onChange={update("expectedSiteVisits")} />
            <input type="number" min="0" className="border rounded px-3 py-2" placeholder="Expected Bookings" value={form.expectedBookings} onChange={update("expectedBookings")} />
            <input type="number" min="0" className="border rounded px-3 py-2" placeholder="Expected Revenue (₹)" value={form.expectedRevenue} onChange={update("expectedRevenue")} />
          </div>
          <input className="w-full border rounded px-3 py-2" placeholder="Campaign Owner (optional)" value={form.campaignOwner} onChange={update("campaignOwner")} />
        </Section>

        <Section title="Attribution (UTM)">
          <div className="grid grid-cols-2 gap-3">
            <input className="border rounded px-3 py-2" placeholder="utm_source" value={form.utmSource} onChange={update("utmSource")} />
            <input className="border rounded px-3 py-2" placeholder="utm_medium" value={form.utmMedium} onChange={update("utmMedium")} />
            <input className="border rounded px-3 py-2" placeholder="utm_campaign" value={form.utmCampaign} onChange={update("utmCampaign")} />
            <input className="border rounded px-3 py-2" placeholder="utm_content" value={form.utmContent} onChange={update("utmContent")} />
            <input className="border rounded px-3 py-2" placeholder="utm_term" value={form.utmTerm} onChange={update("utmTerm")} />
          </div>
        </Section>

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

function Section({ title, children }) {
  return (
    <fieldset className="border rounded p-4 space-y-3">
      <legend className="text-sm font-semibold text-neutral px-1">{title}</legend>
      {children}
    </fieldset>
  );
}
