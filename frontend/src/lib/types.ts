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
  /** What the precision rests on: the decisions of the same seven days. */
  reviewed: number;
}

export interface CountRow {
  key: string;
  count: number;
}

export type PipelineStage = "found" | "screened" | "needs_review" | "approved" | "contacted" | "replied";

export interface Dashboard {
  pipeline: Record<PipelineStage, number>;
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
  cities: CountRow[];
  sources: CountRow[];
  reasons: CountRow[];
  activity: Activity[];
  engine: EngineStatus;
  quota: Quota;
  /** "refused" when YouTube turned the key down at the last try. */
  youtube_problem?: string | null;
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

/** Points that add up to a score, or an AI's marks out of 100. See lib/score.ts for what each key means. */
export interface ScorePart {
  key: string;
  points: number;
  of: number;
  rule?: string;
  words?: string[];
  have?: string[];
  count?: number;
  liked?: number;
  refused?: number;
  /** There was nothing to judge it by. */
  skipped?: boolean;
}

export interface LeadTag {
  slug: string;
  name: string;
  tone: "neutral" | "accent" | "positive" | "warning" | "danger" | "info";
}

export interface Quota {
  search: QuotaBucket;
  general: QuotaBucket;
  resets_at: string;
}

export interface SavedView {
  id: string;
  name: string;
  query: string;
}

/** What people add to any lead, whatever its type. */
export interface LeadExtras {
  score_parts: ScorePart[];
  tags: LeadTag[];
  notes: number;
  pinned_note: string;
  snoozed_until: string | null;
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

export interface Creator extends CreatorBrief, LeadExtras {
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
  /** What the speaker said, from up to three videos. Only when a single creator is loaded. */
  excerpts?: { title: string; language: string; text: string }[];
  pitch_hook: string;
  cpm_low: number;
  cpm_high: number;
  filtered_reason: string;
  speech: { energy?: string; words_per_minute?: number; sponsors?: string[]; confidence?: number };
  last_upload_at: string | null;
  found_at: string;
  query: string;
  videos: { video_id: string; title: string; views: number; is_short: boolean; duration_seconds: number; thumbnail_url: string; published_at: string | null }[];
}

export type EntityKind = "creator" | "business" | "place" | "domain" | "product" | "person" | "job" | "event" | "custom";

export interface EntityField {
  key: string;
  label: string;
  type: "text" | "number" | "url" | "rating" | "boolean" | "tags" | "date";
  badge?: boolean;
  filter?: boolean;
}

export interface EntityTypeInfo {
  type: EntityKind;
  label: { one: string; many: string } | null;
  counts: Partial<Record<string, number>>;
  fields: EntityField[];
}

export interface Entity extends LeadExtras {
  id: number;
  ref: string;
  entity_type: EntityKind;
  external_id: string;
  title: string;
  subtitle: string;
  url: string;
  lat: number | null;
  lng: number | null;
  city: string;
  country: string;
  contacts: { email?: string; phone?: string; discord?: string; socials?: Record<string, string> };
  attributes: Record<string, unknown>;
  ai_score: number;
  ai_reason: string;
  scored_by: string;
  source_plugin: string;
  status: "pending" | "approved" | "rejected" | "banned" | "skipped" | "filtered";
  filtered_reason: string;
  run_id: number | null;
  contact_id: number | null;
  discovered_at: string;
  updated_at: string;
  reviewed_at: string | null;
}

export interface MapPin extends Pick<Entity, "ref" | "entity_type" | "title" | "subtitle"> {
  id?: number;
  city?: string;
  /** How far outreach has got, if it has started. */
  stage?: string;
  lat: number;
  lng: number;
  status: string;
  score: number | null;
}

/** One row of the directory: a creator or any other entity. */
export type Found = Pick<Entity, "id" | "ref" | "entity_type" | "title" | "subtitle" | "url" | "ai_score" | "status">;

export interface TimelineEvent {
  id: string;
  at: string;
  kind: "found" | "decisions" | "browser" | "outreach" | "notes" | "checks";
  type: string;
  actor: string;
  detail: string;
  values: Record<string, string | number | boolean | null>;
}

export interface LeadNote {
  id: number;
  creator_id: number | null;
  entity_id: number | null;
  author_name: string;
  body: string;
  pinned: boolean;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface Tag extends LeadTag {
  id: number;
  count: number;
}

export interface Rule {
  id: number;
  entity_type: EntityKind;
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
  meta: { effect?: "penalty"; points?: number };
  created_at: string;
}

/** One decision behind a rule. */
export interface RuleEvidence {
  id: number;
  ref: string;
  title: string;
  reason: string;
  note: string;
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
  trend: number[];
}

export interface Example {
  creator_id: number | null;
  ref?: string;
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

export type BrowserStatus = "starting" | "running" | "paused" | "human" | "needs_human" | "listening" | "done" | "stopped" | "failed";

export interface BrowserStep {
  n: number;
  at: string;
  kind: "navigate" | "look" | "click" | "found" | "captcha" | "human" | "blocked" | "error" | "ask" | "answer" | "done" | "stopped" | "failed";
  text: string;
  url: string;
  box: { x: number; y: number; w: number; h: number } | null;
  shot: number | null;
}

/** Where the AI is on the page and what it is doing there. */
export interface AiCursor {
  x: number;
  y: number;
  action: "thinking" | "navigating" | "reading" | "clicking" | "typing" | "extracting" | "found" | "scrolling" | "listening";
  detail?: string;
  box?: BrowserStep["box"];
  press?: boolean;
  seq: number;
}

/** A spot a person pointed at, with the element found there. */
export interface PagePoint {
  id: number;
  x: number;
  y: number;
  name: string;
  editable: boolean;
  box: NonNullable<BrowserStep["box"]>;
}

export interface BrowserSummary {
  id: number;
  creator: { id: number; title: string; handle: string } | null;
  entity: { id: number; title: string; entity_type: EntityKind } | null;
  status: BrowserStatus;
  start_url: string;
  current_url: string;
  started_at: string;
  step_count: number;
  findings: { emails?: string[]; discord?: string; twitter?: string; instagram?: string; phone?: string };
  error: string;
  problem?: "no_browser" | null;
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
  kind: "handle" | "email" | "discord" | "domain" | "avatar" | "phone" | "fingerprint";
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

export type Stage = "approved" | "drafted" | "contacted" | "replied" | "booked" | "declined";
export type VideoFormat = "integration" | "dedicated" | "shorts";
export type ReplyLabel = "INTERESTED" | "SENT_PRICE" | "NEEDS_INFO" | "DECLINED" | "AUTO_REPLY";

export interface OutreachItem extends CreatorBrief, Omit<LeadExtras, "score_parts" | "snoozed_until"> {
  /** The lead behind it: for a place or business, its entity. */
  ref: string;
  discord: string;
  stage: Stage;
  reply: ReplyLabel | "";
  quote: { price: number; currency: string } | null;
  next_send_at: string | null;
  last_contact_at: string | null;
  problem: string;
  price: number | null;
  contacted: boolean;
  replied: boolean;
}

export interface OutreachBoard {
  stages: Stage[];
  items: OutreachItem[];
  enabled: boolean;
  simulated: boolean;
  email_provider: string | null;
}

export interface Message {
  id: number;
  creator_id: number;
  direction: "in" | "out";
  step: number;
  to_email: string;
  from_email: string;
  subject: string;
  body: string;
  status: "draft" | "queued" | "sending" | "sent" | "simulated" | "failed" | "cancelled" | "received";
  classification: ReplyLabel | "";
  quoted_price: number | null;
  quoted_currency: string;
  error: string;
  scheduled_at: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface PriceEstimate {
  cpm_low: number;
  cpm_high: number;
  price_low: number;
  price_high: number;
  midpoint: number;
  expected_views: number;
  format: VideoFormat;
  factors: { label: string; value: string }[];
}

export interface Advice {
  quote: number;
  currency: string;
  format: VideoFormat;
  fair: PriceEstimate;
  quote_cpm: number | null;
  verdict: "good" | "fair" | "high" | "too_high" | "unknown";
  reason: "" | "currency" | "no_views";
  recommended: "accept" | "counter" | "hybrid" | null;
  options: { id: "accept" | "counter" | "hybrid"; price: number; bonus?: number; cap?: number; message: string }[];
}

export type RateRow = Advice & { line: string; format_found: boolean };

export interface Conversation {
  creator: CreatorBrief & { ref: string; discord: string; stage: Stage; timezone: string };
  messages: Message[];
  opt_out: string;
  follow_up_days: number[];
  fair: Record<VideoFormat, PriceEstimate>;
  advice: Advice | null;
  blocked: boolean;
  promo_id: number | null;
  stages: Stage[];
  enabled: boolean;
  simulated: boolean;
  /** When a message approved now goes out: at once, or when their day begins. */
  next_slot: string;
  /** What each placeholder stands for in a message to this recipient. Empty when nothing is known. */
  variables: Record<string, string>;
  /** The connected AI that can reword a draft, or "". */
  rewriter: string;
}

export interface PitchTemplate {
  id: number;
  name: string;
  kind: "initial" | "followup_1" | "followup_2" | "general";
  subject: string;
  body: string;
  active: boolean;
  sends: number;
  replies: number;
  positives: number;
  reply_rate: number | null;
  positive_rate: number | null;
  win_chance: number | null;
}

export interface Snapshot {
  label: string;
  status: "pending" | "ok" | "missing_link" | "gone" | "missed";
  views: number | null;
  likes: number;
  comments: number;
  link_present: boolean | null;
  detail: string;
  due_at: string;
  taken_at: string | null;
}

export interface Promo {
  id: number;
  creator_id: number;
  title: string;
  avatar_url: string;
  campaign_id: number | null;
  wave_id: number | null;
  format: VideoFormat;
  price: number;
  currency: string;
  tracking_code: string;
  tracking_url: string;
  video_url: string;
  status: "booked" | "live" | "completed" | "cancelled";
  guard_status: "waiting" | "ok" | "alert";
  share_token: string;
  timezone: string;
  drop_at: string | null;
  live_at: string | null;
  notes: string;
  snapshots: Snapshot[];
}

export interface PromoResult {
  promo_id: number;
  title: string;
  price: number;
  signups: number;
  retained_d1: number;
  retained_d7: number;
  revenue: number;
  cost_per_signup: number | null;
  cost_per_retained: number | null;
  return: number | null;
}

export interface Brief {
  creator: string;
  product: string;
  pitch: string;
  product_url: string;
  format_label: string;
  price: number;
  currency: string;
  tracking_code: string;
  tracking_url: string;
  description_snippet: string;
  drop_at: string | null;
  timezone: string;
  hooks: string[];
  notes: string;
  disclosure: string;
  sender: string;
}

export interface Wave {
  id: number;
  name: string;
  drop_at: string;
  stagger_minutes: number;
  notes: string;
  slots: { promo_id: number; creator_id: number; title: string; drop_at: string | null; timezone: string; status: string; views: number }[];
  connected: { id: number; title: string; status: string; stage: string }[];
}

export type BudgetTier = "anchor" | "mid" | "micro";

export interface BudgetPlan {
  budget: number;
  planned: number;
  left: number;
  views: number;
  cpm: number | null;
  tiers: {
    tier: BudgetTier;
    share: number;
    budget: number;
    planned: number;
    views: number;
    available: number;
    creators: { creator_id: number; title: string; format: VideoFormat; cost: number; views: number; score: number }[];
  }[];
  suggested_split: Record<BudgetTier, number>;
  learned: boolean;
}

export interface Pacing {
  campaign_id: number;
  name: string;
  budget: number;
  spent: number;
  expected: number | null;
  state: "over_budget" | "ahead" | "behind" | "on_pace" | "no_dates";
  days_left: number | null;
}

export interface Diagnostics {
  status: "ok" | "degraded" | "down";
  version: string;
  started_at: string;
  checks: Record<string, string>;
  mode: "docker" | "image" | "desktop" | "source";
  database_bytes: number;
  storage: { database: number; wal: number; shm: number; free: number };
  disk_free_bytes: number;
  backup: { latest: string | null; count: number; bytes: number };
  encryption_key: boolean;
  plugins: { installed: number; enabled: number; errors: number };
  scheduler: { state: "running" | "paused" | "stalled"; age_seconds: number | null; job: string };
  search: { engine: "fts5" | "like"; ok: boolean; checked_at: string };
  jobs: Record<string, string>;
  switches: Record<string, boolean>;
}

export interface UpdateStatus {
  current: string;
  latest: string;
  available: boolean;
  url: string;
  published_at: string | null;
  checked_at: string | null;
  error: string;
  method: "desktop" | "image" | "docker" | "source";
  commands: string[];
  can_install: boolean;
  progress: { state: "idle" | "backing_up" | "checking" | "downloading" | "installing" | "current" | "failed"; percent: number | null; message: string };
}

/** Plain text about one lead. The version goes up with each change, so that nobody overwrites another's words. */
export interface LeadNote {
  id: number;
  creator_id: number | null;
  entity_id: number | null;
  author_name: string;
  body: string;
  pinned: boolean;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface ImportReady {
  token: string;
}

/** What `/transfer/inspect` found in an export, without changing anything. */
export interface Inspection {
  valid: boolean;
  warnings: string[];
  blockers: string[];
  backup_created_at: string | null;
  app_version: string;
  current_version: string;
  schema_revision: string;
  compatible: boolean;
  encryption_key_included: boolean;
  archive_size_bytes: number;
  uncompressed_size_bytes: number;
  file_count: number;
  record_counts: Partial<Record<"accounts" | "workspaces" | "creators" | "entities" | "videos" | "outreach_messages" | "promos" | "learned_rules" | "plugins" | "notes" | "audit_logs", number>>;
  settings_env_included: boolean;
  dry_run_note: string;
}

/** One side of a pair that may be the same lead twice. Creators and entities each fill in their own part. */
export interface DuplicateSide {
  id: number;
  ref: string;
  entity_type: EntityKind;
  title: string;
  subtitle?: string;
  platform: string;
  handle?: string;
  url: string;
  email: string;
  phone?: string;
  discord: string;
  instagram?: string;
  twitter?: string;
  country: string;
  city?: string;
  subscribers?: number;
  avg_views?: number;
  details?: number;
  ai_score: number;
  status: string;
  stage: string;
  found_at: string;
  notes: number;
  messages: number;
  promos: number;
}

export interface DuplicatePair {
  kind: "creator" | "entity";
  level: "exact" | "strong";
  reasons: ("email" | "url" | "person" | "external_id" | "handle" | "place")[];
  first: DuplicateSide;
  second: DuplicateSide;
  /** Which side each value is taken from, unless someone chooses otherwise. `keep` is the row that stays. */
  picks: Record<string, number>;
}

export interface AuditEntry {
  id: number;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string;
  detail: Record<string, unknown>;
  ip: string;
  created_at: string;
}

export interface FormField {
  type: "string" | "number" | "integer" | "boolean" | "array";
  title?: string;
  description?: string;
  default?: unknown;
  enum?: string[];
  examples?: unknown[];
  format?: string;
  secret?: boolean;
  contentMediaType?: string;
  minimum?: number;
  maximum?: number;
  maxLength?: number;
}

/** The part of JSON Schema that plugins use to describe a form. */
export interface FormSchema {
  properties: Record<string, FormField>;
  required?: string[];
}

export interface PluginItem {
  id: string;
  name: string;
  version: string;
  author: string;
  license?: string;
  description: string;
  homepage?: string;
  category: "source" | "enricher" | "scorer" | "action" | "map_layer" | "exporter";
  permissions: ("network" | "browser" | "secrets" | "filesystem_readonly")[];
  network_hosts?: string[];
  capabilities: string[];
  config_schema?: FormSchema;
  input_schema?: FormSchema;
  entity_schema?: { entity_type: EntityKind; fields: EntityField[] } | null;
  guide?: string[];
  notice?: string;
  notice_url?: string;
  builtin: boolean;
  connection?: string | null;
  enabled: boolean;
  health: "ready" | "needs_setup" | "error" | "broken" | "off";
  message: string;
  tested?: boolean;
  latency_ms?: number | null;
  last_checked_at?: string | null;
  values?: Record<string, unknown>;
  source: string;
  checksum?: string;
  installed_at?: string | null;
}

export interface PluginAction {
  plugin_id: string;
  plugin: string;
  id: string;
  label: string;
  confirm: string;
  entity_type: string;
}

export interface PluginList {
  items: PluginItem[];
  actions: PluginAction[];
  isolated: boolean;
  dry_run: boolean;
  map: { tile_url: string; attribution: string };
}

export interface PluginRun {
  id: number;
  plugin_id: string;
  trigger: string;
  input: Record<string, unknown>;
  goal: string;
  status: "queued" | "running" | "done" | "failed" | "stopped";
  message: string;
  found: number;
  queued: number;
  filtered: number;
  duplicates: number;
  /** "busy" when a public server asked for a break. */
  problem?: "busy" | null;
  approved?: number;
  rejected?: number;
  entity_type?: EntityKind | null;
  area: { lat: number; lng: number; radius_m: number } | null;
  created_at: string;
  ended_at: string | null;
}

export interface PluginPreview {
  token: string;
  manifest: PluginItem;
  checksum: string;
  files: number;
  source: string;
  replaces: string | null;
  new_permissions: string[];
}

export interface MCPTool {
  name: string;
  title: string;
  description: string;
  read_only?: boolean;
}

export interface MCPServerItem {
  id: number;
  name: string;
  url: string;
  enabled: boolean;
  allowed_tools: string[];
  status: "untested" | "connected" | "error";
  status_message: string;
  latency_ms: number | null;
  header: string;
  token: string;
  tools: MCPTool[];
  last_checked_at: string | null;
}

export interface MCPTokenItem {
  id: number;
  name: string;
  hint: string;
  can_run: boolean;
  can_act: boolean;
  last_used_at: string | null;
  created_at: string;
}

export interface MCPOverview {
  url: string;
  tokens: MCPTokenItem[];
  servers: MCPServerItem[];
  tools: MCPTool[];
  dry_run: boolean;
}
