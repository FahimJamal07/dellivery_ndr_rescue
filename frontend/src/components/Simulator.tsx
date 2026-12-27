import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import {
  AlertTriangle,
  ArrowDown,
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
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  Smile,
  Sparkles,
  Video,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { OfflineOrigin } from '../App';
import { pickEasterEgg } from '../easterEggs';
import type { EasterEggKey } from '../easterEggs';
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
import type { ChatMessage, ConversationDetail, TmsHealthStatus } from '../types';

interface Props {
  isActive?: boolean;
  opsDeskName?: string;
  defaultTmsConfigured: boolean;
  onInspectInOps: (convId: string) => void;
  externalConvId?: string | null;
  onExternalConvConsumed?: () => void;
  tmsKey: string;
  onTmsKeyChange: (val: string) => void;
  tmsHealth: TmsHealthStatus | null;
  checkingTms: boolean;
  onCheckTmsHealth: (keyOverride?: string) => Promise<TmsHealthStatus | null>;
  offlineMode: boolean;
  offlineOrigin: OfflineOrigin;
  onEnterOfflineMode: (origin: 'manual' | 'fallback', notice?: string) => void;
  onExitOfflineMode: () => void;
  tmsBannerNotice: string | null;
  onDismissTmsNotice: () => void;
  openTmsDrawerSignal: number;
}

const STORAGE_CONV_KEY = 'ndr_sim_active_conv_id';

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

type StageStatus = 'idle' | 'active' | 'running' | 'done' | 'warn' | 'blocked';
type AnimPhase = 'idle' | 's1_run' | 's2_run' | 's3_run' | 's3_done' | 's4_reveal' | 'complete';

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

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function tmsStatusMeta(
  offlineMode: boolean,
  health: TmsHealthStatus | null,
  checking: boolean,
): { label: string; cls: 'ok' | 'warn' | 'error' | 'offline' | 'idle'; dot: string } {
  if (offlineMode) {
    if (health?.state === 'connected') {
      return { label: 'Offline · TMS online', cls: 'offline', dot: 'emerald' };
    }
    return { label: 'Offline mode', cls: 'offline', dot: 'amber' };
  }
  if (!health) {
    return { label: checking ? 'Checking TMS…' : 'TMS status', cls: 'idle', dot: 'slate' };
  }
  if (health.state === 'connected') {
    return {
      label: health.latency_ms != null ? `TMS Connected · ${health.latency_ms}ms` : 'TMS Connected',
      cls: 'ok',
      dot: 'emerald',
    };
  }
  if (health.state === 'no_key') return { label: 'No TMS Key', cls: 'warn', dot: 'amber' };
  if (health.state === 'rate_limited') return { label: 'TMS Rate Limited', cls: 'warn', dot: 'amber' };
  if (health.state === 'auth_error') return { label: `Invalid Key (${health.http_status ?? 401})`, cls: 'error', dot: 'rose' };
  if (health.state === 'server_error') return { label: `TMS Error (${health.http_status ?? '5xx'})`, cls: 'error', dot: 'rose' };
  return { label: 'TMS Unreachable', cls: 'error', dot: 'rose' };
}

export function Simulator({
  isActive = true,
  opsDeskName = 'Gurugram NDR Desk',
  defaultTmsConfigured,
  onInspectInOps,
  externalConvId,
  onExternalConvConsumed,
  tmsKey,
  onTmsKeyChange,
  tmsHealth,
  checkingTms,
  onCheckTmsHealth,
  offlineMode,
  offlineOrigin,
  onEnterOfflineMode,
  onExitOfflineMode,
  tmsBannerNotice,
  onDismissTmsNotice,
  openTmsDrawerSignal,
}: Props) {
  const [showSetup, setShowSetup] = useState(false);
  const [showKeyOverride, setShowKeyOverride] = useState(() => !defaultTmsConfigured && !offlineMode);
  const [activeScenario, setActiveScenario] = useState<string>('reschedule');
  const [reasonCode, setReasonCode] = useState('CUSTOMER_NOT_REACHABLE');
  const [language, setLanguage] = useState('');
  const [customerName, setCustomerName] = useState('Asha Rao');

  const [convId, setConvId] = useState<string | null>(() => localStorage.getItem(STORAGE_CONV_KEY));
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [animPhase, setAnimPhase] = useState<AnimPhase>('idle');
  const [showRawJson, setShowRawJson] = useState(false);
  const [showWritePayload, setShowWritePayload] = useState(false);
  const [showTraps, setShowTraps] = useState(false);
  const [expandedEvId, setExpandedEvId] = useState<number | null>(null);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showJumpLatest, setShowJumpLatest] = useState(false);
  const [easterEgg, setEasterEgg] = useState<string | null>(null);
  const easterCountRef = useRef<Partial<Record<EasterEggKey, number>>>({});
  const easterTimerRef = useRef<number | null>(null);
  const chatScrollRef = useRef<HTMLDivElement | null>(null);
  const prevConvIdRef = useRef<string | null>(null);
  const pendingExternalSyncRef = useRef(false);
  const animRunRef = useRef(0);
  const animTimersRef = useRef<number[]>([]);

  const clearAnimTimers = useCallback(() => {
    animTimersRef.current.forEach((id) => window.clearTimeout(id));
    animTimersRef.current = [];
  }, []);

  const scheduleAnim = useCallback((fn: () => void, ms: number, runId: number) => {
    const id = window.setTimeout(() => {
      if (animRunRef.current === runId) fn();
    }, ms);
    animTimersRef.current.push(id);
  }, []);

  useEffect(
    () => () => {
      clearAnimTimers();
      if (easterTimerRef.current !== null) window.clearTimeout(easterTimerRef.current);
    },
    [clearAnimTimers],
  );

  const triggerEasterEgg = useCallback((key: EasterEggKey) => {
    const count = easterCountRef.current[key] ?? 0;
    easterCountRef.current[key] = count + 1;
    setEasterEgg(pickEasterEgg(key, count));
    if (easterTimerRef.current !== null) window.clearTimeout(easterTimerRef.current);
    easterTimerRef.current = window.setTimeout(() => setEasterEgg(null), 3800);
  }, []);

  useEffect(() => {
    if (openTmsDrawerSignal > 0) {
      setShowSetup(true);
    }
  }, [openTmsDrawerSignal]);

  useEffect(() => {
    if (!defaultTmsConfigured && !offlineMode) {
      setShowKeyOverride(true);
    }
  }, [defaultTmsConfigured, offlineMode]);

  const syncConversation = useCallback(
    async (id: string, snapAnim = false): Promise<ConversationDetail | null> => {
      try {
        const d = await api.getConversation(id);
        setDetail(d);
        if (snapAnim) {
          const hasReply = d.messages.some((m) => m.role === 'customer');
          setAnimPhase(hasReply ? 'complete' : 'idle');
        }
        if (pendingExternalSyncRef.current) {
          setActiveScenario(scenarioForReason(d.reason_code));
          pendingExternalSyncRef.current = false;
        }
        return d;
      } catch {
        localStorage.removeItem(STORAGE_CONV_KEY);
        setConvId(null);
        setDetail(null);
        setAnimPhase('idle');
        pendingExternalSyncRef.current = false;
        return null;
      }
    },
    [],
  );

  useEffect(() => {
    if (externalConvId) {
      clearAnimTimers();
      animRunRef.current += 1;
      pendingExternalSyncRef.current = true;
      localStorage.setItem(STORAGE_CONV_KEY, externalConvId);
      setConvId(externalConvId);
      setError(null);
      setShowTraps(false);
      syncConversation(externalConvId, true);
      onExternalConvConsumed?.();
    }
  }, [clearAnimTimers, externalConvId, onExternalConvConsumed, syncConversation]);

  useEffect(() => {
    if (isActive && convId && !busy) {
      syncConversation(convId, !detail || detail.id !== convId);
    }
  }, [isActive, convId, busy, detail, syncConversation]);

  const handleChatScroll = useCallback(() => {
    const el = chatScrollRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowJumpLatest(dist > 120);
  }, []);

  const scrollChatToBottom = useCallback((behavior: ScrollBehavior = 'smooth') => {
    const el = chatScrollRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior });
    setShowJumpLatest(false);
  }, []);

  useEffect(() => {
    const el = chatScrollRef.current;
    if (!el) return;
    const currentId = detail?.id ?? null;
    const switched = prevConvIdRef.current !== currentId;
    prevConvIdRef.current = currentId;
    el.scrollTo({ top: el.scrollHeight, behavior: switched ? 'auto' : 'smooth' });
    setShowJumpLatest(false);
  }, [detail?.id, detail?.messages.length, busy]);

  const currentState = detail?.state ?? 'IDLE';
  const optedOut = Boolean(detail?.opted_out);
  const isClosedPolite = currentState === 'CLOSED_POLITE';

  const startNdr = async (
    overrideReason?: string,
    overrideLang?: string,
    scenarioId?: string,
    localDemoOverride?: boolean,
  ) => {
    const useLocal = localDemoOverride ?? offlineMode;
    if (!useLocal && !defaultTmsConfigured && !tmsKey.trim()) {
      setShowSetup(true);
      setShowKeyOverride(true);
      setError(
        'No TMS API key is configured. Paste a sandbox key below, or toggle Offline Mode to continue with sample data.',
      );
      return;
    }

    const rCode = overrideReason ?? reasonCode;
    const lang = overrideLang ?? language;
    if (scenarioId) setActiveScenario(scenarioId);
    setReasonCode(rCode);
    setLanguage(lang);
    clearAnimTimers();
    animRunRef.current += 1;
    setAnimPhase('idle');
    setBusy(true);
    setError(null);
    setShowRawJson(false);
    setShowWritePayload(false);
    setShowTraps(false);

    try {
      const res = await api.simStart({
        tms_api_key: useLocal ? undefined : tmsKey.trim() || undefined,
        reason_code: rCode,
        language: lang || undefined,
        customer_name: customerName.trim() || 'Asha Rao',
        local_demo: useLocal,
      });
      localStorage.setItem(STORAGE_CONV_KEY, res.conversation_id);
      setConvId(res.conversation_id);
      setShowSetup(false);
      await syncConversation(res.conversation_id, true);
      if (!useLocal) {
        onCheckTmsHealth();
      }
    } catch (e) {
      const liveMsg = e instanceof Error ? e.message : 'Failed to reach TMS';
      if (!useLocal) {
        // Refresh health status + gracefully fall back to Offline Mode so demo continues uninterrupted
        onCheckTmsHealth();
        onEnterOfflineMode(
          'fallback',
          `${liveMsg} Switched to Offline Mode automatically — polling TMS every 10s to reconnect.`,
        );
        try {
          const fallbackRes = await api.simStart({
            reason_code: rCode,
            language: lang || undefined,
            customer_name: customerName.trim() || 'Asha Rao',
            local_demo: true,
          });
          localStorage.setItem(STORAGE_CONV_KEY, fallbackRes.conversation_id);
          setConvId(fallbackRes.conversation_id);
          setShowSetup(false);
          await syncConversation(fallbackRes.conversation_id, true);
          return;
        } catch (fallbackErr) {
          setError(
            `${liveMsg} (Offline fallback also failed: ${fallbackErr instanceof Error ? fallbackErr.message : 'unknown error'})`,
          );
          return;
        }
      }
      setError(liveMsg);
    } finally {
      setBusy(false);
    }
  };

  const resetChat = () => {
    clearAnimTimers();
    animRunRef.current += 1;
    localStorage.removeItem(STORAGE_CONV_KEY);
    setConvId(null);
    setDetail(null);
    setAnimPhase('idle');
    setDraft('');
    setError(null);
    setShowRawJson(false);
    setShowWritePayload(false);
    setShowTraps(false);
  };

  const send = async (textOverride?: string) => {
    const text = (textOverride ?? draft).trim();
    if (!convId || !text || isClosedPolite) return;

    clearAnimTimers();
    const runId = ++animRunRef.current;
    const reduceMotion = prefersReducedMotion();
    const prevEventCount = detail?.timeline_events.length ?? 0;
    const startTs = Date.now();

    setBusy(true);
    setError(null);
    setShowTraps(false);
    if (!textOverride) setDraft('');

    // Start live stage progression immediately (Stage 1 -> Stage 2 PII Scrubbing -> Stage 3)
    if (!reduceMotion) {
      setAnimPhase('s1_run');
      scheduleAnim(() => setAnimPhase('s2_run'), 220, runId);
      scheduleAnim(() => setAnimPhase('s3_run'), 540, runId);
    }

    try {
      await api.simSend(convId, text);
      const updated = await syncConversation(convId, false);

      // Check for live TMS errors during writeback or pincode verification -> explain + fallback to Offline Mode
      if (updated && !updated.is_local_demo) {
        const newEvents = updated.timeline_events.slice(prevEventCount);
        const tmsErrEv = [...newEvents]
          .reverse()
          .find((ev) => ev.event_type === 'WRITEBACK_FAILED' || ev.event_type === 'PINCODE_CHECK_ERROR');
        if (tmsErrEv) {
          const explanation =
            String(tmsErrEv.details_json?.explanation || tmsErrEv.summary || 'TMS request failed.');
          setError(explanation);
          onCheckTmsHealth();
          onEnterOfflineMode(
            'fallback',
            `Live TMS error during turn: ${explanation} Switched to Offline Mode for new scenarios — polling TMS every 10s to return online.`,
          );
        }
      }

      if (reduceMotion) {
        setAnimPhase('complete');
        setBusy(false);
      } else {
        // Ensure Stage 2 (PII Scrubbing) loading & checkmark are visibly shown even on <40ms template replies
        const elapsed = Date.now() - startTs;
        const waitForS3 = Math.max(0, 740 - elapsed);
        scheduleAnim(() => setAnimPhase('s3_done'), waitForS3, runId);
        scheduleAnim(() => setAnimPhase('s4_reveal'), waitForS3 + 220, runId);
        scheduleAnim(() => {
          setAnimPhase('complete');
          setBusy(false);
        }, waitForS3 + 440, runId);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Message failed');
      setAnimPhase('complete');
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
    [detail],
  );

  const latestWriteback = detail?.writeback_ledger?.[detail.writeback_ledger.length - 1];
  const writebackTrace: string[] = useMemo(() => {
    if (!detail) return [];
    const ev = [...detail.timeline_events]
      .reverse()
      .find(
        (e) =>
          e.event_type === 'WRITEBACK_COMMITTED' ||
          e.event_type === 'WRITEBACK_RECONCILED' ||
          e.event_type === 'OPT_OUT_COMMITTED',
      );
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

  const hasCustomerReply = Boolean(lastCustomerMsg);
  const scrubbedText = String(latestPromptMsg?.masked_prompt_json?.customer_message_scrubbed ?? '');
  const piiRedacted = scrubbedText.includes('_REDACTED]');

  const validationEvents = useMemo(
    () =>
      (detail?.timeline_events || []).filter((e) =>
        [
          'PINCODE_CHECKED',
          'PINCODE_REJECTED',
          'PINCODE_CHECK_ERROR',
          'SUNDAY_REJECTED',
          'DATE_REJECTED',
          'NO_PROMISE_ENFORCED',
          'GUARDRAIL_TRIGGERED',
          'BRAND_POLICY_BLOCKED',
          'PROPOSAL_CREATED',
        ].includes(e.event_type),
      ),
    [detail],
  );

  const postResolveLlmUsed = useMemo(
    () => (detail?.timeline_events || []).some((e) => e.event_type === 'POST_RESOLVE_LLM_REPLY'),
    [detail],
  );

  const postResolveAckEvent = useMemo(
    () =>
      [...(detail?.timeline_events || [])]
        .reverse()
        .find(
          (e) =>
            e.event_type === 'POST_RESOLVE_ACK' ||
            e.event_type === 'POST_RESOLVE_LLM_REPLY' ||
            e.event_type === 'POST_RESOLVE_SUPPORT_REDIRECT',
        ),
    [detail],
  );

  const visibleMessages = useMemo(
    () =>
      (detail?.messages || []).filter(
        (m) => m.role === 'customer' || m.role === 'agent' || m.role === 'human_ops',
      ),
    [detail],
  );

  const activeStep = stepIndex(currentState);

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
  const latestWritebackFailEv = useMemo(
    () =>
      [...(detail?.timeline_events || [])]
        .reverse()
        .find((e) => e.event_type === 'WRITEBACK_FAILED'),
    [detail],
  );

  // Derived stage states: strictly colourless ('idle') until actually reached/animated!
  const isAnimating = animPhase !== 'idle' && animPhase !== 'complete';

  const stage1Status: StageStatus = useMemo(() => {
    if (animPhase === 's1_run') return 'running';
    if (
      animPhase === 's2_run' ||
      animPhase === 's3_run' ||
      animPhase === 's3_done' ||
      animPhase === 's4_reveal'
    ) {
      return 'done';
    }
    if (animPhase === 'complete' && hasCustomerReply) return 'done';
    return 'idle';
  }, [animPhase, hasCustomerReply]);

  const stage2Status: StageStatus = useMemo(() => {
    if (animPhase === 'idle' || animPhase === 's1_run') return 'idle';
    if (animPhase === 's2_run') return 'running';
    if (animPhase === 's3_run' || animPhase === 's3_done' || animPhase === 's4_reveal') return 'done';
    if (animPhase === 'complete' && (latestPromptMsg || hasCustomerReply)) return 'done';
    return 'idle';
  }, [animPhase, hasCustomerReply, latestPromptMsg]);

  const stage3Status: StageStatus = useMemo(() => {
    if (animPhase === 'idle' || animPhase === 's1_run' || animPhase === 's2_run') return 'idle';
    if (animPhase === 's3_run') return 'running';
    if (latestTurnGuardrail) return 'blocked';
    if (hasRealDecisionTurn) return 'done';
    return 'idle';
  }, [animPhase, hasRealDecisionTurn, latestTurnGuardrail]);

  const stage4Info: { status: StageStatus; tone: FlowTone; pill: string } = useMemo(() => {
    if (
      animPhase === 'idle' ||
      animPhase === 's1_run' ||
      animPhase === 's2_run' ||
      animPhase === 's3_run' ||
      animPhase === 's3_done'
    ) {
      return { status: 'idle', tone: 'slate', pill: 'Pending' };
    }
    if (!latestValidationEv) {
      return { status: 'idle', tone: 'slate', pill: 'Idle' };
    }
    const t = latestValidationEv.event_type;
    if (
      t === 'NO_PROMISE_ENFORCED' ||
      t === 'GUARDRAIL_TRIGGERED' ||
      t === 'BRAND_POLICY_BLOCKED'
    ) {
      return { status: 'blocked', tone: 'rose', pill: 'Blocked' };
    }
    if (
      t === 'PINCODE_REJECTED' ||
      t === 'PINCODE_CHECK_ERROR' ||
      t === 'SUNDAY_REJECTED' ||
      t === 'DATE_REJECTED'
    ) {
      return { status: 'warn', tone: 'amber', pill: t === 'PINCODE_CHECK_ERROR' ? 'TMS Error' : 'Rejected' };
    }
    if (
      t === 'PINCODE_CHECKED' &&
      (latestValidationEv.details_json?.valid === false ||
        latestValidationEv.details_json?.serviceable === false)
    ) {
      return { status: 'warn', tone: 'amber', pill: 'Unserviceable' };
    }
    return { status: 'done', tone: 'emerald', pill: 'Passed' };
  }, [animPhase, latestValidationEv]);

  const stage5Info: { status: StageStatus; tone: FlowTone; pill: string } = useMemo(() => {
    if (isAnimating) {
      return { status: 'idle', tone: 'slate', pill: 'Pending' };
    }
    if (latestWriteback) {
      if (postResolveAckEvent) {
        return {
          status: 'done',
          tone: detail?.is_local_demo ? 'amber' : 'emerald',
          pill: detail?.is_local_demo ? 'Simulated · 0 extra' : 'Verified · 0 extra',
        };
      }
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
    if (latestWritebackFailEv) {
      return { status: 'blocked', tone: 'rose', pill: 'Failed' };
    }
    if (currentState === 'AWAITING_CONFIRMATION') {
      return { status: 'active', tone: 'teal', pill: 'Ready' };
    }
    return { status: 'idle', tone: 'slate', pill: 'Idle' };
  }, [currentState, detail?.is_local_demo, isAnimating, latestWriteback, latestWritebackFailEv, postResolveAckEvent]);

  const isRailLit = (s: StageStatus) =>
    s === 'done' || s === 'warn' || s === 'blocked' || s === 'active' || s === 'running';

  const statusMeta = tmsStatusMeta(offlineMode, tmsHealth, checkingTms);

  return (
    <div className="demo-layout">
      {/* Compact scenario starter bar with TMS Status Pill + Offline Mode Switch */}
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

        <div className="btn-row" style={{ gap: 8 }}>
          <button
            type="button"
            role="switch"
            aria-checked={offlineMode}
            className={`offline-switch ${offlineMode ? 'on' : ''}`}
            onClick={() => {
              if (offlineMode) {
                onExitOfflineMode();
              } else {
                onEnterOfflineMode('manual');
              }
            }}
            title={
              offlineMode
                ? 'Offline Mode ON — using pilot_pack data & polling TMS every 10s'
                : 'Switch to Offline Mode (uses pilot_pack data; no live TMS writes)'
            }
          >
            <span className="switch-track" aria-hidden="true">
              <span className="switch-thumb" />
            </span>
            <span className="switch-label">
              {offlineMode ? <WifiOff size={12} /> : <Wifi size={12} />}
              Offline Mode
            </span>
          </button>

          <button
            type="button"
            className={`tms-pill ${statusMeta.cls}`}
            onClick={() => setShowSetup((v) => !v)}
            aria-expanded={showSetup}
            title={tmsHealth?.explanation || tmsHealth?.base_url || 'View TMS connection status'}
          >
            <span className={`dot ${statusMeta.dot}`} />
            <span>{statusMeta.label}</span>
            {showSetup ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>

          {convId && (
            <button
              className="btn btn-sm"
              onClick={resetChat}
              disabled={busy}
              title="Clears this chat view only — the saved conversation, ledger & metrics remain in Ops Console."
            >
              <RotateCcw size={12} />
              Clear
            </button>
          )}
        </div>
      </div>

      {/* TMS recovery / fallback notice banner */}
      {tmsBannerNotice && (
        <div
          className={`toast ${offlineMode ? 'warn' : 'ok'}`}
          style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}
        >
          <span>{tmsBannerNotice}</span>
          <div className="btn-row" style={{ flexWrap: 'nowrap' }}>
            {offlineMode && tmsHealth?.state === 'connected' && (
              <button className="btn btn-sm btn-primary" onClick={onExitOfflineMode}>
                Go Live
              </button>
            )}
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              aria-label="Dismiss notice"
              onClick={onDismissTmsNotice}
            >
              <X size={13} />
            </button>
          </div>
        </div>
      )}

      {/* TMS Connection Health, Error Explanation & Custom Scenario Drawer */}
      {showSetup && (
        <div className="tms-drawer">
          <div className="tms-drawer-top">
            <div className="tms-health-info">
              <div className="tms-health-headline">
                <span className={`dot ${statusMeta.dot}`} />
                <strong>{statusMeta.label}</strong>
                {tmsHealth?.base_url && <span className="tms-host mono">{tmsHealth.base_url}</span>}
                {tmsHealth?.checked_at && (
                  <span className="trace-sub">Checked {fmtTime(tmsHealth.checked_at)}</span>
                )}
              </div>
              {offlineMode ? (
                <div className="tms-health-sub">
                  {tmsHealth?.state === 'connected' ? (
                    <>
                      TMS is reachable again ({tmsHealth.latency_ms ?? 0}ms).{' '}
                      {offlineOrigin === 'manual'
                        ? 'You enabled Offline Mode manually — click Go Live whenever ready.'
                        : 'Switching back to Live Mode.'}
                    </>
                  ) : (
                    <>
                      Running on <code>pilot_pack</code> sample data (no live TMS writes). Polling
                      TMS every 10s to detect recovery automatically.
                    </>
                  )}
                </div>
              ) : tmsHealth?.explanation ? (
                <div className="tms-error-card">
                  <AlertTriangle size={14} style={{ flexShrink: 0, marginTop: 1 }} />
                  <span>{tmsHealth.explanation}</span>
                </div>
              ) : (
                <div className="tms-health-sub">
                  {tmsHealth?.using_default_key
                    ? 'Connected via server DEFAULT_TMS_API_KEY (no polling needed while live).'
                    : tmsKey.trim()
                      ? 'Connected via custom session API key.'
                      : 'Ready to connect to live TMS.'}
                </div>
              )}

              {tmsHealth?.reliability && (
                <div className="tms-metrics-inline">
                  <span>Req: <strong>{tmsHealth.reliability.total_requests}</strong></span>
                  <span>Retries: <strong>{tmsHealth.reliability.retries}</strong></span>
                  <span>429s: <strong>{tmsHealth.reliability.rate_limit_hits}</strong></span>
                  <span>5xx: <strong>{tmsHealth.reliability.server_errors}</strong></span>
                  <span>Dropped: <strong>{tmsHealth.reliability.dropped_responses}</strong></span>
                </div>
              )}

              {tmsHealth?.recent_errors && tmsHealth.recent_errors.length > 0 && (
                <details className="tms-recent-errors">
                  <summary>Recent TMS errors ({tmsHealth.recent_errors.length})</summary>
                  <ul>
                    {tmsHealth.recent_errors.map((err, i) => (
                      <li key={`${err.at}-${i}`}>
                        <span className="mono">{fmtTime(err.at)}</span>{' '}
                        <strong>{err.status_code ? `HTTP ${err.status_code}` : err.kind}</strong>
                        {err.path ? ` (${err.path})` : ''} — {err.explanation || err.message}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>

            <div className="btn-row" style={{ alignItems: 'center', flexWrap: 'nowrap' }}>
              <button
                className="btn btn-sm"
                disabled={checkingTms}
                onClick={() => onCheckTmsHealth()}
              >
                <RefreshCw size={12} className={checkingTms ? 'spin' : ''} />
                Test connection
              </button>
              {offlineMode ? (
                <button className="btn btn-sm btn-primary" onClick={onExitOfflineMode}>
                  Go Live
                </button>
              ) : (
                <button
                  className="btn btn-sm btn-amber"
                  onClick={() => onEnterOfflineMode('manual')}
                >
                  Use Offline
                </button>
              )}
            </div>
          </div>

          <div className="tms-drawer-key-row">
            <button
              type="button"
              className="xray-toggle"
              onClick={() => setShowKeyOverride((v) => !v)}
            >
              <KeyRound size={11} style={{ verticalAlign: '-2px', marginRight: 4 }} />
              {showKeyOverride
                ? 'Hide custom TMS API key'
                : defaultTmsConfigured
                  ? 'Use custom TMS API key (optional — server default configured)'
                  : 'Set custom TMS API key'}
            </button>
            {showKeyOverride && (
              <div className="tms-key-input-wrap">
                <label htmlFor="sim-tms-key" className="sr-only">Custom TMS API key</label>
                <input
                  id="sim-tms-key"
                  name="sim_tms_key"
                  type="password"
                  autoComplete="off"
                  className="input"
                  placeholder="Paste sandbox key (tms_...)"
                  value={tmsKey}
                  onChange={(e) => onTmsKeyChange(e.target.value)}
                />
                <button
                  className="btn btn-sm"
                  disabled={checkingTms || !tmsKey.trim()}
                  onClick={() => onCheckTmsHealth(tmsKey)}
                >
                  Verify key
                </button>
              </div>
            )}
          </div>

          <div className="tms-drawer-scenario">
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
              className={`btn ${offlineMode ? 'btn-amber' : 'btn-primary'}`}
              style={{ alignSelf: 'end', whiteSpace: 'nowrap' }}
              disabled={busy}
              onClick={() => startNdr()}
            >
              {offlineMode ? 'Start Offline NDR' : 'Start Custom NDR'}
            </button>
          </div>
        </div>
      )}

      {error && (
        <div
          className="toast error"
          style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}
        >
          <span>{error}</span>
          <div className="btn-row" style={{ flexWrap: 'nowrap' }}>
            {!offlineMode && (
              <button
                className="btn btn-sm btn-amber"
                disabled={busy}
                onClick={() => {
                  onEnterOfflineMode('fallback', 'Switched to Offline Mode — polling TMS every 10s.');
                  startNdr(reasonCode, language, activeScenario, true);
                }}
              >
                Try Offline Demo
              </button>
            )}
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              aria-label="Dismiss error"
              onClick={() => setError(null)}
            >
              <X size={13} />
            </button>
          </div>
        </div>
      )}

      {/* Main split: Modern WhatsApp Web + Connected Real-Time Flow Trace */}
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
              <div className="wa-icon-group">
                <button
                  type="button"
                  className="wa-header-icon-btn"
                  title="Video call"
                  aria-label="Video call"
                  onClick={() => triggerEasterEgg('video')}
                >
                  <Video size={16} strokeWidth={1.8} />
                </button>
                <button
                  type="button"
                  className="wa-header-icon-btn"
                  title="Voice call"
                  aria-label="Voice call"
                  onClick={() => triggerEasterEgg('phone')}
                >
                  <Phone size={15} strokeWidth={1.8} />
                </button>
                <button
                  type="button"
                  className="wa-header-icon-btn"
                  title="Search chat"
                  aria-label="Search chat"
                  onClick={() => triggerEasterEgg('search')}
                >
                  <Search size={15} strokeWidth={1.8} />
                </button>
                <button
                  type="button"
                  className="wa-header-icon-btn"
                  title="Menu"
                  aria-label="Menu"
                  onClick={() => triggerEasterEgg('menu')}
                >
                  <MoreVertical size={15} strokeWidth={1.8} />
                </button>
              </div>
            </div>
          </div>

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

          <div className="wa-chat-scroll-wrap">
          <div className="wa-canvas" ref={chatScrollRef} onScroll={handleChatScroll}>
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
                  {offlineMode
                    ? 'Offline Mode is ON — creates a simulated NDR from pilot_pack.'
                    : 'Creates a sandbox NDR and opens the live customer thread here.'}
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
                      {isOps && <div className="wa-ops-tag">{opsDeskName}</div>}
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

          {convId && (suggestions.chips.length > 0 || suggestions.trapChips.length > 0) && (
            <div className="wa-chips-bar">
              <div className="wa-chips-head">
                <span className="wa-chips-label">
                  <Sparkles size={11} />
                  {suggestions.contextLabel}
                </span>
                {suggestions.trapChips.length > 0 && !isClosedPolite && !optedOut && (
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
                    !convId || busy || isClosedPolite || (optedOut && q.kind !== 'test');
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
                      disabled={!convId || busy || isClosedPolite}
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
              <button
                type="button"
                className="wa-composer-icon"
                aria-label="Emoji"
                title="Emoji"
                onClick={() => triggerEasterEgg('emoji')}
              >
                <Smile size={18} strokeWidth={1.8} />
              </button>
              <button
                type="button"
                className="wa-composer-icon"
                aria-label="Attach image"
                title="Attach image"
                onClick={() => triggerEasterEgg('attach')}
              >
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
                    : isClosedPolite
                      ? 'Completed (Closed politely) — start a new scenario'
                      : currentState === 'RESOLVED'
                        ? postResolveLlmUsed
                          ? 'Further replies direct to customer service (0 LLM calls, 0 double-writes)'
                          : 'Order saved — ask 1 follow-up question or say thanks (0 double-writes)'
                        : optedOut
                          ? 'Opted out — send a test message to verify silence'
                          : 'Type a message in English, Hinglish, Hindi, or Tamil...'
                }
                disabled={!convId || busy || isClosedPolite}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && send()}
              />
            </div>
            <button
              type="button"
              className={`wa-send-btn ${!draft.trim() ? 'mic-idle' : ''}`}
              aria-label={draft.trim() ? 'Send message' : 'Voice note'}
              title={draft.trim() ? 'Send message' : 'Voice note'}
              disabled={busy || (Boolean(draft.trim()) && (!convId || isClosedPolite))}
              onClick={() => (draft.trim() ? send() : triggerEasterEgg('mic'))}
            >
              {draft.trim() ? <Send size={16} /> : <Mic size={17} />}
            </button>
          </div>
        </section>

        {/* RIGHT: Live Real-Time Pipeline Trace (Colourless -> Coloured) */}
        <aside className="trace-panel" aria-label="Live pipeline trace">
          <div className="trace-head">
            <div>
              <div className="trace-title">Live Pipeline Trace</div>
              <div className="trace-sub">Colourless until each step executes live</div>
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
              idempotent TMS writes light up step by step on every reply.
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
                  style={{ '--rail-next': toneVar(stage2Status === 'idle' ? 'slate' : 'indigo') } as CSSProperties}
                >
                  <span className="stage-node" aria-hidden="true">
                    {renderStageGlyph(1, stage1Status)}
                  </span>
                  <div className="stage-content">
                    <div className="stage-head">
                      <div className="stage-label">1. Language &amp; Script</div>
                      <span className="stage-pill">
                        {stage1Status === 'running'
                          ? 'Detecting…'
                          : stage1Status === 'done'
                            ? labelLanguage(detail.language)
                            : 'Waiting'}
                      </span>
                    </div>
                    <div className="stage-val">
                      {stage1Status === 'running'
                        ? 'Checking Unicode script & Hinglish tokens…'
                        : stage1Status === 'done'
                          ? `${labelLanguage(detail.language)}${lastCustomerMsg?.text ? ` (detected from "${lastCustomerMsg.text.slice(0, 22)}${lastCustomerMsg.text.length > 22 ? '…' : ''}")` : ''}`
                          : `Opener sent in ${labelLanguage(detail.language)} · awaiting reply`}
                    </div>
                  </div>
                </div>

                <div
                  className={`trace-stage tone-indigo is-${stage2Status} ${isRailLit(stage2Status) ? 'rail-lit' : ''}`}
                  style={{ '--rail-next': toneVar(stage3Status === 'idle' ? 'slate' : latestTurnGuardrail ? 'rose' : 'teal') } as CSSProperties}
                >
                  <span className="stage-node" aria-hidden="true">
                    {renderStageGlyph(2, stage2Status)}
                  </span>
                  <div className="stage-content">
                    <div className="stage-head">
                      <div className="stage-label">2. PII Scrubbing</div>
                      <span className="stage-pill">
                        {stage2Status === 'running'
                          ? 'Scrubbing…'
                          : stage2Status === 'done'
                            ? piiRedacted
                              ? 'Redacted'
                              : 'Verified'
                            : 'Waiting'}
                      </span>
                    </div>
                    <div className="stage-val">
                      {stage2Status === 'running'
                        ? 'Scanning & redacting phone, email & UPI locally…'
                        : stage2Status === 'done'
                          ? piiRedacted
                            ? 'Phone/email/UPI scrubbed before LLM (<1ms local)'
                            : `Verified (<1ms local) · stored phone (${detail.customer_phone_masked}) never sent to AI`
                          : 'Runs locally (<1ms) before AI on each reply'}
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
                        {stage3Status === 'running'
                          ? 'Running…'
                          : stage3Status === 'blocked'
                            ? 'Guardrail'
                            : stage3Status === 'done'
                              ? `${agentTurns.length} turn${agentTurns.length === 1 ? '' : 's'}`
                              : 'Waiting'}
                      </span>
                    </div>
                    <div className="stage-val">
                      {stage3Status === 'running' ? (
                        'Calling guarded decision engine…'
                      ) : stage3Status !== 'idle' && agentTurns.length > 0 ? (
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
                        'Opener template sent (0 LLM calls · ₹0)'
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
                      {stage4Info.status !== 'idle' && validationEvents.length > 0 ? (
                        <ul className="stage-list">
                          {validationEvents.slice(-4).map((ev) => (
                            <li key={ev.id}>{ev.summary}</li>
                          ))}
                        </ul>
                      ) : (
                        'Pincode, IST Sunday & brand policy checks run here'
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
                      {stage5Info.status === 'idle' ? (
                        'No write until customer confirms'
                      ) : latestWriteback ? (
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
                              {labelAction(latestWriteback.action)} ·{' '}
                              {detail.is_local_demo ? 'SIMULATED' : latestWriteback.status}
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
                          {postResolveAckEvent && (
                            <div className="trace-sub" style={{ color: 'var(--flow-emerald)', marginTop: 3, fontWeight: 550 }}>
                              ✓ Double-write check passed · 0 extra writes (still {detail.writeback_ledger.length} ledger entry)
                            </div>
                          )}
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
                      ) : latestWritebackFailEv ? (
                        <div>
                          <strong style={{ color: 'var(--flow-rose)' }}>Writeback failed — queued for safe retry</strong>
                          <div className="trace-sub" style={{ marginTop: 2 }}>
                            {String(
                              latestWritebackFailEv.details_json?.explanation ||
                                latestWritebackFailEv.summary,
                            )}
                          </div>
                        </div>
                      ) : (
                        'Proposal ready — waiting for customer confirmation to write'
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
