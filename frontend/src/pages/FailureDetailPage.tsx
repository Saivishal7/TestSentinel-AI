/**
 * Failure Detail — the investigation workspace.
 *
 * The most important screen in the product. It answers, in this order
 * (docs/11_FRONTEND_UI.md sections 20, 55):
 *
 *     What failed?  →  What does TestSentinel think happened?  →  How strong
 *     is the evidence?  →  What evidence supports it?  →  What happened
 *     historically?  →  What should I do?  →  What did a human decide?
 *
 * Four backend reads compose it, issued in parallel:
 *
 *     GET /failures/{id}          the failure and its raw evidence
 *     GET /failures/{id}/review   AI assessment, human decision, flakiness,
 *                                 pattern, quarantine, evidence inventory
 *     GET /failures/{id}/history  execution history and comparison
 *     GET /jira-drafts?failure_id the Jira workflow state
 *
 * A section whose own read failed shows its own error and offers a retry; it
 * never blanks the page. Sections with nothing to show say so explicitly
 * rather than disappearing, so absent evidence stays visible as absent.
 */

import { useCallback, useMemo } from 'react';
import { Link, useParams } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import {
  EvidenceMatrix,
  CodeBlock,
  StackTraceViewer,
} from '../components/domain/evidence';
import {
  ClassificationBadge,
  FailureStatusBadge,
  FlakinessBadge,
  FlakinessSummary,
  ReviewStateIndicator,
} from '../components/domain/indicators';
import { ExecutionStrip } from '../components/domain/timeline';
import { AiAssessmentCard } from '../features/failure/AiAssessment';
import { EvidenceExplorer } from '../features/failure/EvidenceExplorer';
import { JiraFailurePanel } from '../features/jira/JiraFailurePanel';
import { QuarantinePanel } from '../features/quarantine/QuarantinePanel';
import { ReviewPanel } from '../features/review/ReviewPanel';
import { PageIntro } from '../components/ui/PageIntro';
import {
  Badge,
  Button,
  Card,
  DemoBadge,
  LinkButton,
  Meta,
  MetaList,
  Note,
  SectionHeader,
} from '../components/ui/primitives';
import {
  DetailSkeleton,
  EmptyState,
  ErrorState,
  InlineError,
  LoadingState,
} from '../components/ui/states';
import { useToast } from '../components/ui/Toast';
import {
  analyzeFailure,
  getFailure,
  getFailureHistory,
  getFailureReview,
  getFailureEvidence,
  listJiraDrafts,
  reanalyzeFailure,
} from '../services/api';
import {
  formatDateTime,
  formatPercent,
  formatRelative,
  humanize,
} from '../services/display';
import { useMutation, useQuery } from '../hooks/useQuery';
import type { FailureHistory, ReviewPatternContext } from '../services/types';

export function FailureDetailPage() {
  const { failureId = '' } = useParams();
  const toast = useToast();

  const failureQuery = useQuery(
    (signal) => getFailure(failureId, { signal }),
    [failureId],
  );
  const reviewQuery = useQuery(
    (signal) => getFailureReview(failureId, { signal }),
    [failureId],
  );
  const historyQuery = useQuery(
    (signal) => getFailureHistory(failureId, {}, { signal }),
    [failureId],
  );
  const draftsQuery = useQuery(
    (signal) => listJiraDrafts({ failure_id: failureId }, { signal }),
    [failureId],
  );
  // Phase 12: the stored evidence itself, not just its inventory.
  const evidenceQuery = useQuery(
    (signal) => getFailureEvidence(failureId, { signal }),
    [failureId],
  );

  const failure = failureQuery.data?.data ?? null;
  const review = reviewQuery.data?.data ?? null;
  const history = historyQuery.data?.data ?? null;

  const testName = failure?.test_case?.name ?? review?.test_case?.name ?? null;

  usePageMeta(testName ?? 'Failure', [{ label: 'Failures', to: '/failures' }]);

  const analyze = useMutation(
    review?.ai ? reanalyzeFailure : analyzeFailure,
  );

  const refreshAll = useCallback(() => {
    failureQuery.refetch();
    reviewQuery.refetch();
    historyQuery.refetch();
    draftsQuery.refetch();
    evidenceQuery.refetch();
  }, [failureQuery, reviewQuery, historyQuery, draftsQuery, evidenceQuery]);

  const runAnalysis = useCallback(async () => {
    try {
      const response = await analyze.run(failureId);
      toast.success(
        'AI analysis completed',
        `Recorded as analysis v${response.data.analysis_version}. The original evidence is unchanged.`,
      );
      refreshAll();
    } catch (cause) {
      toast.error(
        'AI analysis could not be completed',
        cause instanceof Error ? cause.message : 'The attempt did not finish.',
      );
    }
  }, [analyze, failureId, refreshAll, toast]);

  // The availability matrix still comes from the review state: it lists
  // absent evidence kinds too, which the evidence endpoint cannot (it can
  // only return records that exist).
  const evidenceItems = useMemo(() => review?.evidence ?? [], [review]);

  if (failureQuery.isLoading) return <DetailSkeleton label="Loading failure" />;

  if (!failure) {
    return (
      <ErrorState
        error={failureQuery.error}
        onRetry={failureQuery.refetch}
        action={
          <LinkButton to="/failures" icon="chevron-left">
            Back to Failures
          </LinkButton>
        }
      />
    );
  }

  const effectiveClassification =
    review?.final_classification ?? review?.ai?.classification ?? null;

  return (
    <div className="stack">
      {/* 1. What failed. */}
      <PageIntro
        meta={
          <>
            <FailureStatusBadge status={failure.failure_status} />
            {effectiveClassification ? (
              <ClassificationBadge
                value={effectiveClassification}
                origin={review?.human?.final_classification ? 'human' : 'ai'}
              />
            ) : (
              <Badge tone="neutral">Not classified</Badge>
            )}
            {review ? (
              <ReviewStateIndicator
                hasBeenReviewed={review.has_been_reviewed}
                decision={review.human?.decision ?? null}
              />
            ) : null}
            {failure.is_demo_data ? <DemoBadge size="md" /> : null}
          </>
        }
        description={
          <>
            {failure.test_run ? (
              <>
                Run{' '}
                <Link to={`/test-runs/${failure.test_run.id}`}>
                  {failure.test_run.name ?? failure.test_run.id.slice(0, 8)}
                </Link>{' '}
                ·{' '}
              </>
            ) : null}
            {failure.test_case ? (
              <>
                Test{' '}
                <Link to={`/test-cases/${failure.test_case.id}`}>
                  {failure.test_case.name}
                </Link>{' '}
                ·{' '}
              </>
            ) : null}
            Failed{' '}
            <span title={formatDateTime(failure.failure_timestamp ?? failure.created_at)}>
              {formatRelative(failure.failure_timestamp ?? failure.created_at)}
            </span>
          </>
        }
        actions={
          <Button icon="refresh" onClick={refreshAll} loading={failureQuery.isFetching}>
            Refresh
          </Button>
        }
      />

      <div className="grid grid--investigate">
        {/* Primary column: the failure, the assessment, the evidence. */}
        <div className="stack">
          <Card title="What failed" icon="failures" accent="error">
            <div className="stack stack--tight">
              <MetaList>
                <Meta label="Exception" mono>
                  {failure.exception_type ?? 'Not captured'}
                </Meta>
                <Meta label="Severity">
                  {failure.severity ?? <span className="faint">Not assigned</span>}
                </Meta>
                <Meta label="Analysis status">
                  <Badge tone="neutral" size="sm">
                    {humanize(failure.analysis_status)}
                  </Badge>
                </Meta>
                <Meta label="Failure id" mono>
                  {failure.id}
                </Meta>
              </MetaList>

              <CodeBlock
                label="Error message"
                content={failure.raw_error_message}
                emptyMessage="No error message was captured for this failure."
                wrap
              />

              {failure.normalized_error_message &&
              failure.normalized_error_message !== failure.raw_error_message ? (
                <details>
                  <summary className="btn btn--ghost btn--sm" style={{ width: 'fit-content' }}>
                    Show normalized form
                  </summary>
                  <div style={{ marginTop: 'var(--space-2)' }}>
                    <CodeBlock
                      label="Normalized error message"
                      content={failure.normalized_error_message}
                      wrap
                    />
                    <p className="text-sm faint" style={{ marginTop: 'var(--space-2)' }}>
                      A derived form used for grouping similar failures. The
                      original message above is unchanged.
                    </p>
                  </div>
                </details>
              ) : null}
            </div>
          </Card>

          {/* 2 and 3. The assessment and its evidence strength. */}
          {reviewQuery.isLoading ? (
            <Card title="AI assessment" icon="sparkles">
              <LoadingState label="Loading the AI assessment" />
            </Card>
          ) : reviewQuery.error && !review ? (
            <Card title="AI assessment" icon="sparkles">
              <InlineError error={reviewQuery.error} onRetry={reviewQuery.refetch} />
            </Card>
          ) : (
            <AiAssessmentCard
              ai={review?.ai ?? null}
              analysisStatus={failure.analysis_status}
              onAnalyze={() => void runAnalysis()}
              analyzing={analyze.isPending}
            />
          )}

          {/* 4. The evidence itself. */}
          <Card
            title="Supporting evidence"
            icon="file"
            subtitle="Recorded output from the test run. This is source data — it is never modified by an analysis or a review."
          >
            <div className="stack">
              <div>
                <SectionHeader
                  title="What was captured"
                  note="Absent evidence is listed too, so nothing is silently missing."
                />
                {evidenceItems.length > 0 ? (
                  <EvidenceMatrix items={evidenceItems} />
                ) : reviewQuery.isLoading ? (
                  <LoadingState label="Loading evidence inventory" />
                ) : (
                  <p className="muted text-sm">
                    No evidence records are associated with this failure.
                  </p>
                )}
              </div>

              <hr className="divider" />

              <StackTraceViewer
                trace={failure.stack_trace}
                exceptionType={failure.exception_type}
              />

              <hr className="divider" />

              <div>
                <SectionHeader
                  title="Recorded evidence"
                  note="The stored content itself, exactly as captured."
                />
                <EvidenceExplorer
                  groups={evidenceQuery.data?.data.groups ?? []}
                  isLoading={evidenceQuery.isLoading}
                  error={evidenceQuery.error}
                  onRetry={evidenceQuery.refetch}
                />
              </div>
            </div>
          </Card>

          {/* 5. What happened before. */}
          <HistoryCard
            history={history}
            isLoading={historyQuery.isLoading}
            error={historyQuery.error}
            onRetry={historyQuery.refetch}
            currentExecutionId={failure.test_execution_id}
            testCaseId={failure.test_case?.id ?? null}
          />

          {/* 6. Human decision. */}
          {review ? (
            <ReviewPanel failureId={failureId} state={review} onChanged={refreshAll} />
          ) : null}
        </div>

        {/* Context rail: flakiness, pattern, actions. */}
        <div className="stack">
          {review?.flakiness ? (
            <Card
              title="Flakiness"
              icon="flaky"
              subtitle="Persisted values from the flakiness engine. Not recalculated here."
              actions={
                <LinkButton to="/flaky-tests" size="sm" variant="ghost">
                  All flaky tests
                </LinkButton>
              }
            >
              <div className="stack stack--tight">
                <div className="row">
                  <FlakinessBadge
                    level={review.flakiness.flakiness_level}
                    score={review.flakiness.flakiness_score}
                  />
                </div>
                <FlakinessSummary data={review.flakiness} />
                <p className="text-xs faint">
                  {review.flakiness.calculation_version} · calculated{' '}
                  {formatDateTime(review.flakiness.calculated_at)}
                </p>
              </div>
            </Card>
          ) : review ? (
            <Card title="Flakiness" icon="flaky">
              <EmptyState
                inline
                icon="flaky"
                title="No flakiness assessment"
                message="This test does not yet have enough valid executions for a flakiness measurement."
              />
            </Card>
          ) : null}

          {review?.pattern?.signature_id ? (
            <PatternCard pattern={review.pattern} />
          ) : null}

          {review?.quarantine ? (
            <QuarantinePanel
              review={review.quarantine}
              flakiness={review.flakiness}
              onChanged={refreshAll}
            />
          ) : null}

          <JiraFailurePanel
            failureId={failureId}
            drafts={draftsQuery.data?.data ?? []}
            isLoading={draftsQuery.isLoading}
            error={draftsQuery.error}
            onChanged={refreshAll}
            effectiveClassification={effectiveClassification}
          />
        </div>
      </div>
    </div>
  );
}

/* ================================================================== */
/* Historical behaviour                                                */
/* ================================================================== */

function HistoryCard({
  history,
  isLoading,
  error,
  onRetry,
  currentExecutionId,
  testCaseId,
}: {
  history: FailureHistory | null;
  isLoading: boolean;
  error: unknown;
  onRetry: () => void;
  currentExecutionId: string;
  testCaseId: string | null;
}) {
  if (isLoading) {
    return (
      <Card title="Historical behaviour" icon="history" accent="info">
        <LoadingState label="Retrieving historical context" />
      </Card>
    );
  }
  if (!history) {
    return (
      <Card title="Historical behaviour" icon="history" accent="info">
        <InlineError error={error} onRetry={onRetry} />
      </Card>
    );
  }

  const { statistics, milestones, comparison, timeline } = history;

  return (
    <Card
      title="Historical behaviour"
      icon="history"
      accent="info"
      subtitle="Has this test failed before, and what changed since last time?"
      actions={
        testCaseId ? (
          <LinkButton to={`/test-cases/${testCaseId}`} size="sm" variant="ghost">
            Full test history
          </LinkButton>
        ) : undefined
      }
    >
      <div className="stack">
        {/*
          The single most useful sentence on the page: is this new, or has it
          been happening? Taken from the backend's own comparison.
        */}
        <Note
          tone={comparison.is_first_failure ? 'warn' : 'info'}
          icon={comparison.is_first_failure ? 'alert' : 'history'}
        >
          {comparison.is_first_execution ? (
            <>This is the first recorded execution of this test.</>
          ) : comparison.is_first_failure ? (
            <>
              <strong>First recorded failure of this test.</strong> It has not
              failed before in this scope.
            </>
          ) : (
            <>
              This test has failed before. It has run{' '}
              <strong>{comparison.executions_since_last_pass}</strong> execution
              {comparison.executions_since_last_pass === 1 ? '' : 's'} since its
              last pass
              {comparison.matches_previous_exception_type === true
                ? ', and the previous failure had the same exception type'
                : comparison.matches_previous_exception_type === false
                  ? ', and the previous failure had a different exception type'
                  : ''}
              .
            </>
          )}
        </Note>

        <div className="grid grid--stats">
          <div className="stat">
            <span className="stat__label">Valid Executions</span>
            <span className="stat__value">{statistics.total_valid_executions}</span>
            <span className="stat__meta">
              {statistics.meets_minimum_history
                ? 'Enough history for assessment'
                : `Below the minimum of ${statistics.minimum_valid_executions}`}
            </span>
          </div>
          {/* Coloured only when non-zero: a green 0% or a red 0 mis-signals. */}
          <div className={`stat${statistics.passed > 0 ? ' stat--ok' : ''}`}>
            <span className="stat__label">Pass Rate</span>
            <span className="stat__value">
              {formatPercent(statistics.pass_rate)}
            </span>
            <span className="stat__meta">{statistics.passed} passed</span>
          </div>
          <div className={`stat${statistics.failed > 0 ? ' stat--error' : ''}`}>
            <span className="stat__label">Failure Rate</span>
            <span className="stat__value">
              {formatPercent(statistics.failure_rate)}
            </span>
            <span className="stat__meta">{statistics.failed} failed</span>
          </div>
          <div className="stat">
            <span className="stat__label">Consecutive Failures</span>
            <span className="stat__value">{milestones.consecutive_failures}</span>
            <span className="stat__meta">
              {milestones.most_recent_pass
                ? `Last pass ${formatRelative(milestones.most_recent_pass.executed_at)}`
                : 'Never passed in this scope'}
            </span>
          </div>
        </div>

        <div>
          <SectionHeader
            title="Execution sequence"
            note={`Most recent ${timeline.recent_valid.length} valid executions, oldest first.`}
          />
          <ExecutionStrip
            executions={timeline.recent_valid}
            currentExecutionId={currentExecutionId}
          />
        </div>

        {history.previous_failures.length > 0 ? (
          <details>
            <summary className="btn btn--ghost btn--sm" style={{ width: 'fit-content' }}>
              Previous failures ({history.previous_failure_count})
            </summary>
            <ul className="stack stack--tight" style={{ marginTop: 'var(--space-3)' }}>
              {history.previous_failures.map((previous) => (
                <li key={previous.id} className="card card--flush">
                  <div className="card__body">
                    <div className="row row--between">
                      <span className="row row--tight">
                        <Link to={`/failures/${previous.id}`}>
                          {previous.exception_type ?? 'Failure'}
                        </Link>
                        {previous.environment ? (
                          <Badge tone="neutral" size="sm">
                            {previous.environment.name}
                          </Badge>
                        ) : null}
                      </span>
                      <span className="text-sm faint">
                        {formatDateTime(previous.executed_at)}
                      </span>
                    </div>
                    {previous.error_message_excerpt ? (
                      <p className="text-sm mono muted" style={{ marginTop: 4 }}>
                        {previous.error_message_excerpt}
                        {previous.error_message_truncated ? ' …' : ''}
                      </p>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          </details>
        ) : null}

        {history.related_candidates.length > 0 ? (
          <details>
            <summary className="btn btn--ghost btn--sm" style={{ width: 'fit-content' }}>
              Similar failures elsewhere ({history.related_candidates.length})
            </summary>
            <div style={{ marginTop: 'var(--space-3)' }}>
              <Note icon="info">
                These failures share observable characteristics with this one.
                Similarity is not a confirmed common cause.
              </Note>
              <ul className="stack stack--tight" style={{ marginTop: 'var(--space-2)' }}>
                {history.related_candidates.map((candidate) => (
                  <li key={candidate.failure.id} className="row row--between">
                    <Link to={`/failures/${candidate.failure.id}`}>
                      {candidate.failure.exception_type ?? 'Failure'}
                    </Link>
                    <span className="text-sm faint">
                      {candidate.match_reasons.join(', ')}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </details>
        ) : null}

        {history.scope.excluded_executions_in_other_scope > 0 ? (
          <p className="text-sm faint">
            {history.scope.excluded_executions_in_other_scope} execution
            {history.scope.excluded_executions_in_other_scope === 1 ? '' : 's'} of
            this test {history.scope.is_demo_data ? 'outside' : 'inside'} the demo
            scope {history.scope.excluded_executions_in_other_scope === 1 ? 'was' : 'were'}{' '}
            excluded from these figures.
          </p>
        ) : null}
      </div>
    </Card>
  );
}

/* ================================================================== */
/* Failure pattern                                                     */
/* ================================================================== */

function PatternCard({ pattern }: { pattern: ReviewPatternContext }) {
  return (
    <Card
      title="Failure pattern"
      icon="signature"
      subtitle="Failures that look alike, grouped by their normalized signature."
    >
      <div className="stack stack--tight">
        {/*
          The wording is load-bearing: similarity is not a root cause
          (docs/11 section 34).
        */}
        <Note icon="info">{pattern.similarity_note}</Note>

        <MetaList narrow>
          {pattern.exception_type ? (
            <Meta label="Exception" mono>
              {pattern.exception_type}
            </Meta>
          ) : null}
          {pattern.http_status !== null ? (
            <Meta label="HTTP status" mono>
              {pattern.http_status}
            </Meta>
          ) : null}
          {pattern.endpoint ? (
            <Meta label="Endpoint" mono>
              {pattern.endpoint}
            </Meta>
          ) : null}
          {pattern.application_component ? (
            <Meta label="Component">{pattern.application_component}</Meta>
          ) : null}
          {pattern.occurrence_count !== null ? (
            <Meta label="Occurrences">
              {pattern.occurrence_count} across {pattern.affected_test_count ?? 0} test
              {pattern.affected_test_count === 1 ? '' : 's'}
            </Meta>
          ) : null}
        </MetaList>

        <div className="btn-group">
          {pattern.signature_id ? (
            <LinkButton
              to={`/failure-signatures/${pattern.signature_id}`}
              size="sm"
              icon="signature"
            >
              View signature
            </LinkButton>
          ) : null}
          {pattern.cluster_id ? (
            <LinkButton
              to={`/failure-clusters/${pattern.cluster_id}`}
              size="sm"
              icon="cluster"
            >
              {pattern.cluster_name ?? 'View cluster'}
            </LinkButton>
          ) : null}
        </div>
      </div>
    </Card>
  );
}

