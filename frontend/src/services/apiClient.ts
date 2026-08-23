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

/**
 * Uploads and AI analysis are legitimately slow: ingestion parses the whole
 * report synchronously, and an analysis waits on an external provider. A
 * 15-second cap would abort work the backend is still doing correctly.
 */
export const LONG_TIMEOUT_MS = 120_000;

/**
 * A value that can appear in a query string. `undefined` and `null` mean
 * "filter not applied" and are omitted rather than sent as empty, because an
 * empty string is a different question to the backend.
 */
export type QueryValue = string | number | boolean | null | undefined;

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  /** Multipart payload. Mutually exclusive with `body`. */
  formData?: FormData;
  query?: Record<string, QueryValue>;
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

/** Build a query string, dropping unset filters. */
export function buildQuery(params: Record<string, QueryValue> = {}): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue;
    search.set(key, String(value));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

async function parseErrorBody(response: Response): Promise<ApiErrorBody> {
  try {
    const payload = (await response.json()) as {
      error?: Partial<ApiErrorBody>;
      detail?: unknown;
    };
    if (payload?.error?.code && payload.error.message) {
      return {
        code: payload.error.code,
        message: payload.error.message,
        details: payload.error.details ?? {},
      };
    }
    // FastAPI's own 422 validation errors do not use the app envelope. They
    // are a client bug rather than a domain outcome, so they are reported
    // under a distinct code instead of being flattened into the generic one.
    if (payload?.detail !== undefined) {
      return {
        code: 'REQUEST_VALIDATION_FAILED',
        message: 'The request was rejected as invalid by the backend.',
        details: { detail: payload.detail },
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
    formData,
    query,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    acceptStatuses = [],
  } = options;

  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', () => controller.abort(), { once: true });
  }

  const url = `${config.apiBaseUrl}${path}${buildQuery(query)}`;

  let payload: BodyInit | undefined;
  let headers: Record<string, string> | undefined;
  if (formData !== undefined) {
    // Content-Type is deliberately not set: the browser must add the
    // multipart boundary itself.
    payload = formData;
  } else if (body !== undefined) {
    payload = JSON.stringify(body);
    headers = { 'Content-Type': 'application/json' };
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: payload,
      signal: controller.signal,
    });
  } catch (cause) {
    if (signal?.aborted) {
      // The caller withdrew the request (navigation, a superseded search).
      // Not a failure to report.
      throw new NetworkError(`The request to ${path} was cancelled.`, { cause });
    }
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
  get: <T>(path: string, options?: Omit<RequestOptions, 'method' | 'body' | 'formData'>) =>
    request<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'POST', body }),
  patch: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'PATCH', body }),
  upload: <T>(path: string, formData: FormData, options?: Omit<RequestOptions, 'method' | 'body' | 'formData'>) =>
    request<T>(path, { ...options, method: 'POST', formData }),
};

/**
 * A user-facing sentence for any thrown error, preferring the backend's own
 * message. The backend writes explanatory messages already; restating them
 * generically would lose information (docs/11_FRONTEND_UI.md section 49).
 */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof NetworkError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return 'The request could not be completed.';
}

/** The machine-readable code, when the backend supplied one. */
export function errorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null;
}
