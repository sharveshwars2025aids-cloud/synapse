import {
  HealthResponse,
  SessionCreate,
  SessionRead,
  SynthesisConfirmResponse,
  WorkflowResumeResponse,
  WorkflowRunResponse,
} from '../types/synapse';
import { ApiClientError } from '../utils/errors';

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000';

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
  const trimmed = configured?.trim();
  return (trimmed ? trimmed : DEFAULT_API_BASE_URL).replace(/\/+$/, '');
}

export function getWsUrl(sessionId: string): string {
  const base = getApiBaseUrl();
  const wsBase = base.replace(/^http(s?):\/\//i, (_, s) => (s ? 'wss://' : 'ws://'));
  return `${wsBase}/api/sessions/${encodeURIComponent(sessionId)}/ws`;
}

async function requestJson<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new ApiClientError(
      `Cannot reach SYNAPSE backend at ${getApiBaseUrl()}. Make sure the FastAPI server is running.`,
      { status: 0, errorCode: 'BACKEND_UNREACHABLE' }
    );
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    let message = `Request failed (HTTP ${response.status})`;
    let errorCode: string | null = null;
    let modelId: string | null = null;

    if (parsed && typeof parsed === 'object' && 'detail' in parsed) {
      const detail = (parsed as { detail: unknown }).detail;
      if (typeof detail === 'string') {
        message = detail;
      } else if (detail && typeof detail === 'object') {
        const d = detail as Record<string, unknown>;
        if (typeof d.message === 'string') message = d.message;
        if (typeof d.error_code === 'string') errorCode = d.error_code;
        if (typeof d.model_id === 'string') modelId = d.model_id;
      }
    }
    throw new ApiClientError(message, {
      status: response.status,
      errorCode,
      modelId,
    });
  }

  return parsed as T;
}

export const synapseApi = {
  health(): Promise<HealthResponse> {
    return requestJson<HealthResponse>('/api/health');
  },

  listSessions(): Promise<SessionRead[]> {
    return requestJson<SessionRead[]>('/api/sessions');
  },

  getSession(sessionId: string): Promise<SessionRead> {
    return requestJson<SessionRead>(`/api/sessions/${encodeURIComponent(sessionId)}`);
  },

  createSession(payload: SessionCreate): Promise<SessionRead> {
    return requestJson<SessionRead>('/api/sessions', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  runSession(sessionId: string): Promise<WorkflowRunResponse> {
    return requestJson<WorkflowRunResponse>(
      `/api/sessions/${encodeURIComponent(sessionId)}/run`,
      { method: 'POST' }
    );
  },

  resumeSession(sessionId: string): Promise<WorkflowResumeResponse> {
    return requestJson<WorkflowResumeResponse>(
      `/api/sessions/${encodeURIComponent(sessionId)}/resume`,
      { method: 'POST' }
    );
  },

  confirmSession(
    sessionId: string,
    confirm: boolean
  ): Promise<SynthesisConfirmResponse> {
    return requestJson<SynthesisConfirmResponse>(
      `/api/sessions/${encodeURIComponent(sessionId)}/confirm`,
      {
        method: 'POST',
        body: JSON.stringify({ confirm }),
      }
    );
  },
};
