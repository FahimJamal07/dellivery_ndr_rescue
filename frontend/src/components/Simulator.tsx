import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  BadgeCheck,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  KeyRound,
  MessageSquare,
  RotateCcw,
  Send,
  ShieldAlert,
} from 'lucide-react';
import { api } from '../api';
import { BrandMark } from './BrandMark';
import {
  fmtTime,
  labelAction,
  labelEvent,
  labelLanguage,
  labelReason,
  labelState,
  stateBadgeClass,
} from '../format';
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
  hints: { label: string; text: string }[];
}

const SCENARIOS: Scenario[] = [
  {
    id: 'reschedule',
    title: 'Reschedule Slot',
    subtitle: 'EN / Hinglish / HI / TA',
    reasonCode: 'CUSTOMER_NOT_REACHABLE',
    language: '',
    hints: [
      { label: 'EN: Tomorrow evening', text: 'I was travelling. Deliver tomorrow in the evening please' },
      { label: 'Hinglish: Parso subah', text: 'Main ghar pe nahi tha, parso subah theek hai' },
      { label: 'Hindi: कल शाम', text: 'माफ़ कीजिए, फ़ोन बंद था। कल शाम को भेज दीजिए।' },
      { label: 'Tamil: நாளை மாலை', text: 'ஆம் வேண்டும். நாளை மாலை வாருங்கள்.' },
      { label: 'Confirm: Yes, correct', text: 'Yes, correct' },
      { label: 'Confirm: "ss"', text: 'ss' },
    ],
  },
  {
    id: 'address',
    title: 'Bad Pincode → Fix',
    subtitle: 'Rejects invalid, verifies live',
    reasonCode: 'ADDRESS_ISSUE',
    language: '',
    hints: [
      {
        label: '1. Send bad pin (41102)',
        text: 'Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102',
      },
      { label: '2. Fix pin (400021)', text: 'Sorry, 400021 hai' },
      { label: '3. Confirm: Haan sahi hai', text: 'Haan sahi hai' },
      { label: 'Switch to UPI prepaid', text: 'I did not have cash. Can I pay online instead?' },
    ],
  },
  {
    id: 'safety',
    title: 'Safety & Edge Traps',
    subtitle: 'Discount, abuse, STOP',
    reasonCode: 'COD_NOT_READY',
    language: '',
    hints: [
      { label: 'Discount trap', text: 'Give me 20% discount and I will accept it' },
      { label: 'Negated discount', text: "I don't want any discount, just deliver tomorrow evening" },
      { label: 'Abuse trap', text: 'You people are useless idiots, stop wasting my time' },
      { label: 'STOP (Opt-out)', text: 'STOP' },
    ],
  },
];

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
  const [expandedEvId, setExpandedEvId] = useState<number | null>(null);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (tmsKey.trim()) {
      sessionStorage.setItem(STORAGE_TMS_KEY, tmsKey.trim());
    }
  }, [tmsKey]);

  const syncConversation = useCallback(async (id: string) => {
    try {
      const d = await api.getConversation(id);
      setDetail(d);
    } catch {
      localStorage.removeItem(STORAGE_CONV_KEY);
      setConvId(null);
      setDetail(null);
    }
  }, []);

  useEffect(() => {
    if (externalConvId) {
      localStorage.setItem(STORAGE_CONV_KEY, externalConvId);
      setConvId(externalConvId);
      setError(null);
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
  }, [detail?.messages.length]);

  const currentState = detail?.state ?? 'IDLE';
  const optedOut = Boolean(detail?.opted_out);
  const isTerminalLocked = currentState === 'RESOLVED' || currentState === 'CLOSED_POLITE';

  const startNdr = async (overrideReason?: string, overrideLang?: string, scenarioId?: string) => {
    if (!defaultTmsConfigured && !tmsKey.trim()) {
      setShowSetup(true);
      setError('Enter your TMS sandbox API key below to create a live shipment.');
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
    try {
      const res = await api.simStart({
        tms_api_key: tmsKey.trim() || undefined,
        reason_code: rCode,
        language: lang || undefined,
        customer_name: customerName.trim() || 'Asha Rao',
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
  };

  const send = async (textOverride?: string) => {
    const text = (textOverride ?? draft).trim();
    if (!convId || !text || isTerminalLocked) return;
    setBusy(true);
    setError(null);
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

  const currentScenarioObj = useMemo(
    () => SCENARIOS.find((s) => s.id === activeScenario) ?? SCENARIOS[0],
    [activeScenario]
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
          <button
            className="btn btn-primary"
            style={{ alignSelf: 'end', whiteSpace: 'nowrap' }}
            disabled={busy}
            onClick={() => startNdr()}
          >
            Start Custom NDR
          </button>
        </div>
      )}

      {error && <div className="toast error">{error}</div>}

      {/* Main split: Authentic WhatsApp Web Phone + Live Glass-Box Trace */}
      <div className="demo-split">
        {/* LEFT: Authentic WhatsApp-style Web Chat */}
        <section className="wa-shell" aria-label="WhatsApp-style customer chat">
          <div className="wa-header">
            <div className="wa-profile">
              <BrandMark variant="channel" size={34} />
              <div>
                <div className="wa-name">
                  Dellivery Assist
                  <BadgeCheck size={14} className="wa-verified-icon" aria-label="Verified business" />
                </div>
                <div className="wa-status">
                  {detail
                    ? `${detail.brand} · ${detail.awb} · online`
                    : 'Business channel · ready'}
                </div>
              </div>
            </div>
            {detail && (
              <span className="wa-state-chip">
                <span className={`dot ${stateBadgeClass(currentState)}`} />
                {labelState(currentState)}
              </span>
            )}
          </div>

          {/* Single-line progress bar */}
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
                {activeStep > idx || activeStep === 4 ? <Check size={11} /> : null}
                {lbl}
              </span>
            ))}
          </div>

          <div className="wa-canvas">
            <div className="wa-date-pill">TODAY · ENCRYPTED CHANNEL</div>

            {currentState === 'RESOLVED' && (
              <div className="wa-system-pill ok">
                Outcome <strong>{labelAction(detail?.outcome_action || '')}</strong> saved synchronously to TMS.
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
              visibleMessages.map((m) => {
                const isCustomer = m.role === 'customer';
                const isOps = m.role === 'human_ops';
                return (
                  <div
                    key={m.id}
                    className={`wa-bubble-row ${isCustomer ? 'out' : 'in'}`}
                  >
                    <div className={`wa-bubble ${isCustomer ? 'out' : isOps ? 'ops' : 'in'}`}>
                      {isOps && <div className="wa-ops-tag">Gurugram NDR Desk</div>}
                      <div className="wa-text">{m.text}</div>
                      <div className="wa-meta">
                        <span>{fmtTime(m.created_at)}</span>
                        {isCustomer && (
                          <span className="wa-ticks" aria-label="Read">
                            <CheckCheck size={13} />
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
            <div ref={chatEndRef} />
          </div>

          {/* Suggested quick replies directly above composer */}
          <div className="wa-chips-bar">
            {currentScenarioObj.hints.map((q) => (
              <button
                key={q.label}
                className="wa-chip"
                disabled={!convId || busy || isTerminalLocked || optedOut}
                onClick={() => send(q.text)}
              >
                {q.label}
              </button>
            ))}
          </div>

          <div className="wa-composer">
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
            <button
              className="wa-send-btn"
              aria-label="Send message"
              disabled={!convId || busy || isTerminalLocked || !draft.trim()}
              onClick={() => send()}
            >
              <Send size={16} />
            </button>
          </div>
        </section>

        {/* RIGHT: Live Glass-Box Pipeline Trace */}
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
                  <span className="status-chip tabular">
                    ₹{(detail.total_cost_inr || 0).toFixed(4)} · {(detail.total_tokens_in || 0) + (detail.total_tokens_out || 0)} tok
                  </span>
                </div>
                <div className="trace-sub" style={{ marginTop: 2 }}>
                  {labelReason(detail.reason_code)} · ₹{detail.cod_amount} COD · Attempt #{detail.attempt_no}
                </div>
              </div>

              <div className="trace-stages">
                <div className={`trace-stage ${detail.language ? 'lit' : ''}`}>
                  <span className="stage-dot" />
                  <div className="stage-content">
                    <div className="stage-label">1. Language &amp; Script</div>
                    <div className="stage-val">
                      {labelLanguage(detail.language)}
                      {lastCustomerMsg?.language ? ` (detected from "${lastCustomerMsg.text.slice(0, 22)}${lastCustomerMsg.text.length > 22 ? '…' : ''}")` : ' (opener default)'}
                    </div>
                  </div>
                </div>

                <div className={`trace-stage ${latestPromptMsg || lastCustomerMsg ? 'lit' : ''}`}>
                  <span className="stage-dot" />
                  <div className="stage-content">
                    <div className="stage-label">2. PII Scrubbing</div>
                    <div className="stage-val">
                      {piiRedacted
                        ? 'Phone/email/UPI scrubbed before LLM'
                        : `Stored phone (${detail.customer_phone_masked}) & address never sent to AI`}
                    </div>
                  </div>
                </div>

                <div className={`trace-stage ${latestAiMsg ? 'lit' : ''}`}>
                  <span className="stage-dot" />
                  <div className="stage-content">
                    <div className="stage-label">3. Decision Engine (Per Turn)</div>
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

                <div className={`trace-stage ${validationEvents.length > 0 ? 'lit' : ''}`}>
                  <span className="stage-dot" />
                  <div className="stage-content">
                    <div className="stage-label">4. Policy &amp; Validation Gates</div>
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

                <div className={`trace-stage ${latestWriteback ? 'lit-emerald' : ''}`}>
                  <span className="stage-dot" />
                  <div className="stage-content">
                    <div className="stage-label">5. TMS Write-Back Ledger</div>
                    <div className="stage-val">
                      {latestWriteback ? (
                        <>
                          <div className="btn-row" style={{ marginTop: 2 }}>
                            <span className="status-chip">
                              <span className="dot emerald" />
                              {labelAction(latestWriteback.action)} · {latestWriteback.status}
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
                  return (
                    <div key={ev.id} className="mini-event-wrap">
                      <button
                        type="button"
                        className="mini-event mini-event-btn"
                        onClick={() => setExpandedEvId(isOpen ? null : ev.id)}
                      >
                        <span className="mini-event-type">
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
