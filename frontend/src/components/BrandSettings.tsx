import { useCallback, useEffect, useMemo, useState } from 'react';
import { Check, Lock, Plus, Trash2 } from 'lucide-react';
import { api } from '../api';
import { labelAction } from '../format';
import type { AppSettings, BrandConfig } from '../types';

const ALL_ACTIONS = ['reattempt', 'address_update', 'prepaid', 'rto'];
const FALLBACK_BRAND_SUGGESTIONS = [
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

function serializeSettings(s: AppSettings): string {
  return JSON.stringify({
    default_ops_contact: s.default_ops_contact,
    default_tone: s.default_tone,
    default_language: s.default_language,
    default_allowed_actions: [...s.default_allowed_actions].sort(),
    reminder_after_seconds: s.reminder_after_seconds,
    max_reminders: s.max_reminders,
    ops_desk_name: s.ops_desk_name,
  });
}

interface Props {
  onSettingsSaved?: () => void;
}

export function BrandSettings({ onSettingsSaved }: Props) {
  const [globalCfg, setGlobalCfg] = useState<AppSettings | null>(null);
  const [savedGlobalSnap, setSavedGlobalSnap] = useState('');
  const [propagateContact, setPropagateContact] = useState(true);
  const [savingGlobal, setSavingGlobal] = useState(false);

  const [brands, setBrands] = useState<BrandConfig[]>([]);
  const [knownBrands, setKnownBrands] = useState<string[]>([]);
  const [savedSnapshot, setSavedSnapshot] = useState<Record<string, string>>({});
  const [newBrand, setNewBrand] = useState('');
  const [notice, setNotice] = useState<{ msg: string; error?: boolean } | null>(null);

  const load = useCallback(async () => {
    try {
      const [settingsRes, brandsRes] = await Promise.all([
        api.getSettings(),
        api.listBrands(),
      ]);
      setGlobalCfg(settingsRes);
      setSavedGlobalSnap(serializeSettings(settingsRes));

      setBrands(brandsRes.brands);
      setKnownBrands(brandsRes.known_brands || []);
      const snap: Record<string, string> = {};
      for (const b of brandsRes.brands) snap[b.brand] = serializeBrand(b);
      setSavedSnapshot(snap);
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Failed to load settings', error: true });
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const brandSuggestions = useMemo(() => {
    const existing = new Set(brands.map((b) => b.brand));
    return Array.from(new Set([...knownBrands, ...FALLBACK_BRAND_SUGGESTIONS]))
      .filter((name) => !existing.has(name))
      .sort((a, b) => a.localeCompare(b));
  }, [brands, knownBrands]);

  const isGlobalDirty = useMemo(
    () => Boolean(globalCfg && serializeSettings(globalCfg) !== savedGlobalSnap),
    [globalCfg, savedGlobalSnap],
  );

  const saveGlobal = async () => {
    if (!globalCfg) return;
    setNotice(null);
    setSavingGlobal(true);
    try {
      const res = await api.updateSettings({
        default_ops_contact: globalCfg.default_ops_contact,
        default_tone: globalCfg.default_tone,
        default_language: globalCfg.default_language,
        default_allowed_actions: globalCfg.default_allowed_actions,
        reminder_after_seconds: globalCfg.reminder_after_seconds,
        max_reminders: globalCfg.max_reminders,
        ops_desk_name: globalCfg.ops_desk_name,
        propagate_default_contact: propagateContact,
      });
      const propagated = res.updated_brands_count ?? 0;
      setNotice({
        msg:
          propagated > 0
            ? `Saved global defaults and updated ${propagated} brand${propagated === 1 ? '' : 's'} using the previous default contact.`
            : 'Saved global defaults. Applies to new brands and live ops policy immediately.',
      });
      await load();
      onSettingsSaved?.();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Failed to save global defaults', error: true });
    } finally {
      setSavingGlobal(false);
    }
  };

  const toggleGlobalAction = (action: string) => {
    setGlobalCfg((prev) => {
      if (!prev) return prev;
      const has = prev.default_allowed_actions.includes(action);
      const next = has
        ? prev.default_allowed_actions.filter((a) => a !== action)
        : [...prev.default_allowed_actions, action];
      return { ...prev, default_allowed_actions: next.length ? next : [action] };
    });
  };

  const save = async (b: BrandConfig) => {
    setNotice(null);
    try {
      await api.updateBrand(b.brand, {
        tone: b.tone,
        allowed_actions: b.allowed_actions,
        default_language: b.default_language,
        ops_contact: b.ops_contact,
      });
      setNotice({ msg: `Saved policy for ${b.brand}. Applies on the next turn.` });
      await load();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Save failed', error: true });
    }
  };

  const addBrand = async () => {
    const name = newBrand.trim();
    if (!name) return;
    setNotice(null);
    try {
      await api.updateBrand(name, {
        tone: globalCfg?.default_tone || 'warm',
        allowed_actions: globalCfg?.default_allowed_actions?.length
          ? [...globalCfg.default_allowed_actions]
          : [...ALL_ACTIONS],
        default_language: globalCfg?.default_language || 'en',
        ops_contact: globalCfg?.default_ops_contact || 'support@dellivery.example',
      });
      setNewBrand('');
      setNotice({ msg: `Added policy override for ${name} using current global defaults.` });
      await load();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Could not add brand policy', error: true });
    }
  };

  const removeBrand = async (brand: string) => {
    setNotice(null);
    try {
      await api.deleteBrand(brand);
      setNotice({ msg: `Removed override for ${brand}. It will use global defaults on its next turn.` });
      await load();
    } catch (e) {
      setNotice({ msg: e instanceof Error ? e.message : 'Delete failed', error: true });
    }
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
      }),
    );
  };

  const reminderMinutes = globalCfg ? Math.round(globalCfg.reminder_after_seconds / 60) : 120;

  return (
    <div className="settings-wrap">
      <div className="settings-head">
        <div>
          <h1 className="settings-title">Brand Policy &amp; Defaults</h1>
          <p className="settings-sub">
            Global fallback settings and per-brand overrides enforced live on every conversation turn.
          </p>
        </div>

        <div className="btn-row brand-add-row">
          <label htmlFor="add-brand-input" className="sr-only">Brand name to add</label>
          <input
            id="add-brand-input"
            name="add_brand_input"
            list="brand-suggestions"
            className="input"
            style={{ width: 204 }}
            placeholder="Any brand name…"
            value={newBrand}
            onChange={(e) => setNewBrand(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && addBrand()}
          />
          <datalist id="brand-suggestions">
            {brandSuggestions.map((b) => (
              <option key={b} value={b} />
            ))}
          </datalist>
          <button className="btn btn-primary" disabled={!newBrand.trim()} onClick={addBrand}>
            <Plus size={13} /> Add policy
          </button>
        </div>
      </div>

      <div className="policy-note">
        <Lock size={13} />
        <span>Discounts, refunds, and free delivery promises are locked off globally across all brands and languages. URLs are blocked in support contacts.</span>
      </div>

      {notice && <div className={`toast ${notice.error ? 'error' : ''}`}>{notice.msg}</div>}

      {globalCfg && (
        <section className={`panel brand-card global-settings-card ${isGlobalDirty ? 'dirty' : ''}`}>
          <div className="brand-card-head">
            <div>
              <strong>Global Defaults</strong>
              <span className="global-settings-hint">
                Used automatically for any brand without a custom override and for reminder handoffs.
              </span>
            </div>
            {isGlobalDirty ? (
              <span className="status-chip"><span className="dot amber" />Unsaved</span>
            ) : (
              <span className="tl-time">Synced</span>
            )}
          </div>

          <div className="global-settings-grid">
            <div>
              <label htmlFor="global-ops-contact" className="field-label">
                Default Support Contact
              </label>
              <input
                id="global-ops-contact"
                className="input"
                placeholder="support@yourbrand.com or +91 98765 43210"
                value={globalCfg.default_ops_contact}
                onChange={(e) =>
                  setGlobalCfg((prev) => (prev ? { ...prev, default_ops_contact: e.target.value } : prev))
                }
              />
            </div>

            <div>
              <label htmlFor="global-ops-desk" className="field-label">
                Ops Desk Label
              </label>
              <input
                id="global-ops-desk"
                className="input"
                placeholder="Gurugram NDR Desk"
                value={globalCfg.ops_desk_name}
                onChange={(e) =>
                  setGlobalCfg((prev) => (prev ? { ...prev, ops_desk_name: e.target.value } : prev))
                }
              />
            </div>

            <div>
              <label htmlFor="global-reminder-min" className="field-label">
                Reminder Delay (minutes)
              </label>
              <input
                id="global-reminder-min"
                type="number"
                min={0}
                max={10080}
                className="input tabular"
                value={reminderMinutes}
                onChange={(e) => {
                  const mins = Math.max(0, Math.min(10080, Number(e.target.value) || 0));
                  setGlobalCfg((prev) =>
                    prev ? { ...prev, reminder_after_seconds: mins * 60 } : prev,
                  );
                }}
              />
            </div>

            <div>
              <label htmlFor="global-max-reminders" className="field-label">
                Max Reminders Before Handoff
              </label>
              <input
                id="global-max-reminders"
                type="number"
                min={0}
                max={5}
                className="input tabular"
                value={globalCfg.max_reminders}
                onChange={(e) => {
                  const cap = Math.max(0, Math.min(5, Math.floor(Number(e.target.value) || 0)));
                  setGlobalCfg((prev) => (prev ? { ...prev, max_reminders: cap } : prev));
                }}
              />
            </div>

            <div>
              <label htmlFor="global-tone" className="field-label">Default Tone</label>
              <select
                id="global-tone"
                className="select"
                value={globalCfg.default_tone}
                onChange={(e) =>
                  setGlobalCfg((prev) =>
                    prev
                      ? { ...prev, default_tone: e.target.value as AppSettings['default_tone'] }
                      : prev,
                  )
                }
              >
                <option value="warm">Warm</option>
                <option value="concise">Concise</option>
                <option value="formal">Formal</option>
              </select>
            </div>

            <div>
              <label htmlFor="global-lang" className="field-label">Default Language</label>
              <select
                id="global-lang"
                className="select"
                value={globalCfg.default_language}
                onChange={(e) =>
                  setGlobalCfg((prev) =>
                    prev
                      ? { ...prev, default_language: e.target.value as AppSettings['default_language'] }
                      : prev,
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

          <div className="global-settings-actions-row">
            <div style={{ flex: 1, minWidth: 260 }}>
              <div className="field-label">Default Allowed Recovery Actions</div>
              <div className="action-row-4">
                {ALL_ACTIONS.map((a) => {
                  const active = globalCfg.default_allowed_actions.includes(a);
                  return (
                    <button
                      key={a}
                      type="button"
                      className={`action-pill ${active ? 'on' : ''}`}
                      onClick={() => toggleGlobalAction(a)}
                    >
                      {active && <Check size={11} strokeWidth={2.2} />}
                      {labelAction(a)}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="brand-card-foot global-settings-foot">
            <label className="checkbox-inline">
              <input
                type="checkbox"
                checked={propagateContact}
                onChange={(e) => setPropagateContact(e.target.checked)}
              />
              <span>Update existing brands still using the previous default contact</span>
            </label>
            <button
              className={`btn ${isGlobalDirty ? 'btn-primary' : ''}`}
              disabled={!isGlobalDirty || savingGlobal}
              onClick={saveGlobal}
            >
              {savingGlobal ? 'Saving…' : isGlobalDirty ? 'Save global defaults' : 'Saved'}
            </button>
          </div>
        </section>
      )}

      <div className="brand-grid">
        {brands.length === 0 ? (
          <div className="panel empty-state">
            No custom brand overrides yet. Enter any brand name above and click <strong>Add policy</strong>.
          </div>
        ) : (
          brands.map((b) => {
            const safeId = b.brand.toLowerCase().replace(/[^a-z0-9]+/g, '-');
            const isDirty = savedSnapshot[b.brand] !== serializeBrand(b);
            return (
              <div key={b.brand} className={`panel brand-card ${isDirty ? 'dirty' : ''}`}>
                <div className="brand-card-head">
                  <strong>{b.brand}</strong>
                  <div className="brand-head-right">
                    {isDirty ? (
                      <span className="status-chip"><span className="dot amber" />Unsaved</span>
                    ) : (
                      <span className="tl-time">Synced</span>
                    )}
                    <button
                      type="button"
                      className="icon-btn-danger"
                      title={`Remove override for ${b.brand} (revert to global defaults)`}
                      aria-label={`Remove override for ${b.brand}`}
                      onClick={() => removeBrand(b.brand)}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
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
                            x.brand === b.brand ? { ...x, tone: e.target.value as BrandConfig['tone'] } : x,
                          ),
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
                              : x,
                          ),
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
                          {active && <Check size={11} strokeWidth={2.2} />}
                          {labelAction(a)}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label htmlFor={`contact-${safeId}`} className="field-label">
                    Support Contact
                  </label>
                  <input
                    id={`contact-${safeId}`}
                    name={`contact_${safeId}`}
                    className="input"
                    placeholder="support@yourbrand.com or +91 98765 43210"
                    value={b.ops_contact}
                    onChange={(e) =>
                      setBrands((prev) =>
                        prev.map((x) => (x.brand === b.brand ? { ...x, ops_contact: e.target.value } : x)),
                      )
                    }
                  />
                </div>

                <div className="brand-card-foot">
                  <button
                    className={`btn ${isDirty ? 'btn-primary' : ''}`}
                    disabled={!isDirty}
                    onClick={() => save(b)}
                    style={{ width: '100%', justifyContent: 'center' }}
                  >
                    {isDirty ? 'Save changes' : 'Saved'}
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
