/**
 * Toast notifications.
 *
 * One mechanism for every confirmation and failure message in the product —
 * never `alert()` (Phase 11 brief section 38).
 *
 * A toast reports what the backend confirmed. A success toast is only ever
 * raised from a resolved response, never from the click that started the
 * request (docs/11_FRONTEND_UI.md section 67).
 */

import type { ReactNode } from 'react';
import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';

import { Icon } from './Icon';
import type { IconName } from './Icon';

export type ToastTone = 'success' | 'error' | 'warning' | 'info';

interface Toast {
  id: number;
  tone: ToastTone;
  title: string;
  message?: ReactNode;
  action?: ReactNode;
}

interface ToastInput {
  tone?: ToastTone;
  title: string;
  message?: ReactNode;
  action?: ReactNode;
  /** Milliseconds before auto-dismiss; 0 keeps it until dismissed. */
  durationMs?: number;
}

interface ToastApi {
  push: (toast: ToastInput) => void;
  success: (title: string, message?: ReactNode) => void;
  error: (title: string, message?: ReactNode) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

const TONE_ICONS: Record<ToastTone, IconName> = {
  success: 'check',
  error: 'alert',
  warning: 'alert',
  info: 'info',
};

const DEFAULT_DURATION_MS = 6000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const push = useCallback(
    ({ tone = 'info', title, message, action, durationMs }: ToastInput) => {
      const id = nextId.current++;
      setToasts((current) => [...current, { id, tone, title, message, action }]);

      // Errors persist by default: a message explaining what failed and what
      // to do next should not vanish while the user is still reading it.
      const duration = durationMs ?? (tone === 'error' ? 0 : DEFAULT_DURATION_MS);
      if (duration > 0) {
        window.setTimeout(() => dismiss(id), duration);
      }
    },
    [dismiss],
  );

  const api = useMemo<ToastApi>(
    () => ({
      push,
      success: (title, message) => push({ tone: 'success', title, message }),
      error: (title, message) => push({ tone: 'error', title, message }),
    }),
    [push],
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      {/*
        `aria-live="polite"` so a confirmation is announced without
        interrupting. A named region rather than `role="status"`: the toast
        container is permanently mounted and empty most of the time, and a
        second always-present status landmark competes with the genuine ones
        that screens use to announce loading and results.
      */}
      <div
        className="toast-region"
        role="region"
        aria-label="Notifications"
        aria-live="polite"
        aria-atomic="false"
      >
        {toasts.map((toast) => (
          <div key={toast.id} className={`toast toast--${toast.tone}`}>
            <span className="toast__icon">
              <Icon name={TONE_ICONS[toast.tone]} size={16} />
            </span>
            <div className="toast__body">
              <p className="toast__title">{toast.title}</p>
              {toast.message ? <p className="toast__message">{toast.message}</p> : null}
              {toast.action ? <div className="toast__action">{toast.action}</div> : null}
            </div>
            <button
              type="button"
              className="toast__close"
              onClick={() => dismiss(toast.id)}
              aria-label={`Dismiss: ${toast.title}`}
            >
              <Icon name="close" size={13} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used inside a ToastProvider.');
  }
  return context;
}
