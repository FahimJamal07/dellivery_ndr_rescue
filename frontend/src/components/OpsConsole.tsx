import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import {
  Activity,
  ArrowDown,
  BadgeCheck,
  BarChart3,
  Bell,
  CheckCheck,
  Clock,
  Download,
  Eye,
  Hand,
  Lock,
  MessageCircle,
  Mic,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Smile,
  UserCheck,
  X,
} from 'lucide-react';
import { api } from '../api';
import { pickEasterEgg } from '../easterEggs';
import type { EasterEggKey } from '../easterEggs';
import { BrandMark } from './BrandMark';
import {
  displayCustomerName,
  eventFlowTone,
  fmtTime,
  fmtUptime,
  fmtWaitDuration,
  labelAction,
  labelEvent,
  labelLanguage,
  labelReason,
  labelState,
  stateBadgeClass,
} from '../format';
import type { FlowTone } from '../format';
import type { ConversationDetail, ConversationSummary, OpsMetrics } from '../types';

function flowDotVar(tone: FlowTone): string {
  if (tone === 'emerald') return 'var(--flow-emerald-dot)';
  if (tone === 'amber') return 'var(--flow-amber-dot)';
  if (tone === 'rose') return 'var(--flow-rose-dot)';
  if (tone === 'sky') return 'var(--flow-sky)';
  if (tone === 'indigo') return 'var(--flow-indigo)';
  if (tone === 'teal') return 'var(--flow-teal)';
  return '#94a3b8';
}

interface Props {
  isActive?: boolean;
  opsDeskName?: string;
  focusConvId?: string | null;
  onFocusConsumed?: () => void;
  onOpenInSimulator?: (convId: string) => void;
}

interface AuditPayload {
  title: string;
  subtitle?: string;
  meta?: { label: string; value: string }[];
  json: Record<string, unknown>;
}

export function OpsConsole({
  isActive = true,
  opsDeskName = 'Gurugram NDR Desk',
  focusConvId,
  onFocusConsumed,
  onOpenInSimulator,
}: Props) {
  const [metrics, setMetrics] = useState<OpsMetrics | null>(null);
  const [items, setItems] = useState<ConversationSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedIdRef = useRef<string | null>(null);
  selectedIdRef.current = selectedId;

  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [audit, setAudit] = useState<AuditPayload | null>(null);
  const [openDrawer, setOpenDrawer] = useState<'none' | 'analytics' | 'system'>('none');

  const [opsText, setOpsText] = useState('');
  const [syncKey, setSyncKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState<{ msg: string; error?: boolean } | null>(null);
  const [showJumpLatest, setShowJumpLatest] = useState(false);
  const [easterEgg, setEasterEgg] = useState<string | null>(null);
  const easterCountRef = useRef<Partial<Record<EasterEggKey, number>>>({});
  const easterTimerRef = useRef<number | null>(null);
  const chatScrollRef = useRef<HTMLDivElement | null>(null);
  const prevDetailIdRef = useRef<string | null>(null);
  const prevMsgCountRef = useRef<number>(0);
  const nearBottomRef = useRef(true);

  const [filters, setFilters] = useState({
    q: '',
    state: 'all',
    reason_code: 'all',
    language: 'all',
  });

  const loadDetail = useCallback(async (id: string) => {
    try {
      const d = await api.getConversation(id);
      setDetail(d);
    } catch {
      setDetail(null);
    }
  }, []);

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    try {
      const [m, list] = await Promise.all([api.getMetrics(), api.listConversations(filters)]);
      setMetrics(m);
      setItems(list.items);

      let nextId = selectedIdRef.current;
      if (focusConvId) {
        nextId = focusConvId;
        setSelectedId(focusConvId);
        onFocusConsumed?.();
      } else if (!nextId && list.items.length > 0) {
        nextId = list.items[0].id;
        setSelectedId(nextId);
      } else if (nextId) {
        await loadDetail(nextId);
      }
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Failed to load data', error: true });
    } finally {
      setRefreshing(false);
    }
  }, [filters, focusConvId, loadDetail, onFocusConsumed]);

  useEffect(() => {
    if (!isActive) return;
    refreshAll();
    const timer = setInterval(refreshAll, 5000);
    return () => clearInterval(timer);
  }, [isActive, refreshAll]);

  // Single fetch when user selects a different conversation
  useEffect(() => {
    if (isActive && selectedId) {
      loadDetail(selectedId);
    }
  }, [isActive, selectedId, loadDetail]);

  useEffect(
    () => () => {
      if (easterTimerRef.current !== null) window.clearTimeout(easterTimerRef.current);
    },
    [],
  );

  const triggerEasterEgg = useCallback((key: EasterEggKey) => {
    const count = easterCountRef.current[key] ?? 0;
    easterCountRef.current[key] = count + 1;
    setEasterEgg(pickEasterEgg(key, count));
    if (easterTimerRef.current !== null) window.clearTimeout(easterTimerRef.current);
    easterTimerRef.current = window.setTimeout(() => setEasterEgg(null), 3800);
  }, []);

  // Allow Escape key to close the Audit Inspector drawer
  useEffect(() => {
    if (!audit) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAudit(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [audit]);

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
        msg: `TMS sync complete: fetched ${res.fetched}, added ${res.created}, skipped ${res.skipped_existing} existing.`,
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
            ? 'Sent single reminder (1 of 1 max).'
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
            ? `Reminder sweep: ${res.reminded} reminded, ${res.handed_to_ops} handed to ops (checked ${res.checked}).`
            : `Checked ${res.checked} open thread(s): all still within the ${Math.round(res.sla_seconds / 60)}m SLA.`,
      });
      await refreshAll();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Sweep failed', error: true });
    } finally {
      setBusy(false);
    }
  };

  const handleRetryWrites = async () => {
    setBusy(true);
    setNotice(null);
    try {
      const res = await api.retryFailedWritebacks();
      setNotice({
        msg:
          res.checked === 0
            ? 'No failed or pending TMS write-backs to replay.'
            : `Outbox replay: ${res.committed} committed, ${res.reconciled} reconciled, ${res.still_failed} still failed, ${res.skipped_validation} validation-skipped (checked ${res.checked}).`,
        error: res.still_failed > 0 && res.committed + res.reconciled === 0,
      });
      await refreshAll();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Retry failed', error: true });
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

  const handleChatScroll = useCallback(() => {
    const el = chatScrollRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = dist <= 120;
    nearBottomRef.current = nearBottom;
    setShowJumpLatest(!nearBottom);
  }, []);

  const scrollChatToBottom = useCallback((behavior: ScrollBehavior = 'smooth') => {
    const el = chatScrollRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior });
    nearBottomRef.current = true;
    setShowJumpLatest(false);
  }, []);

  useEffect(() => {
    const el = chatScrollRef.current;
    if (!el || !detail) return;
    const switched = prevDetailIdRef.current !== detail.id;
    const newMsg = detail.messages.length > prevMsgCountRef.current;
    prevDetailIdRef.current = detail.id;
    prevMsgCountRef.current = detail.messages.length;
    if (switched) {
      el.scrollTo({ top: el.scrollHeight, behavior: 'auto' });
      nearBottomRef.current = true;
      setShowJumpLatest(false);
    } else if (newMsg && nearBottomRef.current) {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
      setShowJumpLatest(false);
    } else if (newMsg) {
      setShowJumpLatest(true);
    }
  }, [detail]);

  const byState = metrics?.by_state ?? {};
  const waitingCount = (byState.AWAITING_REPLY ?? 0) + (byState.COLLECTING_DETAILS ?? 0);
  const activePillCount =
    (byState.AWAITING_REPLY ?? 0) +
    (byState.COLLECTING_DETAILS ?? 0) +
    (byState.AWAITING_CONFIRMATION ?? 0) +
    (byState.REMINDED ?? 0);

  const pipelineTabs = useMemo(
    () => [
      { id: 'all', label: 'All', count: metrics?.contacted ?? 0 },
      { id: 'ACTIVE', label: 'Active', count: activePillCount },
      { id: 'AWAITING_REPLY', label: 'Waiting', count: byState.AWAITING_REPLY ?? 0 },
      { id: 'COLLECTING_DETAILS', label: 'Collecting', count: byState.COLLECTING_DETAILS ?? 0 },
      { id: 'AWAITING_CONFIRMATION', label: 'Confirming', count: byState.AWAITING_CONFIRMATION ?? 0 },
      { id: 'RESOLVED', label: 'Resolved', count: metrics?.resolved ?? 0 },
      { id: 'REMINDED', label: 'Reminded', count: byState.REMINDED ?? 0 },
      { id: 'HUMAN_TAKEOVER', label: 'Takeover', count: metrics?.human_takeover ?? 0 },
      { id: 'HANDED_TO_OPS', label: 'Ops Queue', count: metrics?.handed_to_ops ?? 0 },
      { id: 'OPTED_OUT', label: 'Opted Out', count: metrics?.opted_out ?? 0 },
    ],
    [activePillCount, byState, metrics]
  );

  const isDetailTerminal =
    detail?.state === 'RESOLVED' ||
    detail?.state === 'CLOSED_POLITE' ||
    detail?.opted_out === true;

  const canReplyInDemo =
    Boolean(onOpenInSimulator && detail) &&
    detail?.state !== 'RESOLVED' &&
    detail?.state !== 'CLOSED_POLITE';

  const langTotal = useMemo(
    () => Object.values(metrics?.by_language ?? {}).reduce((a, b) => a + b, 0),
    [metrics]
  );

  return (
    <div className="ops-root">
      {/* Row 1: Unified hairline-divided KPI Strip */}
      {metrics && (
        <div className="ops-kpi-strip">
          <div className="ops-kpi-cell">
            <div className="ops-kpi-label">Contacted</div>
            <div className="ops-kpi-main">
              <span className="ops-kpi-val tabular">{metrics.contacted}</span>
              <span className="ops-kpi-sub tabular">{waitingCount} active · {metrics.ops_queue ?? 0} ops</span>
            </div>
          </div>
          <div className="ops-kpi-cell">
            <div className="ops-kpi-label">Rescued</div>
            <div className="ops-kpi-main">
              <span className="ops-kpi-val emerald tabular">{metrics.rescued_pct}%</span>
              <span className="ops-kpi-sub tabular">{metrics.rescued} saved · {metrics.rto_confirmed} RTO · {metrics.opted_out} opt-out</span>
            </div>
          </div>
          <div className="ops-kpi-cell">
            <div className="ops-kpi-label">Est. Freight Saved</div>
            <div className="ops-kpi-main">
              <span className="ops-kpi-val tabular">
                ₹{metrics.est_freight_saved_low_inr.toLocaleString('en-IN')}–{metrics.est_freight_saved_high_inr.toLocaleString('en-IN')}
              </span>
              <span className="ops-kpi-sub tabular">Median {metrics.median_ttr_minutes}m</span>
            </div>
          </div>
          <div className="ops-kpi-cell">
            <div className="ops-kpi-label">Cost / Rescued</div>
            <div className="ops-kpi-main">
              <span className={`ops-kpi-val tabular ${metrics.cost_per_rescued_inr <= 10 ? 'emerald' : 'rose'}`}>
                ₹{metrics.cost_per_rescued_inr.toFixed(3)}
              </span>
              <span className="ops-kpi-sub tabular">&lt; ₹10 target · {metrics.guardrail_blocks} blocked</span>
            </div>
          </div>
        </div>
      )}

      {/* Row 2: Slim Pipeline Filter Pills + Progressive Disclosure Toggles */}
      <div className="ops-toolbar">
        <div className="pipeline-pills" role="tablist" aria-label="Filter by status">
          {pipelineTabs.map((p) => (
            <button
              key={p.id}
              role="tab"
              aria-selected={filters.state === p.id}
              className={`pipe-pill ${filters.state === p.id ? 'active' : ''}`}
              onClick={() => setFilters((f) => ({ ...f, state: p.id }))}
            >
              {p.label}
              <span className="pipe-count">{p.count}</span>
            </button>
          ))}
        </div>

        <div className="btn-row" style={{ flexWrap: 'nowrap' }}>
          <button
            className={`btn btn-sm ${openDrawer === 'analytics' ? 'btn-dark' : ''}`}
            onClick={() => setOpenDrawer((d) => (d === 'analytics' ? 'none' : 'analytics'))}
          >
            <BarChart3 size={13} />
            Analytics
          </button>
          <button
            className={`btn btn-sm ${openDrawer === 'system' ? 'btn-dark' : ''}`}
            onClick={() => setOpenDrawer((d) => (d === 'system' ? 'none' : 'system'))}
          >
            <Activity size={13} />
            System &amp; Sync
          </button>
          <a className="btn btn-sm" href="/api/ops/exceptions.csv" download>
            <Download size={13} />
            CSV
          </a>
          <button
            className="btn btn-sm"
            onClick={refreshAll}
            disabled={refreshing}
            aria-label="Refresh conversations"
            title="Refresh now (auto-refreshes every 5s)"
          >
            <RefreshCw size={13} className={refreshing ? 'spin' : ''} />
          </button>
        </div>
      </div>

      {/* Collapsible Analytics Panel (ALL brands shown — zero truncation!) */}
      {openDrawer === 'analytics' && metrics && (
        <div className="ops-drawer-panel">
          <div className="breakdown-grid">
            <div className="breakdown-card">
              <div className="field-label">Rescue Rate by Brand ({Object.keys(metrics.by_brand).length} brands)</div>
              <div className="breakdown-list">
                {Object.entries(metrics.by_brand)
                  .sort((a, b) => b[1].total - a[1].total)
                  .map(([brand, stats]) => {
                    const pct = stats.total ? Math.round((stats.rescued / stats.total) * 100) : 0;
                    return (
                      <div key={brand} className="breakdown-row">
                        <span className="breakdown-name">{brand}</span>
                        <div className="breakdown-bar">
                          <div className="breakdown-fill emerald" style={{ width: `${pct}%` }} />
                        </div>
                        <span className="breakdown-val">
                          {stats.rescued}/{stats.total} ({pct}%) · {stats.rto} RTO
                        </span>
                      </div>
                    );
                  })}
              </div>
            </div>

            <div className="breakdown-card">
              <div className="field-label">Language / Script Mix ({langTotal} total)</div>
              <div className="breakdown-list">
                {Object.entries(metrics.by_language)
                  .sort((a, b) => b[1] - a[1])
                  .map(([lang, count]) => {
                    const pct = langTotal ? (count / langTotal) * 100 : 0;
                    return (
                      <div key={lang} className="breakdown-row">
                        <span className="breakdown-name">{labelLanguage(lang)}</span>
                        <div className="breakdown-bar">
                          <div className="breakdown-fill indigo" style={{ width: `${pct}%` }} />
                        </div>
                        <span className="breakdown-val">
                          {count} ({pct.toFixed(0)}%)
                        </span>
                      </div>
                    );
                  })}
              </div>
            </div>

            <div className="breakdown-card">
              <div className="field-label">Failure Reasons</div>
              <div className="breakdown-list">
                {Object.entries(metrics.by_reason)
                  .sort((a, b) => b[1] - a[1])
                  .map(([reason, count]) => {
                    const pct = metrics.contacted ? (count / metrics.contacted) * 100 : 0;
                    return (
                      <div key={reason} className="breakdown-row">
                        <span className="breakdown-name">{labelReason(reason)}</span>
                        <div className="breakdown-bar">
                          <div className="breakdown-fill slate" style={{ width: `${pct}%` }} />
                        </div>
                        <span className="breakdown-val">
                          {count} ({pct.toFixed(0)}%)
                        </span>
                      </div>
                    );
                  })}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Collapsible System Health & TMS Sync Panel */}
      {openDrawer === 'system' && metrics && (
        <div className="ops-drawer-panel sys-panel">
          <div className="rel-items">
            <span>
              <strong>TMS Reliability:</strong>
            </span>
            <span>Requests: <strong>{metrics.tms_reliability.total_requests}</strong></span>
            <span>Retries: <strong>{metrics.tms_reliability.retries}</strong></span>
            <span>5xx: <strong>{metrics.tms_reliability.server_errors}</strong></span>
            <span>429s: <strong>{metrics.tms_reliability.rate_limit_hits}</strong></span>
            <span>Reconciled: <strong style={{ color: 'var(--indigo)' }}>{metrics.tms_reliability.reconciliations}</strong></span>
            <span>Double-bookings prevented: <strong style={{ color: 'var(--emerald)' }}>{metrics.tms_reliability.double_bookings_prevented}</strong></span>
            {metrics.background_status && (
              <>
                <span>Uptime: <strong>{fmtUptime(metrics.background_status.uptime_seconds)}</strong></span>
                <span>Webhooks: <strong>{metrics.background_status.total_webhook_events}</strong></span>
              </>
            )}
          </div>
          <div className="sys-actions">
            <label htmlFor="ops-sync-key" className="sr-only">TMS API key for sync</label>
            <input
              id="ops-sync-key"
              name="ops_sync_key"
              type="password"
              autoComplete="off"
              className="input"
              style={{ width: 200 }}
              placeholder="Optional TMS API key..."
              value={syncKey}
              onChange={(e) => setSyncKey(e.target.value)}
            />
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={handleSync}>
              <RefreshCw size={12} />
              Sync Open NDRs
            </button>
            <button
              className="btn btn-sm"
              disabled={busy}
              onClick={handleSweep}
              title="Check idle threads against 2-hour reminder SLA"
            >
              <Clock size={12} />
              Run Reminder Sweep
            </button>
            <button
              className="btn btn-sm btn-amber"
              disabled={busy}
              onClick={handleRetryWrites}
              title="Safely replay transient FAILED/PENDING writebacks with identical Idempotency-Keys"
            >
              <RefreshCw size={12} />
              Retry Failed Writes
            </button>
          </div>
        </div>
      )}

      {notice && (
        <div className={`toast ${notice.error ? 'error' : ''}`}>
          <span>{notice.msg}</span>
          <button
            className="toast-close"
            aria-label="Dismiss notice"
            onClick={() => setNotice(null)}
          >
            <X size={13} />
          </button>
        </div>
      )}

      {/* Row 3: Clean 3-Column Workbench (IMMEDIATELY above the fold on 1280×720!) */}
      <div className="console-grid">
        {/* LEFT: Queue */}
        <section className="panel" aria-label="NDR Queue">
          <div className="panel-head">
            <span>Queue ({items.length})</span>
            <span className="tl-time">Auto-sync 5s</span>
          </div>
          <div className="filters-box">
            <label htmlFor="ops-search" className="sr-only">Search queue</label>
            <input
              id="ops-search"
              name="ops_search"
              className="input"
              placeholder="Search AWB, brand, city..."
              value={filters.q}
              onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
            />
            <div className="filter-row">
              <div>
                <label htmlFor="ops-filter-lang" className="sr-only">Filter by language</label>
                <select
                  id="ops-filter-lang"
                  name="ops_filter_lang"
                  className="select"
                  value={filters.language}
                  onChange={(e) => setFilters((f) => ({ ...f, language: e.target.value }))}
                >
                  <option value="all">All languages</option>
                  <option value="en">English</option>
                  <option value="hinglish">Hinglish</option>
                  <option value="hi">Hindi</option>
                  <option value="ta">Tamil</option>
                </select>
              </div>
              <div>
                <label htmlFor="ops-filter-reason" className="sr-only">Filter by failure reason</label>
                <select
                  id="ops-filter-reason"
                  name="ops_filter_reason"
                  className="select"
                  value={filters.reason_code}
                  onChange={(e) => setFilters((f) => ({ ...f, reason_code: e.target.value }))}
                >
                  <option value="all">All reasons</option>
                  <option value="CUSTOMER_NOT_REACHABLE">Not reachable</option>
                  <option value="ADDRESS_ISSUE">Address issue</option>
                  <option value="FUTURE_DELIVERY_REQUESTED">Future delivery</option>
                  <option value="COD_NOT_READY">Cash not ready</option>
                  <option value="CUSTOMER_REFUSED">Refused</option>
                </select>
              </div>
            </div>
          </div>
          <div className="queue-list">
            {items.length === 0 ? (
              <div className="empty-state">
                No conversations match. Open <strong>Live Demo</strong> or sync open NDRs from{' '}
                <strong>System &amp; Sync</strong>.
              </div>
            ) : (
              items.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`queue-item ${selectedId === c.id ? 'active' : ''}`}
                  onClick={() => setSelectedId(c.id)}
                >
                  <div className="queue-top">
                    <span className="awb">{c.awb}</span>
                    <span className="status-chip">
                      <span className={`dot ${stateBadgeClass(c.state)}`} />
                      {labelState(c.state)}
                    </span>
                  </div>
                  <div className="queue-meta tabular">
                    <strong>{c.brand}</strong> · ₹{c.cod_amount} · {labelLanguage(c.language)} · #{c.attempt_no}
                  </div>
                  <div className="queue-meta">
                    <span>{labelReason(c.reason_code)}</span>
                    {c.outcome_action && <span className="tag-inline emerald">{labelAction(c.outcome_action)}</span>}
                    {c.is_local_demo && <span className="tag-inline amber">Local</span>}
                    {c.human_takeover && <span className="tag-inline amber">Ops</span>}
                  </div>
                </button>
              ))
            )}
          </div>
        </section>

        {/* CENTER: Modern WhatsApp Web Conversation */}
        <section className="panel ops-chat-panel" aria-label="Conversation view">
          <div className="panel-head chat-head-row ops-wa-head">
            <div className="chat-head-info">
              {detail ? (
                <div className="ops-wa-profile">
                  <div className="wa-avatar-ring" style={{ width: 32, height: 32 }}>
                    <BrandMark variant="channel" size={32} />
                  </div>
                  <div style={{ minWidth: 0 }}>
                    <div className="ops-wa-title">
                      <span className="awb">{detail.awb}</span>
                      <BadgeCheck size={13} className="wa-verified-icon" aria-label="Verified business" />
                    </div>
                    <div className="ops-wa-sub">
                      {detail.brand} · {displayCustomerName(detail.customer_name)} ({detail.customer_phone_masked})
                    </div>
                  </div>
                </div>
              ) : (
                'Conversation'
              )}
            </div>
            {detail && !isDetailTerminal && (
              <div className="btn-row" style={{ flexWrap: 'nowrap' }}>
                <button
                  className="btn btn-sm btn-amber"
                  disabled={busy}
                  onClick={handleReminder}
                  title="Sends max 1 reminder, then hands off to ops desk"
                >
                  <Bell size={12} />
                  Remind ({detail.reminder_count}/1)
                </button>
                <button
                  className={`btn btn-sm ${detail.human_takeover ? 'btn-primary' : ''}`}
                  disabled={busy}
                  onClick={handleTakeover}
                >
                  {detail.human_takeover ? <UserCheck size={12} /> : <Hand size={12} />}
                  {detail.human_takeover ? 'Release AI' : 'Take Over'}
                </button>
              </div>
            )}
            {detail && isDetailTerminal && (
              <span className="status-chip">
                <span className={`dot ${stateBadgeClass(detail.state)}`} />
                {labelState(detail.state)}
              </span>
            )}
          </div>

          {!detail ? (
            <div className="empty-state">Select a shipment from the queue to inspect its thread.</div>
          ) : (
            <>
              <div className="wa-chat-scroll-wrap">
              <div
                className="chat-scroll wa-subtle-bg ops-chat-scroll"
                ref={chatScrollRef}
                onScroll={handleChatScroll}
              >
                <div className="wa-date-pill">Today</div>
                <div className="wa-encrypt-pill">
                  <Lock size={11} />
                  <span>
                    Official WhatsApp Business thread · customer PII scrubbed before AI calls.
                  </span>
                </div>

                {(detail.state === 'AWAITING_REPLY' || detail.state === 'REMINDED') && (
                  <div className="state-banner info">
                    <span>
                      Waiting on customer ({fmtWaitDuration(detail.updated_at)} elapsed).
                      {detail.state === 'REMINDED' && ' Reminder 1/1 sent.'}
                    </span>
                    {canReplyInDemo && (
                      <button
                        className="btn btn-primary btn-sm"
                        onClick={() => onOpenInSimulator?.(detail.id)}
                      >
                        <MessageCircle size={12} />
                        Reply as Customer
                      </button>
                    )}
                  </div>
                )}

                {detail.state === 'COLLECTING_DETAILS' && canReplyInDemo && (
                  <div className="state-banner info">
                    <span>Collecting missing details from customer.</span>
                    <button
                      className="btn btn-primary btn-sm"
                      onClick={() => onOpenInSimulator?.(detail.id)}
                    >
                      <MessageCircle size={12} />
                      Continue in Demo
                    </button>
                  </div>
                )}

                {detail.state === 'AWAITING_CONFIRMATION' && (
                  <div className="state-banner warn">
                    <span>Waiting for customer confirmation before writing to TMS.</span>
                    {canReplyInDemo && (
                      <button
                        className="btn btn-sm"
                        onClick={() => onOpenInSimulator?.(detail.id)}
                      >
                        Confirm in Demo
                      </button>
                    )}
                  </div>
                )}

                {detail.payment_link && (
                  <div className="state-banner">
                    Payment link issued: <strong>{detail.payment_link}</strong>
                  </div>
                )}

                {detail.messages.map((m, i) => {
                  const isCust = m.role === 'customer';
                  const isOps = m.role === 'human_ops';
                  const prev = detail.messages[i - 1];
                  const isFirstInGroup = !prev || prev.role !== m.role;
                  return (
                    <div
                      key={m.id}
                      className={`bubble-wrap ${m.role} ${isFirstInGroup ? 'new-group' : ''}`}
                    >
                      <div
                        className={`bubble ${isCust ? 'customer' : isOps ? 'human_ops' : 'agent'} ${isFirstInGroup ? 'has-tail' : ''}`}
                      >
                        {isOps && <div className="wa-ops-tag">{opsDeskName}</div>}
                        <span className="wa-text">{m.text}</span>
                        <span className={`wa-text-spacer ${isCust ? 'out' : ''}`} aria-hidden="true" />
                        <span className="wa-meta">
                          <span>{fmtTime(m.created_at)}</span>
                          {isCust && (
                            <span className="wa-ticks" aria-label="Read">
                              <CheckCheck size={13} />
                            </span>
                          )}
                        </span>
                      </div>
                      <div className="bubble-meta">
                        <span>{isCust ? 'Customer' : isOps ? 'Ops desk' : m.provider === 'gemini' ? 'AI agent' : 'Template'}</span>
                        {m.guardrail_triggered && (
                          <span className="status-chip">
                            <span className="dot rose" />
                            <ShieldAlert size={10} /> Guardrail
                          </span>
                        )}
                        {m.masked_prompt_json && (
                          <button
                            className="xray-toggle"
                            onClick={() =>
                              setAudit({
                                title: 'Masked Prompt Audit',
                                subtitle: `${detail.awb} · ${m.provider ?? 'template'} / ${m.model ?? '—'}`,
                                meta: [
                                  { label: 'Latency', value: m.latency_ms != null ? `${m.latency_ms} ms` : '—' },
                                  { label: 'Tokens', value: `${m.tokens_in} in / ${m.tokens_out} out` },
                                  { label: 'Cost', value: `₹${m.cost_inr.toFixed(4)}` },
                                ],
                                json: m.masked_prompt_json!,
                              })
                            }
                          >
                            <Eye size={11} />
                            Audit Prompt
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
              {easterEgg && (
                <button
                  type="button"
                  className="wa-easter-toast"
                  role="status"
                  aria-live="polite"
                  onClick={() => setEasterEgg(null)}
                >
                  {easterEgg}
                </button>
              )}
              {showJumpLatest && (
                <button
                  type="button"
                  className="wa-jump-latest"
                  aria-label="Scroll to latest messages"
                  title="Jump to latest"
                  onClick={() => scrollChatToBottom('smooth')}
                >
                  <ArrowDown size={16} strokeWidth={2.2} />
                </button>
              )}
              </div>

              {isDetailTerminal ? (
                <div className="terminal-footer">
                  <ShieldCheck size={14} />
                  <span>
                    {detail.opted_out
                      ? 'Customer opted out (STOP) — outbound messaging is legally blocked.'
                      : detail.state === 'RESOLVED'
                        ? detail.is_local_demo
                          ? `Resolved (${labelAction(detail.outcome_action || '')}) locally — simulated TMS, no live write-back.`
                          : `Resolved (${labelAction(detail.outcome_action || '')}) and committed synchronously to TMS.`
                        : 'Conversation closed politely — no TMS write-back.'}
                  </span>
                </div>
              ) : (
                <div className="wa-composer">
                  <div className="wa-composer-pill">
                    <button
                      type="button"
                      className="wa-composer-icon"
                      aria-label="Emoji"
                      title="Emoji"
                      onClick={() => triggerEasterEgg('emoji')}
                    >
                      <Smile size={17} strokeWidth={1.8} />
                    </button>
                    <button
                      type="button"
                      className="wa-composer-icon"
                      aria-label="Attach image"
                      title="Attach image"
                      onClick={() => triggerEasterEgg('attach')}
                    >
                      <Plus size={17} strokeWidth={1.9} />
                    </button>
                    <label htmlFor="ops-reply-input" className="sr-only">Manual ops reply</label>
                    <input
                      id="ops-reply-input"
                      name="ops_reply_input"
                      className="wa-input"
                      placeholder={`Reply manually as ${opsDeskName} (auto-pauses AI)...`}
                      disabled={busy}
                      value={opsText}
                      onChange={(e) => setOpsText(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleOpsSend()}
                    />
                  </div>
                  <button
                    type="button"
                    className={`wa-send-btn ${!opsText.trim() ? 'mic-idle' : ''}`}
                    aria-label={opsText.trim() ? 'Send ops reply' : 'Voice note'}
                    title={opsText.trim() ? 'Send ops reply' : 'Voice note'}
                    disabled={busy}
                    onClick={() => (opsText.trim() ? handleOpsSend() : triggerEasterEgg('mic'))}
                  >
                    {opsText.trim() ? <Send size={15} /> : <Mic size={16} />}
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        {/* RIGHT: Clean Shipment Timeline & Write-Back Ledger */}
        <section className="panel" aria-label="Shipment timeline and ledger">
          <div className="panel-head">
            <span>Timeline &amp; Ledger</span>
            <div className="btn-row" style={{ gap: 6, flexWrap: 'nowrap' }}>
              {detail?.is_local_demo && (
                <span className="badge amber" title="Simulated from pilot_pack; no live TMS write-back">
                  Simulated TMS
                </span>
              )}
              {detail && <span className="tl-time">{detail.timeline_events.length} events</span>}
            </div>
          </div>
          {!detail ? (
            <div className="empty-state">Select a shipment to inspect events and write-back proof.</div>
          ) : (
            <div className="timeline-scroll">
              {detail.writeback_ledger.length > 0 && (
                <div className="tl-section">
                  <div className="field-label">TMS Write-Back Proof</div>
                  {detail.writeback_ledger.map((l) => (
                    <div
                      key={l.idempotency_key}
                      className={`ledger-card ${
                        detail.is_local_demo
                          ? 'simulated'
                          : l.reconciled
                            ? 'reconciled'
                            : l.status !== 'COMMITTED'
                              ? 'failed'
                              : ''
                      }`}
                    >
                      <div className="queue-top">
                        <strong>{labelAction(l.action)}</strong>
                        <span className="status-chip">
                          <span
                            className={`dot ${
                              detail.is_local_demo
                                ? 'amber'
                                : l.reconciled
                                  ? 'indigo'
                                  : l.status === 'COMMITTED'
                                    ? 'emerald'
                                    : 'rose'
                            }`}
                          />
                          {detail.is_local_demo
                            ? 'Simulated'
                            : l.reconciled
                              ? 'Reconciled'
                              : l.status === 'COMMITTED'
                                ? 'Committed'
                                : l.status}
                        </span>
                      </div>
                      <div className="tl-time" style={{ marginTop: 3 }}>
                        HTTP {l.http_status ?? '—'} · {l.attempts} attempt(s)
                      </div>
                      <button
                        className="xray-toggle"
                        style={{ marginTop: 5 }}
                        onClick={() =>
                          setAudit({
                            title: 'TMS Write-Back Ledger Entry',
                            subtitle: `${detail.awb} · ${labelAction(l.action)}`,
                            meta: [
                              { label: 'Status', value: l.status },
                              { label: 'HTTP', value: String(l.http_status ?? '—') },
                              { label: 'Attempts', value: String(l.attempts) },
                              { label: 'Reconciled', value: l.reconciled ? 'Yes' : 'No' },
                            ],
                            json: {
                              idempotency_key: l.idempotency_key,
                              payload: l.payload_json,
                              last_error: l.last_error,
                              updated_at: l.updated_at,
                            },
                          })
                        }
                      >
                        <Eye size={11} />
                        Inspect Ledger Key
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="tl-section">
                <div className="field-label">Event History</div>
                <div className="tl-rail">
                  {detail.timeline_events.map((ev, idx) => {
                    const tone = eventFlowTone(ev.event_type);
                    const nextEv = detail.timeline_events[idx + 1];
                    const nextTone = nextEv ? eventFlowTone(nextEv.event_type) : tone;
                    const isLatest = idx === detail.timeline_events.length - 1;
                    return (
                      <div
                        key={ev.id}
                        className={`tl-event tone-${tone} ${isLatest ? 'is-latest' : ''}`}
                        style={{ '--rail-next': flowDotVar(nextTone) } as CSSProperties}
                      >
                        <span className="tl-node" aria-hidden="true" />
                        <div className="tl-card">
                          <div className="tl-top">
                            <span className="tl-ev-title">{labelEvent(ev.event_type)}</span>
                            <span className="tl-time tabular">{fmtTime(ev.created_at)}</span>
                          </div>
                          <div className="tl-summary">{ev.summary}</div>
                          {ev.details_json && (
                            <button
                              className="xray-toggle"
                              style={{ marginTop: 3 }}
                              onClick={() =>
                                setAudit({
                                  title: labelEvent(ev.event_type),
                                  subtitle: `${detail.awb} · ${fmtTime(ev.created_at)}`,
                                  json: ev.details_json!,
                                })
                              }
                            >
                              <Eye size={10} />
                              JSON
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </section>
      </div>

      {/* Wide Slide-Over Audit Inspector Drawer (no clipped inline JSON!) */}
      {audit && (
        <div
          className="drawer-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={audit.title}
          onClick={() => setAudit(null)}
        >
          <div className="drawer-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <div>
                <div className="drawer-title">{audit.title}</div>
                {audit.subtitle && <div className="tl-time">{audit.subtitle}</div>}
              </div>
              <button className="btn btn-sm" onClick={() => setAudit(null)} aria-label="Close inspector">
                <X size={14} />
                Close
              </button>
            </div>
            {audit.meta && (
              <div className="drawer-meta-grid">
                {audit.meta.map((m) => (
                  <div key={m.label} className="drawer-meta-item">
                    <span className="tl-time">{m.label}</span>
                    <strong>{m.value}</strong>
                  </div>
                ))}
              </div>
            )}
            <pre className="drawer-json">{JSON.stringify(audit.json, null, 2)}</pre>
          </div>
        </div>
      )}
    </div>
  );
}
