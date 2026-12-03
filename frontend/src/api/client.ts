import { useAppStore } from '../store/useAppStore';
import type {
  ChatEvent,
  ChatRequest,
  ChatSessionDetailOut,
  ChatSessionOut,
  ChatSyncResponse,
  EvaluatePropertyOut,
  EvaluatePropertyRequest,
  FavoriteCreateRequest,
  FavoriteOut,
  HealthResponse,
  InterestCreateRequest,
  InterestOut,
  InterestUpdateRequest,
  LocationPriceStatsOut,
  MarketStatsOut,
  Property,
  ReadyResponse,
  SearchRequest,
  SearchResponse,
  TokenResponse,
  UserLoginRequest,
  UserOut,
  UserRegisterRequest,
} from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly payload?: unknown;

  constructor(status: number, detail: string, payload?: unknown) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.payload = payload;
  }
}

function extractErrorDetail(payload: unknown, fallback: string): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const rawDetail = (payload as { detail?: unknown }).detail;
    if (typeof rawDetail === 'string' && rawDetail.trim()) {
      return rawDetail;
    }
    if (Array.isArray(rawDetail) && rawDetail.length > 0) {
      const messages = rawDetail
        .map((item) => {
          if (item && typeof item === 'object' && 'msg' in item) {
            return String((item as { msg: unknown }).msg);
          }
          return typeof item === 'string' ? item : JSON.stringify(item);
        })
        .filter(Boolean);
      if (messages.length > 0) {
        return messages.join('، ');
      }
    }
  }
  if (typeof payload === 'string' && payload.trim()) {
    return payload.trim();
  }
  return fallback;
}

function buildHeaders(extra?: HeadersInit, hasJsonBody = false): Headers {
  const headers = new Headers(extra);
  if (!headers.has('Accept')) {
    headers.set('Accept', 'application/json');
  }
  if (hasJsonBody && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const token = useAppStore.getState().token;
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  return headers;
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  const fallback = res.statusText || `HTTP ${res.status}`;
  const rawText = await res.text().catch(() => '');
  if (!rawText) {
    return new ApiError(res.status, fallback);
  }
  try {
    const parsed: unknown = JSON.parse(rawText);
    return new ApiError(res.status, extractErrorDetail(parsed, fallback), parsed);
  } catch {
    return new ApiError(res.status, rawText, rawText);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const hasJsonBody = typeof init.body === 'string';
  const headers = buildHeaders(init.headers, hasJsonBody);

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    throw await parseErrorResponse(res);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  if (!text) {
    return undefined as T;
  }
  return JSON.parse(text) as T;
}

function isChatEvent(value: unknown): value is ChatEvent {
  if (!value || typeof value !== 'object') {
    return false;
  }
  const type = (value as { type?: unknown }).type;
  return (
    type === 'token' ||
    type === 'tool' ||
    type === 'properties' ||
    type === 'done' ||
    type === 'error'
  );
}

export const api = {
  health(): Promise<HealthResponse> {
    return request<HealthResponse>('/health', { method: 'GET' });
  },

  ready(): Promise<ReadyResponse> {
    return request<ReadyResponse>('/ready', { method: 'GET' });
  },

  search(req: SearchRequest): Promise<SearchResponse> {
    return request<SearchResponse>('/api/v1/search', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  },

  getProperty(id: string): Promise<Property> {
    return request<Property>(`/api/v1/properties/${encodeURIComponent(id)}`, {
      method: 'GET',
    });
  },

  chat(req: ChatRequest): Promise<ChatSyncResponse> {
    return request<ChatSyncResponse>('/api/v1/chat', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  },

  async streamChat(
    req: ChatRequest,
    onEvent: (event: ChatEvent) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const headers = buildHeaders(
      {
        Accept: 'text/event-stream',
      },
      true
    );

    const res = await fetch(`${API_BASE}/api/v1/chat/stream`, {
      method: 'POST',
      headers,
      body: JSON.stringify(req),
      signal,
    });

    if (!res.ok) {
      throw await parseErrorResponse(res);
    }

    if (!res.body) {
      throw new ApiError(res.status, 'Stream response body is unavailable');
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let lineBuffer = '';
    let pendingData = '';

    const emitIfValid = (rawJson: string): boolean => {
      const trimmed = rawJson.trim();
      if (!trimmed || trimmed === '[DONE]') {
        return true;
      }
      try {
        const parsed: unknown = JSON.parse(trimmed);
        if (isChatEvent(parsed)) {
          onEvent(parsed);
        }
        return true;
      } catch {
        return false;
      }
    };

    const processLine = (rawLine: string) => {
      const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine;

      if (line === '') {
        if (pendingData) {
          emitIfValid(pendingData);
          pendingData = '';
        }
        return;
      }

      if (line.startsWith(':')) {
        return;
      }

      if (line.startsWith('data:')) {
        const payloadChunk = line.slice(5).trimStart();
        pendingData = pendingData ? `${pendingData}\n${payloadChunk}` : payloadChunk;
        if (emitIfValid(pendingData)) {
          pendingData = '';
        }
      }
    };

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          break;
        }
        lineBuffer += decoder.decode(value, { stream: true });

        let newlineIndex = lineBuffer.indexOf('\n');
        while (newlineIndex !== -1) {
          const line = lineBuffer.slice(0, newlineIndex);
          lineBuffer = lineBuffer.slice(newlineIndex + 1);
          processLine(line);
          newlineIndex = lineBuffer.indexOf('\n');
        }
      }

      lineBuffer += decoder.decode();
      if (lineBuffer) {
        for (const trailingLine of lineBuffer.split('\n')) {
          processLine(trailingLine);
        }
      }
      if (pendingData) {
        emitIfValid(pendingData);
      }
    } finally {
      reader.releaseLock();
    }
  },

  listSessions(): Promise<ChatSessionOut[]> {
    return request<ChatSessionOut[]>('/api/v1/sessions', { method: 'GET' });
  },

  getSession(id: string): Promise<ChatSessionDetailOut> {
    return request<ChatSessionDetailOut>(`/api/v1/sessions/${encodeURIComponent(id)}`, {
      method: 'GET',
    });
  },

  deleteSession(id: string): Promise<void> {
    return request<void>(`/api/v1/sessions/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  },

  register(req: UserRegisterRequest): Promise<TokenResponse> {
    return request<TokenResponse>('/api/v1/auth/register', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  },

  login(req: UserLoginRequest): Promise<TokenResponse> {
    return request<TokenResponse>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  },

  me(): Promise<UserOut> {
    return request<UserOut>('/api/v1/auth/me', { method: 'GET' });
  },

  createInterest(req: InterestCreateRequest): Promise<InterestOut> {
    return request<InterestOut>('/api/v1/interests', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  },

  listInterests(): Promise<InterestOut[]> {
    return request<InterestOut[]>('/api/v1/interests', { method: 'GET' });
  },

  updateInterest(id: string, req: InterestUpdateRequest): Promise<InterestOut> {
    return request<InterestOut>(`/api/v1/interests/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(req),
    });
  },

  deleteInterest(id: string): Promise<void> {
    return request<void>(`/api/v1/interests/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  },

  listFavorites(): Promise<FavoriteOut[]> {
    return request<FavoriteOut[]>('/api/v1/favorites', { method: 'GET' });
  },

  addFavorite(req: FavoriteCreateRequest): Promise<FavoriteOut> {
    return request<FavoriteOut>('/api/v1/favorites', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  },

  removeFavorite(propertyId: string): Promise<void> {
    return request<void>(`/api/v1/favorites/${encodeURIComponent(propertyId)}`, {
      method: 'DELETE',
    });
  },

  getMarketStats(transactionType: 'sale' | 'rent' = 'sale'): Promise<MarketStatsOut> {
    return request<MarketStatsOut>(`/api/v1/stats?transaction_type=${transactionType}`, { method: 'GET' });
  },

  getLocationPriceStats(
    locationOrParams: string | {
      location: string;
      property_type?: string | null;
      transaction_type?: 'sale' | 'rent';
    },
    propertyType?: string | null,
    transactionType: 'sale' | 'rent' = 'sale'
  ): Promise<LocationPriceStatsOut> {
    const location =
      typeof locationOrParams === 'string' ? locationOrParams : locationOrParams.location;
    const resolvedType =
      typeof locationOrParams === 'string' ? propertyType : locationOrParams.property_type;
    const resolvedTransactionType =
      typeof locationOrParams === 'string'
        ? transactionType
        : locationOrParams.transaction_type ?? 'sale';

    const params = new URLSearchParams({ location });
    if (resolvedType) {
      params.set('property_type', resolvedType);
    }
    params.set('transaction_type', resolvedTransactionType);
    return request<LocationPriceStatsOut>(`/api/v1/stats/price?${params.toString()}`, {
      method: 'GET',
    });
  },

  evaluateProperty(req: EvaluatePropertyRequest): Promise<EvaluatePropertyOut> {
    return request<EvaluatePropertyOut>('/api/v1/stats/evaluate', {
      method: 'POST',
      body: JSON.stringify(req),
    });
  },
};
