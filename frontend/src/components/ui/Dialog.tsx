/**
 * Modal dialog, side drawer and confirmation dialog.
 *
 * All three share one accessible implementation: labelled by their heading,
 * closable with Escape, focus moved in on open and returned on close, and
 * background scrolling locked while open
 * (docs/11_FRONTEND_UI.md sections 58, 66; Phase 11 brief sections 13, 39).
 */

import type { ReactNode } from 'react';
import { useCallback, useEffect, useId, useRef } from 'react';

import { Icon } from './Icon';
import { Button, IconButton } from './primitives';

/** Focusable descendants, in document order. */
const FOCUSABLE =
  'a[href],button:not([disabled]),textarea:not([disabled]),input:not([disabled]),select:not([disabled]),[tabindex]:not([tabindex="-1"])';

function useDialogBehaviour(open: boolean, onClose: () => void) {
  const panelRef = useRef<HTMLDivElement>(null);
  const restoreRef = useRef<HTMLElement | null>(null);

  /*
   * `onClose` is held in a ref so it can be called from the key handler
   * WITHOUT appearing in the effect's dependencies.
   *
   * Callers pass an inline arrow, so its identity changes on every render.
   * With it in the dependency list this whole effect tore down and re-ran on
   * each keystroke: the cleanup returned focus to the trigger, the effect
   * then moved focus to the dialog's first control, and the rest of the
   * user's typing landed on the close button. Typing into any dialog field
   * was effectively impossible.
   */
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;

    restoreRef.current = document.activeElement as HTMLElement | null;

    // Move focus into the dialog: the first control if there is one, the
    // panel itself otherwise. Without this, keyboard focus stays behind the
    // overlay on content the user cannot see.
    const panel = panelRef.current;
    const firstFocusable = panel?.querySelector<HTMLElement>(FOCUSABLE);
    (firstFocusable ?? panel)?.focus();

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab' || !panel) return;

      // Keep Tab inside the dialog; escaping into the page behind it would
      // let the user operate controls they cannot see.
      const focusable = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.removeEventListener('keydown', onKeyDown, true);
      document.body.style.overflow = previousOverflow;
      restoreRef.current?.focus?.();
    };
    // Deliberately keyed on `open` alone — see the note on onCloseRef above.
  }, [open]);

  return panelRef;
}

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  footerNote?: ReactNode;
  /** `drawer` slides in from the right, for long-form review content. */
  variant?: 'modal' | 'drawer';
  wide?: boolean;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  footerNote,
  variant = 'modal',
  wide = false,
}: DialogProps) {
  const panelRef = useDialogBehaviour(open, onClose);
  const titleId = useId();
  const descriptionId = useId();

  const onOverlayClick = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      if (event.target === event.currentTarget) onClose();
    },
    [onClose],
  );

  if (!open) return null;

  const isDrawer = variant === 'drawer';

  return (
    <div
      className={`overlay ${isDrawer ? 'overlay--right' : 'overlay--center'}`}
      onClick={onOverlayClick}
    >
      <div
        ref={panelRef}
        className={isDrawer ? 'drawer' : `dialog${wide ? ' dialog--wide' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        tabIndex={-1}
      >
        <header className="dialog__header">
          <div className="dialog__heading">
            <h2 className="dialog__title" id={titleId}>
              {title}
            </h2>
            {description ? (
              <p className="dialog__description" id={descriptionId}>
                {description}
              </p>
            ) : null}
          </div>
          <IconButton icon="close" label="Close" onClick={onClose} />
        </header>
        <div className="dialog__body">{children}</div>
        {footer || footerNote ? (
          <footer className="dialog__footer">
            {footerNote ? <p className="dialog__footer-note">{footerNote}</p> : null}
            {footer}
          </footer>
        ) : null}
      </div>
    </div>
  );
}

interface ConfirmationDialogProps {
  open: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  title: string;
  /** Say plainly what will happen — including what will NOT happen. */
  description: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  /** Use for anything outward-facing or hard to reverse. */
  destructive?: boolean;
  loading?: boolean;
  children?: ReactNode;
}

/**
 * Confirmation for a consequential action.
 *
 * Required before anything outward-facing or hard to undo: submitting to
 * Jira, accepting a quarantine recommendation, rejecting a draft, overriding
 * a classification (docs/11_FRONTEND_UI.md section 66).
 */
export function ConfirmationDialog({
  open,
  onCancel,
  onConfirm,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Cancel',
  destructive = false,
  loading = false,
  children,
}: ConfirmationDialogProps) {
  return (
    <Dialog
      open={open}
      onClose={loading ? () => undefined : onCancel}
      title={title}
      description={description}
      footer={
        <>
          <Button onClick={onCancel} disabled={loading}>
            {cancelLabel}
          </Button>
          <Button
            variant={destructive ? 'danger' : 'primary'}
            onClick={onConfirm}
            loading={loading}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      {children}
    </Dialog>
  );
}

/** A dismissible inline panel used for evidence detail inside a page. */
export function Disclosure({
  summary,
  children,
  defaultOpen = false,
}: {
  summary: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  return (
    <details open={defaultOpen} className="disclosure">
      <summary className="disclosure__summary">
        <Icon name="chevron-right" size={12} className="disclosure__chevron" />
        {summary}
      </summary>
      <div className="disclosure__body">{children}</div>
    </details>
  );
}
