/**
 * Technical evidence presentation: code, logs, stack traces, availability.
 *
 * The rule throughout: the original content is preserved exactly. Nothing is
 * reformatted, summarised, truncated for display without saying so, or
 * invented when absent (docs/11_FRONTEND_UI.md sections 25, 26, 27, 28, 50).
 */

import { useCallback, useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import { Icon } from '../ui/Icon';
import { Badge, IconButton } from '../ui/primitives';
import { formatBytes, humanize } from '../../services/display';
import type { EvidenceType } from '../../services/types';

/* ================================================================== */
/* Code / log / trace viewer                                           */
/* ================================================================== */

interface CodeBlockProps {
  label: string;
  content: string | null | undefined;
  /** Shown when there is no content. Says what is missing, not "empty". */
  emptyMessage?: string;
  /** Soft-wrap long lines. Right for messages, wrong for stack traces. */
  wrap?: boolean;
  tall?: boolean;
  /** Case-insensitive substring to highlight, e.g. the active search term. */
  highlight?: string;
  actions?: ReactNode;
  /** Line-level classification, used to lift application frames in a trace. */
  lineClass?: (line: string) => string | undefined;
}

/**
 * A monospace viewer for logs, traces and raw error text.
 *
 * Long content scrolls inside the block rather than stretching the page, and
 * a copy control is offered because the first thing a QA engineer does with a
 * stack trace is paste it somewhere else.
 */
export function CodeBlock({
  label,
  content,
  emptyMessage = 'Not captured for this failure.',
  wrap = false,
  tall = false,
  highlight,
  actions,
  lineClass,
}: CodeBlockProps) {
  const [copied, setCopied] = useState(false);

  const copy = useCallback(() => {
    if (!content) return;
    // The clipboard API is unavailable over plain HTTP on some hosts; failing
    // silently is better than an error the user cannot act on.
    void navigator.clipboard
      ?.writeText(content)
      .then(() => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1600);
      })
      .catch(() => undefined);
  }, [content]);

  const lines = useMemo(() => (content ? content.split('\n') : []), [content]);
  const needle = highlight?.trim().toLowerCase() ?? '';

  return (
    <div className="code-block">
      <div className="code-block__bar">
        <span>{label}</span>
        {content ? (
          <span className="faint" style={{ textTransform: 'none', letterSpacing: 0 }}>
            {lines.length} {lines.length === 1 ? 'line' : 'lines'}
          </span>
        ) : null}
        <span className="code-block__bar-actions">
          {actions}
          {content ? (
            <IconButton
              icon={copied ? 'check' : 'copy'}
              label={copied ? 'Copied' : `Copy ${label.toLowerCase()}`}
              size={13}
              onClick={copy}
            />
          ) : null}
        </span>
      </div>
      {content ? (
        <pre
          className={[
            'code-block__pre',
            wrap ? 'code-block__pre--wrap' : '',
            tall ? 'code-block__pre--tall' : '',
          ]
            .filter(Boolean)
            .join(' ')}
          tabIndex={0}
        >
          {lines.map((line, index) => {
            const extra = lineClass?.(line);
            const matched = needle !== '' && line.toLowerCase().includes(needle);
            const className = [
              'code-line',
              matched ? 'code-line--match' : '',
              extra ?? '',
            ]
              .filter(Boolean)
              .join(' ');
            return (
              <code className={className} key={index}>
                {line === '' ? ' ' : line}
              </code>
            );
          })}
        </pre>
      ) : (
        <p className="code-block__empty">{emptyMessage}</p>
      )}
    </div>
  );
}

/**
 * Frames that are more likely to be the code under test than framework
 * internals.
 *
 * This is a readability aid only — it lifts lines that do not look like
 * runtime, standard-library or test-framework frames. It makes no claim about
 * the cause, and nothing in the product depends on it.
 */
const FRAMEWORK_FRAME = /(^|[/\\.])(java\.|javax\.|jdk\.|sun\.|org\.junit|org\.testng|org\.apache\.maven|site-packages|node_modules|_pytest|unittest|pytest|selenium\.webdriver\.remote)/i;

export function applicationFrameClass(line: string): string | undefined {
  const trimmed = line.trim();
  if (!trimmed.startsWith('at ') && !trimmed.startsWith('File ')) return undefined;
  return FRAMEWORK_FRAME.test(trimmed) ? undefined : 'code-line--app';
}

/**
 * A stack trace with a search box.
 *
 * Long traces are navigable rather than a wall of text
 * (docs/11_FRONTEND_UI.md section 27).
 */
export function StackTraceViewer({
  trace,
  exceptionType,
}: {
  trace: string | null;
  exceptionType?: string | null;
}) {
  const [filter, setFilter] = useState('');

  return (
    <div className="stack stack--tight">
      {exceptionType ? (
        <div className="row">
          <span className="meta__label">Exception</span>
          <span className="mono">{exceptionType}</span>
        </div>
      ) : null}
      {trace ? (
        <label className="search" style={{ maxWidth: 320 }}>
          <span className="sr-only">Find in stack trace</span>
          <span className="search__icon">
            <Icon name="search" size={13} />
          </span>
          <input
            className="input"
            type="search"
            value={filter}
            placeholder="Find in trace…"
            onChange={(event) => setFilter(event.target.value)}
          />
        </label>
      ) : null}
      <CodeBlock
        label="Stack trace"
        content={trace}
        emptyMessage="No stack trace was captured for this failure."
        tall
        highlight={filter}
        lineClass={applicationFrameClass}
      />
    </div>
  );
}

/* ================================================================== */
/* Evidence availability                                               */
/* ================================================================== */

/** The evidence kinds a QA engineer looks for first, in that order. */
const PRIMARY_EVIDENCE: EvidenceType[] = [
  'ERROR_MESSAGE',
  'STACK_TRACE',
  'LOG',
  'SCREENSHOT',
  'HTTP_RESPONSE',
  'ASSERTION_RESULT',
  'ENVIRONMENT_METADATA',
];

const EVIDENCE_LABELS: Partial<Record<EvidenceType, string>> = {
  ERROR_MESSAGE: 'Error message',
  STACK_TRACE: 'Stack trace',
  LOG: 'Logs',
  SCREENSHOT: 'Screenshot',
  HTTP_RESPONSE: 'HTTP response',
  ASSERTION_RESULT: 'Assertion result',
  ENVIRONMENT_METADATA: 'Environment metadata',
  TEST_METADATA: 'Test metadata',
  EXECUTION_METADATA: 'Execution metadata',
  LOCATOR_ERROR: 'Locator error',
  TIMEOUT: 'Timeout',
  HISTORICAL_RESULT: 'Historical result',
  OTHER: 'Other',
};

export function evidenceLabel(type: EvidenceType | string | null): string {
  if (!type) return 'Unknown';
  return EVIDENCE_LABELS[type as EvidenceType] ?? humanize(String(type));
}

export interface EvidencePresence {
  evidence_type: EvidenceType;
  is_available: boolean;
  has_inline_content?: boolean;
  has_file_reference?: boolean;
  content_size_bytes?: number | null;
}

/**
 * What evidence exists, and what does not.
 *
 * Absence is stated explicitly rather than left blank, so a missing
 * screenshot is visibly missing rather than silently unmentioned
 * (docs/11_FRONTEND_UI.md section 50).
 */
export function EvidenceMatrix({ items }: { items: EvidencePresence[] }) {
  const byType = new Map<string, EvidencePresence>();
  for (const item of items) {
    const existing = byType.get(item.evidence_type);
    // Prefer an available record over an unavailable one of the same kind.
    if (!existing || (!existing.is_available && item.is_available)) {
      byType.set(item.evidence_type, item);
    }
  }

  const extra = items
    .map((item) => item.evidence_type)
    .filter((type) => !PRIMARY_EVIDENCE.includes(type));
  const order = [...PRIMARY_EVIDENCE, ...Array.from(new Set(extra))];

  return (
    <ul className="evidence-grid">
      {order.map((type) => {
        const item = byType.get(type);
        const present = Boolean(item?.is_available);
        return (
          <li
            key={type}
            className={`evidence-chip evidence-chip--${present ? 'present' : 'absent'}`}
          >
            <span className="evidence-chip__mark">
              <Icon name={present ? 'check' : 'cross'} size={13} />
            </span>
            <span className="evidence-chip__name">{evidenceLabel(type)}</span>
            <span className="evidence-chip__note">
              {!item
                ? 'Not provided'
                : !present
                  ? 'Unavailable'
                  : item.content_size_bytes
                    ? formatBytes(item.content_size_bytes)
                    : item.has_file_reference
                      ? 'File'
                      : 'Present'}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * A screenshot reference.
 *
 * The backend stores a reference but exposes no artifact-fetch endpoint yet,
 * so the reference is shown and the absence of the image is stated. A
 * placeholder image presented as the real screenshot is exactly what
 * docs/11_FRONTEND_UI.md section 28 forbids.
 */
export function ScreenshotReference({
  reference,
  available,
}: {
  reference: string | null;
  available: boolean;
}) {
  return (
    <div className="note">
      <span className="note__icon">
        <Icon name="file" size={14} />
      </span>
      <div>
        <div>
          {available
            ? 'A screenshot was captured for this failure.'
            : 'No screenshot is available for this failure.'}
        </div>
        {reference ? (
          <div className="text-sm muted" style={{ marginTop: 2 }}>
            Reference: <span className="mono">{reference}</span>
          </div>
        ) : null}
        {available ? (
          <div className="text-sm faint" style={{ marginTop: 2 }}>
            The artifact itself is stored by the backend and is not yet
            retrievable through the API.
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** A labelled group of evidence entries with a count. */
export function EvidenceGroup({
  title,
  count,
  children,
}: {
  title: string;
  count?: number;
  children: ReactNode;
}) {
  return (
    <div className="stack stack--tight">
      <div className="row">
        <span className="meta__label">{title}</span>
        {count !== undefined ? (
          <Badge tone="neutral" size="sm">
            {count}
          </Badge>
        ) : null}
      </div>
      {children}
    </div>
  );
}
