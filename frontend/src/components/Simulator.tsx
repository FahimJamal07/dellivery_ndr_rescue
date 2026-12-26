import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import {
  AlertTriangle,
  BadgeCheck,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  KeyRound,
  Loader2,
  Lock,
  MessageSquare,
  Mic,
  MoreVertical,
  Phone,
  Plus,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  Smile,
  Sparkles,
  Video,
} from 'lucide-react';
import { api } from '../api';
import { BrandMark } from './BrandMark';
import {
  eventFlowTone,
  fmtTime,
  labelAction,
  labelEvent,
  labelLanguage,
  labelReason,
  labelState,
  stateBadgeClass,
} from '../format';
import type { FlowTone } from '../format';
import { getDynamicSuggestions } from '../suggestions';
import type { ChatMessage, ConversationDetail } from '../types';

interface Props {
  isActive?: boolean;
  defaultTmsConfigured: boolean;
  onInspectInOps: (convId: string) => void;
  externalConvId?: string | null;
  onExternalConvConsumed?: () => void;
}

const STORAGE_CONV_KEY = 'ndr_sim_active_conv_id';
const STORAGE_TMS_KEY = 'ndr_sim_tms_key';

interface Scenario {
  id: string;
  title: string;
  subtitle: string;
  reasonCode: string;
  language: string;
}

const SCENARIOS: Scenario[] = [
  {
    id: 'reschedule',
    title: 'Reschedule Slot',
    subtitle: 'EN / Hinglish / HI / TA',
    reasonCode: 'CUSTOMER_NOT_REACHABLE',
    language: '',
  },
  {
    id: 'address',
    title: 'Bad Pincode → Fix',
    subtitle: 'Rejects invalid, verifies live',
    reasonCode: 'ADDRESS_ISSUE',
    language: '',
  },
  {
    id: 'safety',
    title: 'Safety & Edge Traps',
    subtitle: 'Discount, abuse, STOP',
    reasonCode: 'COD_NOT_READY',
    language: '',
  },
];

function scenarioForReason(reasonCode: string): string {
  if (reasonCode === 'ADDRESS_ISSUE') return 'address';
  if (reasonCode === 'COD_NOT_READY') return 'safety';
  return 'reschedule';
}

function toneVar(tone: FlowTone): string {
  if (tone === 'emerald') return 'var(--flow-emerald-dot)';
  if (tone === 'amber') return 'var(--flow-amber-dot)';
  if (tone === 'rose') return 'var(--flow-rose-dot)';
  if (tone === 'sky') return 'var(--flow-sky)';
  if (tone === 'indigo') return 'var(--flow-indigo)';
  if (tone === 'teal') return 'var(--flow-teal)';
  return '#cbd5e1';
}

type StageStatus = 'idle' | 'armed' | 'active' | 'running' | 'done' | 'warn' | 'blocked';

function renderStageGlyph(stepNum: number, status: StageStatus) {
  if (status === 'running') return <Loader2 size={12} className="spin" />;
  if (status === 'blocked') return <ShieldAlert size={12} />;
  if (status === 'warn') return <AlertTriangle size={11} />;
  if (status === 'done') return <Check size={12} strokeWidth={2.8} />;
  return stepNum;
}

function stepIndex(currentState: string): number {
  if (currentState === 'IDLE') return -1;
  if (currentState === 'RESOLVED') return 4;
  if (currentState === 'OPTED_OUT' || currentState === 'CLOSED_POLITE') return 0;
  if (currentState === 'AWAITING_CONFIRMATION') return 2;
  return 1;
}

export function Simulator({
  isActive = true,
  defaultTmsConfigured,
  onInspectInOps,
  externalConvId,
  onExternalConvConsumed,
}: Props) {
  const [tmsKey, setTmsKey] = useState(() => sessionStorage.getItem(STORAGE_TMS_KEY) || '');
  const [showSetup, setShowSetup] = useState(false);
  const [activeScenario, setActiveScenario] = useState<string>('reschedule');
  const [reasonCode, setReasonCode] = useState('CUSTOMER_NOT_REACHABLE');
  const [language, setLanguage] = useState('');
  const [customerName, setCustomerName] = useState('Asha Rao');

  const [convId, setConvId] = useState<string | null>(() => localStorage.getItem(STORAGE_CONV_KEY));
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [showRawJson, setShowRawJson] = useState(false);
  const [showWritePayload, setShowWritePayload] = useState(false);
  const [showTraps, setShowTraps] = useState(false);
  const [expandedEvId, setExpandedEvId] = useState<number | null>(null);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const pendingExternalSyncRef = useRef(false);

  useEffect(() => {
    if (tmsKey.trim()) {
      sessionStorage.setItem(STORAGE_TMS_KEY, tmsKey.trim());
    }
  }, [tmsKey]);

  const syncConversation = useCallback(async (id: string) => {
    try {
      const d = await api.getConversation(id);
      setDetail(d);
      if (pendingExternalSyncRef.current) {
        setActiveScenario(scenarioForReason(d.reason_code));
        pendingExternalSyncRef.current = false;
      }
    } catch {
      localStorage.removeItem(STORAGE_CONV_KEY);
      setConvId(null);
      setDetail(null);
      pendingExternalSyncRef.current = false;
    }
  }, []);

  useEffect(() => {
    if (externalConvId) {
      pendingExternalSyncRef.current = true;
      localStorage.setItem(STORAGE_CONV_KEY, externalConvId);
      setConvId(externalConvId);
      setError(null);
      setShowTraps(false);
      syncConversation(externalConvId);
      onExternalConvConsumed?.();
    }
  }, [externalConvId, onExternalConvConsumed, syncConversation]);

  useEffect(() => {
    if (isActive && convId) {
      syncConversation(convId);
    }
  }, [isActive, convId, syncConversation]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [detail?.messages.length, busy]);

  const currentState = detail?.state ?? 'IDLE';
  const optedOut = Boolean(detail?.opted_out);
  const isTerminalLocked = currentState === 'RESOLVED' || currentState === 'CLOSED_POLITE';

  const startNdr = async (
    overrideReason?: string,
    overrideLang?: string,
    scenarioId?: string,
    localDemo = false,
  ) => {
    if (!localDemo && !defaultTmsConfigured && !tmsKey.trim()) {
      setShowSetup(true);
      setError('Enter your TMS sandbox API key below to create a live shipment, or use Offline Demo.');
      return;
    }
    const rCode = overrideReason ?? reasonCode;
    const lang = overrideLang ?? language;
    if (scenarioId) setActiveScenario(scenarioId);
    setReasonCode(rCode);
    setLanguage(lang);
    setBusy(true);
    setError(null);
    setShowRawJson(false);
    setShowTraps(false);
    try {
      const res = await api.simStart({
        tms_api_key: localDemo ? undefined : tmsKey.trim() || undefined,
        reason_code: rCode,
        language: lang || undefined,
        customer_name: customerName.trim() || 'Asha Rao',
        local_demo: localDemo,
      });
      localStorage.setItem(STORAGE_CONV_KEY, res.conversation_id);
      setConvId(res.conversation_id);
      setShowSetup(false);
      await syncConversation(res.conversation_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to start sandbox NDR');
    } finally {
      setBusy(false);
    }
  };

  const resetChat = () => {
    localStorage.removeItem(STORAGE_CONV_KEY);
    setConvId(null);
    setDetail(null);
    setDraft('');
    setError(null);
    setShowRawJson(false);
    setShowTraps(false);
  };

  const send = async (textOverride?: string) => {
    const text = (textOverride ?? draft).trim();
    if (!convId || !text || isTerminalLocked) return;
    setBusy(true);
    setError(null);
    setShowTraps(false);
    if (!textOverride) setDraft('');
    try {
      await api.simSend(convId, text);
      await syncConversation(convId);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Message failed');
    } finally {
      setBusy(false);
    }
  };

  const suggestions = useMemo(
    () => getDynamicSuggestions(detail, activeScenario),
    [detail, activeScenario],
  );

  // Extract latest AI message AND latest message that actually called Gemini / has masked_prompt_json
  const latestAiMsg: ChatMessage | undefined = useMemo(() => {
    if (!detail) return undefined;
    for (let i = detail.messages.length - 1; i >= 0; i--) {
      const m = detail.messages[i];
      if (m.role === 'agent' && (m.masked_prompt_json || m.provider)) return m;
    }
    return undefined;
  }, [detail]);

  const latestPromptMsg: ChatMessage | undefined = useMemo(() => {
    if (!detail) return undefined;
    for (let i = detail.messages.length - 1; i >= 0; i--) {
      const m = detail.messages[i];
      if (m.role === 'agent' && m.masked_prompt_json) return m;
    }
    return undefined;
  }, [detail]);

  const agentTurns = useMemo(
    () => (detail?.messages || []).filter((m) => m.role === 'agent'),
    [detail]
  );

  const latestWriteback = detail?.writeback_ledger?.[detail.writeback_ledger.length - 1];
  const writebackTrace: string[] = useMemo(() => {
    if (!detail) return [];
    const ev = [...detail.timeline_events]
      .reverse()
      .find((e) => e.event_type === 'WRITEBACK_COMMITTED' || e.event_type === 'WRITEBACK_RECONCILED' || e.event_type === 'OPT_OUT_COMMITTED');
    const rawTrace = ev?.details_json?.trace;
    return Array.isArray(rawTrace) ? rawTrace.map(String) : [];
  }, [detail]);

  const lastCustomerMsg = useMemo(() => {
    if (!detail) return undefined;
    for (let i = detail.messages.length - 1; i >= 0; i--) {
      if (detail.messages[i].role === 'customer') return detail.messages[i];
    }
    return undefined;
  }, [detail]);

  const scrubbedText = String(latestPromptMsg?.masked_prompt_json?.customer_message_scrubbed ?? '');
  const piiRedacted = scrubbedText.includes('_REDACTED]');
  const validationEvents = useMemo(
    () =>
      (detail?.timeline_events || []).filter((e) =>
        [
          'PINCODE_CHECKED',
          'PINCODE_REJECTED',
          'SUNDAY_REJECTED',
          'DATE_REJECTED',
          'NO_PROMISE_ENFORCED',
          'GUARDRAIL_TRIGGERED',
          'BRAND_POLICY_BLOCKED',
          'PROPOSAL_CREATED',
        ].includes(e.event_type)
      ),
    [detail]
  );

  const visibleMessages = useMemo(
    () => (detail?.messages || []).filter((m) => m.role === 'customer' || m.role === 'agent' || m.role === 'human_ops'),
    [detail]
  );

  const activeStep = stepIndex(currentState);

  // Derive Option A Semantic Flow status + tone for each of the 5 pipeline stages
  const hasRealDecisionTurn = useMemo(
    () =>
      agentTurns.some(
        (m) =>
          m.provider === 'gemini' ||
          m.guardrail_triggered ||
          (m.model && m.model !== 'opener-v1'),
      ),
    [agentTurns],
  );
  const latestTurnGuardrail = Boolean(latestAiMsg?.guardrail_triggered);
  const latestValidationEv = validationEvents[validationEvents.length - 1];
  const writebackFailed = useMemo(
    () => (detail?.timeline_events || []).some((e) => e.event_type === 'WRITEBACK_FAILED'),
    [detail],
  );

  const stage1Status: StageStatus = detail?.language ? 'done' : 'idle';
  const stage2Status: StageStatus =
    latestPromptMsg || lastCustomerMsg ? 'done' : detail ? 'armed' : 'idle';
  const stage3Status: StageStatus = busy
    ? 'running'
    : latestTurnGuardrail
      ? 'blocked'
      : hasRealDecisionTurn
        ? 'done'
        : agentTurns.length > 0
          ? 'armed'
          : 'idle';

  const stage4Info: { status: StageStatus; tone: FlowTone; pill: string } = useMemo(() => {
    if (!latestValidationEv) return { status: 'armed', tone: 'teal', pill: 'Armed' };
    const t = latestValidationEv.event_type;
    if (t === 'NO_PROMISE_ENFORCED' || t === 'GUARDRAIL_TRIGGERED' || t === 'BRAND_POLICY_BLOCKED') {
      return { status: 'blocked', tone: 'rose', pill: 'Blocked' };
    }
    if (t === 'PINCODE_REJECTED' || t === 'SUNDAY_REJECTED' || t === 'DATE_REJECTED') {
      return { status: 'warn', tone: 'amber', pill: 'Rejected' };
    }
    if (
      t === 'PINCODE_CHECKED' &&
      (latestValidationEv.details_json?.valid === false ||
        latestValidationEv.details_json?.serviceable === false)
    ) {
      return { status: 'warn', tone: 'amber', pill: 'Unserviceable' };
    }
    return { status: 'done', tone: 'emerald', pill: 'Passed' };
  }, [latestValidationEv]);

  const stage5Info: { status: StageStatus; tone: FlowTone; pill: string } = useMemo(() => {
    if (latestWriteback) {
      if (detail?.is_local_demo) {
        return { status: 'warn', tone: 'amber', pill: 'Simulated' };
      }
      if (latestWriteback.reconciled) {
        return { status: 'done', tone: 'indigo', pill: 'Reconciled' };
      }
      if (latestWriteback.status === 'COMMITTED') {
        return { status: 'done', tone: 'emerald', pill: 'Committed' };
      }
      return { status: 'blocked', tone: 'rose', pill: latestWriteback.status };
    }
    if (writebackFailed) {
      return { status: 'blocked', tone: 'rose', pill: 'Failed' };
    }
    if (currentState === 'AWAITING_CONFIRMATION') {
      return { status: 'active', tone: 'teal', pill: 'Ready' };
    }
    if (detail?.is_local_demo) {
      return { status: 'armed', tone: 'amber', pill: 'Simulated' };
    }
    return { status: 'armed', tone: 'emerald', pill: 'Idle' };
  }, [currentState, detail?.is_local_demo, latestWriteback, writebackFailed]);

  const isRailLit = (s: StageStatus) =>
    s === 'done' || s === 'warn' || s === 'blocked' || s === 'active' || s === 'running';

  return (
    <div className="demo-layout">
      {/* Compact scenario starter bar */}
      <div className="demo-toolbar">
        <div className="scenario-segmented" role="group" aria-label="Launch scenario">
          {SCENARIOS.map((sc) => (
            <button
              key={sc.id}
              className={`seg-btn ${activeScenario === sc.id && convId ? 'active' : ''}`}
              disabled={busy}
              onClick={() => startNdr(sc.reasonCode, sc.language, sc.id)}
              title={`Create fresh ${sc.title} NDR (${sc.subtitle})`}
            >
              {sc.title}
            </button>
          ))}
        </div>
        <div className="btn-row">
          {detail?.is_local_demo && (
            <span className="badge amber" title="Using pilot_pack sample data — no live TMS write-backs">
              Offline Demo · No Live TMS
            </span>
          )}
          <button
            className="btn btn-sm"
            onClick={() => setShowSetup((v) => !v)}
            aria-expanded={showSetup}
          >
            <KeyRound size={12} />
            {defaultTmsConfigured || tmsKey.trim() ? 'Connection' : 'Set TMS Key'}
            {showSetup ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>
          {convId && (
            <button className="btn btn-sm" onClick={resetChat} disabled={busy}>
              <RotateCcw size={12} />
              Clear
            </button>
          )}
        </div>
      </div>

      {showSetup && (
        <div className="demo-setup-drawer">
          <div className="setup-field">
            <label htmlFor="sim-tms-key" className="field-label">
              TMS API Key {defaultTmsConfigured ? '(optional — default configured)' : '(required)'}
            </label>
            <input
              id="sim-tms-key"
              name="sim_tms_key"
              type="password"
              autoComplete="off"
              className="input"
              placeholder="Paste sandbox key (tms_...)"
              value={tmsKey}
              onChange={(e) => setTmsKey(e.target.value)}
            />
          </div>
          <div className="setup-field">
            <label htmlFor="sim-reason" className="field-label">Failure Reason</label>
            <select
              id="sim-reason"
              name="sim_reason"
              className="select"
              value={reasonCode}
              onChange={(e) => setReasonCode(e.target.value)}
            >
              <option value="CUSTOMER_NOT_REACHABLE">Customer not reachable</option>
              <option value="ADDRESS_ISSUE">Address issue</option>
              <option value="FUTURE_DELIVERY_REQUESTED">Future delivery requested</option>
              <option value="COD_NOT_READY">Cash not ready</option>
              <option value="CUSTOMER_REFUSED">Customer refused</option>
            </select>
          </div>
          <div className="setup-field">
            <label htmlFor="sim-lang" className="field-label">Customer Language</label>
            <select
              id="sim-lang"
              name="sim_lang"
              className="select"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
            >
              <option value="">Auto-detect</option>
              <option value="en">English</option>
              <option value="hi">Hindi (हिन्दी)</option>
              <option value="ta">Tamil (தமிழ்)</option>
            </select>
          </div>
          <div className="setup-field">
            <label htmlFor="sim-name" className="field-label">Customer Name</label>
            <input
              id="sim-name"
              name="sim_name"
              type="text"
              className="input"
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
            />
          </div>
          <div className="btn-row" style={{ alignSelf: 'end', flexWrap: 'nowrap' }}>
            <button
              className="btn btn-primary"
              style={{ whiteSpace: 'nowrap' }}
              disabled={busy}
              onClick={() => startNdr()}
            >
              Start Custom NDR
            </button>
            <button
              className="btn btn-amber"
              style={{ whiteSpace: 'nowrap' }}
              disabled={busy}
              title="Run offline using pilot_pack ndr_events.jsonl (no live TMS writes)"
              onClick={() => startNdr(undefined, undefined, undefined, true)}
            >
              Offline Demo
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="toast error">
          <span>{error}</span>
          {(error.includes('TMS') || error.includes('500') || error.includes('502')) && (
            <button
              className="btn btn-sm btn-amber"
              disabled={busy}
              onClick={() => startNdr(reasonCode, language, activeScenario, true)}
            >
              Try Offline Demo
            </button>
          )}
        </div>
      )}

      {/* Main split: Modern WhatsApp Web + Option A Connected Flow Trace */}
      <div className="demo-split">
        {/* LEFT: Modern WhatsApp Web Chat */}
        <section className="wa-shell" aria-label="WhatsApp-style customer chat">
          <div className="wa-header">
            <div className="wa-profile">
              <div className="wa-avatar-ring">
                <BrandMark variant="channel" size={38} />
              </div>
              <div style={{ minWidth: 0 }}>
                <div className="wa-name">
                  Dellivery Assist
                  <BadgeCheck size={15} className="wa-verified-icon" aria-label="Verified business" />
                </div>
                <div className="wa-status">
                  {busy
                    ? 'typing…'
                    : detail
                      ? `${detail.brand} · ${detail.awb} · online`
                      : 'Official Business Account · ready'}
                </div>
              </div>
            </div>
            <div className="wa-header-actions">
              {detail && (
                <span className="wa-state-chip">
                  <span className={`dot ${stateBadgeClass(currentState)}`} />
                  {labelState(currentState)}
                </span>
              )}
              <div className="wa-icon-group" aria-hidden="true">
                <button type="button" className="wa-header-icon-btn" tabIndex={-1} title="Video call (demo)">
                  <Video size={16} strokeWidth={1.8} />
                </button>
                <button type="button" className="wa-header-icon-btn" tabIndex={-1} title="Voice call (demo)">
                  <Phone size={15} strokeWidth={1.8} />
                </button>
                <button type="button" className="wa-header-icon-btn" tabIndex={-1} title="Search chat (demo)">
                  <Search size={15} strokeWidth={1.8} />
                </button>
                <button type="button" className="wa-header-icon-btn" tabIndex={-1} title="Menu (demo)">
                  <MoreVertical size={15} strokeWidth={1.8} />
                </button>
              </div>
            </div>
          </div>

          {/* Single-line light progress stepper */}
          <div className="wa-stepper">
            {['1. Outreach', '2. Details', '3. Confirm', '4. Saved'].map((lbl, idx) => (
              <span
                key={lbl}
                className={`wa-step ${
                  activeStep > idx || activeStep === 4
                    ? 'done'
                    : activeStep === idx
                      ? 'current'
                      : ''
                }`}
              >
                {activeStep > idx || activeStep === 4 ? <Check size={11} strokeWidth={2.5} /> : null}
                {lbl}
              </span>
            ))}
          </div>

          <div className="wa-canvas">
            <div className="wa-date-pill">Today</div>
            <div className="wa-encrypt-pill">
              <Lock size={11} />
              <span>
                Messages in this simulated WhatsApp Business thread are PII-scrubbed before AI processing.
              </span>
            </div>

            {currentState === 'RESOLVED' && (
              <div className="wa-system-pill ok">
                Outcome <strong>{labelAction(detail?.outcome_action || '')}</strong>{' '}
                {detail?.is_local_demo
                  ? 'saved locally (simulated TMS — no live write-back).'
                  : 'saved synchronously to TMS.'}
                {detail?.payment_link ? ` Payment link: ${detail.payment_link}` : ''}
              </div>
            )}
            {currentState === 'CLOSED_POLITE' && (
              <div className="wa-system-pill warn">
                Closed politely with no TMS write-back. Start another scenario above.
              </div>
            )}
            {optedOut && (
              <div className="wa-system-pill rose">
                Customer opted out (STOP). Try sending a message below — AI stays completely silent.
              </div>
            )}
            {currentState === 'HUMAN_TAKEOVER' && (
              <div className="wa-system-pill warn">
                Human desk takeover is active — AI is paused while ops replies.
              </div>
            )}

            {visibleMessages.length === 0 ? (
              <div className="wa-empty">
                <MessageSquare size={18} strokeWidth={1.7} />
                <strong>Select a scenario above to start</strong>
                <span>
                  Creates a sandbox NDR and opens the live customer thread here.
                </span>
              </div>
            ) : (
              visibleMessages.map((m, i) => {
                const isCustomer = m.role === 'customer';
                const isOps = m.role === 'human_ops';
                const prev = visibleMessages[i - 1];
                const isFirstInGroup = !prev || prev.role !== m.role;
                return (
                  <div
                    key={m.id}
                    className={`wa-bubble-row ${isCustomer ? 'out' : 'in'} ${isFirstInGroup ? 'new-group' : ''}`}
                  >
                    <div
                      className={`wa-bubble ${isCustomer ? 'out' : isOps ? 'ops' : 'in'} ${isFirstInGroup ? 'has-tail' : ''}`}
                    >
                      {isOps && <div className="wa-ops-tag">Gurugram NDR Desk</div>}
                      <span className="wa-text">{m.text}</span>
                      <span className={`wa-text-spacer ${isCustomer ? 'out' : ''}`} aria-hidden="true" />
                      <span className="wa-meta">
                        <span>{fmtTime(m.created_at)}</span>
                        {isCustomer && (
                          <span className="wa-ticks" aria-label="Read">
                            <CheckCheck size={14} />
                          </span>
                        )}
                      </span>
                    </div>
                  </div>
                );
              })
            )}
            {busy && convId && (
              <div className="wa-bubble-row in new-group" aria-live="polite" aria-label="Assistant typing">
                <div className="wa-bubble in has-tail wa-typing-bubble">
                  <span className="wa-typing-dot" />
                  <span className="wa-typing-dot" />
                  <span className="wa-typing-dot" />
                </div>
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {/* Dynamic contextual quick replies directly above composer */}
          {convId && (suggestions.chips.length > 0 || suggestions.trapChips.length > 0) && (
            <div className="wa-chips-bar">
              <div className="wa-chips-head">
                <span className="wa-chips-label">
                  <Sparkles size={11} />
                  {suggestions.contextLabel}
                </span>
                {suggestions.trapChips.length > 0 && !isTerminalLocked && !optedOut && (
                  <button
                    type="button"
                    className={`wa-chip-toggle ${showTraps ? 'open' : ''}`}
                    onClick={() => setShowTraps((v) => !v)}
                    aria-expanded={showTraps}
                  >
                    Traps {showTraps ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
                  </button>
                )}
              </div>
              <div className="wa-chips-row">
                {suggestions.chips.map((q) => {
                  const chipDisabled =
                    !convId || busy || (isTerminalLocked && currentState !== 'RESOLVED') || (optedOut && q.kind !== 'test');
                  return (
                    <button
                      key={`${q.label}-${q.text}`}
                      type="button"
                      className={`wa-chip ${q.kind ?? ''}`}
                      disabled={chipDisabled}
                      onClick={() => send(q.text)}
                    >
                      {q.label}
                    </button>
                  );
                })}
                {showTraps &&
                  suggestions.trapChips.map((q) => (
                    <button
                      key={`trap-${q.label}`}
                      type="button"
                      className={`wa-chip ${q.kind ?? 'trap'}`}
                      disabled={!convId || busy || isTerminalLocked}
                      onClick={() => send(q.text)}
                    >
                      {q.label}
                    </button>
                  ))}
              </div>
            </div>
          )}

          <div className="wa-composer">
            <div className="wa-composer-pill">
              <button type="button" className="wa-composer-icon" tabIndex={-1} aria-label="Emoji (demo)">
                <Smile size={18} strokeWidth={1.8} />
              </button>
              <button type="button" className="wa-composer-icon" tabIndex={-1} aria-label="Attach (demo)">
                <Plus size={18} strokeWidth={1.9} />
              </button>
              <label htmlFor="wa-input" className="sr-only">Customer reply message</label>
              <input
                id="wa-input"
                name="wa_input"
                className="wa-input"
                placeholder={
                  !convId
                    ? 'Pick a scenario above to start...'
                    : isTerminalLocked
                      ? `Completed (${labelState(currentState)}) — start a new scenario`
                      : optedOut
                        ? 'Opted out — send a test message to verify silence'
                        : 'Type a message in English, Hinglish, Hindi, or Tamil...'
                }
                disabled={!convId || busy || isTerminalLocked}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && send()}
              />
            </div>
            <button
              type="button"
              className={`wa-send-btn ${!draft.trim() && convId && !isTerminalLocked ? 'mic-idle' : ''}`}
              aria-label={draft.trim() ? 'Send message' : 'Voice message unavailable in demo'}
              disabled={!convId || busy || isTerminalLocked || !draft.trim()}
              onClick={() => send()}
            >
              {draft.trim() ? <Send size={16} /> : <Mic size={17} />}
            </button>
          </div>
        </section>

        {/* RIGHT: Live Option A Semantic Flow Pipeline Trace */}
        <aside className="trace-panel" aria-label="Live pipeline trace">
          <div className="trace-head">
            <div>
              <div className="trace-title">Live Pipeline Trace</div>
              <div className="trace-sub">Exact backend steps for the latest turn</div>
            </div>
            {detail && (
              <button className="btn" onClick={() => onInspectInOps(detail.id)}>
                <ExternalLink size={12} />
                Open in Ops
              </button>
            )}
          </div>

          {!detail ? (
            <div className="trace-empty">
              Start a scenario to watch language detection, PII scrubbing, validation gates, and
              idempotent TMS writes execute live on every turn.
            </div>
          ) : (
            <div className="trace-body">
              <div className="trace-shipment">
                <div className="queue-top">
                  <strong>{detail.brand} · {detail.awb}</strong>
                  <div className="btn-row" style={{ gap: 4, flexWrap: 'nowrap' }}>
                    {detail.is_local_demo && (
                      <span className="badge amber" title="Simulated from pilot_pack; no live TMS write-back">
                        Simulated TMS
                      </span>
                    )}
                    <span className="status-chip tabular">
                      ₹{(detail.total_cost_inr || 0).toFixed(4)} · {(detail.total_tokens_in || 0) + (detail.total_tokens_out || 0)} tok
                    </span>
                  </div>
                </div>
                <div className="trace-sub" style={{ marginTop: 2 }}>
                  {labelReason(detail.reason_code)} · ₹{detail.cod_amount} COD · Attempt #{detail.attempt_no}
                </div>
              </div>

              <div className="trace-stages">
                <div
                  className={`trace-stage tone-sky is-${stage1Status} ${isRailLit(stage1Status) ? 'rail-lit' : ''}`}
                  style={{ '--rail-next': toneVar('indigo') } as CSSProperties}
                >
                  <span className="stage-node" aria-hidden="true">
                    {renderStageGlyph(1, stage1Status)}
                  </span>
                  <div className="stage-content">
                    <div className="stage-head">
                      <div className="stage-label">1. Language &amp; Script</div>
                      <span className="stage-pill">
                        {stage1Status === 'done' ? labelLanguage(detail.language) : 'Idle'}
                      </span>
                    </div>
                    <div className="stage-val">
                      {labelLanguage(detail.language)}
                      {lastCustomerMsg?.language
                        ? ` (detected from "${lastCustomerMsg.text.slice(0, 22)}${lastCustomerMsg.text.length > 22 ? '…' : ''}")`
                        : ' (opener default)'}
                    </div>
                  </div>
                </div>

                <div
                  className={`trace-stage tone-indigo is-${stage2Status} ${isRailLit(stage2Status) ? 'rail-lit' : ''}`}
                  style={{ '--rail-next': toneVar('teal') } as CSSProperties}
                >
                  <span className="stage-node" aria-hidden="true">
                    {renderStageGlyph(2, stage2Status)}
                  </span>
                  <div className="stage-content">
                    <div className="stage-head">
                      <div className="stage-label">2. PII Scrubbing</div>
                      <span className="stage-pill">
                        {piiRedacted ? 'Redacted' : stage2Status === 'done' ? 'Verified' : 'Armed'}
                      </span>
                    </div>
                    <div className="stage-val">
                      {piiRedacted
                        ? 'Phone/email/UPI scrubbed before LLM'
                        : `Stored phone (${detail.customer_phone_masked}) & address never sent to AI`}
                    </div>
                  </div>
                </div>

                <div
                  className={`trace-stage tone-${latestTurnGuardrail ? 'rose' : 'teal'} is-${stage3Status} ${isRailLit(stage3Status) ? 'rail-lit' : ''}`}
                  style={{ '--rail-next': toneVar(stage4Info.tone) } as CSSProperties}
                >
                  <span className="stage-node" aria-hidden="true">
                    {renderStageGlyph(3, stage3Status)}
                  </span>
                  <div className="stage-content">
                    <div className="stage-head">
                      <div className="stage-label">3. Decision Engine</div>
                      <span className="stage-pill">
                        {busy
                          ? 'Running'
                          : latestTurnGuardrail
                            ? 'Guardrail'
                            : hasRealDecisionTurn
                              ? `${agentTurns.length} turn${agentTurns.length === 1 ? '' : 's'}`
                              : 'Template ₹0'}
                      </span>
                    </div>
                    <div className="stage-val">
                      {agentTurns.length > 0 ? (
                        <div className="turn-trail">
                          {agentTurns.map((m, idx) => (
                            <div key={m.id} className="turn-row">
                              <span className="turn-tag">T{idx + 1}</span>
                              <span className="turn-model">
                                {m.provider === 'gemini'
                                  ? m.model || 'gemini'
                                  : m.model || 'template'}
                              </span>
                              <span className="turn-meta">
                                {m.provider === 'gemini'
                                  ? `${m.latency_ms ?? 0}ms · ₹${m.cost_inr.toFixed(4)}`
                                  : '0 LLM calls · ₹0'}
                              </span>
                              {m.guardrail_triggered && (
                                <span className="status-chip">
                                  <span className="dot rose" />
                                  <ShieldAlert size={9} /> Blocked
                                </span>
                              )}
                            </div>
                          ))}
                        </div>
                      ) : (
                        'Opener template sent (₹0)'
                      )}
                    </div>
                  </div>
                </div>

                <div
                  className={`trace-stage tone-${stage4Info.tone} is-${stage4Info.status} ${isRailLit(stage4Info.status) ? 'rail-lit' : ''}`}
                  style={{ '--rail-next': toneVar(stage5Info.tone) } as CSSProperties}
                >
                  <span className="stage-node" aria-hidden="true">
                    {renderStageGlyph(4, stage4Info.status)}
                  </span>
                  <div className="stage-content">
                    <div className="stage-head">
                      <div className="stage-label">4. Policy &amp; Validation Gates</div>
                      <span className="stage-pill">{stage4Info.pill}</span>
                    </div>
                    <div className="stage-val">
                      {validationEvents.length > 0 ? (
                        <ul className="stage-list">
                          {validationEvents.slice(-4).map((ev) => (
                            <li key={ev.id}>{ev.summary}</li>
                          ))}
                        </ul>
                      ) : (
                        'Pincode, IST Sunday & brand rules armed'
                      )}
                    </div>
                  </div>
                </div>

                <div className={`trace-stage tone-${stage5Info.tone} is-${stage5Info.status}`}>
                  <span className="stage-node" aria-hidden="true">
                    {renderStageGlyph(5, stage5Info.status)}
                  </span>
                  <div className="stage-content">
                    <div className="stage-head">
                      <div className="stage-label">5. TMS Write-Back Ledger</div>
                      <span className="stage-pill">{stage5Info.pill}</span>
                    </div>
                    <div className="stage-val">
                      {latestWriteback ? (
                        <>
                          <div className="btn-row" style={{ marginTop: 2 }}>
                            <span className="status-chip">
                              <span
                                className={`dot ${
                                  detail.is_local_demo
                                    ? 'amber'
                                    : latestWriteback.reconciled
                                      ? 'indigo'
                                      : latestWriteback.status === 'COMMITTED'
                                        ? 'emerald'
                                        : 'rose'
                                }`}
                              />
                              {labelAction(latestWriteback.action)} · {detail.is_local_demo ? 'SIMULATED' : latestWriteback.status}
                            </span>
                            <button
                              className="xray-toggle"
                              onClick={() => setShowWritePayload((v) => !v)}
                            >
                              {showWritePayload ? 'Hide payload' : 'Payload'}
                            </button>
                          </div>
                          <div className="trace-mono">
                            Key: {latestWriteback.idempotency_key}
                          </div>
                          <div className="trace-sub">
                            HTTP {latestWriteback.http_status ?? '—'} · Attempts: {latestWriteback.attempts} · Reconciled: {latestWriteback.reconciled ? 'Yes' : 'No'}
                          </div>
                          {writebackTrace.length > 0 && (
                            <ul className="stage-list trace-http-list">
                              {writebackTrace.map((line, i) => (
                                <li key={i}>{line}</li>
                              ))}
                            </ul>
                          )}
                          {showWritePayload && (
                            <pre className="xray-box" style={{ maxHeight: 140 }}>
                              {JSON.stringify(latestWriteback.payload_json, null, 2)}
                            </pre>
                          )}
                        </>
                      ) : (
                        'No write until customer confirms'
                      )}
                    </div>
                  </div>
                </div>
              </div>

              {latestPromptMsg?.masked_prompt_json && (
                <div className="trace-json-section">
                  <button
                    className="btn"
                    style={{ width: '100%', justifyContent: 'center' }}
                    onClick={() => setShowRawJson((v) => !v)}
                  >
                    {showRawJson
                      ? 'Hide Last Masked Prompt JSON'
                      : `Inspect Last Masked Prompt JSON (${latestPromptMsg.model || 'LLM'})`}
                  </button>
                  {showRawJson && (
                    <pre className="xray-box" style={{ maxHeight: 220 }}>
                      {JSON.stringify(latestPromptMsg.masked_prompt_json, null, 2)}
                    </pre>
                  )}
                </div>
              )}

              <div className="trace-events-mini">
                <div className="field-label">
                  All Events ({detail.timeline_events.length}) — click to inspect JSON
                </div>
                {[...detail.timeline_events].reverse().map((ev) => {
                  const isOpen = expandedEvId === ev.id;
                  const tone = eventFlowTone(ev.event_type);
                  return (
                    <div key={ev.id} className={`mini-event-wrap tone-${tone}`}>
                      <button
                        type="button"
                        className="mini-event mini-event-btn"
                        onClick={() => setExpandedEvId(isOpen ? null : ev.id)}
                      >
                        <span className="mini-event-type">
                          <span className="mini-ev-dot" aria-hidden="true" />
                          {isOpen ? '▾ ' : '▸ '}
                          {labelEvent(ev.event_type)}
                        </span>
                        <span className="mini-event-time">{fmtTime(ev.created_at)}</span>
                      </button>
                      {isOpen && (
                        <div className="mini-event-detail">
                          <div>{ev.summary}</div>
                          {ev.details_json && (
                            <pre className="xray-box" style={{ maxHeight: 160 }}>
                              {JSON.stringify(ev.details_json, null, 2)}
                            </pre>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
