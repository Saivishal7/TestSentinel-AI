/**
 * Execution history presentation.
 *
 * The PASS/FAIL strip is the primary way a QA engineer recognises
 * instability, so it is built to be scanned: fixed cells, a glyph as well as
 * a colour, and the execution under investigation marked structurally
 * (docs/11_FRONTEND_UI.md sections 29, 58).
 *
 * The order is the backend's. The frontend never re-sorts a canonical
 * sequence — the meaning of "recent" belongs to the history service
 * (Phase 11 brief section 23).
 */

import { Link } from 'react-router-dom';

import { Icon } from '../ui/Icon';
import { executionGlyph, formatDateTime, formatRelative } from '../../services/display';
import type { ExecutionStatus, HistoricalExecution } from '../../services/types';

const CELL_CLASS: Record<ExecutionStatus, string> = {
  PASS: 'timeline__cell--pass',
  FAIL: 'timeline__cell--fail',
  ERROR: 'timeline__cell--fail',
  BLOCKED: 'timeline__cell--warn',
  SKIPPED: 'timeline__cell--skipped',
  UNKNOWN: '',
};

/**
 * The PASS/FAIL strip.
 *
 * `executions` arrives in the backend's own order and is rendered in it.
 * Each cell states its status in text for assistive technology, so the row
 * is not a wall of unlabelled colour.
 */
export function ExecutionStrip({
  executions,
  currentExecutionId,
  linkTo,
}: {
  executions: HistoricalExecution[];
  currentExecutionId?: string | null;
  /** Where a cell navigates. Omitted makes the strip non-interactive. */
  linkTo?: (execution: HistoricalExecution) => string;
}) {
  if (executions.length === 0) {
    return (
      <p className="muted text-sm">
        No execution history is available for this test yet.
      </p>
    );
  }

  return (
    <div className="stack stack--tight">
      <ol className="timeline">
        {executions.map((execution) => {
          const isCurrent = execution.id === currentExecutionId;
          const className = [
            'timeline__cell',
            CELL_CLASS[execution.status],
            isCurrent ? 'timeline__cell--current' : '',
          ]
            .filter(Boolean)
            .join(' ');
          const title = `${execution.status} · ${formatDateTime(execution.executed_at)}${
            execution.test_run?.name ? ` · ${execution.test_run.name}` : ''
          }${isCurrent ? ' · this execution' : ''}`;

          const inner = (
            <>
              <span aria-hidden="true">{executionGlyph(execution.status)}</span>
              <span className="sr-only">
                {execution.status} on {formatDateTime(execution.executed_at)}
                {isCurrent ? ' (this execution)' : ''}
              </span>
            </>
          );

          return (
            <li key={execution.id}>
              {linkTo ? (
                <Link className={className} to={linkTo(execution)} title={title}>
                  {inner}
                </Link>
              ) : (
                <span className={className} title={title}>
                  {inner}
                </span>
              )}
            </li>
          );
        })}
      </ol>
      <div className="timeline__legend">
        <span className="timeline__legend-item">
          <span className="timeline__cell timeline__cell--pass" aria-hidden="true">
            ✓
          </span>
          Pass
        </span>
        <span className="timeline__legend-item">
          <span className="timeline__cell timeline__cell--fail" aria-hidden="true">
            ✕
          </span>
          Fail
        </span>
        <span className="timeline__legend-item">
          <span className="timeline__cell timeline__cell--skipped" aria-hidden="true">
            –
          </span>
          Skipped / not counted
        </span>
        <span className="faint">Oldest to newest, as ordered by the backend.</span>
      </div>
    </div>
  );
}

export type EventTone = 'ok' | 'error' | 'warn' | 'accent' | 'info' | 'neutral';

export interface TimelineEvent {
  id: string;
  tone: EventTone;
  title: React.ReactNode;
  meta?: React.ReactNode;
  timestamp?: string | null;
}

/**
 * A chronological event list.
 *
 * Used for the review history and the Jira draft lifecycle, where the point
 * is the sequence of decisions rather than a count.
 */
export function EventTimeline({ events }: { events: TimelineEvent[] }) {
  if (events.length === 0) {
    return <p className="muted text-sm">No recorded activity.</p>;
  }
  return (
    <ol className="events">
      {events.map((event) => (
        <li className="event" key={event.id}>
          <span
            className={`event__dot${event.tone !== 'neutral' ? ` event__dot--${event.tone}` : ''}`}
            aria-hidden="true"
          />
          <div className="event__body">
            <div className="event__title">{event.title}</div>
            <div className="event__meta">
              {event.timestamp ? (
                <span title={formatDateTime(event.timestamp)}>
                  {formatRelative(event.timestamp)}
                </span>
              ) : null}
              {event.timestamp && event.meta ? ' · ' : null}
              {event.meta}
            </div>
          </div>
        </li>
      ))}
    </ol>
  );
}

/**
 * A proportional bar built from real counts.
 *
 * Renders nothing when the total is zero rather than drawing an empty chart
 * that implies a measurement (Phase 11 brief section 17).
 */
export function DistributionBar({
  segments,
}: {
  segments: { key: string; label: string; value: number; tone: 'ok' | 'error' | 'warn' | 'neutral' }[];
}) {
  const total = segments.reduce((sum, segment) => sum + segment.value, 0);
  if (total === 0) {
    return <p className="muted text-sm">No executions recorded.</p>;
  }

  return (
    <div className="stack stack--tight">
      <div
        className="distribution"
        role="img"
        aria-label={segments
          .map((segment) => `${segment.label}: ${segment.value}`)
          .join(', ')}
      >
        {segments
          .filter((segment) => segment.value > 0)
          .map((segment) => (
            <span
              key={segment.key}
              className={`distribution__part distribution__part--${segment.tone}`}
              style={{ width: `${(segment.value / total) * 100}%` }}
            />
          ))}
      </div>
      <ul className="legend">
        {segments.map((segment) => (
          <li className="legend__item" key={segment.key}>
            <span
              className="legend__swatch"
              style={{
                background:
                  segment.tone === 'ok'
                    ? 'var(--ok)'
                    : segment.tone === 'error'
                      ? 'var(--error)'
                      : segment.tone === 'warn'
                        ? 'var(--warn)'
                        : 'var(--text-faint)',
              }}
              aria-hidden="true"
            />
            {segment.label}
            <span className="legend__value">{segment.value.toLocaleString()}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** A back link that names where it goes, so no screen is a dead end. */
export function BackLink({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <Link to={to} className="row row--tight text-sm muted" style={{ width: 'fit-content' }}>
      <Icon name="chevron-left" size={12} />
      {children}
    </Link>
  );
}
