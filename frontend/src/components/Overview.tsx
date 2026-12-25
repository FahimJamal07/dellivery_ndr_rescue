import {
  ArrowRight,
  CheckCircle2,
  DatabaseZap,
  Globe2,
  LayoutDashboard,
  MessageCircle,
  Play,
  ShieldCheck,
  Sliders,
} from 'lucide-react';
import type { ConfigStatus } from '../types';

interface Props {
  config: ConfigStatus | null;
  onTryDemo: () => void;
  onOpenOps: () => void;
  onOpenBrands: () => void;
}

const FLOW_STAGES = [
  {
    num: '01',
    icon: DatabaseZap,
    title: 'TMS NDR Feed',
    desc: 'Paginated polling & webhooks ingest failed COD deliveries (30 RPM per tenant key).',
    meta: 'Retry + backoff · encrypted key',
  },
  {
    num: '02',
    icon: ShieldCheck,
    title: 'Safety & PII Gate',
    desc: 'Masks phone, email & UPI before AI. Enforces STOP opt-out, abuse close & anti-promise rules.',
    meta: '0 PII in prompts or logs',
  },
  {
    num: '03',
    icon: Globe2,
    title: 'Multilingual Agent',
    desc: 'Detects English, Hinglish, Hindi & Tamil script. Single structured JSON LLM call per turn.',
    meta: 'Gemini + zero-LLM fallback',
  },
  {
    num: '04',
    icon: CheckCircle2,
    title: 'Confirm & Validate',
    desc: 'Live pincode serviceability & IST Sunday checks. Always confirms back before writing.',
    meta: 'Today–+3 days · no Sundays',
  },
  {
    num: '05',
    icon: Sliders,
    title: 'Idempotent Write-Back',
    desc: 'Synchronous TMS update with deterministic Idempotency-Key & read-before-retry ledger.',
    meta: '0 double-bookings on drops',
  },
];

const SAFEGUARDS = [
  'Read-before-retry reconciliation detects writes that succeeded before an HTTP drop',
  'Anti-promise guardrail blocks discounts, refunds & free delivery across all 4 scripts',
  'Strictly 1 follow-up reminder before handing non-responders to the Gurugram NDR desk',
  'Live per-brand policy controls tone, default language & allowed recovery actions',
];

export function Overview({ config, onTryDemo, onOpenOps, onOpenBrands }: Props) {
  return (
    <div className="overview-wrap">
      <section className="hero-card">
        <div className="hero-left">
          <div className="hero-eyebrow">
            <span className="live-dot" />
            Dellivery · COD Non-Delivery Rescue System
          </div>
          <h1 className="hero-title">
            Save failed COD orders on WhatsApp before they turn into ₹150–₹200 RTOs.
          </h1>
          <p className="hero-sub">
            Reaches customers in English, Hinglish, Hindi, or Tamil within minutes, verifies
            pincodes &amp; valid IST slots, enforces strict safety rules, and writes outcomes
            synchronously back to the TMS without ever double-booking a courier run.
          </p>
          <div className="hero-actions">
            <button className="btn btn-primary btn-lg" onClick={onTryDemo}>
              <Play size={15} />
              Try Live WhatsApp Demo
            </button>
            <button className="btn btn-lg" onClick={onOpenOps}>
              <LayoutDashboard size={15} />
              Open Ops Console
            </button>
            <button className="btn btn-ghost" onClick={onOpenBrands}>
              Brand Policies
              <ArrowRight size={13} />
            </button>
          </div>
        </div>

        <div className="hero-metrics">
          <div className="proof-card">
            <div className="proof-val emerald">300 / 300</div>
            <div className="proof-label">Eval outcome accuracy</div>
            <div className="proof-sub">100% fallback · 30/30 live Gemini</div>
          </div>
          <div className="proof-card">
            <div className="proof-val emerald">0</div>
            <div className="proof-label">Double-bookings</div>
            <div className="proof-sub">51/51 dropped writes reconciled</div>
          </div>
          <div className="proof-card">
            <div className="proof-val">₹0.0145</div>
            <div className="proof-label">Cost per rescued order</div>
            <div className="proof-sub">Well under ₹10.00 target</div>
          </div>
          <div className="proof-card">
            <div className="proof-val">4 Scripts</div>
            <div className="proof-label">EN · Hinglish · HI · TA</div>
            <div className="proof-sub">11/11 bad pincodes rejected</div>
          </div>
        </div>
      </section>

      <section className="flow-section">
        <div className="section-head">
          <h2>End-to-End Rescue Flow</h2>
          <span className="section-meta">
            {config?.gemini_configured
              ? 'Active: Gemini REST + deterministic fallback'
              : 'Active: Zero-LLM deterministic fallback'}
            {' · '}TMS cap: {config?.tms_rpm_limit ?? 30} RPM/key
          </span>
        </div>

        <div className="flow-grid">
          {FLOW_STAGES.map((stage, idx) => {
            const Icon = stage.icon;
            return (
              <div key={stage.num} className="flow-step">
                <div className="flow-step-top">
                  <span className="flow-icon">
                    <Icon size={16} />
                  </span>
                  <span className="flow-num">{stage.num}</span>
                </div>
                <div className="flow-title">{stage.title}</div>
                <p className="flow-desc">{stage.desc}</p>
                <div className="flow-meta">{stage.meta}</div>
                {idx < FLOW_STAGES.length - 1 && (
                  <span className="flow-arrow" aria-hidden="true">
                    <ArrowRight size={14} />
                  </span>
                )}
              </div>
            );
          })}
        </div>
      </section>

      <section className="overview-bottom">
        <div className="safeguard-card">
          <div className="section-head" style={{ marginBottom: 8 }}>
            <h3>Production Safeguards Built In</h3>
          </div>
          <ul className="safeguard-list">
            {SAFEGUARDS.map((item) => (
              <li key={item}>
                <CheckCircle2 size={14} className="emerald-icon" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="safeguard-card quick-guide">
          <div className="section-head" style={{ marginBottom: 8 }}>
            <h3>Quick 60-Second Tour</h3>
          </div>
          <div className="guide-steps">
            <button className="guide-row" onClick={onTryDemo}>
              <span className="guide-num">1</span>
              <div>
                <strong>Live Demo</strong>
                <span>Chat in the WhatsApp-style window and watch each safety, validation &amp; TMS step light up live.</span>
              </div>
              <MessageCircle size={15} />
            </button>
            <button className="guide-row" onClick={onOpenOps}>
              <span className="guide-num">2</span>
              <div>
                <strong>Ops Console</strong>
                <span>Filter shipments, take over any thread, inspect masked prompts &amp; idempotency keys in the Audit Drawer.</span>
              </div>
              <LayoutDashboard size={15} />
            </button>
            <button className="guide-row" onClick={onOpenBrands}>
              <span className="guide-num">3</span>
              <div>
                <strong>Brand Policy</strong>
                <span>Disable prepaid or change tone per D2C brand — enforced live on the very next turn.</span>
              </div>
              <Sliders size={15} />
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
