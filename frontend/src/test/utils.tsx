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
