/**
 * Loading / empty / error primitives.
 *
 * Every screen must handle these states, and an error must say what failed
 * and what the user can do next rather than "Something went wrong"
 * (docs/11_FRONTEND_UI.md sections 47, 48, 49, 68).
 */

import type { ReactNode } from 'react';

interface LoadingStateProps {
  /** What is being loaded, e.g. "Checking backend status". */
  label: string;
}

export function LoadingState({ label }: LoadingStateProps) {
  return (
    <div className="state-block" role="status" aria-live="polite">
      <p className="state-block__title">{label}…</p>
    </div>
  );
}

interface EmptyStateProps {
  title: string;
  message?: string;
  action?: ReactNode;
}

export function EmptyState({ title, message, action }: EmptyStateProps) {
  return (
    <div className="state-block">
      <p className="state-block__title">{title}</p>
      {message ? <p className="state-block__message">{message}</p> : null}
      {action}
    </div>
  );
}

interface ErrorStateProps {
  title: string;
  message: string;
  /** Recovery action. Provide one whenever the error is recoverable. */
  onRetry?: () => void;
  retryLabel?: string;
}

export function ErrorState({
  title,
  message,
  onRetry,
  retryLabel = 'Retry',
}: ErrorStateProps) {
  return (
    <div className="state-block state-block--error" role="alert">
      <p className="state-block__title">{title}</p>
      <p className="state-block__message">{message}</p>
      {onRetry ? (
        <button type="button" className="button" onClick={onRetry}>
          {retryLabel}
        </button>
      ) : null}
    </div>
  );
}
