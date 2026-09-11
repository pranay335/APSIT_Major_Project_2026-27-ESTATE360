import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { createCampaign, listCampaigns } from "../api/campaigns";
import {
  ALL_ATTRIBUTION_FIELD_NAMES,
  CAMPAIGN_ATTRIBUTION_CONFIG,
  buildDefaultAttributionValues,
  getChannelConfig,
  getChannelsForSourceType,
} from "../config/campaignAttribution";

const SOURCE_TYPES = Object.keys(CAMPAIGN_ATTRIBUTION_CONFIG);

const emptyAttribution = () => Object.fromEntries(ALL_ATTRIBUTION_FIELD_NAMES.map((name) => [name, ""]));

// Create Parent or Child Campaign — Vision_Document_V2.md §8.1, SRS
// FR-CAM-001/002. A Child requires an existing Parent (enforced both here
// for a good UX and on the backend as the real gate). Sectioned per the
// production Campaign spec: Basic Info / Channel / Duration / Budget &
// Targets / Attribution & Tracking — the last section is fully dynamic,
// driven by CAMPAIGN_ATTRIBUTION_CONFIG (Dynamic Campaign Attribution spec).
export default function CampaignForm() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const presetParentId = searchParams.get("parentId");
  const [type, setType] = useState(presetParentId ? "child" : "parent");
  const [parents, setParents] = useState([]);
  const [form, setForm] = useState({
    parentId: presetParentId || "",
    name: "",
    description: "",
    projectName: "",
    sourceType: "digital",
    channelKey: "",
    startDate: new Date().toISOString().slice(0, 10),
    endDate: "",
    budget: "",
    expectedLeadsTarget: "",
    expectedQualifiedLeads: "",
    expectedSiteVisits: "",
    expectedBookings: "",
    expectedRevenue: "",
    campaignOwner: "",
  });
  const [attribution, setAttribution] = useState(emptyAttribution());
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    listCampaigns({ type: "parent" }).then(setParents).catch(() => {});
  }, []);

  function update(field) {
    return (e) => setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  function updateAttribution(field) {
    return (e) => setAttribution((a) => ({ ...a, [field]: e.target.value }));
  }

  // Source Type change: clear Channel selection and every attribution field
  // — nothing from the previous type may silently remain (spec §7/§13).
  function handleSourceTypeChange(e) {
    const sourceType = e.target.value;
    setForm((f) => ({ ...f, sourceType, channelKey: "" }));
    setAttribution(emptyAttribution());
  }

  // Channel change: clear attribution fields belonging to the PREVIOUS
  // channel, then populate the new channel's defaults (prefilled but
  // editable) — never retain e.g. utm_source=instagram after switching to
  // Google (spec §13's worked example).
  function handleChannelChange(e) {
    const channelKey = e.target.value;
    setForm((f) => ({ ...f, channelKey }));
    setAttribution(buildDefaultAttributionValues(form.sourceType, channelKey));
  }

  function num(value) {
    return value === "" ? null : Number(value);
  }

  const channels = getChannelsForSourceType(form.sourceType);
  const activeChannel = getChannelConfig(form.sourceType, form.channelKey);

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      // Only submit attribution fields that belong to the selected channel
      // (plus its fixedValues) — irrelevant fields stay "" and are sent as
      // null, never leaking a stale value from a different channel/type
      // (spec §7/§21 frontend test #20).
      const relevantFieldNames = new Set([
        ...(activeChannel?.fields.map((f) => f.name) ?? []),
        ...(activeChannel?.fixedValues ? Object.keys(activeChannel.fixedValues) : []),
      ]);
      const attributionPayload = Object.fromEntries(
        ALL_ATTRIBUTION_FIELD_NAMES.map((name) => [
          name,
          relevantFieldNames.has(name) && attribution[name] ? attribution[name] : null,
        ])
      );

      const campaign = await createCampaign({
        type,
        parent_id: type === "child" ? form.parentId : null,
        name: form.name,
        description: form.description || null,
        project_name: form.projectName || null,
        source_type: form.sourceType,
        channel: CAMPAIGN_ATTRIBUTION_CONFIG[form.sourceType]?.label || null,
        source: activeChannel?.source || null,
        medium: activeChannel?.medium || null,
        start_date: form.startDate,
        end_date: form.endDate || null,
        budget: num(form.budget),
        expected_leads_target: num(form.expectedLeadsTarget),
        expected_qualified_leads: num(form.expectedQualifiedLeads),
        expected_site_visits: num(form.expectedSiteVisits),
        expected_bookings: num(form.expectedBookings),
        expected_revenue: num(form.expectedRevenue),
        campaign_owner: form.campaignOwner || null,
        ...attributionPayload,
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

      {!presetParentId && (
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
      )}

      <form onSubmit={handleSubmit} className="space-y-6">
        <Section title="Basic Information">
          {type === "child" && presetParentId && (
            <p className="text-sm">
              Parent Campaign: <span className="font-medium">{parents.find((p) => p.id === presetParentId)?.name ?? presetParentId}</span>
            </p>
          )}
          {type === "child" && !presetParentId && (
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
          {type === "child" && !presetParentId && parents.length === 0 && (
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
            placeholder="Project (e.g. Estate360 Heights — Thane, optional)"
            value={form.projectName}
            onChange={update("projectName")}
          />
        </Section>

        <Section title="Channel">
          <label className="block text-sm">
            Source Type
            <select className="w-full border rounded px-3 py-2 mt-1" value={form.sourceType} onChange={handleSourceTypeChange}>
              {SOURCE_TYPES.map((s) => (
                <option key={s} value={s}>
                  {CAMPAIGN_ATTRIBUTION_CONFIG[s].label}
                </option>
              ))}
            </select>
          </label>

          {type === "child" && (
            <label className="block text-sm">
              Channel
              <select className="w-full border rounded px-3 py-2 mt-1" value={form.channelKey} onChange={handleChannelChange} required>
                <option value="" disabled>
                  Select Channel
                </option>
                {Object.entries(channels).map(([key, ch]) => (
                  <option key={key} value={key}>
                    {ch.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          {type === "parent" && (
            <p className="text-xs text-neutral">
              A Parent Campaign groups Child Campaigns under one initiative — pick a specific Channel (and its
              Attribution & Tracking) on each Child Campaign instead.
            </p>
          )}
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

        {type === "child" && (
          activeChannel ? (
            <Section title={activeChannel.sectionTitle}>
              <div className="grid grid-cols-2 gap-3">
                {activeChannel.fields.map((field) => (
                  <label key={field.name} className="text-sm">
                    {field.label}
                    {field.type === "select" ? (
                      <select
                        className="w-full border rounded px-3 py-2 mt-1"
                        value={attribution[field.name]}
                        onChange={updateAttribution(field.name)}
                      >
                        <option value="">—</option>
                        {field.options.map((opt) => (
                          <option key={opt} value={opt}>
                            {opt}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        type={field.type === "date" ? "date" : "text"}
                        className="w-full border rounded px-3 py-2 mt-1"
                        placeholder={field.placeholder}
                        value={attribution[field.name]}
                        onChange={updateAttribution(field.name)}
                      />
                    )}
                  </label>
                ))}
              </div>
            </Section>
          ) : (
            <Section title="Attribution & Tracking">
              <p className="text-xs text-neutral">Select a Channel above to configure attribution for this campaign.</p>
            </Section>
          )
        )}

        <button
          type="submit"
          disabled={submitting || (type === "child" && !presetParentId && parents.length === 0)}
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
