import { useEffect, useState } from 'react';
import {
  Home,
  LayoutDashboard,
  MessageCircle,
  Sliders,
} from 'lucide-react';
import { api } from './api';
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
          <span className="brand-dot">D</span>
          <span>
            Dellivery NDR Rescue
            <span className="brand-sub">COD Recovery</span>
          </span>
        </button>

        <nav className="nav-tabs" aria-label="Primary navigation">
          <button
            className={`nav-tab ${tab === 'overview' ? 'active' : ''}`}
            onClick={() => setTab('overview')}
          >
            <Home size={14} />
            Overview
          </button>
          <button
            className={`nav-tab ${tab === 'demo' ? 'active' : ''}`}
            onClick={() => setTab('demo')}
          >
            <MessageCircle size={14} />
            Live Demo
          </button>
          <button
            className={`nav-tab ${tab === 'ops' ? 'active' : ''}`}
            onClick={() => setTab('ops')}
          >
            <LayoutDashboard size={14} />
            Ops Console
          </button>
          <button
            className={`nav-tab ${tab === 'brands' ? 'active' : ''}`}
            onClick={() => setTab('brands')}
          >
            <Sliders size={14} />
            Brand Policy
          </button>
        </nav>

        <div className="status-pills">
          {config && (
            <span className={`status-pill ${config.gemini_configured ? 'ok' : 'warn'}`}>
              <span className={`status-dot ${config.gemini_configured ? 'ok' : 'warn'}`} />
              {config.gemini_configured ? 'Live · Gemini' : 'Live · Rules Fallback'}
            </span>
          )}
        </div>
      </header>

      <main className={`page-wrap ${tab === 'ops' ? 'page-ops' : ''}`}>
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
