export type Role = "ADMIN" | "REVIEWER" | "READ_ONLY";

export interface User {
  id: number;
  username: string;
  role: Role;
  is_active: boolean;
  workspace_id: number | null;
  last_login_at: string | null;
  created_at: string;
}

export interface AuthState {
  needs_setup: boolean;
  needs_onboarding: boolean;
  dry_run: boolean;
  user: User | null;
}

export interface Workspace {
  id: number;
  name: string;
  preset: string;
  niche_description: string;
  product_name: string;
  product_url: string;
  product_pitch: string;
  sender_name: string;
  keywords: string[];
  exclude_keywords: string[];
  target_languages: string[];
  target_regions: string[];
  min_subscribers: number;
  max_subscribers: number;
  min_avg_views: number;
  kpi_label: string;
  currency: string;
  is_demo: boolean;
  onboarded: boolean;
  events: Record<string, string>;
  tracking_hint: string;
}

export interface Preset {
  id: string;
  name: string;
  icon: string;
  description: string;
  niche_description: string;
  focus_options: { id: string; label: string; keywords: string[] }[];
}

export interface Activity {
  id: number;
  kind: string;
  level: "info" | "success" | "warning" | "error";
  message: string;
  created_at: string;
}

export interface QuotaBucket {
  used: number;
  limit: number;
  exhausted: boolean;
}

export interface EngineStatus {
  running: boolean;
  cycling: boolean;
  next_run_at: string | null;
}

export interface Trend {
  day: string;
  found: number;
  approved: number;
  punished: number;
  avoided: number;
  precision: number | null;
}

export interface CountRow {
  key: string;
  count: number;
}

export interface Dashboard {
  kpis: {
    total_found: number;
    found_today: number;
    pending: number;
    approved: number;
    punished: number;
    precision: number | null;
    avoided: number;
  };
  trends: Trend[];
  regions: CountRow[];
  languages: CountRow[];
  reasons: CountRow[];
  activity: Activity[];
  engine: EngineStatus;
  quota: { search: QuotaBucket; general: QuotaBucket; resets_at: string };
  ai: { provider: string; demo: boolean };
  dry_run: boolean;
}

export interface IntegrationField {
  key: string;
  label: string;
  type: "text" | "password" | "number" | "select";
  secret: boolean;
  required: boolean;
  placeholder: string;
  help: string;
  default: string;
  options: string[];
}

export interface IntegrationItem {
  id: string;
  name: string;
  category: "ai" | "data" | "email" | "chat" | "crm";
  description: string;
  docs_url: string;
  fields: IntegrationField[];
  guide: string[];
  oauth: boolean;
  configured: boolean;
  from_environment: boolean;
  enabled: boolean;
  values: Record<string, string>;
  signed_in_as: string;
  redirect_url: string;
  status: "connected" | "error" | "untested" | "not_configured";
  status_message: string;
  latency_ms: number | null;
  last_checked_at: string | null;
  active: boolean | null;
}

export interface Committee {
  scout: { niche_score: number; language_score: number; region_score: number; thumbnail_polish: number | null; strengths: string[]; summary: string };
  auditor: { risk_score: number; recommend_reject: boolean; objections: string[]; similar_to_rejected: string; summary: string };
  closer: { ai_score: number; promo_score: number; pitch_hook: string; reasoning: string };
  mode: "llm" | "heuristic";
  model: string;
  latency_ms: number;
}

export interface CreatorBrief {
  id: number;
  platform: string;
  title: string;
  handle: string;
  url: string;
  avatar_url: string;
  country: string;
  email: string;
  subscribers: number;
  avg_views: number;
  ai_score: number;
  stage: string;
  status: string;
  recommended_format: string;
}

export interface Creator extends CreatorBrief {
  declared_language: string;
  spoken_language: string;
  spoken_confidence: number;
  engagement_rate: number;
  view_sub_ratio: number;
  shorts_ratio: number;
  uploads_per_week: number;
  integrity_badge: "verified" | "needs_review" | "suspected";
  integrity_score: number;
  integrity_notes: string[];
  brand_safety: string[];
  discord: string;
  twitter: string;
  instagram: string;
  source_type: string;
  promo_score: number;
  committee: Partial<Committee>;
  competitor: string;
  linked: { id: number; platform: string; title: string; url: string }[];
  pitch_hook: string;
  cpm_low: number;
  cpm_high: number;
  filtered_reason: string;
  speech: { energy?: string; words_per_minute?: number; sponsors?: string[]; confidence?: number };
  last_upload_at: string | null;
  found_at: string;
  query: string;
  videos: { video_id: string; title: string; views: number; is_short: boolean; duration_seconds: number; thumbnail_url: string }[];
}

export interface Rule {
  id: number;
  kind: "penalty" | "filter" | "guidance" | "trait";
  field: string;
  operator: string;
  pattern: string;
  description: string;
  reason_code: string;
  status: "active" | "suggested" | "disabled";
  source: "manual" | "feedback" | "learned";
  evidence_count: number;
  hits: number;
  created_at: string;
}

export interface SearchQuery {
  id: number;
  text: string;
  region: string;
  language: string;
  status: "active" | "boosted" | "retired" | "paused";
  runs: number;
  found: number;
  approved: number;
  rejected: number;
  precision: number | null;
}

export interface Example {
  creator_id: number;
  title: string;
  line: string;
  reason: string;
  note: string;
  created_at: string;
}

export interface Learning {
  filters: Rule[];
  guidance: Rule[];
  penalties: Rule[];
  queries: SearchQuery[];
  examples: { approved: Example[]; rejected: Example[] };
  summary: { precision: number | null; punishments: number; avoided: number };
  trends: Trend[];
  auto_apply_filters: boolean;
}

export type BrowserStatus = "starting" | "running" | "paused" | "human" | "needs_human" | "done" | "stopped" | "failed";

export interface BrowserStep {
  n: number;
  at: string;
  kind: "navigate" | "look" | "click" | "found" | "captcha" | "human" | "blocked" | "error" | "done" | "stopped" | "failed";
  text: string;
  url: string;
  box: { x: number; y: number; w: number; h: number } | null;
  shot: number | null;
}

export interface BrowserSummary {
  id: number;
  creator: { id: number; title: string; handle: string } | null;
  status: BrowserStatus;
  start_url: string;
  current_url: string;
  started_at: string;
  step_count: number;
  findings: { emails?: string[]; discord?: string; twitter?: string; instagram?: string };
  error: string;
}

export interface BrowserDetail extends BrowserSummary {
  steps: BrowserStep[];
  viewport: { width: number; height: number };
}

export interface SettingsData {
  profile: {
    name: string;
    niche_description: string;
    product_name: string;
    product_url: string;
    product_pitch: string;
    sender_name: string;
    exclude_keywords: string[];
    target_languages: string[];
    target_regions: string[];
    min_subscribers: number;
    max_subscribers: number;
    min_avg_views: number;
    kpi_label: string;
    currency: string;
  };
  alerts: { creators: boolean; quota: boolean; digest: boolean; promo: boolean; replies: boolean; threshold: number };
  connectors: { id: string; name: string; connected: boolean; enabled: boolean; last_run_at: string | null }[];
  min_queue_score: number;
  vision_scoring_enabled: boolean;
  outreach_enabled: boolean;
  environment: { dry_run: boolean; discord_bot_enabled: boolean; browser_enabled: boolean; public_base_url: string };
}

export interface Campaign {
  id: number;
  name: string;
  description: string;
  keywords: string[];
  regions: string[];
  languages: string[];
  budget: number;
  status: "active" | "paused" | "ended";
  starts_on: string | null;
  ends_on: string | null;
  spent: number;
  booked: number;
  found: number;
  approved: number;
  searches: number;
}

export interface Competitor {
  id: number;
  name: string;
  domains: string[];
  keywords: string[];
  notes: string;
  active: boolean;
  last_scanned_at: string | null;
  matches: number;
  top: { id: number; title: string; promo_score: number; status: string }[];
}

export interface FraudEntry {
  id: number;
  kind: "handle" | "email" | "discord" | "domain" | "avatar";
  value: string;
  reason: string;
  creator_id: number | null;
  created_at: string;
}

export interface CreatorNetwork {
  clusters: {
    name: string;
    reach: number;
    approved: number;
    members: { id: number; title: string; status: string; stage: string; platform: string; avg_views: number; ai_score: number }[];
  }[];
  edges: { source: number; target: number; kind: "featured" | "mention" | "same_person" }[];
}
