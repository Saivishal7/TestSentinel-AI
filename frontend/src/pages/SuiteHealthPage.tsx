/**
 * Suite Health — the documented suite-level view.
 *
 * Contents are exactly what docs/02 FR-038 and docs/10 section 45 list: total
 * tests, pass rate, failure rate, flakiness, the classification breakdown,
 * tests requiring review, and a historical trend.
 *
 * The one thing deliberately absent is a composite score. Every document that
 * mentions one (docs/00 section 13, docs/03 section 17.3, docs/10 section 45)
 * permits it only where the scoring formula is documented, and no formula is
 * defined anywhere. The backend returns `health_score: null` with a note
 * saying why, and this page shows that reasoning rather than hiding it.
 */

import { useParams } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import { ClassificationChart, TrendChart } from '../components/domain/charts';
import { FlakinessBadge } from '../components/domain/indicators';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Button,
  Card,
  LinkButton,
  StatCard,
} from '../components/ui/primitives';
import { DetailSkeleton, ErrorState } from '../components/ui/states';
import { getSuiteHealth } from '../services/api';
import {
  classificationLabel,
  flakinessLevelLabel,
  formatDateTime,
  formatPercent,
} from '../services/display';
import { useQuery } from '../hooks/useQuery';

export function SuiteHealthPage() {
  const { suiteId = '' } = useParams();

  const query = useQuery(
    (signal) => getSuiteHealth(suiteId, { signal }),
    [suiteId],
  );
  const data = query.data?.data ?? null;

  usePageMeta(data?.suite.name ?? 'Suite health', [
    { label: 'Suites', to: '/suites' },
  ]);

  if (query.isLoading) return <DetailSkeleton label="Loading suite health" />;

  if (!data) {
    return (
      <ErrorState
        error={query.error}
        onRetry={query.refetch}
        action={
          <LinkButton to="/suites" icon="chevron-left">
            Back to Suites
          </LinkButton>
        }
      />
    );
  }

  return (
    <div className="stack">
      <PageIntro
        meta={
          <>
            <Badge tone="neutral">{data.suite.framework}</Badge>
            <Badge tone="neutral">{data.total_tests} tests</Badge>
          </>
        }
        description="Pass rate, failure rate, flakiness, classifications and trend for this suite."
        actions={
          <>
            <Button icon="refresh" onClick={query.refetch} loading={query.isFetching}>
              Refresh
            </Button>
            <LinkButton
              to={`/failures?suite_id=${data.suite.id}`}
              icon="failures"
            >
              Suite failures
            </LinkButton>
          </>
        }
      />

      <div className="grid grid--stats">
        <StatCard label="Tests" value={data.total_tests} />
        <StatCard
          label="Pass Rate"
          value={
            data.executions.pass_rate === null
              ? null
              : formatPercent(data.executions.pass_rate)
          }
          unavailableLabel="Not measurable"
          tone={data.executions.pass_rate === null ? undefined : 'ok'}
          meta={`${data.executions.valid_executions} valid executions`}
        />
        <StatCard
          label="Failure Rate"
          value={
            data.executions.failure_rate === null
              ? null
              : formatPercent(data.executions.failure_rate)
          }
          unavailableLabel="Not measurable"
          tone={data.executions.failure_rate === null ? undefined : 'error'}
          meta={`${data.executions.failed} failed`}
        />
        <StatCard
          label="Failures"
          value={data.total_failures}
          to={`/failures?suite_id=${data.suite.id}`}
        />
        <StatCard
          label="Tests Requiring Review"
          value={data.tests_requiring_review}
          tone={data.tests_requiring_review > 0 ? 'warn' : undefined}
          meta="Analysed, no human decision yet"
        />
      </div>

      <div className="grid grid--halves">
        <Card title="Classification breakdown" icon="failures">
          <div className="stack stack--tight">
            <ClassificationChart
              counts={data.classifications.counts}
              unclassified={data.classifications.unclassified}
              total={data.classifications.total_failures}
              renderLink={(count) => (
                <span>{classificationLabel(count.classification)}</span>
              )}
            />
            <p className="text-sm faint">{data.classifications.source_note}</p>
          </div>
        </Card>

        <Card
          title="Flakiness"
          icon="flaky"
          subtitle="Persisted values from the flakiness engine"
        >
          {data.flakiness.assessed_tests === 0 ? (
            <p className="muted text-sm">
              No test in this suite has enough valid executions to be measured
              yet.
            </p>
          ) : (
            <div className="stack stack--tight">
              <div className="row row--between">
                <span className="meta__label">Tests assessed</span>
                <span className="legend__value">{data.flakiness.assessed_tests}</span>
              </div>
              <ul className="stack stack--tight">
                {data.flakiness.by_level.map((entry) => (
                  <li className="row row--between" key={entry.level}>
                    <span className="row row--tight">
                      <FlakinessBadge level={entry.level} size="sm" />
                      <span className="sr-only">
                        {flakinessLevelLabel(entry.level)}
                      </span>
                    </span>
                    <span className="legend__value">{entry.total}</span>
                  </li>
                ))}
              </ul>
              <p className="text-sm faint">{data.flakiness.source_note}</p>
            </div>
          )}
        </Card>
      </div>

      <Card
        title="Historical trend"
        icon="analytics"
        subtitle="Executions and failures per day for this suite"
      >
        <TrendChart points={data.trend} granularity="day" />
      </Card>

      {/*
        Stated openly rather than silently omitted: a reader looking for the
        score deserves to know why there isn't one.
      */}
      <Card title="On a composite health score" icon="info">
        <p className="prose">{data.health_score_note}</p>
      </Card>

      <p className="text-sm faint">
        Generated {formatDateTime(data.generated_at)} ·{' '}
        {data.scope.is_demo_data
          ? 'covering seeded demonstration data'
          : 'covering real test results'}
      </p>
    </div>
  );
}
