/**
 * Analytics charts.
 *
 * Hand-drawn inline SVG rather than a charting library: the product needs two
 * chart shapes, and a dependency that ships thirty is weight without benefit.
 *
 * Three rules, and they are the reason these exist at all:
 *
 *  1. A chart is built from the points the backend returned. There is no
 *     zero-filling, no interpolation and no synthetic series — a gap in the
 *     data is drawn as a gap, because a period nobody ran tests in is not a
 *     period in which everything passed.
 *  2. Every chart has a table underneath it carrying the same numbers. The
 *     numbers are the deliverable; the drawing is a convenience, and it is
 *     never the only way to read the data (docs/11 section 58).
 *  3. Colour never carries meaning alone. Each series is labelled, and the
 *     table repeats the values in text.
 */

import { useId, useMemo } from 'react';
import type { ReactNode } from 'react';

import { Badge } from '../ui/primitives';
import { EmptyState } from '../ui/states';
import {
  NOT_AVAILABLE,
  classificationLabel,
  classificationTone,
  formatDate,
  formatDateTime,
  formatPercent,
} from '../../services/display';
import type { ClassificationCount, TrendPoint } from '../../services/types';

/* ================================================================== */
/* Trend chart                                                         */
/* ================================================================== */

interface Series {
  key: 'passed' | 'failed' | 'failures';
  label: string;
  colour: string;
}

const TREND_SERIES: Series[] = [
  { key: 'passed', label: 'Passed', colour: 'var(--ok)' },
  { key: 'failed', label: 'Failed', colour: 'var(--error)' },
];

/**
 * Executions over time.
 *
 * Rendered as a grouped bar per period. Bars, not a smoothed line, because a
 * line drawn between two non-adjacent periods would imply values for the days
 * in between that nobody measured.
 */
export function TrendChart({
  points,
  granularity,
}: {
  points: TrendPoint[];
  granularity: string;
}) {
  const titleId = useId();

  const max = useMemo(
    () =>
      points.reduce(
        (highest, point) => Math.max(highest, point.passed, point.failed),
        0,
      ),
    [points],
  );

  if (points.length === 0) {
    return (
      <EmptyState
        inline
        icon="analytics"
        title="No executions in this window"
        message="Nothing has run in the selected period, so there is nothing to plot. This is an absence of data, not a result of zero."
      />
    );
  }

  // Sized from the data, not stretched to the container: one recorded day
  // must not become two bars the width of the card, which would read as a
  // far larger sample than it is.
  const height = 150;
  const barGroupWidth = 44;
  const width = points.length * barGroupWidth;

  return (
    <div className="stack stack--tight">
      <div className="chart-scroll">
        <svg
          className="chart"
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-labelledby={titleId}
        >
          <title id={titleId}>
            Executions per {granularity} across {points.length} recorded{' '}
            {points.length === 1 ? 'period' : 'periods'}. The same figures are
            listed in the table below.
          </title>
          {/*
            A vertical fade per series. Cosmetic only: the hue is unchanged,
            so the legend swatch and the bar still match, and the figures
            remain in the table below either way.
          */}
          <defs>
            {TREND_SERIES.map((series) => (
              <linearGradient
                key={series.key}
                id={`${titleId}-${series.key}`}
                x1="0"
                y1="0"
                x2="0"
                y2="1"
              >
                <stop offset="0%" stopColor={series.colour} stopOpacity="0.95" />
                <stop offset="100%" stopColor={series.colour} stopOpacity="0.45" />
              </linearGradient>
            ))}
          </defs>
          {points.map((point, index) => {
            const groupX = index * barGroupWidth;
            const barWidth = Math.max((barGroupWidth - 10) / 2, 3);
            return TREND_SERIES.map((series, seriesIndex) => {
              const value = point[series.key];
              // A zero-height bar would be invisible and read as missing, so a
              // real zero keeps a 1px stub that the table then explains.
              const barHeight =
                max === 0 ? 0 : Math.max((value / max) * (height - 20), value > 0 ? 2 : 1);
              return (
                <rect
                  key={`${point.period_start}-${series.key}`}
                  x={groupX + 5 + seriesIndex * barWidth}
                  y={height - barHeight}
                  width={barWidth}
                  height={barHeight}
                  // A rounded cap, clamped so a short bar is not turned into
                  // a lozenge that reads taller than the value it plots.
                  rx={Math.min(2, barHeight / 2)}
                  fill={
                    value === 0 ? series.colour : `url(#${titleId}-${series.key})`
                  }
                  opacity={value === 0 ? 0.25 : 1}
                >
                  <title>
                    {formatDate(point.period_start)} — {series.label}: {value}
                  </title>
                </rect>
              );
            });
          })}
          {/* A baseline, so bars sit on something rather than float. */}
          <line
            x1="0"
            y1={height - 0.5}
            x2={width}
            y2={height - 0.5}
            stroke="var(--border-strong)"
            strokeWidth="1"
          />
        </svg>
      </div>

      <ul className="legend">
        {TREND_SERIES.map((series) => (
          <li className="legend__item" key={series.key}>
            <span
              className="legend__swatch"
              style={{ background: series.colour }}
              aria-hidden="true"
            />
            {series.label}
          </li>
        ))}
        <li className="legend__item faint">
          Periods with no recorded executions are omitted, not shown as zero.
        </li>
      </ul>

      {/* The accessible equivalent, and the authoritative reading. */}
      <details>
        <summary className="btn btn--ghost btn--sm" style={{ width: 'fit-content' }}>
          Show the figures as a table
        </summary>
        <div className="table-wrap" style={{ marginTop: 'var(--space-3)' }}>
          <table className="table">
            <caption className="sr-only">
              Executions per {granularity}, the same data plotted above
            </caption>
            <thead>
              <tr>
                <th scope="col">Period</th>
                <th scope="col" className="table__num">Runs</th>
                <th scope="col" className="table__num">Executions</th>
                <th scope="col" className="table__num">Passed</th>
                <th scope="col" className="table__num">Failed</th>
                <th scope="col" className="table__num">Failures</th>
                <th scope="col" className="table__num">Pass rate</th>
              </tr>
            </thead>
            <tbody>
              {points.map((point) => (
                <tr key={point.period_start}>
                  <td title={formatDateTime(point.period_start)}>
                    {formatDate(point.period_start)}
                  </td>
                  <td className="table__num">{point.runs}</td>
                  <td className="table__num">{point.executions}</td>
                  <td className="table__num">{point.passed}</td>
                  <td className="table__num">{point.failed}</td>
                  <td className="table__num">{point.failures}</td>
                  <td className="table__num">
                    {/* null means no valid execution, so no rate exists. */}
                    {point.pass_rate === null ? (
                      <span className="faint" title="No PASS or FAIL execution in this period">
                        {NOT_AVAILABLE}
                      </span>
                    ) : (
                      formatPercent(point.pass_rate)
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}

/* ================================================================== */
/* Classification distribution                                         */
/* ================================================================== */

const TONE_COLOURS: Record<string, string> = {
  error: 'var(--error)',
  warn: 'var(--warn)',
  info: 'var(--info)',
  accent: 'var(--violet)',
  neutral: 'var(--text-faint)',
  ok: 'var(--ok)',
};

/**
 * Failures by classification, as a proportional bar plus a labelled list.
 *
 * Each row links to the failures it counted, so a number on this chart is
 * always one click from the records behind it.
 */
export function ClassificationChart({
  counts,
  unclassified,
  total,
  renderLink,
}: {
  counts: ClassificationCount[];
  unclassified: number;
  total: number;
  /** Where a classification drills through to. */
  renderLink?: (count: ClassificationCount) => ReactNode;
}) {
  if (total === 0) {
    return (
      <EmptyState
        inline
        icon="failures"
        title="No failures recorded"
        message="Classification distribution appears once failures have been ingested and assessed."
      />
    );
  }

  const segments = [
    ...counts.map((count) => ({
      key: count.classification ?? 'none',
      label: classificationLabel(count.classification),
      value: count.total,
      humanDecided: count.human_decided,
      colour: TONE_COLOURS[classificationTone(count.classification)] ?? 'var(--text-faint)',
      count,
    })),
  ];
  if (unclassified > 0) {
    segments.push({
      key: 'unclassified',
      label: 'Not classified yet',
      value: unclassified,
      humanDecided: 0,
      colour: 'var(--text-faint)',
      count: null as unknown as ClassificationCount,
    });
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
              className="distribution__part"
              title={`${segment.label}: ${segment.value}`}
              style={{
                width: `${(segment.value / total) * 100}%`,
                // A vertical fade in the segment's own hue. The hue is what
                // carries the meaning and it is unchanged; the fade only
                // stops a wide bar reading as a flat block of colour.
                background: `linear-gradient(180deg, ${segment.colour}, color-mix(in srgb, ${segment.colour} 72%, transparent))`,
              }}
            />
          ))}
      </div>

      <ul className="stack stack--tight">
        {segments.map((segment) => (
          <li className="row row--between" key={segment.key}>
            <span className="row row--tight">
              <span
                className="legend__swatch"
                style={{ background: segment.colour }}
                aria-hidden="true"
              />
              {segment.count && renderLink ? (
                renderLink(segment.count)
              ) : (
                <span>{segment.label}</span>
              )}
              {segment.humanDecided > 0 ? (
                <Badge tone="ok" size="sm" icon="user-check">
                  {segment.humanDecided} human
                </Badge>
              ) : null}
            </span>
            <span className="row row--tight nowrap">
              <span className="legend__value">{segment.value}</span>
              <span className="faint text-sm">
                {((segment.value / total) * 100).toFixed(1)}%
              </span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ================================================================== */
/* Sparkline                                                           */
/* ================================================================== */

/**
 * A compact pass-rate trace for a suite row.
 *
 * Periods with no measurable rate are skipped rather than drawn at zero, so
 * the line only ever connects points that were actually measured.
 */
export function PassRateSparkline({ points }: { points: TrendPoint[] }) {
  const titleId = useId();

  const measured = points
    .map((point, index) => ({ index, rate: point.pass_rate }))
    .filter((entry): entry is { index: number; rate: string } => entry.rate !== null);

  if (measured.length < 2) {
    return (
      <span className="faint text-sm">
        {measured.length === 0 ? 'No pass rate recorded' : 'Not enough periods to trend'}
      </span>
    );
  }

  const width = 120;
  const height = 28;
  const step = width / Math.max(points.length - 1, 1);

  const path = measured
    .map((entry, position) => {
      const x = entry.index * step;
      const y = height - (Number.parseFloat(entry.rate) / 100) * height;
      return `${position === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');

  const latest = measured[measured.length - 1].rate;

  return (
    <span className="row row--tight nowrap">
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-labelledby={titleId}
        className="sparkline"
      >
        <title id={titleId}>
          Pass rate across {measured.length} measured periods, most recently{' '}
          {formatPercent(latest)}
        </title>
        <path
          d={path}
          fill="none"
          stroke="var(--accent)"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* The most recent measured point, marked so the end of the trace is
            unambiguous when the line runs off a short series. */}
        <circle
          cx={measured[measured.length - 1].index * step}
          cy={
            height -
            (Number.parseFloat(measured[measured.length - 1].rate) / 100) * height
          }
          r="2"
          fill="var(--accent)"
        />
      </svg>
      <span className="mono text-sm">{formatPercent(latest)}</span>
    </span>
  );
}
