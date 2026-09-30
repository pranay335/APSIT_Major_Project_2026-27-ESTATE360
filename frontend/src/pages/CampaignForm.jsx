import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Layers, Megaphone } from "lucide-react";
import { createCampaign, listCampaigns } from "../api/campaigns";
import PageHeader from "../components/ui/PageHeader";
import { InlineError } from "../components/ui/States";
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
    <div className="page max-w-4xl">
      <PageHeader
        breadcrumbs={[{ label: "Campaigns", to: "/campaigns" }, { label: "New campaign" }]}
        title="New campaign"
        description="Parent campaigns group an initiative; child campaigns are the individual channels that generate leads."
      />

      {!presetParentId && (
        <div className="grid sm:grid-cols-2 gap-3 mb-5" role="radiogroup" aria-label="Campaign type">
          <TypeCard
            active={type === "parent"}
            onClick={() => setType("parent")}
            icon={Layers}
            title="Parent campaign"
            desc="An overall marketing initiative that groups channels."
          />
          <TypeCard
            active={type === "child"}
            onClick={() => setType("child")}
            icon={Megaphone}
            title="Child campaign"
            desc="A specific channel with its own budget, targets and attribution."
          />
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-5">
        <Section step={1} title="Basic information">
          {type === "child" && presetParentId && (
            <p className="text-sm rounded-xl bg-primary/[0.05] border border-primary/15 px-3 py-2.5">
              Parent campaign: <span className="font-medium text-gray-900">{parents.find((p) => p.id === presetParentId)?.name ?? presetParentId}</span>
            </p>
          )}
          {type === "child" && !presetParentId && (
            <Field label="Parent campaign">
              <select className="field" value={form.parentId} onChange={update("parentId")} required>
                <option value="" disabled>
                  Select parent campaign
                </option>
                {parents.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {type === "child" && !presetParentId && parents.length === 0 && (
            <p className="text-xs text-warning">No Parent Campaigns exist yet — create one first before adding a Child Campaign.</p>
          )}

          <Field label="Campaign name">
            <input className="field" placeholder="e.g. Instagram Ads" value={form.name} onChange={update("name")} required />
          </Field>
          <Field label="Description (optional)">
            <textarea className="w-full px-3 py-2.5 text-sm border" rows={2} value={form.description} onChange={update("description")} />
          </Field>
          <Field label="Project (optional)">
            <input className="field" placeholder="e.g. Estate360 Heights — Thane" value={form.projectName} onChange={update("projectName")} />
          </Field>
        </Section>

        <Section step={2} title="Channel">
          <div className="grid sm:grid-cols-2 gap-4">
            <Field label="Source type">
              <select className="field" value={form.sourceType} onChange={handleSourceTypeChange}>
                {SOURCE_TYPES.map((s) => (
                  <option key={s} value={s}>
                    {CAMPAIGN_ATTRIBUTION_CONFIG[s].label}
                  </option>
                ))}
              </select>
            </Field>

            {type === "child" && (
              <Field label="Channel">
                <select className="field" value={form.channelKey} onChange={handleChannelChange} required>
                  <option value="" disabled>
                    Select channel
                  </option>
                  {Object.entries(channels).map(([key, ch]) => (
                    <option key={key} value={key}>
                      {ch.label}
                    </option>
                  ))}
                </select>
              </Field>
            )}
          </div>
          {type === "parent" && (
            <p className="text-xs text-neutral">
              A Parent Campaign groups Child Campaigns under one initiative — pick a specific Channel (and its Attribution & Tracking) on each Child
              Campaign instead.
            </p>
          )}
        </Section>

        <Section step={3} title="Duration">
          <div className="grid sm:grid-cols-2 gap-4">
            <Field label="Start date">
              <input type="date" className="field" value={form.startDate} onChange={update("startDate")} required />
            </Field>
            <Field label="End date (optional)">
              <input type="date" className="field" value={form.endDate} onChange={update("endDate")} />
            </Field>
          </div>
        </Section>

        <Section step={4} title="Budget & targets">
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <Field label="Budget (₹)">
              <input type="number" min="0" className="field" value={form.budget} onChange={update("budget")} />
            </Field>
            <Field label="Expected leads">
              <input type="number" min="0" className="field" value={form.expectedLeadsTarget} onChange={update("expectedLeadsTarget")} />
            </Field>
            <Field label="Expected qualified leads">
              <input type="number" min="0" className="field" value={form.expectedQualifiedLeads} onChange={update("expectedQualifiedLeads")} />
            </Field>
            <Field label="Expected site visits">
              <input type="number" min="0" className="field" value={form.expectedSiteVisits} onChange={update("expectedSiteVisits")} />
            </Field>
            <Field label="Expected bookings">
              <input type="number" min="0" className="field" value={form.expectedBookings} onChange={update("expectedBookings")} />
            </Field>
            <Field label="Expected revenue (₹)">
              <input type="number" min="0" className="field" value={form.expectedRevenue} onChange={update("expectedRevenue")} />
            </Field>
          </div>
          <Field label="Campaign owner (optional)">
            <input className="field" value={form.campaignOwner} onChange={update("campaignOwner")} />
          </Field>
        </Section>

        {type === "child" &&
          (activeChannel ? (
            <Section step={5} title={activeChannel.sectionTitle}>
              <div className="grid sm:grid-cols-2 gap-4">
                {activeChannel.fields.map((field) => (
                  <Field key={field.name} label={field.label}>
                    {field.type === "select" ? (
                      <select className="field" value={attribution[field.name]} onChange={updateAttribution(field.name)}>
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
                        className="field"
                        placeholder={field.placeholder}
                        value={attribution[field.name]}
                        onChange={updateAttribution(field.name)}
                      />
                    )}
                  </Field>
                ))}
              </div>
            </Section>
          ) : (
            <Section step={5} title="Attribution & tracking">
              <p className="text-xs text-neutral">Select a Channel above to configure attribution for this campaign.</p>
            </Section>
          ))}

        {error && <InlineError>{error}</InlineError>}

        <div className="sticky bottom-4 z-10 glass rounded-2xl shadow-lift px-4 py-3 flex items-center justify-between gap-3">
          <p className="text-xs text-neutral hidden sm:block">
            {type === "child" ? "Child campaigns are submitted for approval before going live." : "You can add child campaigns once the parent exists."}
          </p>
          <div className="flex gap-2 ml-auto">
            <button type="button" onClick={() => navigate(-1)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={submitting || (type === "child" && !presetParentId && parents.length === 0)} className="btn-primary btn-shine">
              {submitting ? "Creating…" : "Create campaign"}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}

function Section({ step, title, children }) {
  return (
    <fieldset className="card p-5 sm:p-6 space-y-4">
      <legend className="sr-only">{title}</legend>
      <p className="flex items-center gap-2.5 text-[15px] font-semibold text-gray-900" aria-hidden="true">
        <span className="w-6 h-6 rounded-full bg-primary/10 text-primary text-xs font-semibold flex items-center justify-center tabular-nums">{step}</span>
        {title}
      </p>
      {children}
    </fieldset>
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

function TypeCard({ active, onClick, icon: Icon, title, desc }) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={active}
      onClick={onClick}
      className={`text-left card p-4 flex items-start gap-3 transition-all ${active ? "!border-primary/50 ring-4 ring-primary/10" : "hover:border-gray-300"}`}
    >
      <span className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 transition-colors ${active ? "bg-gradient-to-br from-primary to-info text-white" : "bg-gray-100 text-gray-500"}`}>
        <Icon size={18} />
      </span>
      <span>
        <span className="block text-sm font-semibold text-gray-900">{title}</span>
        <span className="block text-xs text-neutral mt-0.5">{desc}</span>
      </span>
    </button>
  );
}
