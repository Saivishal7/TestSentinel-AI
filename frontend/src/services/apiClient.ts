/**
 * Centralised API client.
 *
 * All backend communication goes through this module. UI components must not
 * call fetch directly, and must never talk to PostgreSQL, an AI provider, or
 * Jira — those are reached only via the backend.
 *
 * Backend errors use one envelope
 * (docs/10_API_SPECIFICATION.md section 6):
 *
 *   { "error": { "code": "...", "message": "...", "details": { ... } } }
 *
 * which this client turns into a typed ApiError so screens can show the real
 * reason instead of a generic failure message.
 *
 * Reference: docs/11_FRONTEND_UI.md sections 59, 65, 67
 */

import { config } from './config';

export interface ApiErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

/** An error the backend reported using the standard envelope. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = 'ApiError';
    this.status = status;
    this.code = body.code;
    this.details = body.details ?? {};
  }
}

/** The backend could not be reached at all (offline, DNS, CORS, timeout). */
export class NetworkError extends Error {
  constructor(message: string, options?: { cause?: unknown }) {
    super(message, options);
    this.name = 'NetworkError';
  }
}

const DEFAULT_TIMEOUT_MS = 15_000;

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
  /**
   * Non-2xx statuses whose body is a normal domain response rather than an
   * error envelope, and should therefore be parsed instead of thrown.
   *
   * Example: /health/ready answers 503 when a dependency is down but still
   * returns a full readiness report.
   */
  acceptStatuses?: number[];
}

async function parseErrorBody(response: Response): Promise<ApiErrorBody> {
  try {
    const payload = (await response.json()) as { error?: Partial<ApiErrorBody> };
    if (payload?.error?.code && payload.error.message) {
      return {
        code: payload.error.code,
        message: payload.error.message,
        details: payload.error.details ?? {},
      };
    }
  } catch {
    // Fall through to the generic shape below.
  }
  return {
    code: 'UNEXPECTED_RESPONSE',
    message: `Request failed with status ${response.status}.`,
    details: {},
  };
}

/**
 * Perform an API request and return the parsed JSON body.
 *
 * Throws ApiError for a backend-reported failure and NetworkError when the
 * backend cannot be reached. A rejected promise always means the operation
 * did NOT succeed — callers must never report success without a resolved
 * response (docs/11_FRONTEND_UI.md section 67).
 */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    body,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    acceptStatuses = [],
  } = options;

  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);
  if (signal) {
    signal.addEventListener('abort', () => controller.abort(), { once: true });
  }

  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (cause) {
    if (controller.signal.aborted) {
      throw new NetworkError(
        `The request to ${path} timed out after ${timeoutMs}ms.`,
        { cause },
      );
    }
    throw new NetworkError(
      'The TestSentinel AI backend is unreachable. Check that it is running.',
      { cause },
    );
  } finally {
    window.clearTimeout(timeoutId);
  }

  if (!response.ok && !acceptStatuses.includes(response.status)) {
    throw new ApiError(response.status, await parseErrorBody(response));
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const apiClient = {
  get: <T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method'>) =>
    request<T>(path, { ...options, method: 'POST', body }),
  patch: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method'>) =>
    request<T>(path, { ...options, method: 'PATCH', body }),
};
