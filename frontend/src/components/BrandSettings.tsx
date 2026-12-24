import { useEffect, useState } from 'react';
import { Lock, Plus, Save } from 'lucide-react';
import { api } from '../api';
import type { BrandConfig } from '../types';

const ALL_ACTIONS = ['reattempt', 'address_update', 'prepaid', 'rto'];
const KNOWN_BRANDS = [
  'Wakefit', 'Plum', 'boAt', 'Sugar Cosmetics', 'Mamaearth',
  'Bewakoof', 'Lenskart Lite', 'Bombay Shaving Co', 'Snitch', 'The Souled Store',
];

export function BrandSettings() {
  const [brands, setBrands] = useState<BrandConfig[]>([]);
  const [newBrand, setNewBrand] = useState('boAt');
  const [notice, setNotice] = useState<{ msg: string; error?: boolean } | null>(null);

  const load = async () => {
    try {
      const res = await api.listBrands();
      setBrands(res.brands);
      const existing = new Set(res.brands.map((b) => b.brand));
      const nextUnconfigured = KNOWN_BRANDS.find((b) => !existing.has(b));
      if (nextUnconfigured) setNewBrand(nextUnconfigured);
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Failed to load brands', error: true });
    }
  };

  useEffect(() => {
    load();
  }, []);

  const save = async (b: BrandConfig) => {
    setNotice(null);
    try {
      await api.updateBrand(b.brand, {
        tone: b.tone,
        allowed_actions: b.allowed_actions,
        default_language: b.default_language,
        ops_contact: b.ops_contact,
      });
      setNotice({ msg: `Saved live policy for ${b.brand}. Applies immediately on next turn.` });
      await load();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Save failed', error: true });
    }
  };

  const addBrand = async () => {
    const name = newBrand.trim();
    if (!name) return;
    await save({
      brand: name,
      tone: 'warm',
      allowed_actions: [...ALL_ACTIONS],
      default_language: 'en',
      ops_contact: 'support@dellivery.example',
      allow_discounts: false,
    });
  };

  const toggleAction = (brand: string, action: string) => {
    setBrands((prev) =>
      prev.map((b) => {
        if (b.brand !== brand) return b;
        const has = b.allowed_actions.includes(action);
        const next = has
          ? b.allowed_actions.filter((a) => a !== action)
          : [...b.allowed_actions, action];
        return { ...b, allowed_actions: next.length ? next : [action] };
      })
    );
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="reliability-bar">
        <div>
          <strong>Per-Brand Policy Engine (G2)</strong>
          <div className="tl-time">
            Changes apply immediately without restarting the server. Discounts/refunds are locked OFF globally.
          </div>
        </div>
        <div className="btn-row">
          <select className="select" style={{ width: 180 }} value={newBrand} onChange={(e) => setNewBrand(e.target.value)}>
            {KNOWN_BRANDS.map((b) => (
              <option key={b} value={b}>{b}</option>
            ))}
          </select>
          <button className="btn btn-primary" onClick={addBrand}>
            <Plus size={13} /> Configure Brand
          </button>
        </div>
      </div>

      {notice && <div className={`toast ${notice.error ? 'error' : ''}`}>{notice.msg}</div>}

      <div className="brand-grid">
        {brands.length === 0 ? (
          <div className="panel empty-state">
            No custom brand policies yet. Pick a brand above (e.g., <strong>boAt</strong> or <strong>Plum</strong>) to configure tone, default language, and allowed recovery actions.
          </div>
        ) : (
          brands.map((b) => (
            <div key={b.brand} className="panel" style={{ padding: 14, gap: 10 }}>
              <div className="queue-top">
                <strong style={{ fontSize: 15 }}>{b.brand}</strong>
                <span className="badge rose">
                  <Lock size={10} /> Discounts Locked OFF
                </span>
              </div>

              <div className="filter-row">
                <div>
                  <label className="kpi-label">Tone</label>
                  <select
                    className="select"
                    value={b.tone}
                    onChange={(e) =>
                      setBrands((prev) =>
                        prev.map((x) =>
                          x.brand === b.brand ? { ...x, tone: e.target.value as BrandConfig['tone'] } : x
                        )
                      )
                    }
                  >
                    <option value="warm">Warm</option>
                    <option value="concise">Concise</option>
                    <option value="formal">Formal</option>
                  </select>
                </div>
                <div>
                  <label className="kpi-label">Default Language</label>
                  <select
                    className="select"
                    value={b.default_language}
                    onChange={(e) =>
                      setBrands((prev) =>
                        prev.map((x) =>
                          x.brand === b.brand
                            ? { ...x, default_language: e.target.value as BrandConfig['default_language'] }
                            : x
                        )
                      )
                    }
                  >
                    <option value="en">English</option>
                    <option value="hinglish">Hinglish</option>
                    <option value="hi">Hindi</option>
                    <option value="ta">Tamil</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="kpi-label">Allowed Recovery Actions</label>
                <div className="chip-grid">
                  {ALL_ACTIONS.map((a) => {
                    const active = b.allowed_actions.includes(a);
                    return (
                      <button
                        key={a}
                        className="chip"
                        style={
                          active
                            ? { background: 'var(--emerald-soft)', borderColor: '#6ee7b7', color: 'var(--emerald)', fontWeight: 600 }
                            : { opacity: 0.55 }
                        }
                        onClick={() => toggleAction(b.brand, a)}
                      >
                        {active ? '✓ ' : '✗ '} {a}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <label className="kpi-label">Ops Contact (shown on polite close)</label>
                <input
                  className="input"
                  value={b.ops_contact}
                  onChange={(e) =>
                    setBrands((prev) =>
                      prev.map((x) => (x.brand === b.brand ? { ...x, ops_contact: e.target.value } : x))
                    )
                  }
                />
              </div>

              <button className="btn btn-primary" onClick={() => save(b)} style={{ justifyContent: 'center' }}>
                <Save size={13} /> Save Policy
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
