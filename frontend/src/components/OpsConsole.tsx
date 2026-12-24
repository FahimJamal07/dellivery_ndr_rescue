import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  Bell,
  Clock,
  Download,
  Eye,
  Hand,
  MessageSquare,
  RefreshCw,
  Send,
  ShieldAlert,
  UserCheck,
} from 'lucide-react';
import { api } from '../api';
import type { ConversationDetail, ConversationSummary, OpsMetrics } from '../types';

interface Props {
  isActive?: boolean;
  focusConvId?: string | null;
  onFocusConsumed?: () => void;
  onOpenInSimulator?: (convId: string) => void;
}

function fmtWaitDuration(iso?: string | null): string {
  if (!iso) return '—';
  const sec = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 1000));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

function fmtUptime(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function stateBadgeClass(state: string): string {
  if (state === 'RESOLVED') return 'emerald';
  if (state === 'OPTED_OUT' || state === 'CLOSED_POLITE') return 'rose';
  if (state === 'HANDED_TO_OPS' || state === 'HUMAN_TAKEOVER' || state === 'REMINDED') return 'amber';
  if (state === 'AWAITING_CONFIRMATION') return 'indigo';
  return 'slate';
}

function fmtTime(iso?: string | null): string {
  if (!iso) return '';
  return new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
}

export function OpsConsole({ isActive = true, focusConvId, onFocusConsumed, onOpenInSimulator }: Props) {
  const [metrics, setMetrics] = useState<OpsMetrics | null>(null);
  const [items, setItems] = useState<ConversationSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedIdRef = useRef<string | null>(null);
  selectedIdRef.current = selectedId;
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [expandedXray, setExpandedXray] = useState<Record<number, boolean>>({});
  const [expandedEvent, setExpandedEvent] = useState<Record<number, boolean>>({});
  const [opsText, setOpsText] = useState('');
  const [syncKey, setSyncKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [lastRefreshedAt, setLastRefreshedAt] = useState<Date | null>(null);
  const [pollCount, setPollCount] = useState(0);
  const [notice, setNotice] = useState<{ msg: string; error?: boolean } | null>(null);

  const [filters, setFilters] = useState({
    q: '',
    state: 'all',
    reason_code: 'all',
    language: 'all',
  });

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    try {
      const [m, list] = await Promise.all([api.getMetrics(), api.listConversations(filters)]);
      setMetrics(m);
      setItems(list.items);
      setLastRefreshedAt(new Date());
      setPollCount((c) => c + 1);
      if (focusConvId) {
        setSelectedId(focusConvId);
        onFocusConsumed?.();
      } else if (!selectedIdRef.current && list.items.length > 0) {
        setSelectedId(list.items[0].id);
      }
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Failed to load data', error: true });
    } finally {
      setRefreshing(false);
    }
  }, [filters, focusConvId, onFocusConsumed]);

  const loadDetail = useCallback(async (id: string) => {
    try {
      const d = await api.getConversation(id);
      setDetail(d);
    } catch {
      setDetail(null);
    }
  }, []);

  useEffect(() => {
    if (!isActive) return;
    refreshAll();
    const timer = setInterval(refreshAll, 5000);
    return () => clearInterval(timer);
  }, [isActive, refreshAll]);

  useEffect(() => {
    if (isActive && selectedId) loadDetail(selectedId);
  }, [isActive, selectedId, lastRefreshedAt, loadDetail]);

  const handleSync = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const res = await api.syncTms({
        tms_api_key: syncKey.trim() || undefined,
        max_pages: 1,
        per_page: 10,
      });
      setNotice({
        msg: `TMS sync done: fetched ${res.fetched}, created ${res.created}, skipped ${res.skipped_existing} existing.`,
      });
      await refreshAll();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Sync failed', error: true });
    } finally {
      setBusy(false);
    }
  };

  const handleTakeover = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      await api.toggleTakeover(detail.id, !detail.human_takeover);
      await Promise.all([loadDetail(detail.id), refreshAll()]);
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Failed', error: true });
    } finally {
      setBusy(false);
    }
  };

  const handleReminder = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      const res = await api.triggerReminder(detail.id);
      setNotice({
        msg:
          res.status === 'reminded'
            ? 'Sent single reminder (1/1 max).'
            : res.status === 'handed_to_ops'
              ? 'No reply after 1 reminder — handed off to ops desk.'
              : res.reason || 'Reminder blocked.',
        error: res.status === 'blocked',
      });
      await Promise.all([loadDetail(detail.id), refreshAll()]);
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Failed', error: true });
    } finally {
      setBusy(false);
    }
  };

  const handleSweep = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const res = await api.sweepReminders();
      setNotice({
        msg:
          res.reminded + res.handed_to_ops > 0
            ? `Reminder sweep done: ${res.reminded} reminded, ${res.handed_to_ops} handed to ops (checked ${res.checked}).`
            : `Reminder sweep checked ${res.checked} open chat(s): all still within the ${Math.round(res.sla_seconds / 60)}m SLA window (use per-chat Reminder to send early).`,
      });
      await refreshAll();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Sweep failed', error: true });
    } finally {
      setBusy(false);
    }
  };

  const handleOpsSend = async () => {
    if (!detail || !opsText.trim()) return;
    setBusy(true);
    try {
      await api.sendOpsMessage(detail.id, opsText.trim());
      setOpsText('');
      await Promise.all([loadDetail(detail.id), refreshAll()]);
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Send failed', error: true });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {metrics && (
        <>
          <div className="live-strip">
            <div className="rel-items">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: 'var(--ink)', fontWeight: 600 }}>
                <span className={`live-dot ${busy || metrics.background_status?.sync_in_progress ? 'busy' : ''}`} />
                {metrics.background_status?.sync_in_progress
                  ? 'TMS SYNCING...'
                  : refreshing
                    ? 'REFRESHING...'
                    : 'LIVE'}
              </span>
              <span>
                <Activity size={11} style={{ verticalAlign: 'middle', marginRight: 3 }} />
                Auto-refresh: <strong>5s</strong> (tick #{pollCount})
              </span>
              <span>
                Last update: <strong>{lastRefreshedAt ? lastRefreshedAt.toLocaleTimeString('en-IN') : '—'}</strong>
              </span>
              {metrics.background_status && (
                <>
                  <span>
                    Server uptime: <strong>{fmtUptime(metrics.background_status.uptime_seconds)}</strong>
                  </span>
                  <span>
                    TMS Poller:{' '}
                    <strong>
                      {metrics.background_status.auto_poll_interval_seconds > 0
                        ? `every ${metrics.background_status.auto_poll_interval_seconds}s`
                        : 'Manual + Webhook Ready'}
                    </strong>
                    {metrics.background_status.last_sync_at && (
                      <>
                        {' '}(last {fmtTime(metrics.background_status.last_sync_at)}:{' '}
                        +{metrics.background_status.last_sync_result?.created ?? 0} new)
                      </>
                    )}
                  </span>
                  <span>
                    Webhooks: <strong>{metrics.background_status.total_webhook_events}</strong>
                  </span>
                </>
              )}
            </div>
            <div className="btn-row">
              <button className="btn" style={{ padding: '4px 9px' }} onClick={handleSweep} disabled={busy} title="Check idle chats against 2-hour reminder SLA">
                <Clock size={12} />
                Run Reminder Sweep
              </button>
              <button className="btn" style={{ padding: '4px 9px' }} onClick={refreshAll} disabled={refreshing}>
                <RefreshCw size={12} className={refreshing ? 'spin' : ''} />
                {refreshing ? 'Refreshing' : 'Refresh Now'}
              </button>
            </div>
          </div>

          <div className="pipeline-pills">
            <span className="tl-time" style={{ fontWeight: 600, marginRight: 2 }}>Pipeline:</span>
            {[
              { id: 'all', label: 'All', count: metrics.contacted },
              { id: 'AWAITING_REPLY', label: 'Waiting on Customer', count: undefined },
              { id: 'AWAITING_CONFIRMATION', label: 'Confirming', count: undefined },
              { id: 'RESOLVED', label: 'Rescued / Resolved', count: metrics.resolved },
              { id: 'REMINDED', label: 'Reminded (1/1)', count: undefined },
              { id: 'HUMAN_TAKEOVER', label: 'Human Takeover', count: metrics.human_takeover },
              { id: 'HANDED_TO_OPS', label: 'Handed to Ops', count: metrics.handed_to_ops },
              { id: 'OPTED_OUT', label: 'Opted Out', count: metrics.opted_out },
            ].map((p) => (
              <button
                key={p.id}
                className={`pipe-pill ${filters.state === p.id ? 'active' : ''}`}
                onClick={() => setFilters((f) => ({ ...f, state: p.id }))}
              >
                {p.label}
                {p.count !== undefined && <strong>{p.count}</strong>}
              </button>
            ))}
          </div>

          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-label">Contacted</div>
              <div className="kpi-value">{metrics.contacted}</div>
              <div className="kpi-sub">{metrics.active} active · {metrics.ops_queue ?? metrics.handed_to_ops} ops queue</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Resolved</div>
              <div className="kpi-value">{metrics.resolved}</div>
              <div className="kpi-sub">Median TTR: {metrics.median_ttr_minutes} min</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Rescued %</div>
              <div className="kpi-value emerald">{metrics.rescued_pct}%</div>
              <div className="kpi-sub">
                {metrics.rescued} rescued (reattempt/addr/prepaid)
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Est. RTO Freight Saved</div>
              <div className="kpi-value emerald">
                ₹{metrics.est_freight_saved_low_inr.toLocaleString('en-IN')}–
                {metrics.est_freight_saved_high_inr.toLocaleString('en-IN')}
              </div>
              <div className="kpi-sub">At ₹150–200/RTO (client brief)</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Cost / Rescued (G1)</div>
              <div className={`kpi-value ${metrics.cost_per_rescued_inr <= 10 ? 'emerald' : 'rose'}`}>
                ₹{metrics.cost_per_rescued_inr.toFixed(3)}
              </div>
              <div className="kpi-sub">Ceiling: ₹{metrics.cost_target_inr.toFixed(0)} · Total ₹{metrics.total_cost_inr.toFixed(3)}</div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">RTO / Opt-Out / Safety</div>
              <div className="kpi-value rose">{metrics.rto_confirmed} / {metrics.opted_out}</div>
              <div className="kpi-sub">{metrics.guardrail_blocks} guardrail block(s)</div>
            </div>
          </div>

          <div className="reliability-bar">
            <div className="rel-items">
              <span><strong>TMS Reliability:</strong></span>
              <span>Requests: <strong>{metrics.tms_reliability.total_requests}</strong></span>
              <span>Retries: <strong>{metrics.tms_reliability.retries}</strong></span>
              <span>5xx: <strong>{metrics.tms_reliability.server_errors}</strong></span>
              <span>429s: <strong>{metrics.tms_reliability.rate_limit_hits}</strong></span>
              <span>Reconciliations: <strong style={{ color: 'var(--indigo)' }}>{metrics.tms_reliability.reconciliations}</strong></span>
              <span>Double-Bookings Prevented: <strong style={{ color: 'var(--emerald)' }}>{metrics.tms_reliability.double_bookings_prevented}</strong></span>
            </div>
            <div className="btn-row">
              <input
                className="input"
                style={{ width: 190 }}
                placeholder="Optional TMS API key..."
                value={syncKey}
                onChange={(e) => setSyncKey(e.target.value)}
              />
              <button className="btn btn-primary" disabled={busy} onClick={handleSync}>
                <RefreshCw size={13} />
                Sync Open NDRs
              </button>
              <a className="btn" href="/api/ops/exceptions.csv" download>
                <Download size={13} />
                Export Exceptions CSV
              </a>
            </div>
          </div>
        </>
      )}

      {notice && (
        <div className={`toast ${notice.error ? 'error' : ''}`}>{notice.msg}</div>
      )}

      <div className="console-grid">
        {/* LEFT: Queue */}
        <section className="panel">
          <div className="panel-head">
            <span>NDR Queue ({items.length})</span>
            <button className="btn" style={{ padding: '4px 8px' }} onClick={refreshAll}>
              <RefreshCw size={12} />
            </button>
          </div>
          <div className="filters-box">
            <input
              className="input"
              placeholder="Search AWB, brand, city, name..."
              value={filters.q}
              onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
            />
            <div className="filter-row">
              <select
                className="select"
                value={filters.state}
                onChange={(e) => setFilters((f) => ({ ...f, state: e.target.value }))}
              >
                <option value="all">All states</option>
                <option value="AWAITING_REPLY">Awaiting Reply</option>
                <option value="COLLECTING_DETAILS">Collecting</option>
                <option value="AWAITING_CONFIRMATION">Confirming</option>
                <option value="RESOLVED">Resolved</option>
                <option value="REMINDED">Reminded</option>
                <option value="HANDED_TO_OPS">Handed to Ops</option>
                <option value="HUMAN_TAKEOVER">Human Takeover</option>
                <option value="OPTED_OUT">Opted Out</option>
                <option value="CLOSED_POLITE">Closed Polite</option>
              </select>
              <select
                className="select"
                value={filters.language}
                onChange={(e) => setFilters((f) => ({ ...f, language: e.target.value }))}
              >
                <option value="all">All languages</option>
                <option value="en">English</option>
                <option value="hinglish">Hinglish</option>
                <option value="hi">Hindi (हिन्दी)</option>
                <option value="ta">Tamil (தமிழ்)</option>
              </select>
            </div>
            <select
              className="select"
              value={filters.reason_code}
              onChange={(e) => setFilters((f) => ({ ...f, reason_code: e.target.value }))}
            >
              <option value="all">All failure reasons</option>
              <option value="CUSTOMER_NOT_REACHABLE">Customer Not Reachable</option>
              <option value="ADDRESS_ISSUE">Address Issue</option>
              <option value="FUTURE_DELIVERY_REQUESTED">Future Delivery Requested</option>
              <option value="COD_NOT_READY">COD Not Ready</option>
              <option value="CUSTOMER_REFUSED">Customer Refused</option>
            </select>
          </div>
          <div className="queue-list">
            {items.length === 0 ? (
              <div className="empty-state">
                No conversations yet. Open the <strong>WhatsApp Simulator</strong> tab or click <strong>Sync Open NDRs</strong>.
              </div>
            ) : (
              items.map((c) => (
                <div
                  key={c.id}
                  className={`queue-item ${selectedId === c.id ? 'active' : ''}`}
                  onClick={() => setSelectedId(c.id)}
                >
                  <div className="queue-top">
                    <span className="awb">{c.awb}</span>
                    <span className={`badge ${stateBadgeClass(c.state)}`}>{c.state}</span>
                  </div>
                  <div className="queue-meta">
                    <strong>{c.brand}</strong> · ₹{c.cod_amount} · {c.language.toUpperCase()} · Attempt #{c.attempt_no}
                  </div>
                  <div className="queue-meta">
                    <span>{c.reason_code}</span>
                    {c.outcome_action && <span className="badge emerald">{c.outcome_action}</span>}
                    {c.human_takeover && <span className="badge amber">OPS</span>}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        {/* CENTER: Conversation + X-Ray */}
        <section className="panel">
          <div className="panel-head">
            <div>
              {detail ? (
                <>
                  <span className="awb">{detail.awb}</span> · {detail.brand} ({detail.customer_name}, {detail.customer_phone_masked})
                </>
              ) : (
                'Conversation'
              )}
            </div>
            {detail && (
              <div className="btn-row">
                {onOpenInSimulator && detail.state !== 'RESOLVED' && detail.state !== 'CLOSED_POLITE' && (
                  <button
                    className="btn"
                    disabled={busy}
                    onClick={() => onOpenInSimulator(detail.id)}
                    title="Open this shipment in the WhatsApp Simulator to reply as the customer"
                  >
                    <MessageSquare size={12} />
                    Reply as Customer
                  </button>
                )}
                <button
                  className="btn btn-amber"
                  disabled={busy || detail.opted_out}
                  onClick={handleReminder}
                  title="Enforces 1 reminder max, then hands off to ops"
                >
                  <Bell size={12} />
                  Reminder ({detail.reminder_count}/1)
                </button>
                <button
                  className={`btn ${detail.human_takeover ? 'btn-primary' : ''}`}
                  disabled={busy || detail.opted_out}
                  onClick={handleTakeover}
                >
                  {detail.human_takeover ? <UserCheck size={12} /> : <Hand size={12} />}
                  {detail.human_takeover ? 'Release to AI' : 'Take Over'}
                </button>
              </div>
            )}
          </div>

          {!detail ? (
            <div className="empty-state">Select a conversation to view chat and masked AI X-Ray.</div>
          ) : (
            <>
              <div className="chat-scroll">
                {(detail.state === 'AWAITING_REPLY' || detail.state === 'REMINDED') && (
                  <div className="state-banner info">
                    <span>
                      Waiting on customer reply ({fmtWaitDuration(detail.updated_at)} elapsed) — AI responds automatically once they reply.
                      {detail.state === 'REMINDED' && ' Reminder 1/1 already sent; next sweep hands off to Ops.'}
                    </span>
                    {onOpenInSimulator && (
                      <button
                        className="btn btn-primary"
                        style={{ padding: '4px 10px', fontSize: 11.5 }}
                        onClick={() => onOpenInSimulator(detail.id)}
                      >
                        <MessageSquare size={11} />
                        Reply as Customer
                      </button>
                    )}
                  </div>
                )}
                {detail.state === 'AWAITING_CONFIRMATION' && (
                  <div className="state-banner warn">
                    <span>
                      Proposal sent — waiting for customer confirmation (e.g. &quot;Yes&quot;, &quot;ss&quot;, &quot;Haan sahi hai&quot;) before writing to TMS.
                    </span>
                  </div>
                )}
                {detail.payment_link && (
                  <div className="toast">
                    Payment link issued by TMS: <strong>{detail.payment_link}</strong>
                  </div>
                )}
                {detail.messages.map((m) => (
                  <div key={m.id} className={`bubble-wrap ${m.role}`}>
                    <div className={`bubble ${m.role}`}>{m.text}</div>
                    <div className="bubble-meta">
                      <span>{m.role === 'human_ops' ? 'ops desk' : m.role}</span>
                      <span>{fmtTime(m.created_at)}</span>
                      {m.provider && <span>{m.provider}{m.model ? `/${m.model}` : ''}</span>}
                      {m.latency_ms != null && <span>{m.latency_ms}ms</span>}
                      {m.cost_inr > 0 && <span>₹{m.cost_inr.toFixed(4)}</span>}
                      {m.guardrail_triggered && (
                        <span className="badge rose">
                          <ShieldAlert size={10} /> Guardrail
                        </span>
                      )}
                      {m.masked_prompt_json && (
                        <button
                          className="xray-toggle"
                          onClick={() =>
                            setExpandedXray((prev) => ({ ...prev, [m.id]: !prev[m.id] }))
                          }
                        >
                          <Eye size={11} />
                          {expandedXray[m.id] ? 'Hide' : 'Masked Prompt'}
                        </button>
                      )}
                    </div>
                    {expandedXray[m.id] && m.masked_prompt_json && (
                      <pre className="xray-box">
                        {JSON.stringify(m.masked_prompt_json, null, 2)}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
              <div className="composer">
                <input
                  className="input"
                  placeholder={
                    detail.opted_out
                      ? 'Customer opted out — outbound messaging legally blocked'
                      : 'Send manual reply as Gurugram NDR desk (auto-pauses AI)...'
                  }
                  disabled={detail.opted_out || busy}
                  value={opsText}
                  onChange={(e) => setOpsText(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && handleOpsSend()}
                />
                <button
                  className="btn btn-primary"
                  disabled={detail.opted_out || busy || !opsText.trim()}
                  onClick={handleOpsSend}
                >
                  <Send size={13} />
                  Send
                </button>
              </div>
            </>
          )}
        </section>

        {/* RIGHT: Timeline & Writeback Ledger */}
        <section className="panel">
          <div className="panel-head">
            <span>Timeline & Writeback Ledger</span>
          </div>
          {!detail ? (
            <div className="empty-state">Select a shipment to inspect events and idempotency proofs.</div>
          ) : (
            <div className="timeline-scroll">
              {detail.writeback_ledger.length > 0 && (
                <div>
                  <div className="kpi-label" style={{ marginBottom: 6 }}>
                    Writeback Ledger ({detail.writeback_ledger.length})
                  </div>
                  {detail.writeback_ledger.map((l) => (
                    <div key={l.idempotency_key} className="ledger-card" style={{ marginBottom: 6 }}>
                      <div className="queue-top">
                        <strong>{l.action}</strong>
                        <span className={`badge ${l.reconciled ? 'indigo' : l.status === 'COMMITTED' ? 'emerald' : 'rose'}`}>
                          {l.status}
                        </span>
                      </div>
                      <div className="tl-time" style={{ wordBreak: 'break-all', marginTop: 3 }}>
                        Key: {l.idempotency_key}
                      </div>
                      <div className="tl-time" style={{ marginTop: 2 }}>
                        HTTP {l.http_status ?? '—'} · Attempts: {l.attempts} · Reconciled: {l.reconciled ? 'Yes' : 'No'}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <div className="kpi-label">Shipment Timeline ({detail.timeline_events.length})</div>
              {detail.timeline_events.map((ev) => (
                <div key={ev.id} className="tl-event">
                  <div className="tl-top">
                    <span className="badge slate">{ev.event_type}</span>
                    <span className="tl-time">{fmtTime(ev.created_at)}</span>
                  </div>
                  <div className="tl-summary">{ev.summary}</div>
                  {ev.details_json && (
                    <>
                      <button
                        className="xray-toggle"
                        style={{ marginTop: 4 }}
                        onClick={() =>
                          setExpandedEvent((prev) => ({ ...prev, [ev.id]: !prev[ev.id] }))
                        }
                      >
                        <Eye size={10} />
                        {expandedEvent[ev.id] ? 'Hide details' : 'Inspect JSON'}
                      </button>
                      {expandedEvent[ev.id] && (
                        <pre className="xray-box">{JSON.stringify(ev.details_json, null, 2)}</pre>
                      )}
                    </>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </>
  );
}
