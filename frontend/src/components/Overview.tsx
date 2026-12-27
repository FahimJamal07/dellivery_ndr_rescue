import {
  ArrowRight,
  Check,
  Database,
  Globe,
  Inbox,
  MessageSquare,
  ShieldCheck,
  Webhook,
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
    icon: Webhook,
    title: 'TMS NDR Feed',
    desc: 'Paginated polling & webhooks ingest failed COD deliveries (30 RPM/key).',
    meta: 'Backoff · encrypted key',
  },
  {
    num: '02',
    icon: ShieldCheck,
    title: 'Safety & PII Gate',
    desc: 'Masks phone, email & UPI before AI. Enforces STOP opt-out & anti-promise rules.',
    meta: '0 PII in prompts/logs',
  },
  {
    num: '03',
    icon: Globe,
    title: 'Multilingual Agent',
    desc: 'Mirrors English, Hinglish, Hindi & Tamil script. One structured LLM call per turn.',
    meta: 'Gemini + rules fallback',
  },
  {
    num: '04',
    icon: Check,
    title: 'Confirm & Validate',
    desc: 'Live pincode serviceability & IST Sunday checks before asking for confirmation.',
    meta: 'Today to +3d · no Sundays',
  },
  {
    num: '05',
    icon: Database,
    title: 'Idempotent Write',
    desc: 'Synchronous TMS update with Idempotency-Key & read-before-retry ledger.',
    meta: '0 double-bookings',
  },
];

const BASE_SAFEGUARDS = [
  'Read-before-retry reconciliation catches writes that landed before an HTTP drop',
  'Anti-promise guardrail blocks discounts, refunds & free delivery across all 4 scripts',
  'Live per-brand policy controls tone, default language & allowed recovery actions',
];

export function Overview({ config, onTryDemo, onOpenOps, onOpenBrands }: Props) {
  const maxRem = config?.max_reminders ?? 1;
  const deskName = config?.ops_desk_name || 'Gurugram NDR Desk';
  const reminderRule =
    maxRem === 0
      ? `Reminders disabled — non-responders route directly to the ${deskName}`
      : `Strictly ${maxRem} follow-up reminder${maxRem === 1 ? '' : 's'} before handing non-responders to the ${deskName}`;
  const SAFEGUARDS = [
    BASE_SAFEGUARDS[0],
    BASE_SAFEGUARDS[1],
    reminderRule,
    BASE_SAFEGUARDS[2],
  ];
  return (
    <div className="overview-wrap">
      <section className="hero-panel">
        <div className="hero-left">
          <div className="hero-kicker">COD Non-Delivery Recovery</div>
          <h1 className="hero-title">
            Recover failed COD orders on WhatsApp before they turn into RTOs.
          </h1>
          <p className="hero-sub">
            Reaches customers in English, Hinglish, Hindi, or Tamil within minutes, verifies
            pincodes and valid IST delivery windows, enforces brand guardrails, and writes
            outcomes synchronously back to the TMS without double-booking a courier run.
          </p>
          <div className="hero-actions">
            <button className="btn btn-primary btn-lg" onClick={onTryDemo}>
              <MessageSquare size={14} strokeWidth={1.9} />
              Open Live Demo
            </button>
            <button className="btn btn-lg" onClick={onOpenOps}>
              <Inbox size={14} strokeWidth={1.8} />
              Ops Console
            </button>
            <button className="btn btn-ghost" onClick={onOpenBrands}>
              Brand Policy
              <ArrowRight size={13} />
            </button>
          </div>
        </div>

        <div className="proof-grid" aria-label="Verified evaluation metrics">
          <div className="proof-cell">
            <div className="proof-label">Eval outcome accuracy</div>
            <div className="proof-val tabular">300 / 300</div>
            <div className="proof-sub">100% fallback · 30/30 live Gemini</div>
          </div>
          <div className="proof-cell">
            <div className="proof-label">Double-bookings</div>
            <div className="proof-val emerald tabular">0</div>
            <div className="proof-sub">51/51 dropped writes reconciled</div>
          </div>
          <div className="proof-cell">
            <div className="proof-label">Cost per rescued order</div>
            <div className="proof-val tabular">₹0.0145</div>
            <div className="proof-sub">Target: under ₹10.00</div>
          </div>
          <div className="proof-cell">
            <div className="proof-label">Bad pincode rejections</div>
            <div className="proof-val tabular">11 / 11</div>
            <div className="proof-sub">Live Gemini · EN / Hinglish / HI / TA</div>
          </div>
        </div>
      </section>

      <section className="surface-block">
        <div className="section-head">
          <h2>Rescue Pipeline</h2>
          <span className="section-meta tabular">
            {config?.gemini_configured ? 'Gemini REST + deterministic fallback' : 'Rules fallback active'}
            {' · '}
            {config?.tms_rpm_limit ?? 30} RPM/key cap
            {config?.database_dialect ? ` · ${config.database_dialect}` : ''}
          </span>
        </div>

        <div className="flow-grid">
          {FLOW_STAGES.map((stage) => {
            const Icon = stage.icon;
            return (
              <div key={stage.num} className="flow-cell">
                <div className="flow-step-top">
                  <span className="flow-num mono">{stage.num}</span>
                  <Icon size={15} strokeWidth={1.7} className="muted-icon" />
                </div>
                <div className="flow-title">{stage.title}</div>
                <p className="flow-desc">{stage.desc}</p>
                <div className="flow-meta">{stage.meta}</div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="overview-bottom">
        <div className="surface-block">
          <div className="section-head">
            <h3>Operational Safeguards</h3>
          </div>
          <ul className="safeguard-list">
            {SAFEGUARDS.map((item) => (
              <li key={item}>
                <Check size={14} strokeWidth={2} className="emerald-icon" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="surface-block">
          <div className="section-head">
            <h3>Walkthrough Views</h3>
          </div>
          <div className="guide-list">
            <button className="guide-row" onClick={onTryDemo}>
              <span className="guide-idx mono">01</span>
              <div className="guide-text">
                <strong>Live Demo</strong>
                <span>Chat as the customer and inspect every safety check, prompt &amp; TMS write live.</span>
              </div>
              <ArrowRight size={14} className="guide-arrow" />
            </button>
            <button className="guide-row" onClick={onOpenOps}>
              <span className="guide-idx mono">02</span>
              <div className="guide-text">
                <strong>Ops Console</strong>
                <span>Triage exceptions, take over threads, inspect ledger keys &amp; export masked CSV.</span>
              </div>
              <ArrowRight size={14} className="guide-arrow" />
            </button>
            <button className="guide-row" onClick={onOpenBrands}>
              <span className="guide-idx mono">03</span>
              <div className="guide-text">
                <strong>Brand Policy</strong>
                <span>Adjust tone, default language &amp; allowed actions per D2C brand on the fly.</span>
              </div>
              <ArrowRight size={14} className="guide-arrow" />
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
