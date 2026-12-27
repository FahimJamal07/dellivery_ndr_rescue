export interface ConversationSummary {
  id: string;
  awb: string;
  brand: string;
  reason_code: string;
  courier_remark?: string | null;
  attempt_no: number;
  cod_amount: number;
  item_summary: string;
  customer_name: string;
  customer_phone_masked: string;
  city: string;
  original_pincode: string;
  language: string;
  state: string;
  outcome_action?: string | null;
  opted_out: boolean;
  reminder_count: number;
  human_takeover: boolean;
  is_eval: boolean;
  is_local_demo?: boolean;
  total_cost_inr: number;
  created_at: string;
  updated_at: string;
  resolved_at?: string | null;
}

export interface ChatMessage {
  id: number;
  role: 'customer' | 'agent' | 'human_ops' | 'system';
  text: string;
  language?: string | null;
  masked_prompt_json?: Record<string, unknown> | null;
  provider?: string | null;
  model?: string | null;
  tokens_in: number;
  tokens_out: number;
  cost_inr: number;
  latency_ms?: number | null;
  guardrail_triggered: boolean;
  guardrail_reason?: string | null;
  created_at: string;
}

export interface TimelineEvent {
  id: number;
  awb: string;
  event_type: string;
  summary: string;
  details_json?: Record<string, unknown> | null;
  created_at: string;
}

export interface WritebackEntry {
  idempotency_key: string;
  action: string;
  payload_json: Record<string, unknown>;
  status: string;
  http_status?: number | null;
  attempts: number;
  reconciled: boolean;
  last_error?: string | null;
  updated_at: string;
}

export interface ConversationDetail extends ConversationSummary {
  pending_proposal?: Record<string, unknown> | null;
  outcome_payload?: Record<string, unknown> | null;
  payment_link?: string | null;
  total_tokens_in: number;
  total_tokens_out: number;
  messages: ChatMessage[];
  timeline_events: TimelineEvent[];
  writeback_ledger: WritebackEntry[];
}

export interface BackgroundStatus {
  uptime_seconds: number;
  sync_in_progress: boolean;
  last_sync_at?: string | null;
  last_sync_result?: { fetched: number; created: number; skipped_existing: number } | null;
  total_sync_runs: number;
  last_webhook_at?: string | null;
  total_webhook_events: number;
  auto_poll_interval_seconds: number;
}

export interface OpsMetrics {
  contacted: number;
  resolved: number;
  rescued: number;
  rescued_pct: number;
  rto_confirmed: number;
  opted_out: number;
  handed_to_ops: number;
  human_takeover?: number;
  ops_queue?: number;
  closed_polite: number;
  active: number;
  median_ttr_minutes: number;
  total_cost_inr: number;
  cost_per_rescued_inr: number;
  cost_target_inr: number;
  est_freight_saved_low_inr: number;
  est_freight_saved_high_inr: number;
  guardrail_blocks: number;
  by_reason: Record<string, number>;
  by_language: Record<string, number>;
  by_state?: Record<string, number>;
  by_brand: Record<string, { total: number; rescued: number; rto: number }>;
  tms_reliability: {
    total_requests: number;
    retries: number;
    rate_limit_hits: number;
    server_errors: number;
    dropped_responses: number;
    reconciliations: number;
    ledger_hits: number;
    double_bookings_prevented: number;
  };
  background_status?: BackgroundStatus;
  server_time?: string;
}

export interface AppSettings {
  default_ops_contact: string;
  default_tone: 'warm' | 'concise' | 'formal';
  default_language: 'en' | 'hinglish' | 'hi' | 'ta';
  default_allowed_actions: string[];
  reminder_after_seconds: number;
  max_reminders: number;
  ops_desk_name: string;
  allow_discounts: boolean;
  updated_at?: string | null;
  updated_brands_count?: number;
}

export interface AppSettingsUpdate {
  default_ops_contact?: string;
  default_tone?: 'warm' | 'concise' | 'formal';
  default_language?: 'en' | 'hinglish' | 'hi' | 'ta';
  default_allowed_actions?: string[];
  reminder_after_seconds?: number;
  max_reminders?: number;
  ops_desk_name?: string;
  propagate_default_contact?: boolean;
}

export interface BrandConfig {
  brand: string;
  tone: 'warm' | 'concise' | 'formal';
  allowed_actions: string[];
  default_language: 'en' | 'hinglish' | 'hi' | 'ta';
  ops_contact: string;
  allow_discounts: boolean;
}

export interface ConfigStatus {
  eval_hooks_enabled: boolean;
  gemini_configured: boolean;
  gemini_models: string[];
  default_tms_configured: boolean;
  default_tms_key_masked?: string | null;
  tms_base_url: string;
  tms_rpm_limit: number;
  database_dialect: string;
  auto_poll_interval_seconds?: number;
  outbox_retry_interval_seconds?: number;
  allow_local_demo_fallback?: boolean;
  default_ops_contact?: string;
  reminder_after_seconds?: number;
  max_reminders?: number;
  ops_desk_name?: string;
  background_status?: BackgroundStatus;
}

export type TmsHealthState =
  | 'connected'
  | 'auth_error'
  | 'rate_limited'
  | 'server_error'
  | 'unreachable'
  | 'no_key';

export interface TmsErrorEntry {
  kind: TmsHealthState | 'validation_error' | string;
  status_code?: number | null;
  message: string;
  explanation?: string;
  path?: string;
  at: string;
}

export interface TmsHealthStatus {
  state: TmsHealthState;
  http_status?: number | null;
  latency_ms?: number | null;
  error?: string | null;
  explanation?: string | null;
  base_url: string;
  checked_at: string;
  using_default_key: boolean;
  key_configured: boolean;
  last_ok_at?: string | null;
  last_latency_ms?: number | null;
  last_error?: TmsErrorEntry | null;
  recent_errors: TmsErrorEntry[];
  reliability?: OpsMetrics['tms_reliability'];
}
