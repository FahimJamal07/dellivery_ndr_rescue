import type {
  AppSettings,
  AppSettingsUpdate,
  BrandConfig,
  ConfigStatus,
  ConversationDetail,
  ConversationSummary,
  OpsMetrics,
  TmsHealthStatus,
} from './types';

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || msg;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  getConfig: () => req<ConfigStatus>('/api/config/status'),
  getTmsHealth: (customKey?: string) =>
    req<TmsHealthStatus>('/api/tms/health', {
      headers: customKey?.trim() ? { 'X-TMS-API-Key': customKey.trim() } : {},
    }),
  getMetrics: () => req<OpsMetrics>('/api/metrics'),
  listConversations: (params: Record<string, string>) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== '' && v !== 'all')
    ).toString();
    return req<{ items: ConversationSummary[]; count: number }>(
      `/api/conversations${qs ? `?${qs}` : ''}`
    );
  },
  getConversation: (id: string) => req<ConversationDetail>(`/api/conversations/${id}`),
  toggleTakeover: (id: string, enabled: boolean) =>
    req<{ id: string; human_takeover: boolean; state: string }>(
      `/api/conversations/${id}/takeover`,
      { method: 'POST', body: JSON.stringify({ enabled }) }
    ),
  sendOpsMessage: (id: string, text: string) =>
    req<{ status: string }>(`/api/conversations/${id}/ops-message`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),
  triggerReminder: (id: string) =>
    req<{ status: string; reason?: string; reminder_count?: number }>(
      `/api/conversations/${id}/reminder`,
      { method: 'POST' }
    ),
  sweepReminders: (minIdleSeconds?: number) =>
    req<{
      checked: number;
      reminded: number;
      handed_to_ops: number;
      skipped_within_sla: number;
      sla_seconds: number;
    }>(
      `/api/ops/sweep-reminders${minIdleSeconds != null ? `?min_idle_seconds=${minIdleSeconds}` : ''}`,
      { method: 'POST' }
    ),
  retryFailedWritebacks: () =>
    req<{
      checked: number;
      committed: number;
      reconciled: number;
      still_failed: number;
      skipped_validation: number;
      skipped_local_demo: number;
      skipped_key_error: number;
    }>('/api/ops/retry-failed-writebacks', { method: 'POST' }),
  syncTms: (body: { tms_api_key?: string; max_pages?: number; per_page?: number }) =>
    req<{ fetched: number; created: number; skipped_existing: number }>('/api/tms/sync', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  simStart: (body: {
    tms_api_key?: string;
    reason_code: string;
    language?: string;
    customer_name: string;
    local_demo?: boolean;
  }) =>
    req<{ conversation_id: string; awb: string; brand: string; reason_code: string; is_local_demo?: boolean; messages: { text: string }[] }>(
      '/api/simulator/start',
      { method: 'POST', body: JSON.stringify(body) }
    ),
  simSend: (id: string, text: string) =>
    req<{
      conversation_id: string;
      state: string;
      outcome_action?: string | null;
      opted_out: boolean;
      messages: { text: string }[];
    }>(`/api/simulator/${id}/message`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    }),
  getSettings: () => req<AppSettings>('/api/settings'),
  updateSettings: (payload: AppSettingsUpdate) =>
    req<AppSettings>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  listBrands: () => req<{ brands: BrandConfig[]; known_brands?: string[] }>('/api/brands'),
  updateBrand: (brand: string, payload: Partial<BrandConfig>) =>
    req<BrandConfig>(`/api/brands/${encodeURIComponent(brand)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteBrand: (brand: string) =>
    req<{ deleted: boolean; brand: string }>(`/api/brands/${encodeURIComponent(brand)}`, {
      method: 'DELETE',
    }),
};
