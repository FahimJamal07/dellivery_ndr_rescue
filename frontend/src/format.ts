const STATE_LABELS: Record<string, string> = {
  AWAITING_REPLY: 'Awaiting reply',
  COLLECTING_DETAILS: 'Collecting details',
  AWAITING_CONFIRMATION: 'Awaiting confirm',
  RESOLVED: 'Resolved',
  REMINDED: 'Reminded',
  HANDED_TO_OPS: 'Handed to ops',
  HUMAN_TAKEOVER: 'Human takeover',
  OPTED_OUT: 'Opted out',
  CLOSED_POLITE: 'Closed politely',
  IDLE: 'Not started',
};

const REASON_LABELS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: 'Customer not reachable',
  ADDRESS_ISSUE: 'Address issue',
  FUTURE_DELIVERY_REQUESTED: 'Future delivery requested',
  COD_NOT_READY: 'Cash not ready',
  CUSTOMER_REFUSED: 'Customer refused',
};

const ACTION_LABELS: Record<string, string> = {
  reattempt: 'Reattempt',
  address_update: 'Address',
  prepaid: 'Prepaid',
  rto: 'RTO',
  opt_out: 'Opt out',
};

const LANG_LABELS: Record<string, string> = {
  en: 'English',
  hinglish: 'Hinglish',
  hi: 'Hindi',
  ta: 'Tamil',
};

const EVENT_LABELS: Record<string, string> = {
  NDR_INGESTED: 'NDR ingested',
  OUTREACH_SENT: 'Opener sent',
  PROPOSAL_CREATED: 'Proposal sent',
  PROPOSAL_REJECTED: 'Proposal declined',
  PINCODE_CHECKED: 'Pincode checked',
  PINCODE_REJECTED: 'Invalid pincode',
  PINCODE_CHECK_ERROR: 'Pincode check error',
  SUNDAY_REJECTED: 'Sunday rejected',
  DATE_REJECTED: 'Date out of window',
  WRITEBACK_COMMITTED: 'TMS updated',
  WRITEBACK_RECONCILED: 'TMS reconciled',
  WRITEBACK_FAILED: 'TMS write failed',
  WRITEBACK_VALIDATION_ERROR: 'TMS rejected write',
  POST_RESOLVE_ACK: 'Double-write check passed',
  POST_RESOLVE_LLM_REPLY: 'Post-resolve reply (1/1)',
  POST_RESOLVE_SUPPORT_REDIRECT: 'Redirected to support',
  OPT_OUT_COMMITTED: 'Opt-out saved',
  OPT_OUT_BLOCKED: 'Blocked (opted out)',
  NO_PROMISE_ENFORCED: 'Discount refused',
  GUARDRAIL_TRIGGERED: 'Guardrail replaced reply',
  OFF_TOPIC_REDIRECT: 'Off-topic redirected',
  BRAND_POLICY_BLOCKED: 'Blocked by brand policy',
  CLOSED_POLITE: 'Closed politely',
  REMINDER_SENT: 'Reminder sent',
  HANDED_TO_OPS: 'Handed to ops',
  HUMAN_TAKEOVER_ON: 'Agent paused (human)',
  HUMAN_TAKEOVER_OFF: 'Returned to AI',
  HUMAN_OPS_REPLY: 'Manual desk reply',
  CUSTOMER_MSG_HUMAN_QUEUE: 'Reply queued for human',
  LOCAL_DEMO_MODE: 'Local demo mode',
  SHIPMENT_FETCH_DEGRADED: 'Degraded shipment fetch',
  NDR_FETCH_DEGRADED: 'Degraded NDR fetch',
};

export function labelState(state: string): string {
  return STATE_LABELS[state] ?? state.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export function labelReason(reason: string): string {
  return REASON_LABELS[reason] ?? reason.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export function labelAction(action: string): string {
  return ACTION_LABELS[action] ?? action;
}

export function labelLanguage(lang: string): string {
  return LANG_LABELS[lang] ?? lang.toUpperCase();
}

export function labelEvent(evType: string): string {
  return EVENT_LABELS[evType] ?? evType.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export type FlowTone = 'sky' | 'indigo' | 'teal' | 'emerald' | 'amber' | 'rose' | 'slate';

const EVENT_TONES: Record<string, FlowTone> = {
  // Stage 1: Intake & Outreach (Sky)
  NDR_INGESTED: 'sky',
  OUTREACH_SENT: 'sky',
  // Stage 2: Privacy / Verification (Indigo)
  PINCODE_CHECKED: 'indigo',
  // Stage 3: Decision / Proposal (Teal)
  PROPOSAL_CREATED: 'teal',
  OFF_TOPIC_REDIRECT: 'teal',
  // Stage 4: Validation Warnings & Ops Transitions (Amber)
  PINCODE_REJECTED: 'amber',
  PINCODE_CHECK_ERROR: 'amber',
  SUNDAY_REJECTED: 'amber',
  DATE_REJECTED: 'amber',
  PROPOSAL_REJECTED: 'amber',
  REMINDER_SENT: 'amber',
  HANDED_TO_OPS: 'amber',
  HUMAN_TAKEOVER_ON: 'amber',
  HUMAN_TAKEOVER_OFF: 'teal',
  HUMAN_OPS_REPLY: 'amber',
  CUSTOMER_MSG_HUMAN_QUEUE: 'amber',
  LOCAL_DEMO_MODE: 'amber',
  SHIPMENT_FETCH_DEGRADED: 'amber',
  NDR_FETCH_DEGRADED: 'amber',
  // Safety Blocks & Failures (Rose)
  NO_PROMISE_ENFORCED: 'rose',
  GUARDRAIL_TRIGGERED: 'rose',
  BRAND_POLICY_BLOCKED: 'rose',
  OPT_OUT_COMMITTED: 'rose',
  OPT_OUT_BLOCKED: 'rose',
  CLOSED_POLITE: 'rose',
  WRITEBACK_FAILED: 'rose',
  WRITEBACK_VALIDATION_ERROR: 'rose',
  // Stage 5: Committed / Reconciled Write-Back (Emerald)
  WRITEBACK_COMMITTED: 'emerald',
  WRITEBACK_RECONCILED: 'emerald',
  POST_RESOLVE_ACK: 'emerald',
  POST_RESOLVE_LLM_REPLY: 'teal',
  POST_RESOLVE_SUPPORT_REDIRECT: 'teal',
};

export function eventFlowTone(evType: string): FlowTone {
  return EVENT_TONES[evType] ?? 'slate';
}

export function stateBadgeClass(state: string): string {
  if (state === 'RESOLVED') return 'emerald';
  if (state === 'OPTED_OUT' || state === 'CLOSED_POLITE') return 'rose';
  if (state === 'HANDED_TO_OPS' || state === 'HUMAN_TAKEOVER' || state === 'REMINDED') return 'amber';
  if (state === 'AWAITING_CONFIRMATION') return 'indigo';
  return 'slate';
}

export function displayCustomerName(name?: string | null): string {
  const n = (name || '').trim();
  if (!n || /^DLV[A-Z0-9]{5,}$/i.test(n)) return 'Customer';
  return n;
}

function parseUtc(iso: string): Date {
  // SQLite drops timezone offsets; append 'Z' when missing so JS converts UTC -> local IST accurately.
  const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso);
  return new Date(hasTz ? iso : `${iso}Z`);
}

export function fmtTime(iso?: string | null): string {
  if (!iso) return '';
  return parseUtc(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
}

export function fmtWaitDuration(iso?: string | null): string {
  if (!iso) return '—';
  const sec = Math.max(0, Math.floor((Date.now() - parseUtc(iso).getTime()) / 1000));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

export function fmtUptime(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}
