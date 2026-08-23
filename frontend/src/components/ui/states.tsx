/**
 * Loading, empty and error states.
 *
 * Every data-driven screen must handle all three, and an error must say what
 * failed and what the user can do next rather than "Something went wrong"
 * (docs/11_FRONTEND_UI.md sections 47, 48, 49, 68).
 *
 * Loading uses skeletons that match the shape of the content that is coming,
 * so the layout does not jump when data arrives.
 */

import type { ReactNode } from 'react';

import { Icon } from './Icon';
import type { IconName } from './Icon';
import { Button } from './primitives';
import { ApiError, NetworkError, describeError, errorCode } from '../../services/apiClient';

/* ================================================================== */
/* Loading                                                             */
/* ================================================================== */

export function Skeleton({
  width = '100%',
  height = 12,
}: {
  width?: string | number;
  height?: number;
}) {
  return (
    <span
      className="skeleton"
      style={{ width, height, display: 'block' }}
      aria-hidden="true"
    />
  );
}

/**
 * A table-shaped placeholder.
 *
 * `role="status"` with a visually hidden label so a screen reader is told
 * that content is loading, rather than encountering silence.
 */
export function TableSkeleton({
  rows = 6,
  columns = 5,
  label = 'Loading',
}: {
  rows?: number;
  columns?: number;
  label?: string;
}) {
  return (
    <div className="skeleton-rows" role="status" aria-live="polite">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }, (_, rowIndex) => (
        <div className="skeleton-row" key={rowIndex}>
          {Array.from({ length: columns }, (_, columnIndex) => (
            <Skeleton
              key={columnIndex}
              width={columnIndex === 0 ? '32%' : `${Math.max(9, 22 - columnIndex * 2)}%`}
              height={columnIndex === 0 ? 14 : 12}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

/** A placeholder shaped like a detail page: header block plus sections. */
export function DetailSkeleton({ label = 'Loading' }: { label?: string }) {
  return (
    <div className="stack" role="status" aria-live="polite">
      <span className="sr-only">{label}…</span>
      <div className="card">
        <div className="skeleton-rows">
          <Skeleton width="42%" height={20} />
          <Skeleton width="64%" />
          <div className="skeleton-row">
            <Skeleton width="18%" height={26} />
            <Skeleton width="18%" height={26} />
            <Skeleton width="18%" height={26} />
          </div>
        </div>
      </div>
      <div className="card">
        <div className="skeleton-rows">
          <Skeleton width="24%" height={14} />
          <Skeleton width="90%" />
          <Skeleton width="78%" />
          <Skeleton width="84%" />
        </div>
      </div>
    </div>
  );
}

/**
 * A named-step wait.
 *
 * Used where the operation has real phases the user can be told about, rather
 * than an anonymous spinner (docs/11_FRONTEND_UI.md section 48).
 */
export function ProgressState({
  title,
  steps,
  activeIndex,
}: {
  title: string;
  steps: string[];
  activeIndex: number;
}) {
  return (
    <div className="state" role="status" aria-live="polite">
      <span className="btn__spinner" style={{ width: 18, height: 18 }} aria-hidden="true" />
      <p className="state__title">{title}</p>
      <ul className="progress-steps" style={{ textAlign: 'left' }}>
        {steps.map((step, index) => {
          const done = index < activeIndex;
          const active = index === activeIndex;
          return (
            <li
              key={step}
              className={`progress-step${done ? ' is-done' : ''}${active ? ' is-active' : ''}`}
            >
              <span className="progress-step__marker">
                {done ? (
                  <Icon name="check" size={12} />
                ) : active ? (
                  <Icon name="chevron-right" size={12} />
                ) : (
                  '·'
                )}
              </span>
              {step}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** A minimal inline "working…" line, for a section rather than a page. */
export function LoadingState({ label }: { label: string }) {
  return (
    <div className="state state--inline" role="status" aria-live="polite">
      <span className="btn__spinner" style={{ width: 16, height: 16 }} aria-hidden="true" />
      <p className="state__message">{label}…</p>
    </div>
  );
}

/* ================================================================== */
/* Empty                                                               */
/* ================================================================== */

export function EmptyState({
  title,
  message,
  icon = 'inbox',
  action,
  inline = false,
}: {
  title: string;
  message?: ReactNode;
  icon?: IconName;
  action?: ReactNode;
  inline?: boolean;
}) {
  return (
    <div className={`state${inline ? ' state--inline' : ''}`}>
      <span className="state__icon">
        <Icon name={icon} size={19} />
      </span>
      <p className="state__title">{title}</p>
      {message ? <p className="state__message">{message}</p> : null}
      {action ? <div className="state__actions">{action}</div> : null}
    </div>
  );
}

/**
 * A capability that exists in the product but has no backend endpoint yet.
 *
 * Says so plainly instead of showing an invented chart. Nothing here is
 * simulated (docs/16 section 9; Phase 11 brief sections 3, 17).
 */
export function NotAvailableYet({
  title,
  message,
  requires,
}: {
  title: string;
  message: string;
  requires?: string;
}) {
  return (
    <div className="state state--inline">
      <span className="state__icon">
        <Icon name="clock" size={19} />
      </span>
      <p className="state__title">{title}</p>
      <p className="state__message">{message}</p>
      {requires ? (
        <p className="state__message faint text-sm">Requires: {requires}</p>
      ) : null}
    </div>
  );
}

/* ================================================================== */
/* Error                                                               */
/* ================================================================== */

/**
 * A recovery hint chosen from the backend's own error code.
 *
 * The backend already writes explanatory messages, so this adds the next
 * action rather than restating the problem (Phase 11 brief section 42).
 */
function recoveryHint(code: string | null): string | null {
  switch (code) {
    case 'AI_NOT_CONFIGURED':
      return 'Set the AI provider and its API key in the backend configuration, then retry.';
    case 'AI_PROVIDER_TIMEOUT':
    case 'AI_PROVIDER_RATE_LIMITED':
    case 'AI_PROVIDER_UNAVAILABLE':
      return 'The failure and its evidence are preserved. You can retry the analysis.';
    case 'AI_PROVIDER_AUTH_FAILED':
      return 'Check the AI provider credentials in the backend configuration.';
    case 'JIRA_NOT_CONFIGURED':
      return 'Configure Jira in the backend, then verify the connection from Integrations.';
    case 'JIRA_AUTHENTICATION_FAILED':
    case 'JIRA_PERMISSION_DENIED':
      return 'Check the Jira credentials and the account permissions on the project.';
    case 'JIRA_UNAVAILABLE':
    case 'JIRA_RATE_LIMITED':
      return 'This is a temporary condition. Your draft and its approval are preserved — you can retry.';
    case 'JIRA_SUBMISSION_INDETERMINATE':
      return 'Check Jira for the issue before retrying, to avoid creating a duplicate.';
    case 'JIRA_APPROVAL_REQUIRED':
      return 'Approve the draft before submitting it.';
    case 'FILE_TOO_LARGE':
      return 'Upload a smaller report, or split the run.';
    case 'UNSUPPORTED_FORMAT':
    case 'INVALID_XML':
    case 'INVALID_JSON':
      return 'Choose a supported JUnit XML, TestNG XML or JSON test report.';
    case 'DUPLICATE_RUN':
      // The backend already says the run was ingested; the hint adds only
      // the next step rather than repeating it.
      return 'Open the existing run from Test Runs.';
    default:
      return null;
  }
}

interface ErrorStateProps {
  title?: string;
  error: unknown;
  onRetry?: () => void;
  retryLabel?: string;
  inline?: boolean;
  action?: ReactNode;
}

/**
 * A full-block error.
 *
 * Prefers the backend's own message, keeps the machine-readable code visible
 * for support, and never shows a stack trace (Phase 11 brief section 42).
 */
export function ErrorState({
  title,
  error,
  onRetry,
  retryLabel = 'Retry',
  inline = false,
  action,
}: ErrorStateProps) {
  const code = errorCode(error);
  const heading =
    title ??
    (error instanceof NetworkError
      ? 'The backend could not be reached'
      : error instanceof ApiError && error.status === 404
        ? 'Not found'
        : 'This could not be loaded');
  const hint = recoveryHint(code);

  return (
    <div className={`state state--error${inline ? ' state--inline' : ''}`} role="alert">
      <span className="state__icon">
        <Icon name="alert" size={19} />
      </span>
      <p className="state__title">{heading}</p>
      <p className="state__message">{describeError(error)}</p>
      {hint ? <p className="state__message text-sm">{hint}</p> : null}
      {code ? (
        <p className="text-xs faint mono" style={{ marginTop: 2 }}>
          {code}
        </p>
      ) : null}
      {onRetry || action ? (
        <div className="state__actions">
          {onRetry ? (
            <Button icon="refresh" onClick={onRetry}>
              {retryLabel}
            </Button>
          ) : null}
          {action}
        </div>
      ) : null}
    </div>
  );
}

/** A compact error for one section of an otherwise working page. */
export function InlineError({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  const code = errorCode(error);
  return (
    <div className="inline-error" role="alert">
      <span className="inline-error__icon">
        <Icon name="alert" size={15} />
      </span>
      <div className="inline-error__body">
        <div>{describeError(error)}</div>
        {code ? <div className="inline-error__code">{code}</div> : null}
      </div>
      {onRetry ? (
        <Button size="sm" icon="refresh" onClick={onRetry}>
          Retry
        </Button>
      ) : null}
    </div>
  );
}

/**
 * Render the right state for a query result.
 *
 * A single place decides loading vs error vs empty vs content, so no screen
 * can accidentally render a blank page for one of them.
 */
export function QueryBoundary<T>({
  query,
  skeleton,
  isEmpty,
  empty,
  errorTitle,
  children,
}: {
  query: { data: T | null; isLoading: boolean; error: unknown; refetch: () => void };
  skeleton: ReactNode;
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
  errorTitle?: string;
  children: (data: T) => ReactNode;
}) {
  if (query.isLoading) return <>{skeleton}</>;
  if (query.error && query.data === null) {
    return <ErrorState title={errorTitle} error={query.error} onRetry={query.refetch} />;
  }
  if (query.data === null) return <>{skeleton}</>;
  if (isEmpty?.(query.data) && empty) return <>{empty}</>;
  return <>{children(query.data)}</>;
}
