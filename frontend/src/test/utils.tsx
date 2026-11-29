/**
 * Test helpers.
 *
 * Two things live here: a render function that mounts a component inside the
 * providers the real application uses, and fixture builders.
 *
 * ON FIXTURES
 * -----------
 * These objects exist only inside tests. They are never imported by
 * application code, and nothing in the product ships sample data — the
 * no-fabrication rule is about what the UI shows a user, and it is itself one
 * of the things this suite regression-tests.
 *
 * Every fixture mirrors the backend's real response schema field for field
 * (transcribed from the OpenAPI components), because a fixture that drifts
 * from the wire format tests a contract the backend does not implement.
 * Decimal fields are strings here exactly as they are on the wire.
 */

import type { ReactElement, ReactNode } from 'react';
import { render } from '@testing-library/react';
import type { RenderOptions, RenderResult } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import userEvent from '@testing-library/user-event';

import { PageMetaProvider } from '../app/pageMeta';
import { ToastProvider } from '../components/ui/Toast';
import type {
  AIDecisionSummary,
  DashboardResponse,
  EvidenceGroup,
  SuiteHealthResponse,
  TrendResponse,
  FailureDetail,
  FailureHistory,
  FailureReviewState,
  FlakyTestListItem,
  IntegrationResponse,
  JiraDraftDetail,
  PaginatedResponse,
  QuarantineReviewResponse,
  TestRunListItem,
} from '../services/types';

/* ================================================================== */
/* Rendering                                                           */
/* ================================================================== */

interface Options extends Omit<RenderOptions, 'wrapper'> {
  /** Initial URL. Use to exercise filters read from the query string. */
  route?: string;
  /** Route pattern, when the component reads params via `useParams`. */
  path?: string;
}

/**
 * Render inside the providers the application actually uses.
 *
 * A component tested outside them would be tested in a configuration that
 * never ships.
 */
export function renderWithProviders(
  ui: ReactElement,
  { route = '/', path, ...options }: Options = {},
): RenderResult {
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <MemoryRouter initialEntries={[route]}>
        <ToastProvider>
          <PageMetaProvider>
            {path ? (
              <Routes>
                <Route path={path} element={children} />
              </Routes>
            ) : (
              children
            )}
          </PageMetaProvider>
        </ToastProvider>
      </MemoryRouter>
    );
  }

  return render(ui, { wrapper: Wrapper, ...options });
}

/** Wrap items in the backend's paginated envelope. */
export function paginated<T>(items: T[], total = items.length): PaginatedResponse<T> {
  return { data: items, pagination: { page: 1, page_size: 20, total } };
}

/** Wrap one item in the backend's single-resource envelope. */
export function wrap<T>(item: T): { data: T } {
  return { data: item };
}

/**
 * A user-event session with no inter-keystroke delay.
 *
 * The default delay makes every simulated keystroke wait on a real timer,
 * which is fine for one test and costly for a suite — under parallel load it
 * pushed multi-character typing past the test timeout. Removing it changes
 * only the pacing, not the events dispatched.
 */
export function setupUser() {
  return userEvent.setup({ delay: null });
}

/* ================================================================== */
/* Fixtures                                                            */
/* ================================================================== */

export const TEST_CASE = {
  id: 'tc-1',
  name: 'Checkout_Test',
  framework: 'Selenium',
  suite_id: 'suite-1',
};

export const TEST_RUN_SUMMARY = {
  id: 'run-1',
  name: 'Checkout Regression — nightly',
  external_run_id: 'CI-4821',
  framework: 'Selenium',
  started_at: '2026-08-20T10:00:00Z',
};

export function testRun(overrides: Partial<TestRunListItem> = {}): TestRunListItem {
  return {
    id: 'run-1',
    name: 'Checkout Regression — nightly',
    external_run_id: 'CI-4821',
    framework: 'Selenium',
    source_format: 'JUNIT_XML',
    status: 'COMPLETED',
    analysis_status: 'COMPLETED',
    started_at: '2026-08-20T10:00:00Z',
    completed_at: '2026-08-20T10:12:00Z',
    duration_ms: 720000,
    total_tests: 250,
    passed_tests: 214,
    failed_tests: 31,
    skipped_tests: 5,
    suite: { id: 'suite-1', name: 'Checkout Regression', framework: 'Selenium' },
    is_demo_data: false,
    created_at: '2026-08-20T10:12:30Z',
    ...overrides,
  };
}

export function failure(overrides: Partial<FailureDetail> = {}): FailureDetail {
  return {
    id: 'fail-1',
    test_execution_id: 'exec-1',
    failure_type: 'UNCLASSIFIED',
    failure_status: 'ANALYZED',
    analysis_status: 'COMPLETED',
    severity: 'HIGH',
    exception_type: 'AssertionError',
    failure_timestamp: '2026-08-20T10:05:00Z',
    test_case: TEST_CASE,
    test_run: TEST_RUN_SUMMARY,
    is_demo_data: false,
    created_at: '2026-08-20T10:05:01Z',
    raw_error_message: 'Expected HTTP 200 but received HTTP 500 from /api/checkout',
    stack_trace:
      'at com.shop.CheckoutTest.submitOrder(CheckoutTest.java:88)\n' +
      '\tat java.base/jdk.internal.reflect.Method.invoke(Method.java:568)\n' +
      '\tat org.junit.runners.ParentRunner.run(ParentRunner.java:413)',
    normalized_error_message: 'Expected HTTP <NUM> but received HTTP <NUM> from <PATH>',
    failure_signature_id: 'sig-1',
    failure_cluster_id: 'clu-1',
    test_execution: null,
    updated_at: '2026-08-20T10:06:00Z',
    ...overrides,
  };
}

export function aiDecision(
  overrides: Partial<AIDecisionSummary> = {},
): AIDecisionSummary {
  return {
    analysis_id: 'an-1',
    analysis_version: 1,
    is_current: true,
    status: 'COMPLETED',
    classification: 'GENUINE_FUNCTIONAL_DEFECT',
    confidence_score: 82,
    confidence_level: 'HIGH',
    confidence_rubric_version: 'rubric-1.0',
    confidence_breakdown: null,
    summary: 'The checkout endpoint returned an application-level HTTP 500.',
    explanation:
      'The same test has historically passed in this environment, making an application defect more likely than an environment failure.',
    recommended_action: 'REVIEW_JIRA_DRAFT',
    supporting_evidence: [
      {
        evidence_id: 'ev-1',
        evidence_type: 'HTTP_RESPONSE',
        tier: 'A',
        reason: 'HTTP 500 returned by the checkout endpoint.',
      },
    ],
    missing_evidence: [
      { kind: 'SCREENSHOT', reason: 'No screenshot was captured for this run.' },
    ],
    contradictions: [],
    error_reason: null,
    created_at: '2026-08-20T10:07:00Z',
    ...overrides,
  };
}

export function reviewState(
  overrides: Partial<FailureReviewState> = {},
): FailureReviewState {
  return {
    failure_id: 'fail-1',
    test_case: TEST_CASE,
    failure_status: 'ANALYZED',
    has_been_reviewed: false,
    ai: aiDecision(),
    human: null,
    final_classification: 'GENUINE_FUNCTIONAL_DEFECT',
    human_agrees_with_ai: null,
    reviewed_analysis_is_current: null,
    available_decisions: ['ACCEPT', 'OVERRIDE', 'REJECT', 'NEEDS_MORE_INVESTIGATION'],
    history: [],
    feedback: [],
    evidence: [
      {
        evidence_id: 'ev-1',
        evidence_type: 'ERROR_MESSAGE',
        source: 'report',
        is_available: true,
        has_inline_content: true,
        has_file_reference: false,
        content_size_bytes: 128,
        mime_type: 'text/plain',
        timestamp: null,
      },
      {
        evidence_id: 'ev-2',
        evidence_type: 'STACK_TRACE',
        source: 'report',
        is_available: true,
        has_inline_content: true,
        has_file_reference: false,
        content_size_bytes: 512,
        mime_type: 'text/plain',
        timestamp: null,
      },
    ],
    flakiness: null,
    pattern: null,
    quarantine: null,
    action_note: 'No external system was changed by this review.',
    ...overrides,
  };
}

export function history(overrides: Partial<FailureHistory> = {}): FailureHistory {
  const statistics = {
    total_executions: 12,
    total_valid_executions: 12,
    passed: 9,
    failed: 3,
    skipped: 0,
    blocked: 0,
    errored: 0,
    unknown: 0,
    // Percentages on a 0-100 scale, exactly as the API returns them.
    pass_rate: 75,
    failure_rate: 25,
    minimum_valid_executions: 5,
    meets_minimum_history: true,
  };

  const executions = (['PASS', 'PASS', 'FAIL', 'PASS', 'FAIL'] as const).map(
    (status, index) => ({
      id: `exec-${index}`,
      status,
      executed_at: `2026-08-1${index}T10:00:00Z`,
      sequence_index: index,
      started_at: null,
      duration_ms: 1200,
      has_failure: status === 'FAIL',
      test_run: TEST_RUN_SUMMARY,
      environment_id: 'env-1',
      is_demo_data: false,
    }),
  );

  return {
    failure_id: 'fail-1',
    test_case: TEST_CASE,
    scope: { is_demo_data: false, excluded_executions_in_other_scope: 0 },
    statistics,
    milestones: {
      first_observed: null,
      most_recent: null,
      most_recent_pass: {
        id: 'exec-3',
        status: 'PASS',
        executed_at: '2026-08-13T10:00:00Z',
        test_run: TEST_RUN_SUMMARY,
      },
      most_recent_failure: null,
      consecutive_failures: 1,
      consecutive_passes: 0,
    },
    timeline: {
      window_size: 5,
      recent_valid: executions,
      recent_valid_statuses: executions.map((execution) => execution.status),
      recent_all: executions,
      recent_statistics: statistics,
    },
    comparison: {
      current: {
        id: 'exec-4',
        status: 'FAIL',
        executed_at: '2026-08-20T10:05:00Z',
        test_run: TEST_RUN_SUMMARY,
      },
      previous: null,
      is_first_execution: false,
      status_changed: true,
      is_first_failure: false,
      executions_since_last_pass: 1,
      previous_failure: null,
      matches_previous_exception_type: true,
    },
    environment_history: null,
    previous_failure_count: 2,
    previous_failures: [],
    related_candidates: [],
    ...overrides,
  };
}

export function flakyTest(
  overrides: Partial<FlakyTestListItem> = {},
): FlakyTestListItem {
  return {
    test_case: TEST_CASE,
    total_valid_executions: 50,
    passed_executions: 38,
    failed_executions: 12,
    transition_count: 11,
    possible_transitions: 49,
    failure_rate: '24.00',
    flakiness_score: '48.98',
    flakiness_level: 'HIGH',
    recent_flakiness_score: '55.00',
    trend: 'WORSENING',
    calculation_version: 'flakiness-1.0',
    calculated_at: '2026-08-20T11:00:00Z',
    is_demo_data: false,
    ...overrides,
  };
}

export function quarantineReview(
  overrides: Partial<QuarantineReviewResponse> = {},
): QuarantineReviewResponse {
  return {
    id: 'qr-1',
    test_case_id: TEST_CASE.id,
    test_case: TEST_CASE,
    triggering_failure_id: 'fail-1',
    recommendation_id: 'rec-1',
    recommendation_type: 'QUARANTINE_REVIEW',
    status: 'RECOMMENDED',
    reason: 'High historical instability',
    flakiness_value: '68.00',
    reviewer_id: null,
    review_notes: null,
    reviewed_at: null,
    created_at: '2026-08-20T11:05:00Z',
    updated_at: '2026-08-20T11:05:00Z',
    is_demo_data: false,
    action_note:
      'Accepting this recommendation records a decision. It does not disable or quarantine the test in any test framework.',
    ...overrides,
  };
}

export function jiraDraft(overrides: Partial<JiraDraftDetail> = {}): JiraDraftDetail {
  return {
    id: 'draft-1',
    status: 'DRAFT',
    title: 'Checkout returns HTTP 500 on order submission',
    summary: 'Checkout returns HTTP 500 on order submission',
    description:
      'Observed Behavior:\nThe checkout endpoint returned HTTP 500.\n\nTest:\nCheckout_Test',
    environment: 'Staging · Chrome 126 · Windows',
    expected_result: 'The order is submitted and HTTP 200 is returned.',
    actual_result: 'HTTP 500 was returned by /api/checkout.',
    steps_to_reproduce: null,
    failure_id: 'fail-1',
    analysis_id: 'an-1',
    test_run_id: 'run-1',
    recommendation_id: 'rec-1',
    human_review_id: null,
    test_case: TEST_CASE,
    test_name: 'Checkout_Test',
    error_message: 'Expected HTTP 200 but received HTTP 500 from /api/checkout',
    stack_trace: 'at com.shop.CheckoutTest.submitOrder(CheckoutTest.java:88)',
    logs_reference: null,
    screenshot_references: [],
    evidence_references: [
      {
        evidence_id: 'ev-1',
        evidence_type: 'HTTP_RESPONSE',
        source: 'report',
        is_available: true,
        file_reference: null,
      },
    ],
    historical_context: 'This test passed in the previous 9 of 12 executions.',
    classification: 'GENUINE_FUNCTIONAL_DEFECT',
    confidence_score: 82,
    approved_by: null,
    approved_at: null,
    rejected_reason: null,
    jira_issue: null,
    submission_error: null,
    can_submit: false,
    outcome_unconfirmed: false,
    is_retryable: null,
    editable_fields: [
      'title',
      'summary',
      'description',
      'environment',
      'expected_result',
      'actual_result',
      'steps_to_reproduce',
    ],
    ai_generated_snapshot: null,
    created_at: '2026-08-20T11:10:00Z',
    updated_at: '2026-08-20T11:10:00Z',
    is_demo_data: false,
    draft_note:
      'This defect draft was generated from the failure analysis. It requires human review and explicit approval before it is submitted to Jira.',
    ...overrides,
  };
}

export function integration(
  overrides: Partial<IntegrationResponse> = {},
): IntegrationResponse {
  return {
    id: 'int-1',
    integration_type: 'JIRA',
    name: 'Jira',
    status: 'NOT_CONFIGURED',
    is_configured: false,
    is_verified: false,
    configuration: {},
    last_connection_test_at: null,
    last_connection_error: null,
    created_at: '2026-08-01T09:00:00Z',
    updated_at: '2026-08-01T09:00:00Z',
    ...overrides,
  };
}

export const READINESS = {
  status: 'ready',
  app_env: 'development',
  demo_mode: false,
  dependencies: {
    database: { status: 'CONNECTED', required: true, verified: true, detail: null },
    ai_provider: {
      status: 'NOT_CONFIGURED',
      required: false,
      verified: false,
      detail: null,
    },
    jira: { status: 'CONFIGURED', required: false, verified: false, detail: null },
  },
};

/* ================================================================== */
/* Analytics fixtures (Phase 12)                                       */
/*                                                                      */
/* Rates are strings or null exactly as the wire carries them, and the  */
/* trend deliberately contains a GAP (no 2026-05-02) so the "periods    */
/* are omitted, not zero-filled" rule is exercised by real fixture      */
/* shape rather than only by assertion.                                 */
/* ================================================================== */

export function dashboardResponse(
  overrides: Partial<DashboardResponse> = {},
): DashboardResponse {
  return {
    scope: {
      is_demo_data: false,
      date_from: null,
      date_to: null,
      suite_id: null,
    },
    generated_at: '2026-05-04T10:00:00Z',
    total_runs: 11,
    executions: {
      total_executions: 24,
      passed: 9,
      failed: 8,
      skipped: 3,
      other: 4,
      valid_executions: 17,
      pass_rate: '52.94',
      failure_rate: '47.06',
    },
    total_failures: 12,
    classifications: {
      total_failures: 12,
      unclassified: 9,
      counts: [
        {
          classification: 'GENUINE_FUNCTIONAL_DEFECT',
          total: 2,
          human_decided: 1,
        },
        { classification: 'FLAKY_UNSTABLE_TEST', total: 1, human_decided: 0 },
      ],
      source_note:
        'Each failure is counted under the classification that currently stands: the human decision where one has been recorded, otherwise the current AI analysis.',
    },
    backlog: {
      failures_awaiting_analysis: 12,
      analyses_failed: 0,
      failures_awaiting_review: 0,
      quarantine_open: 0,
      jira_drafts_open: 0,
      jira_drafts_failed_submission: 0,
      jira_issues_created: 0,
    },
    flakiness: {
      assessed_tests: 6,
      attention_tests: 1,
      by_level: [
        { level: 'CRITICAL', total: 1 },
        { level: 'INSUFFICIENT_HISTORY', total: 5 },
      ],
      source_note:
        'Produced by the flakiness engine and read as stored. Analytics does not recalculate a flakiness score.',
    },
    patterns: {
      signature_count: 8,
      cluster_count: 8,
      recurring_signature_count: 3,
      similarity_note:
        'Signatures and clusters group failures that look alike. That is a potential common failure pattern, not a confirmed shared cause.',
    },
    coverage: {
      failures_total: 12,
      failures_analysed: 3,
      analysis_coverage_rate: '25.00',
      analyses_completed: 3,
      reviews_recorded: 0,
      human_agreed: 0,
      human_overrode: 0,
      agreement_rate: null,
    },
    ...overrides,
  };
}

export function trendResponse(
  overrides: Partial<TrendResponse> = {},
): TrendResponse {
  return {
    scope: { is_demo_data: false, date_from: null, date_to: null, suite_id: null },
    granularity: 'day',
    points: [
      {
        period_start: '2026-05-01T00:00:00Z',
        runs: 3,
        executions: 11,
        passed: 3,
        failed: 3,
        skipped: 5,
        failures: 6,
        pass_rate: '50.00',
        failure_rate: '50.00',
      },
      // 2026-05-02 is deliberately absent: nothing ran that day.
      {
        period_start: '2026-05-03T00:00:00Z',
        runs: 7,
        executions: 8,
        passed: 4,
        failed: 4,
        skipped: 0,
        failures: 4,
        pass_rate: '50.00',
        failure_rate: '50.00',
      },
      {
        period_start: '2026-05-04T00:00:00Z',
        runs: 1,
        executions: 5,
        passed: 2,
        failed: 1,
        skipped: 2,
        failures: 2,
        pass_rate: '66.67',
        failure_rate: '33.33',
      },
    ],
    classification_points: [],
    gap_note:
      'Only periods containing recorded executions are returned. A missing period means nothing ran then; it is not a zero.',
    ...overrides,
  };
}

export function suiteHealth(
  overrides: Partial<SuiteHealthResponse> = {},
): SuiteHealthResponse {
  return {
    scope: {
      is_demo_data: false,
      date_from: null,
      date_to: null,
      suite_id: 'suite-1',
    },
    suite: { id: 'suite-1', name: 'Checkout Regression', framework: 'Selenium' },
    generated_at: '2026-05-04T10:00:00Z',
    total_tests: 4,
    executions: {
      total_executions: 8,
      passed: 2,
      failed: 2,
      skipped: 2,
      other: 2,
      valid_executions: 4,
      pass_rate: '50.00',
      failure_rate: '50.00',
    },
    total_failures: 4,
    classifications: {
      total_failures: 4,
      unclassified: 3,
      counts: [
        {
          classification: 'GENUINE_FUNCTIONAL_DEFECT',
          total: 1,
          human_decided: 0,
        },
      ],
      source_note: 'Effective classification.',
    },
    flakiness: {
      assessed_tests: 0,
      attention_tests: 0,
      by_level: [],
      source_note: 'Read as stored.',
    },
    tests_requiring_review: 1,
    trend: trendResponse().points,
    health_score: null,
    health_score_note:
      'No composite health score is published: the product specification permits one only when its formula is documented, and no formula is defined. The component metrics above are the documented suite health information.',
    ...overrides,
  };
}

export function evidenceGroups(): EvidenceGroup[] {
  return [
    {
      evidence_type: 'ERROR_MESSAGE',
      label: 'Error message',
      items: [
        {
          id: 'ev-1',
          evidence_type: 'ERROR_MESSAGE',
          source: 'report',
          is_available: true,
          has_content: true,
          content: 'Connection refused',
          content_truncated: false,
          content_size_bytes: 18,
          mime_type: 'text/plain',
          has_file_reference: false,
          artifact_retrievable: false,
          collected_at: '2026-05-01T10:00:00Z',
        },
      ],
    },
  ];
}
