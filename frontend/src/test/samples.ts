import type { Creator, Entity, Rule, Snapshot } from "../lib/types";

/** A creator as the API sends it, with only what a test cares about changed. */
export const creator = (over: Partial<Creator> = {}): Creator => ({
  id: 7, platform: "youtube", title: "Quiet Pixel", handle: "@quietpixel", url: "https://example.com/c", avatar_url: "", country: "US", email: "hi@quiet.example", subscribers: 20_000, avg_views: 6000, ai_score: 78, stage: "", status: "pending", recommended_format: "integration",
  declared_language: "en", spoken_language: "en", spoken_confidence: 0.93, engagement_rate: 0.05, view_sub_ratio: 0.3, shorts_ratio: 0.1, uploads_per_week: 2, integrity_badge: "verified", integrity_score: 86, integrity_notes: [], brand_safety: [], discord: "", twitter: "", instagram: "", source_type: "search", promo_score: 70,
  committee: { scout: { niche_score: 80, language_score: 95, region_score: 75, thumbnail_polish: null, strengths: ["Videos reach 30% of subscribers"], summary: "Strong niche match." }, auditor: { risk_score: 5, recommend_reject: false, objections: [], similar_to_rejected: "", summary: "Found no reason to reject." }, closer: { ai_score: 78, promo_score: 70, pitch_hook: "", reasoning: "The fit outweighs the concerns." }, mode: "heuristic", model: "", latency_ms: 0 },
  competitor: "", linked: [], pitch_hook: "", cpm_low: 12, cpm_high: 25, filtered_reason: "", speech: {}, last_upload_at: null, found_at: "2027-01-01T00:00:00+00:00", query: "", videos: [], excerpts: [],
  score_parts: [{ key: "niche", points: 31, of: 38 }, { key: "language", points: 17, of: 18 }, { key: "region", points: 10, of: 14 }, { key: "reach", points: 20, of: 30 }], tags: [], notes: 0, pinned_note: "", snoozed_until: null,
  ...over,
});

export const entity = (over: Partial<Entity> = {}): Entity => ({
  id: 3, ref: "entity:3", entity_type: "place", external_id: "osm/1", title: "Fern Cafe", subtitle: "Cafe", url: "https://fern.example", lat: 1, lng: 2, city: "Lisbon", country: "PT", contacts: { email: "hi@fern.example" }, attributes: { category: "cafe" }, ai_score: 71, ai_reason: "Matches cafe. Has an email and a website", scored_by: "rules", source_plugin: "map-places-scout", status: "pending", filtered_reason: "", run_id: null, contact_id: null, discovered_at: "2027-01-01T00:00:00+00:00", updated_at: "2027-01-01T00:00:00+00:00", reviewed_at: null,
  score_parts: [{ key: "start", points: 40, of: 40 }, { key: "match", points: 14, of: 20, words: ["cafe"] }, { key: "location", points: 0, of: 20, words: [], skipped: true }, { key: "contact", points: 22, of: 33, have: ["email", "website"] }, { key: "details", points: 1, of: 6, count: 1 }, { key: "rule", points: -6, of: 6, rule: "Skip places in Lisbon" }], tags: [], notes: 0, pinned_note: "", snoozed_until: null,
  ...over,
});

export const rule = (over: Partial<Rule> = {}): Rule => ({ id: 1, entity_type: "creator", kind: "filter", field: "shorts_ratio", operator: "gt", pattern: "0.85", description: "raw", reason_code: "", status: "active", source: "manual", evidence_count: 0, hits: 0, meta: {}, created_at: "2026-12-12T00:00:00+00:00", ...over });

export const shot = (over: Partial<Snapshot> = {}): Snapshot => ({ label: "T+1h", status: "pending", views: null, likes: 0, comments: 0, link_present: null, detail: "", due_at: "2027-01-02T00:00:00+00:00", taken_at: null, ...over });
