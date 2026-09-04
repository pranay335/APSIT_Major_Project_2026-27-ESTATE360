// CAMPAIGN_ATTRIBUTION_CONFIG — single source of truth for the Campaign
// Form's dynamic Attribution & Tracking section (Dynamic Campaign
// Attribution spec). Mirrors the backend's source_type -> attribution
// field-group rule in backend/app/services/campaign/schemas.py
// (_ALLOWED_ATTRIBUTION_FIELDS) so frontend and backend agree on what's
// valid — the backend is still the enforcement point, this only drives the
// UI's progressive disclosure and sensible defaults.
//
// Shape:
// sourceType -> { label, channels: { channelKey -> { label, source, medium, sectionTitle, fields: [...] } } }
//
// Each field descriptor: { name, label, type, placeholder?, options?, prefill? }
// `prefill` is a fixed suggested value (e.g. utm_source=instagram) — shown
// as the default but always editable, never locked.

export const CAMPAIGN_ATTRIBUTION_CONFIG = {
  digital: {
    label: "Digital Media",
    channels: {
      instagram_ads: {
        label: "Instagram Ads",
        source: "Instagram",
        medium: "Paid Social",
        sectionTitle: "Attribution & Tracking — Instagram Ads",
        fields: [
          { name: "utm_source", label: "UTM Source", type: "text", prefill: "instagram" },
          { name: "utm_medium", label: "UTM Medium", type: "text", prefill: "paid_social" },
          { name: "utm_campaign", label: "UTM Campaign", type: "text", placeholder: "e.g. thane_2bhk_launch" },
          { name: "utm_content", label: "UTM Content", type: "text", placeholder: "e.g. reel_03" },
          { name: "utm_term", label: "UTM Term (optional)", type: "text" },
        ],
      },
      facebook_ads: {
        label: "Facebook Ads",
        source: "Facebook",
        medium: "Paid Social",
        sectionTitle: "Attribution & Tracking — Facebook Ads",
        fields: [
          { name: "utm_source", label: "UTM Source", type: "text", prefill: "facebook" },
          { name: "utm_medium", label: "UTM Medium", type: "text", prefill: "paid_social" },
          { name: "utm_campaign", label: "UTM Campaign", type: "text", placeholder: "e.g. thane_2bhk_launch" },
          { name: "utm_content", label: "UTM Content", type: "text", placeholder: "e.g. carousel_02" },
          { name: "utm_term", label: "UTM Term (optional)", type: "text" },
        ],
      },
      google_search_ads: {
        label: "Google Search Ads",
        source: "Google",
        medium: "Paid Search",
        sectionTitle: "Attribution & Tracking — Google Search Ads",
        fields: [
          { name: "utm_source", label: "UTM Source", type: "text", prefill: "google" },
          { name: "utm_medium", label: "UTM Medium", type: "text", prefill: "paid_search" },
          { name: "utm_campaign", label: "UTM Campaign", type: "text", placeholder: "e.g. thane_2bhk_search" },
          { name: "utm_content", label: "UTM Content (optional)", type: "text" },
          { name: "utm_term", label: "Keyword (optional)", type: "text", placeholder: "e.g. 2bhk thane" },
        ],
      },
    },
  },

  portal: {
    label: "Property Portals",
    channels: {
      "99acres": {
        label: "99acres",
        source: "99acres",
        medium: "Portal Lead",
        sectionTitle: "Portal Attribution — 99acres",
        fields: [
          { name: "portal_listing_id", label: "Listing ID (optional)", type: "text", placeholder: "e.g. 99A-THN-23891" },
          { name: "portal_campaign_id", label: "Portal Campaign ID (optional)", type: "text" },
        ],
      },
      magicbricks: {
        label: "MagicBricks",
        source: "MagicBricks",
        medium: "Portal Lead",
        sectionTitle: "Portal Attribution — MagicBricks",
        fields: [
          { name: "portal_listing_id", label: "Listing ID (optional)", type: "text" },
          { name: "portal_campaign_id", label: "Portal Campaign ID (optional)", type: "text" },
        ],
      },
      housing_com: {
        label: "Housing.com",
        source: "Housing.com",
        medium: "Portal Lead",
        sectionTitle: "Portal Attribution — Housing.com",
        fields: [
          { name: "portal_listing_id", label: "Listing ID (optional)", type: "text" },
          { name: "portal_campaign_id", label: "Portal Campaign ID (optional)", type: "text" },
        ],
      },
    },
  },

  offline: {
    label: "Offline",
    channels: {
      hoardings: {
        label: "Hoardings",
        source: "Hoarding",
        medium: "Offline",
        sectionTitle: "Offline Attribution — Hoarding",
        fields: [
          { name: "offline_location", label: "Location", type: "text", placeholder: "e.g. Thane West" },
          { name: "hoarding_code", label: "Hoarding / Site Code", type: "text", placeholder: "e.g. THN-W-01" },
          { name: "offline_reference", label: "Campaign Reference (optional)", type: "text", placeholder: "e.g. THANE_2BHK_HOARDING" },
        ],
      },
      events: {
        label: "Events",
        source: "Event",
        medium: "Offline",
        sectionTitle: "Offline Attribution — Event",
        fields: [
          { name: "event_name", label: "Event Name", type: "text", placeholder: "e.g. Thane Property Expo" },
          { name: "offline_location", label: "Event Location", type: "text", placeholder: "e.g. Viviana Mall" },
          { name: "event_date", label: "Event Date (optional)", type: "date" },
          { name: "offline_reference", label: "Event Reference / Code (optional)", type: "text" },
        ],
      },
      walk_ins: {
        label: "Walk-ins",
        source: "Walk-in",
        medium: "Offline",
        sectionTitle: "Offline Attribution — Walk-in",
        fields: [
          {
            name: "offline_location", label: "Walk-in Source", type: "select",
            options: ["Direct Walk-in", "Sales Office", "Property Site", "Other"],
          },
          { name: "offline_reference", label: "Reference (optional)", type: "text" },
        ],
      },
    },
  },

  referral: {
    label: "Referrals",
    channels: {
      customer_referral: {
        label: "Customer Referral",
        source: "Customer Referral",
        medium: "Word of Mouth",
        sectionTitle: "Referral Attribution — Customer Referral",
        fields: [
          // No real Customer/Lead-picker exists yet — captured as a free-text
          // reference rather than fabricating a searchable customer list.
          { name: "referrer_id", label: "Referrer (Lead ID or name, optional)", type: "text" },
          { name: "referral_code", label: "Referral Code (optional)", type: "text" },
          { name: "offline_reference", label: "Referral Notes (optional)", type: "text" },
        ],
        fixedValues: { referral_type: "customer_referral" },
      },
      channel_partner: {
        label: "Channel Partner",
        source: "Channel Partner",
        medium: "CP Referral",
        sectionTitle: "Referral Attribution — Channel Partner",
        fields: [
          // No Channel Partner module exists yet (backend/app/services/cp is
          // an empty stub) — captured as free text rather than a fake
          // partner-picker, per the "do not create fake partner records" rule.
          { name: "referrer_id", label: "Channel Partner (name/ID, optional)", type: "text" },
          { name: "referral_code", label: "Partner Reference (optional)", type: "text" },
        ],
        fixedValues: { referral_type: "channel_partner" },
      },
    },
  },
};

// Every attribution field name that ANY channel in the config can produce —
// used to know which keys to clear when Source Type/Channel changes, so no
// stale value from a previous selection silently survives (spec §7/§13).
export const ALL_ATTRIBUTION_FIELD_NAMES = Array.from(
  new Set(
    Object.values(CAMPAIGN_ATTRIBUTION_CONFIG).flatMap((sourceType) =>
      Object.values(sourceType.channels).flatMap((channel) => [
        ...channel.fields.map((f) => f.name),
        ...(channel.fixedValues ? Object.keys(channel.fixedValues) : []),
      ])
    )
  )
);

export function getChannelsForSourceType(sourceType) {
  return CAMPAIGN_ATTRIBUTION_CONFIG[sourceType]?.channels ?? {};
}

export function getChannelConfig(sourceType, channelKey) {
  return CAMPAIGN_ATTRIBUTION_CONFIG[sourceType]?.channels?.[channelKey] ?? null;
}

// Builds the initial field values for a freshly-selected channel: prefilled
// defaults (editable) + fixedValues (e.g. referral_type) + empty for the rest.
export function buildDefaultAttributionValues(sourceType, channelKey) {
  const channel = getChannelConfig(sourceType, channelKey);
  const values = Object.fromEntries(ALL_ATTRIBUTION_FIELD_NAMES.map((name) => [name, ""]));
  if (!channel) return values;
  for (const field of channel.fields) {
    values[field.name] = field.prefill ?? "";
  }
  if (channel.fixedValues) {
    Object.assign(values, channel.fixedValues);
  }
  return values;
}
