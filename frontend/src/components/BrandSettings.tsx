import { useEffect, useState } from 'react';
import { Check, Lock, Plus, Save } from 'lucide-react';
import { api } from '../api';
import { labelAction } from '../format';
import type { BrandConfig } from '../types';

const ALL_ACTIONS = ['reattempt', 'address_update', 'prepaid', 'rto'];
const KNOWN_BRANDS = [
  'Wakefit', 'Plum', 'boAt', 'Sugar Cosmetics', 'Mamaearth',
  'Bewakoof', 'Lenskart Lite', 'Bombay Shaving Co', 'Snitch', 'The Souled Store',
];

function serializeBrand(b: BrandConfig): string {
  return JSON.stringify({
    tone: b.tone,
    default_language: b.default_language,
    ops_contact: b.ops_contact,
    allowed_actions: [...b.allowed_actions].sort(),
  });
}

export function BrandSettings() {
  const [brands, setBrands] = useState<BrandConfig[]>([]);
  const [savedSnapshot, setSavedSnapshot] = useState<Record<string, string>>({});
  const [newBrand, setNewBrand] = useState('boAt');
  const [notice, setNotice] = useState<{ msg: string; error?: boolean } | null>(null);

  const load = async () => {
    try {
      const res = await api.listBrands();
      setBrands(res.brands);
      const snap: Record<string, string> = {};
      for (const b of res.brands) snap[b.brand] = serializeBrand(b);
      setSavedSnapshot(snap);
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
      setNotice({ msg: `Saved live policy for ${b.brand}. Applies on the very next turn.` });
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
        <div className="brand-header-left">
          <div>
            <strong style={{ fontSize: 15 }}>Per-Brand Policies</strong>
            <div className="tl-time">
              Live rules enforced without restarting the server.
            </div>
          </div>
          <span className="badge rose" style={{ padding: '4px 10px' }}>
            <Lock size={11} /> Discounts &amp; refunds locked OFF globally
          </span>
        </div>

        <div className="btn-row">
          <label htmlFor="add-brand-select" className="field-label" style={{ margin: 0 }}>
            Add brand:
          </label>
          <select
            id="add-brand-select"
            name="add_brand_select"
            className="select"
            style={{ width: 170 }}
            value={newBrand}
            onChange={(e) => setNewBrand(e.target.value)}
          >
            {KNOWN_BRANDS.map((b) => (
              <option key={b} value={b}>{b}</option>
            ))}
          </select>
          <button className="btn btn-primary" onClick={addBrand}>
            <Plus size={13} /> Add Policy
          </button>
        </div>
      </div>

      {notice && <div className={`toast ${notice.error ? 'error' : ''}`}>{notice.msg}</div>}

      <div className="brand-grid">
        {brands.length === 0 ? (
          <div className="panel empty-state">
            No custom brand policies yet. Choose a brand above and click <strong>Add Policy</strong>.
          </div>
        ) : (
          brands.map((b) => {
            const safeId = b.brand.toLowerCase().replace(/[^a-z0-9]+/g, '-');
            const isDirty = savedSnapshot[b.brand] !== serializeBrand(b);
            return (
              <div key={b.brand} className={`panel brand-card ${isDirty ? 'dirty' : ''}`}>
                <div className="queue-top">
                  <strong style={{ fontSize: 15 }}>{b.brand}</strong>
                  {isDirty && <span className="badge amber">Unsaved changes</span>}
                </div>

                <div className="filter-row">
                  <div>
                    <label htmlFor={`tone-${safeId}`} className="field-label">Tone</label>
                    <select
                      id={`tone-${safeId}`}
                      name={`tone_${safeId}`}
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
                    <label htmlFor={`lang-${safeId}`} className="field-label">Default Language</label>
                    <select
                      id={`lang-${safeId}`}
                      name={`lang_${safeId}`}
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
                  <div className="field-label">Allowed Recovery Actions</div>
                  <div className="action-row-4">
                    {ALL_ACTIONS.map((a) => {
                      const active = b.allowed_actions.includes(a);
                      return (
                        <button
                          key={a}
                          type="button"
                          className={`action-pill ${active ? 'on' : ''}`}
                          onClick={() => toggleAction(b.brand, a)}
                        >
                          {active && <Check size={11} />}
                          {labelAction(a)}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label htmlFor={`contact-${safeId}`} className="field-label">
                    Support Contact (polite close)
                  </label>
                  <input
                    id={`contact-${safeId}`}
                    name={`contact_${safeId}`}
                    className="input"
                    value={b.ops_contact}
                    onChange={(e) =>
                      setBrands((prev) =>
                        prev.map((x) => (x.brand === b.brand ? { ...x, ops_contact: e.target.value } : x))
                      )
                    }
                  />
                </div>

                <button
                  className={`btn ${isDirty ? 'btn-primary' : ''}`}
                  disabled={!isDirty}
                  onClick={() => save(b)}
                  style={{ justifyContent: 'center' }}
                >
                  {isDirty ? <Save size={13} /> : <Check size={13} />}
                  {isDirty ? 'Save Changes' : 'Saved'}
                </button>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
