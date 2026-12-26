import { useEffect, useState } from 'react';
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
import type { ConfigStatus } from './types';

type Tab = 'overview' | 'demo' | 'ops' | 'brands';

export default function App() {
  const [tab, setTab] = useState<Tab>('overview');
  const [config, setConfig] = useState<ConfigStatus | null>(null);
  const [focusConvId, setFocusConvId] = useState<string | null>(null);
  const [simTargetConvId, setSimTargetConvId] = useState<string | null>(null);

  useEffect(() => {
    api.getConfig().then(setConfig).catch(() => {});
  }, []);

  const jumpToOps = (convId: string) => {
    setFocusConvId(convId);
    setTab('ops');
  };

  const jumpToSimulator = (convId: string) => {
    setSimTargetConvId(convId);
    setTab('demo');
  };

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
            onInspectInOps={jumpToOps}
            externalConvId={simTargetConvId}
            onExternalConvConsumed={() => setSimTargetConvId(null)}
            defaultTmsConfigured={Boolean(config?.default_tms_configured)}
          />
        </div>
        <div style={{ display: tab === 'ops' ? 'contents' : 'none' }}>
          <OpsConsole
            isActive={tab === 'ops'}
            focusConvId={focusConvId}
            onFocusConsumed={() => setFocusConvId(null)}
            onOpenInSimulator={jumpToSimulator}
          />
        </div>
        <div style={{ display: tab === 'brands' ? 'contents' : 'none' }}>
          <BrandSettings />
        </div>
      </main>
    </div>
  );
}
