/**
 * Core UI primitives: buttons, badges, cards, metadata, inputs.
 *
 * These are the pieces every screen is assembled from. Keeping them here — as
 * one small set rather than several near-identical variants — is what makes
 * ten screens read as one product (docs/11_FRONTEND_UI.md section 63).
 */

import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react';
import { forwardRef, useId } from 'react';
import { Link } from 'react-router-dom';

import { Icon } from './Icon';
import type { IconName } from './Icon';
import type { Tone } from '../../services/display';

/* ================================================================== */
/* Badge                                                               */
/* ================================================================== */

interface BadgeProps {
  children: ReactNode;
  tone?: Tone;
  icon?: IconName;
  size?: 'sm' | 'md';
  square?: boolean;
  title?: string;
}

/**
 * A status pill.
 *
 * Always renders its label as text. Tone adds colour on top of the word; it
 * never replaces it, so the badge stays readable in monochrome and to anyone
 * who cannot separate the hues (docs/11_FRONTEND_UI.md section 58).
 */
export function Badge({
  children,
  tone = 'neutral',
  icon,
  size = 'md',
  square = false,
  title,
}: BadgeProps) {
  const classes = [
    'badge',
    `badge--${tone}`,
    size === 'sm' ? 'badge--sm' : '',
    square ? 'badge--square' : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <span className={classes} title={title}>
      {icon ? <Icon name={icon} size={size === 'sm' ? 10 : 12} /> : null}
      <span className="badge__text">{children}</span>
    </span>
  );
}

/**
 * The demo-data marker.
 *
 * Rendered wherever a record carries `is_demo_data`, so seeded demonstration
 * data can never be mistaken for a real test result
 * (docs/11_FRONTEND_UI.md sections 6, 46, 60).
 */
export function DemoBadge({ size = 'sm' }: { size?: 'sm' | 'md' }) {
  return (
    <span
      className={`badge badge--demo${size === 'sm' ? ' badge--sm' : ''}`}
      title="Seeded demonstration data, not a real test result."
    >
      <span className="badge__text">Demo</span>
    </span>
  );
}

/* ================================================================== */
/* Button                                                              */
/* ================================================================== */

type ButtonVariant = 'default' | 'primary' | 'danger' | 'ghost';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: 'sm' | 'md' | 'lg';
  icon?: IconName;
  iconAfter?: IconName;
  /** Shows a spinner and blocks re-entry while the action is in flight. */
  loading?: boolean;
  block?: boolean;
}

export function Button({
  variant = 'default',
  size = 'md',
  icon,
  iconAfter,
  loading = false,
  block = false,
  children,
  className,
  disabled,
  ...rest
}: ButtonProps) {
  const classes = [
    'btn',
    variant !== 'default' ? `btn--${variant}` : '',
    size !== 'md' ? `btn--${size}` : '',
    block ? 'btn--block' : '',
    className ?? '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <button
      type="button"
      className={classes}
      disabled={disabled || loading}
      // Announces the pending state to assistive technology, which cannot
      // see the spinner.
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? (
        <span className="btn__spinner" aria-hidden="true" />
      ) : icon ? (
        <Icon name={icon} size={size === 'sm' ? 12 : 14} />
      ) : null}
      {children}
      {iconAfter && !loading ? (
        <Icon name={iconAfter} size={size === 'sm' ? 12 : 14} />
      ) : null}
    </button>
  );
}

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: IconName;
  /** Required: an icon-only control still needs an accessible name. */
  label: string;
  variant?: ButtonVariant;
  size?: number;
}

/**
 * An icon-only control.
 *
 * Forwards its ref so a caller can return focus to it — the shell does this
 * when the navigation drawer closes, so keyboard focus lands back on the
 * button that opened it rather than at the top of the document.
 */
export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(
  function IconButton(
    { icon, label, variant = 'ghost', size = 15, className, ...rest },
    ref,
  ) {
    const classes = [
      'btn',
      'btn--icon',
      variant !== 'default' ? `btn--${variant}` : '',
      className ?? '',
    ]
      .filter(Boolean)
      .join(' ');

    return (
      <button
        ref={ref}
        type="button"
        className={classes}
        aria-label={label}
        title={label}
        {...rest}
      >
        <Icon name={icon} size={size} />
      </button>
    );
  },
);

/** A link that looks like a button. Used for navigation, never for actions. */
export function LinkButton({
  to,
  children,
  variant = 'default',
  size = 'md',
  icon,
  iconAfter,
}: {
  to: string;
  children: ReactNode;
  variant?: ButtonVariant;
  size?: 'sm' | 'md' | 'lg';
  icon?: IconName;
  iconAfter?: IconName;
}) {
  const classes = [
    'btn',
    variant !== 'default' ? `btn--${variant}` : '',
    size !== 'md' ? `btn--${size}` : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <Link to={to} className={classes}>
      {icon ? <Icon name={icon} size={size === 'sm' ? 12 : 14} /> : null}
      {children}
      {iconAfter ? <Icon name={iconAfter} size={size === 'sm' ? 12 : 14} /> : null}
    </Link>
  );
}

/* ================================================================== */
/* Card                                                                */
/* ================================================================== */

interface CardProps {
  title?: ReactNode;
  subtitle?: ReactNode;
  icon?: IconName;
  actions?: ReactNode;
  footer?: ReactNode;
  /**
   * A coloured rail, header wash and tinted icon marking the card's
   * semantic role. Two of these are reserved product-wide: `violet` means
   * AI inference, `info` means evidence and source material.
   */
  accent?: 'accent' | 'error' | 'warn' | 'ok' | 'violet' | 'info';
  /** Removes body padding, for a card whose body is a table. */
  flush?: boolean;
  children?: ReactNode;
  id?: string;
}

export function Card({
  title,
  subtitle,
  icon,
  actions,
  footer,
  accent,
  flush = false,
  children,
  id,
}: CardProps) {
  return (
    <section className={`card${accent ? ` card--${accent}` : ''}`} id={id}>
      {title !== undefined ? (
        <header className="card__header">
          <div className="card__header-text">
            <h2 className="card__title">
              {icon ? <Icon name={icon} size={13} /> : null}
              {title}
            </h2>
            {subtitle ? <p className="card__subtitle">{subtitle}</p> : null}
          </div>
          {actions ? <div className="card__actions">{actions}</div> : null}
        </header>
      ) : null}
      {children !== undefined ? (
        <div className={flush ? 'card__body card__body--flush' : 'card__body'}>
          {children}
        </div>
      ) : null}
      {footer ? <div className="card__footer">{footer}</div> : null}
    </section>
  );
}

export function SectionHeader({
  title,
  note,
  actions,
}: {
  title: ReactNode;
  note?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="section-header">
      <h3 className="section-header__title">{title}</h3>
      {note ? <span className="section-header__note">{note}</span> : null}
      {actions ? <span style={{ marginLeft: 'auto' }}>{actions}</span> : null}
    </div>
  );
}

/* ================================================================== */
/* Stat card                                                           */
/* ================================================================== */

interface StatCardProps {
  label: string;
  /** `null` renders as "not available", never as zero. */
  value: string | number | null;
  meta?: ReactNode;
  tone?: 'ok' | 'warn' | 'error' | 'accent';
  to?: string;
  /** Shown instead of the value when the measurement does not exist. */
  unavailableLabel?: string;
}

export function StatCard({
  label,
  value,
  meta,
  tone,
  to,
  unavailableLabel = 'Not available',
}: StatCardProps) {
  const available = value !== null && value !== undefined;
  const body = (
    <>
      <span className="stat__label">{label}</span>
      <span className={`stat__value${available ? '' : ' stat__value--unavailable'}`}>
        {available ? value : unavailableLabel}
      </span>
      {meta ? <span className="stat__meta">{meta}</span> : null}
    </>
  );

  const classes = `stat${tone && available ? ` stat--${tone}` : ''}`;

  if (to) {
    return (
      <Link className={classes} to={to}>
        {body}
      </Link>
    );
  }
  return <div className={classes}>{body}</div>;
}

/* ================================================================== */
/* Metadata                                                            */
/* ================================================================== */

export function Meta({
  label,
  children,
  mono = false,
  muted = false,
}: {
  label: string;
  children: ReactNode;
  mono?: boolean;
  muted?: boolean;
}) {
  const classes = [
    'meta__value',
    mono ? 'meta__value--mono' : '',
    muted ? 'meta__value--muted' : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className="meta">
      <div className="meta__label">{label}</div>
      <div className={classes}>{children}</div>
    </div>
  );
}

export function MetaList({
  children,
  narrow = false,
}: {
  children: ReactNode;
  narrow?: boolean;
}) {
  return (
    <div className={`meta-list${narrow ? ' meta-list--narrow' : ''}`}>{children}</div>
  );
}

/** An identifier rendered compactly, with the full value on hover. */
export function TechId({ value }: { value: string | null | undefined }) {
  if (!value) return <span className="faint">—</span>;
  return (
    <span className="tech-id" title={value}>
      {value.length > 12 ? `${value.slice(0, 8)}…` : value}
    </span>
  );
}

/* ================================================================== */
/* Callouts                                                            */
/* ================================================================== */

export function Note({
  children,
  tone = 'neutral',
  icon = 'info',
}: {
  children: ReactNode;
  tone?: 'neutral' | 'warn' | 'info' | 'accent';
  icon?: IconName;
}) {
  return (
    <div className={`note${tone !== 'neutral' ? ` note--${tone}` : ''}`}>
      <span className="note__icon">
        <Icon name={icon} size={14} />
      </span>
      <div>{children}</div>
    </div>
  );
}

/* ================================================================== */
/* Form controls                                                       */
/* ================================================================== */

interface FieldProps {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  children: (props: { id: string; describedBy: string | undefined }) => ReactNode;
}

/**
 * Wraps a control with its label, hint and error, wired together by id.
 *
 * The render-prop shape exists so the association cannot be forgotten: the
 * control receives the id and `aria-describedby` it must use.
 */
export function Field({ label, hint, error, children }: FieldProps) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined;

  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        {label}
      </label>
      {children({ id, describedBy })}
      {hint ? (
        <span className="field__hint" id={hintId}>
          {hint}
        </span>
      ) : null}
      {error ? (
        <span className="field__error" id={errorId}>
          {error}
        </span>
      ) : null}
    </div>
  );
}

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`input ${props.className ?? ''}`} />;
}

export function TextArea({
  mono = false,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { mono?: boolean }) {
  return (
    <textarea
      {...props}
      className={`textarea${mono ? ' textarea--mono' : ''} ${props.className ?? ''}`}
    />
  );
}

interface SelectOption {
  value: string;
  label: string;
}

interface SelectProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, 'children'> {
  options: SelectOption[];
  /** Label for the "no filter applied" choice. */
  placeholder?: string;
}

export function Select({ options, placeholder, ...rest }: SelectProps) {
  return (
    <select {...rest} className={`select ${rest.className ?? ''}`}>
      {placeholder !== undefined ? <option value="">{placeholder}</option> : null}
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  );
}

interface SearchInputProps {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  label: string;
  id?: string;
}

export function SearchInput({
  value,
  onChange,
  placeholder,
  label,
  id,
}: SearchInputProps) {
  const generated = useId();
  const inputId = id ?? generated;
  return (
    <div className="search">
      <label className="sr-only" htmlFor={inputId}>
        {label}
      </label>
      <span className="search__icon">
        <Icon name="search" size={14} />
      </span>
      <input
        id={inputId}
        className="input"
        type="search"
        value={value}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
      />
      {value ? (
        <button
          type="button"
          className="search__clear"
          onClick={() => onChange('')}
          aria-label="Clear search"
        >
          <Icon name="close" size={12} />
        </button>
      ) : null}
    </div>
  );
}
