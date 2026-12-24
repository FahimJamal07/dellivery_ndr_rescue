import { useEffect, useState } from 'react';
import { LayoutDashboard, MessageSquare, ShieldCheck, Sliders } from 'lucide-react';
import { api } from './api';
import { BrandSettings } from './components/BrandSettings';
import { OpsConsole } from './components/OpsConsole';
import { Simulator } from './components/Simulator';
import type { ConfigStatus } from './types';

type Tab = 'ops' | 'simulator' | 'brands';

export default function App() {
  const [tab, setTab] = useState<Tab>('ops');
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
    setTab('simulator');
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-mark">
          <div className="brand-dot">D</div>
          <div>
            Dellivery NDR Rescue
            <span className="brand-sub">COD Recovery · Ops Control</span>
          </div>
        </div>

        <nav className="nav-tabs">
          <button
            className={`nav-tab ${tab === 'ops' ? 'active' : ''}`}
            onClick={() => setTab('ops')}
          >
            <LayoutDashboard size={15} />
            Ops Console
          </button>
          <button
            className={`nav-tab ${tab === 'simulator' ? 'active' : ''}`}
            onClick={() => setTab('simulator')}
          >
            <MessageSquare size={15} />
            WhatsApp Simulator
          </button>
          <button
            className={`nav-tab ${tab === 'brands' ? 'active' : ''}`}
            onClick={() => setTab('brands')}
          >
            <Sliders size={15} />
            Brand Policy (G2)
          </button>
        </nav>

        <div className="status-pills">
          {config && (
            <>
              <span className={`status-pill ${config.gemini_configured ? 'ok' : 'warn'}`}>
                <ShieldCheck size={12} />
                {config.gemini_configured ? 'Gemini Live' : 'Rules Fallback'}
              </span>
              <span className="status-pill">DB: {config.database_dialect}</span>
              <span className="status-pill">
                Eval Hooks: {config.eval_hooks_enabled ? 'ON' : 'OFF'}
              </span>
            </>
          )}
        </div>
      </header>

      {/* Keep all tabs mounted so switching between Simulator & Ops Console NEVER resets state */}
      <main className="page-wrap">
        <div style={{ display: tab === 'ops' ? 'contents' : 'none' }}>
          <OpsConsole
            isActive={tab === 'ops'}
            focusConvId={focusConvId}
            onFocusConsumed={() => setFocusConvId(null)}
            onOpenInSimulator={jumpToSimulator}
          />
        </div>
        <div style={{ display: tab === 'simulator' ? 'contents' : 'none' }}>
          <Simulator
            isActive={tab === 'simulator'}
            onInspectInOps={jumpToOps}
            externalConvId={simTargetConvId}
            onExternalConvConsumed={() => setSimTargetConvId(null)}
            defaultTmsConfigured={Boolean(config?.default_tms_configured)}
          />
        </div>
        <div style={{ display: tab === 'brands' ? 'contents' : 'none' }}>
          <BrandSettings />
        </div>
      </main>
    </div>
  );
}
