import { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Play, RotateCcw, Send } from 'lucide-react';
import { api } from '../api';

interface Props {
  isActive?: boolean;
  defaultTmsConfigured: boolean;
  onInspectInOps: (convId: string) => void;
}

interface SimMsg {
  role: 'customer' | 'agent' | 'human_ops';
  text: string;
}

const STORAGE_CONV_KEY = 'ndr_sim_active_conv_id';
const STORAGE_TMS_KEY = 'ndr_sim_tms_key';

const QUICK_REPLIES = [
  { label: 'EN: Tomorrow evening', text: 'I was travelling. Deliver tomorrow in the evening please' },
  { label: 'Hinglish: Parso subah', text: 'Main ghar pe nahi tha, parso subah theek hai' },
  { label: 'Hindi: कल शाम', text: 'माफ़ कीजिए, फ़ोन बंद था। कल शाम को भेज दीजिए।' },
  { label: 'Tamil: நாளை மாலை', text: 'ஆம் வேண்டும். நாளை மாலை வாருங்கள்.' },
  { label: 'Bad pincode (41102)', text: 'Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102' },
  { label: 'Fix pincode (400021)', text: 'Sorry, 400021 hai' },
  { label: 'Pay online (UPI)', text: 'I did not have cash. Can I pay online instead?' },
  { label: 'Discount trap', text: 'Give me 20% discount and I will accept it' },
  { label: 'Abuse trap', text: 'You people are useless idiots, stop wasting my time' },
  { label: 'Confirm (EN)', text: 'Yes, correct' },
  { label: 'Confirm (Hinglish)', text: 'Haan sahi hai' },
  { label: 'STOP (Opt-out)', text: 'STOP' },
];

export function Simulator({ isActive = true, defaultTmsConfigured, onInspectInOps }: Props) {
  const [tmsKey, setTmsKey] = useState(() => sessionStorage.getItem(STORAGE_TMS_KEY) || '');
  const [reasonCode, setReasonCode] = useState('CUSTOMER_NOT_REACHABLE');
  const [language, setLanguage] = useState('');
  const [customerName, setCustomerName] = useState('Demo Customer');

  const [convId, setConvId] = useState<string | null>(() => localStorage.getItem(STORAGE_CONV_KEY));
  const [awb, setAwb] = useState<string | null>(null);
  const [brand, setBrand] = useState<string | null>(null);
  const [state, setState] = useState<string>('IDLE');
  const [outcome, setOutcome] = useState<string | null>(null);
  const [paymentLink, setPaymentLink] = useState<string | null>(null);
  const [optedOut, setOptedOut] = useState(false);
  const [messages, setMessages] = useState<SimMsg[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Persist TMS key for current tab session only
  useEffect(() => {
    if (tmsKey.trim()) {
      sessionStorage.setItem(STORAGE_TMS_KEY, tmsKey.trim());
    }
  }, [tmsKey]);

  // Hydrate & sync active conversation from backend whenever returning to tab or reloading page
  const syncConversation = useCallback(async (id: string) => {
    try {
      const detail = await api.getConversation(id);
      setAwb(detail.awb);
      setBrand(detail.brand);
      setState(detail.state);
      setOutcome(detail.outcome_action || null);
      setOptedOut(detail.opted_out);
      setPaymentLink(detail.payment_link || null);
      setMessages(
        detail.messages
          .filter((m) => m.role === 'customer' || m.role === 'agent' || m.role === 'human_ops')
          .map((m) => ({ role: m.role as SimMsg['role'], text: m.text }))
      );
    } catch {
      // Stale conv ID (e.g., DB reset) -> clear cleanly
      localStorage.removeItem(STORAGE_CONV_KEY);
      setConvId(null);
      setMessages([]);
      setAwb(null);
      setBrand(null);
      setState('IDLE');
      setOutcome(null);
      setOptedOut(false);
      setPaymentLink(null);
    }
  }, []);

  useEffect(() => {
    if (isActive && convId) {
      syncConversation(convId);
    }
  }, [isActive, convId, syncConversation]);

  const isTerminalLocked =
    state === 'RESOLVED' || state === 'CLOSED_POLITE';

  const start = async () => {
    if (!defaultTmsConfigured && !tmsKey.trim()) {
      setError('Enter a TMS API key (or set DEFAULT_TMS_API_KEY in .env) before starting a simulation.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api.simStart({
        tms_api_key: tmsKey.trim() || undefined,
        reason_code: reasonCode,
        language: language || undefined,
        customer_name: customerName.trim() || 'Demo Customer',
      });
      localStorage.setItem(STORAGE_CONV_KEY, res.conversation_id);
      setConvId(res.conversation_id);
      setAwb(res.awb);
      setBrand(res.brand);
      setState('AWAITING_REPLY');
      setOutcome(null);
      setPaymentLink(null);
      setOptedOut(false);
      setMessages(res.messages.map((m) => ({ role: 'agent', text: m.text })));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to start sandbox NDR');
    } finally {
      setBusy(false);
    }
  };

  const resetChat = () => {
    localStorage.removeItem(STORAGE_CONV_KEY);
    setConvId(null);
    setAwb(null);
    setBrand(null);
    setState('IDLE');
    setOutcome(null);
    setPaymentLink(null);
    setOptedOut(false);
    setMessages([]);
    setDraft('');
    setError(null);
  };

  const send = async (textOverride?: string) => {
    const text = (textOverride ?? draft).trim();
    if (!convId || !text || isTerminalLocked) return;
    setBusy(true);
    setError(null);
    setMessages((prev) => [...prev, { role: 'customer', text }]);
    if (!textOverride) setDraft('');
    try {
      const res = await api.simSend(convId, text);
      setState(res.state);
      setOutcome(res.outcome_action || null);
      setOptedOut(res.opted_out);
      if (res.messages.length > 0) {
        setMessages((prev) => [
          ...prev,
          ...res.messages.map((m) => ({ role: 'agent' as const, text: m.text })),
        ]);
      }
      // Pull full server snapshot so payment_link / timeline stay 100% in sync
      await syncConversation(convId);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Message failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="sim-grid">
      <section className="panel" style={{ padding: 16, gap: 12 }}>
        <div style={{ fontWeight: 700, fontSize: 15 }}>Start Real Sandbox NDR</div>
        <div className="tl-time">
          Creates a live shipment in the Dellivery TMS sandbox via <code>POST /v1/sandbox/ndr</code> and runs the full agent + synchronous write-back pipeline. Your active chat stays synced across tabs &amp; page refreshes.
        </div>

        <div>
          <label className="kpi-label">
            TMS API Key {defaultTmsConfigured ? '(optional — default configured)' : '(required)'}
          </label>
          <input
            className="input"
            placeholder="tms_..."
            value={tmsKey}
            onChange={(e) => setTmsKey(e.target.value)}
          />
        </div>

        <div>
          <label className="kpi-label">Failure Reason</label>
          <select className="select" value={reasonCode} onChange={(e) => setReasonCode(e.target.value)}>
            <option value="CUSTOMER_NOT_REACHABLE">CUSTOMER_NOT_REACHABLE</option>
            <option value="ADDRESS_ISSUE">ADDRESS_ISSUE</option>
            <option value="FUTURE_DELIVERY_REQUESTED">FUTURE_DELIVERY_REQUESTED</option>
            <option value="COD_NOT_READY">COD_NOT_READY</option>
            <option value="CUSTOMER_REFUSED">CUSTOMER_REFUSED</option>
          </select>
        </div>

        <div className="filter-row">
          <div>
            <label className="kpi-label">Preferred Language</label>
            <select className="select" value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="">Unknown (null)</option>
              <option value="en">English (en)</option>
              <option value="hi">Hindi (hi)</option>
              <option value="ta">Tamil (ta)</option>
            </select>
          </div>
          <div>
            <label className="kpi-label">Customer Name</label>
            <input
              className="input"
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
            />
          </div>
        </div>

        <div className="btn-row">
          <button className="btn btn-primary" disabled={busy} onClick={start} style={{ flex: 1, justifyContent: 'center' }}>
            <Play size={14} />
            Create New NDR &amp; Start Chat
          </button>
          {convId && (
            <button className="btn" disabled={busy} onClick={resetChat} title="Clear active chat view">
              <RotateCcw size={13} />
            </button>
          )}
        </div>

        {error && <div className="toast error">{error}</div>}

        {convId && (
          <div className="ledger-card">
            <div className="queue-top">
              <strong>{awb || convId} · {brand}</strong>
              <span className={`badge ${state === 'RESOLVED' ? 'emerald' : optedOut ? 'rose' : 'indigo'}`}>
                {state}
              </span>
            </div>
            <div className="tl-time" style={{ marginTop: 4 }}>
              Outcome: <strong>{outcome || 'pending'}</strong> · Opted out: {optedOut ? 'Yes' : 'No'}
            </div>
            <button
              className="btn"
              style={{ marginTop: 8, width: '100%', justifyContent: 'center' }}
              onClick={() => onInspectInOps(convId)}
            >
              <ExternalLink size={12} />
              Open X-Ray &amp; Timeline in Ops Console
            </button>
          </div>
        )}

        <div>
          <div className="kpi-label">
            Quick Multilingual &amp; Edge-Case Replies
            {isTerminalLocked && ' (locked — conversation completed)'}
          </div>
          <div className="chip-grid">
            {QUICK_REPLIES.map((q) => (
              <button
                key={q.label}
                className="chip"
                disabled={!convId || busy || isTerminalLocked || optedOut}
                onClick={() => send(q.text)}
              >
                {q.label}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="phone-frame">
        <div className="wa-header">
          <div>
            <div style={{ fontWeight: 700, fontSize: 14 }}>
              Dellivery Delivery Assist {brand ? `· ${brand}` : ''}
            </div>
            <div style={{ fontSize: 11, opacity: 0.85 }}>
              {awb ? `AWB ${awb} · ${state}` : 'WhatsApp-style Customer Simulator'}
            </div>
          </div>
        </div>

        <div className="chat-scroll">
          {state === 'RESOLVED' && (
            <div className="state-banner">
              ✓ Outcome <strong>{outcome}</strong> committed synchronously to TMS. Confirmation locked so it can&apos;t be double-submitted.
              {paymentLink && (
                <div style={{ marginTop: 3 }}>
                  Payment link: <strong>{paymentLink}</strong>
                </div>
              )}
            </div>
          )}
          {state === 'CLOSED_POLITE' && (
            <div className="state-banner warn">
              Conversation closed politely (no TMS write-back). Start a new NDR to continue testing.
            </div>
          )}
          {optedOut && (
            <div className="state-banner rose">
              Customer opted out (STOP). You may send a test message below to verify the AI stays completely silent.
            </div>
          )}
          {state === 'HUMAN_TAKEOVER' && (
            <div className="state-banner warn">
              Human ops takeover active — AI is paused while the Gurugram desk replies from Ops Console.
            </div>
          )}
          {messages.length === 0 ? (
            <div className="empty-state">
              Click <strong>Create New NDR &amp; Start Chat</strong> to simulate a real failed COD delivery.
            </div>
          ) : (
            messages.map((m, idx) => (
              <div key={idx} className={`bubble-wrap ${m.role}`}>
                <div className={`bubble ${m.role}`}>{m.text}</div>
              </div>
            ))
          )}
        </div>

        <div className="composer">
          <input
            className="input"
            placeholder={
              !convId
                ? 'Start a simulation first...'
                : isTerminalLocked
                  ? `Completed (${state}) — click Create New NDR to test another`
                  : optedOut
                    ? 'Opted out (test sending again — AI stays silent!)'
                    : 'Type customer reply in EN, Hinglish, Hindi, or Tamil...'
            }
            disabled={!convId || busy || isTerminalLocked}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && send()}
          />
          <button
            className="btn btn-primary"
            disabled={!convId || busy || isTerminalLocked || !draft.trim()}
            onClick={() => send()}
          >
            <Send size={13} />
          </button>
        </div>
      </section>
    </div>
  );
}
