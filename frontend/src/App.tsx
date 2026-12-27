import { useCallback, useEffect, useState } from 'react';
import {
  LayoutGrid,
  MessageSquare,
  Inbox,
  SlidersHorizontal,
} from 'lucide-react';
import { api } from './api';
import { BrandMark } from './components/BrandMark';
import { BrandSettings } from './components/BrandSettings';
import { OpsConsole } from './components/OpsConsole';
import { Overview } from './components/Overview';
import { Simulator } from './components/Simulator';
import type { ConfigStatus, TmsHealthStatus } from './types';

type Tab = 'overview' | 'demo' | 'ops' | 'brands';
export type OfflineOrigin = 'manual' | 'fallback' | null;

const STORAGE_TMS_KEY = 'ndr_sim_tms_key';
const STORAGE_OFFLINE_KEY = 'ndr_sim_offline_mode';
const RECOVERY_POLL_MS = 10_000;

function tmsPillInfo(
  offlineMode: boolean,
  health: TmsHealthStatus | null,
  checking: boolean,
): { label: string; tone: 'ok' | 'warn' | 'error'; dot: string; title: string } {
  if (offlineMode) {
    if (health?.state === 'connected') {
      return {
        label: 'Offline (TMS ready)',
        tone: 'warn',
        dot: 'amber',
        title: 'Offline Mode is active, and TMS is reachable again. Click to go live.',
      };
    }
    return {
      label: 'Offline mode',
      tone: 'warn',
      dot: 'amber',
      title: health?.explanation || 'Running on pilot_pack sample data; polling TMS every 10s for recovery.',
    };
  }
  if (!health) {
    return {
      label: checking ? 'Checking TMS…' : 'TMS status',
      tone: 'warn',
      dot: 'slate',
      title: 'Checking live TMS connectivity…',
    };
  }
  if (health.state === 'connected') {
    return {
      label: health.latency_ms != null ? `TMS live · ${health.latency_ms}ms` : 'TMS live',
      tone: 'ok',
      dot: 'emerald',
      title: `Connected to ${health.base_url}`,
    };
  }
  if (health.state === 'no_key') {
    return {
      label: 'No TMS key',
      tone: 'warn',
      dot: 'amber',
      title: health.explanation || 'No TMS API key configured.',
    };
  }
  if (health.state === 'rate_limited') {
    return {
      label: 'TMS 429',
      tone: 'warn',
      dot: 'amber',
      title: health.explanation || 'TMS rate limit reached.',
    };
  }
  if (health.state === 'auth_error') {
    return {
      label: `TMS ${health.http_status ?? 401}`,
      tone: 'error',
      dot: 'rose',
      title: health.explanation || 'TMS rejected the API key.',
    };
  }
  if (health.state === 'server_error') {
    return {
      label: `TMS ${health.http_status ?? '5xx'}`,
      tone: 'error',
      dot: 'rose',
      title: health.explanation || 'TMS server error.',
    };
  }
  return {
    label: 'TMS unreachable',
    tone: 'error',
    dot: 'rose',
    title: health.explanation || 'Could not reach TMS server.',
  };
}

export default function App() {
  const [tab, setTab] = useState<Tab>('overview');
  const [config, setConfig] = useState<ConfigStatus | null>(null);
  const [focusConvId, setFocusConvId] = useState<string | null>(null);
  const [simTargetConvId, setSimTargetConvId] = useState<string | null>(null);

  const [tmsKey, setTmsKey] = useState(() => sessionStorage.getItem(STORAGE_TMS_KEY) || '');
  const [offlineMode, setOfflineMode] = useState(
    () => localStorage.getItem(STORAGE_OFFLINE_KEY) === 'true',
  );
  const [offlineOrigin, setOfflineOrigin] = useState<OfflineOrigin>(
    () => (localStorage.getItem(STORAGE_OFFLINE_KEY) === 'true' ? 'manual' : null),
  );
  const [tmsHealth, setTmsHealth] = useState<TmsHealthStatus | null>(null);
  const [checkingTms, setCheckingTms] = useState(false);
  const [tmsBannerNotice, setTmsBannerNotice] = useState<string | null>(null);
  const [openTmsDrawerSignal, setOpenTmsDrawerSignal] = useState(0);

  const refreshConfig = useCallback(() => {
    api.getConfig().then(setConfig).catch(() => {});
  }, []);

  useEffect(() => {
    refreshConfig();
  }, [refreshConfig]);

  useEffect(() => {
    if (tmsKey.trim()) {
      sessionStorage.setItem(STORAGE_TMS_KEY, tmsKey.trim());
    } else {
      sessionStorage.removeItem(STORAGE_TMS_KEY);
    }
  }, [tmsKey]);

  useEffect(() => {
    localStorage.setItem(STORAGE_OFFLINE_KEY, String(offlineMode));
  }, [offlineMode]);

  const checkTmsHealth = useCallback(
    async (keyOverride?: string): Promise<TmsHealthStatus | null> => {
      setCheckingTms(true);
      try {
        const keyToUse = keyOverride !== undefined ? keyOverride : tmsKey;
        const h = await api.getTmsHealth(keyToUse);
        setTmsHealth(h);
        if (h.state === 'connected' && offlineMode && offlineOrigin === 'fallback') {
          setOfflineMode(false);
          setOfflineOrigin(null);
          setTmsBannerNotice('TMS is back online — switched automatically back to Live Mode.');
        }
        return h;
      } catch (e) {
        const fallback: TmsHealthStatus = {
          state: 'unreachable',
          http_status: null,
          latency_ms: null,
          error: e instanceof Error ? e.message : 'Health probe failed',
          explanation: 'Could not reach the backend TMS health check endpoint.',
          base_url: config?.tms_base_url || '',
          checked_at: new Date().toISOString(),
          using_default_key: Boolean(config?.default_tms_configured),
          key_configured: Boolean(config?.default_tms_configured || tmsKey.trim()),
          recent_errors: [],
        };
        setTmsHealth(fallback);
        return fallback;
      } finally {
        setCheckingTms(false);
      }
    },
    [config?.default_tms_configured, config?.tms_base_url, offlineMode, offlineOrigin, tmsKey],
  );

  // Live mode: single probe once config loads (NO polling while TMS is live!)
  useEffect(() => {
    if (config && !offlineMode && tmsHealth === null) {
      checkTmsHealth();
    }
  }, [config, offlineMode, tmsHealth, checkTmsHealth]);

  // Offline Mode: constant recovery polling every 10s until back online
  useEffect(() => {
    if (!offlineMode) return;
    checkTmsHealth();
    const timer = window.setInterval(() => {
      checkTmsHealth();
    }, RECOVERY_POLL_MS);
    return () => window.clearInterval(timer);
  }, [offlineMode, checkTmsHealth]);

  const enterOfflineMode = useCallback((origin: 'manual' | 'fallback', notice?: string) => {
    setOfflineMode(true);
    setOfflineOrigin(origin);
    setTmsBannerNotice(notice ?? null);
  }, []);

  const exitOfflineMode = useCallback(() => {
    setOfflineMode(false);
    setOfflineOrigin(null);
    setTmsBannerNotice(null);
    checkTmsHealth();
  }, [checkTmsHealth]);

  const jumpToOps = (convId: string) => {
    setFocusConvId(convId);
    setTab('ops');
  };

  const jumpToSimulator = (convId: string) => {
    setSimTargetConvId(convId);
    setTab('demo');
  };

  const openTmsDrawerInDemo = () => {
    setTab('demo');
    setOpenTmsDrawerSignal((n) => n + 1);
  };

  const pill = tmsPillInfo(offlineMode, tmsHealth, checkingTms);

  return (
    <div className="app-shell">
      <header className="topbar">
        <button className="brand-mark brand-btn" onClick={() => setTab('overview')}>
          <BrandMark variant="app" size={24} />
          <span className="brand-wordmark">
            <strong>Dellivery</strong>
            <span className="brand-slash">/</span>
            <span className="brand-sub">NDR Rescue</span>
          </span>
        </button>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            className={`nav-tab ${tab === 'overview' ? 'active' : ''}`}
            onClick={() => setTab('overview')}
          >
            <LayoutGrid size={14} strokeWidth={1.8} />
            Overview
          </button>
          <button
            className={`nav-tab ${tab === 'demo' ? 'active' : ''}`}
            onClick={() => setTab('demo')}
          >
            <MessageSquare size={14} strokeWidth={1.8} />
            Live Demo
          </button>
          <button
            className={`nav-tab ${tab === 'ops' ? 'active' : ''}`}
            onClick={() => setTab('ops')}
          >
            <Inbox size={14} strokeWidth={1.8} />
            Ops Console
          </button>
          <button
            className={`nav-tab ${tab === 'brands' ? 'active' : ''}`}
            onClick={() => setTab('brands')}
          >
            <SlidersHorizontal size={14} strokeWidth={1.8} />
            Brand Policy
          </button>
        </nav>

        <div className="status-pills">
          <button
            type="button"
            className={`sys-status sys-status-btn ${pill.tone}`}
            title={pill.title}
            onClick={openTmsDrawerInDemo}
          >
            <span className={`dot ${pill.dot}`} />
            {pill.label}
          </button>
          {config && (
            <span className={`sys-status ${config.gemini_configured ? 'ok' : 'warn'}`}>
              <span className={`dot ${config.gemini_configured ? 'emerald' : 'amber'}`} />
              {config.gemini_configured ? 'Gemini live' : 'Rules fallback'}
            </span>
          )}
        </div>
      </header>

      <main className={`page-wrap ${tab === 'ops' ? 'page-ops' : tab === 'demo' ? 'page-demo' : ''}`}>
        <div style={{ display: tab === 'overview' ? 'contents' : 'none' }}>
          <Overview
            config={config}
            onTryDemo={() => setTab('demo')}
            onOpenOps={() => setTab('ops')}
            onOpenBrands={() => setTab('brands')}
          />
        </div>
        <div style={{ display: tab === 'demo' ? 'contents' : 'none' }}>
          <Simulator
            isActive={tab === 'demo'}
            opsDeskName={config?.ops_desk_name}
            onInspectInOps={jumpToOps}
            externalConvId={simTargetConvId}
            onExternalConvConsumed={() => setSimTargetConvId(null)}
            defaultTmsConfigured={Boolean(config?.default_tms_configured)}
            tmsKey={tmsKey}
            onTmsKeyChange={setTmsKey}
            tmsHealth={tmsHealth}
            checkingTms={checkingTms}
            onCheckTmsHealth={checkTmsHealth}
            offlineMode={offlineMode}
            offlineOrigin={offlineOrigin}
            onEnterOfflineMode={enterOfflineMode}
            onExitOfflineMode={exitOfflineMode}
            tmsBannerNotice={tmsBannerNotice}
            onDismissTmsNotice={() => setTmsBannerNotice(null)}
            openTmsDrawerSignal={openTmsDrawerSignal}
          />
        </div>
        <div style={{ display: tab === 'ops' ? 'contents' : 'none' }}>
          <OpsConsole
            isActive={tab === 'ops'}
            opsDeskName={config?.ops_desk_name}
            focusConvId={focusConvId}
            onFocusConsumed={() => setFocusConvId(null)}
            onOpenInSimulator={jumpToSimulator}
          />
        </div>
        <div style={{ display: tab === 'brands' ? 'contents' : 'none' }}>
          <BrandSettings onSettingsSaved={refreshConfig} />
        </div>
      </main>
    </div>
  );
}
