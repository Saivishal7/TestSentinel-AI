/**
 * The interface under conditions nobody designed for.
 *
 * Every other frontend module tests the screens against data shaped the way
 * the backend usually shapes it. These test what happens when it is not:
 *
 *  * a test name long enough to break a table row;
 *  * counts far larger than the fixtures ever produce;
 *  * fields the API declares optional actually arriving as null;
 *  * a filter value typed straight into the address bar.
 *
 * The Phase 14 brief lists these as hardening cases (long text, large
 * numbers, missing values, invalid filter input), and none of them had
 * coverage. A screen that throws on one null field takes the whole
 * page down, which is the failure mode an error boundary hides and a test
 * like this catches.
 *
 * Reference: docs/13_TESTING_AND_ACCEPTANCE.md sections 55, 56, 57, 58
 *            docs/11_FRONTEND_UI.md sections 17, 18
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';

import { FailuresPage } from '../pages/FailuresPage';
import { DashboardPage } from '../pages/DashboardPage';
import { TestRunsPage } from '../pages/TestRunsPage';
import { ApiError } from '../services/apiClient';
import * as api from '../services/api';
import {
  dashboardResponse,
  failure,
  paginated,
  renderWithProviders,
  setupUser,
  testRun,
  trendResponse,
  wrap,
} from './utils';

vi.mock('../services/api');

const mocked = vi.mocked(api);
const EMPTY = { data: [], pagination: { page: 1, page_size: 20, total: 0 } };

beforeEach(() => {
  vi.resetAllMocks();
  mocked.getDashboard.mockResolvedValue(wrap(dashboardResponse()));
  mocked.getTrends.mockResolvedValue(wrap(trendResponse()));
  mocked.listFailures.mockResolvedValue(EMPTY);
  mocked.listTestRuns.mockResolvedValue(EMPTY);
});

/* ================================================================== */
/* Text that does not fit                                              */
/* ================================================================== */

describe('unusually long text', () => {
  const LONG_NAME =
    'com.example.integration.checkout.payment.gateway.regression.' +
    'VeryDeeplyNestedPackageStructureTest.' +
    'test_that_the_customer_can_complete_a_checkout_with_a_coupon_and_a_gift_card_' +
    'applied_at_the_same_time_across_three_currencies';

  it('renders a very long test name without breaking the row', async () => {
    mocked.listFailures.mockResolvedValue(
      paginated([
        failure({
          test_case: { ...failure().test_case!, name: LONG_NAME },
        }),
      ]),
    );

    renderWithProviders(<FailuresPage />);

    const cell = await screen.findByTitle(LONG_NAME);
    expect(cell).toBeInTheDocument();
    // Truncated for layout, but the full value stays available as a title
    // rather than being cut out of the DOM.
    expect(cell).toHaveClass('truncate');
  });

  it('keeps a very long exception type in the document', async () => {
    const LONG_EXCEPTION = `java.lang.${'Nested'.repeat(40)}Exception`;
    mocked.listFailures.mockResolvedValue(
      paginated([failure({ exception_type: LONG_EXCEPTION })]),
    );

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByTitle(LONG_EXCEPTION)).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Numbers larger than any fixture                                     */
/* ================================================================== */

describe('large numbers', () => {
  it('groups large counts rather than printing a wall of digits', async () => {
    mocked.getDashboard.mockResolvedValue(
      wrap(
        dashboardResponse({
          total_runs: 1234567,
          total_failures: 987654,
        }),
      ),
    );

    renderWithProviders(<DashboardPage />);

    // Formatted the way the page formats it, rather than pinned to one
    // locale's separator: the property under test is that a seven-digit
    // count renders as a grouped number, not which character groups it.
    expect(
      await screen.findByText((1234567).toLocaleString()),
    ).toBeInTheDocument();
    expect(screen.getByText((987654).toLocaleString())).toBeInTheDocument();
  });

  it('renders a very large pagination total without error', async () => {
    mocked.listFailures.mockResolvedValue(paginated([failure()], 500000));

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByText('Checkout_Test')).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Optional fields that really are absent                              */
/* ================================================================== */

describe('missing values', () => {
  it('renders a failure row with every optional field null', async () => {
    mocked.listFailures.mockResolvedValue(
      paginated([
        failure({
          exception_type: null,
          severity: null,
          failure_timestamp: null,
          test_case: null,
          test_run: null,
        }),
      ]),
    );

    renderWithProviders(<FailuresPage />);

    // The row renders, and says what is absent rather than showing blanks.
    expect(await screen.findByText('Unknown test')).toBeInTheDocument();
    expect(screen.getByText('Not captured')).toBeInTheDocument();
  });

  it('renders a run that never reported a duration or an end time', async () => {
    // Only the fields the API actually declares optional. The counts are
    // non-null at every layer - a NOT NULL column, a required schema field
    // and a `number` in the client type - so a test that nulled them would
    // be demanding defensive code against data the contract forbids.
    mocked.listTestRuns.mockResolvedValue(
      paginated([testRun({ duration_ms: null, completed_at: null })]),
    );

    renderWithProviders(<TestRunsPage />);

    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByText('NaN')).not.toBeInTheDocument();
  });

  it('renders a run with zero tests without dividing by zero', async () => {
    mocked.listTestRuns.mockResolvedValue(
      paginated([
        testRun({
          total_tests: 0,
          passed_tests: 0,
          failed_tests: 0,
          skipped_tests: 0,
        }),
      ]),
    );

    renderWithProviders(<TestRunsPage />);

    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByText('NaN')).not.toBeInTheDocument();
    expect(screen.queryByText('Infinity')).not.toBeInTheDocument();
  });

  it('renders the dashboard when every rate is unmeasurable', async () => {
    mocked.getDashboard.mockResolvedValue(
      wrap(
        dashboardResponse({
          executions: {
            total_executions: 0,
            passed: 0,
            failed: 0,
            skipped: 0,
            other: 0,
            valid_executions: 0,
            pass_rate: null,
            failure_rate: null,
          },
        }),
      ),
    );

    renderWithProviders(<DashboardPage />);

    expect(await screen.findByText('Requires attention')).toBeInTheDocument();
    expect(screen.queryByText('NaN')).not.toBeInTheDocument();
    expect(screen.queryByText('Infinity')).not.toBeInTheDocument();
  });
});

/* ================================================================== */
/* Filter values that came from the address bar                        */
/* ================================================================== */

describe('a filter value typed into the URL', () => {
  it('surfaces the backend refusal instead of a blank screen', async () => {
    // The backend refuses an undocumented enum value with 422. The user must
    // see that, not an empty list that looks like "no results".
    mocked.listFailures.mockRejectedValue(
      new ApiError(422, {
        code: 'VALIDATION_ERROR',
        message: 'The request contains invalid data.',
        details: {},
      }),
    );

    renderWithProviders(<FailuresPage />, {
      route: '/failures?classification=NOT_A_REAL_CLASSIFICATION',
    });

    expect(
      await screen.findByText('The request contains invalid data.'),
    ).toBeInTheDocument();
    expect(screen.queryByText('No failures recorded')).not.toBeInTheDocument();
  });

  it('still sends an unrecognised value rather than silently dropping it', async () => {
    // Dropping it would show an unfiltered list under a URL that promises a
    // filtered one - a wrong answer presented as a right one.
    renderWithProviders(<FailuresPage />, {
      route: '/failures?analysis_status=NONSENSE',
    });

    await screen.findByText('No failures match this selection');
    expect(mocked.listFailures).toHaveBeenLastCalledWith(
      expect.objectContaining({ analysis_status: 'NONSENSE' }),
      expect.anything(),
    );
  });

  it('ignores a non-numeric confidence bound rather than sending it', async () => {
    // This one is different: confidence_min is typed, and the API answers 422
    // for a non-number. Sending "abc" would turn a filter the user cannot see
    // into an error page, so it is dropped and the list stays honest.
    renderWithProviders(<FailuresPage />, {
      route: '/failures?confidence_min=abc',
    });

    await screen.findByText('No failures match this selection');
    const sent = mocked.listFailures.mock.calls.at(-1)![0]!;
    expect(sent.confidence_min).toBeUndefined();
  });

  it('restores every documented filter from a shared link', async () => {
    renderWithProviders(<FailuresPage />, {
      route:
        '/failures?classification=TEST_SCRIPT_ISSUE&review_status=NOT_REVIEWED' +
        '&jira_status=NOT_DRAFTED&flakiness_level=CRITICAL&confidence_min=60',
    });

    await screen.findByText('No failures match this selection');
    expect(mocked.listFailures).toHaveBeenLastCalledWith(
      expect.objectContaining({
        classification: 'TEST_SCRIPT_ISSUE',
        review_status: 'NOT_REVIEWED',
        jira_status: 'NOT_DRAFTED',
        flakiness_level: 'CRITICAL',
        confidence_min: 60,
      }),
      expect.anything(),
    );
  });
});

/* ================================================================== */
/* Clearing filters                                                    */
/* ================================================================== */

describe('clearing a filtered view', () => {
  it('drops every filter, not only the one most recently set', async () => {
    const user = setupUser();
    renderWithProviders(<FailuresPage />, {
      route: '/failures?classification=TEST_SCRIPT_ISSUE&review_status=ACCEPT',
    });

    await screen.findByText('No failures match this selection');
    await user.click(screen.getByRole('button', { name: /^clear$/i }));

    const sent = mocked.listFailures.mock.calls.at(-1)![0]!;
    expect(sent.classification).toBeUndefined();
    expect(sent.review_status).toBeUndefined();
  });

  it('reports how many filters are active', async () => {
    renderWithProviders(<FailuresPage />, {
      route: '/failures?classification=TEST_SCRIPT_ISSUE&jira_status=APPROVED',
    });

    expect(await screen.findByText('2 filters')).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Partial backend failure                                             */
/* ================================================================== */

describe('a section failing on its own', () => {
  it('keeps the rest of the dashboard when the trend endpoint is down', async () => {
    mocked.getTrends.mockRejectedValue(
      new ApiError(503, {
        code: 'SERVICE_UNAVAILABLE',
        message: 'The database is currently unavailable. Please retry.',
        details: {},
      }),
    );

    renderWithProviders(<DashboardPage />);

    expect(await screen.findByText('Requires attention')).toBeInTheDocument();
    expect(
      screen.getByText('The database is currently unavailable. Please retry.'),
    ).toBeInTheDocument();
  });

  it('shows a validation refusal as the client error it is', async () => {
    mocked.listFailures.mockRejectedValue(
      new ApiError(422, {
        code: 'VALIDATION_ERROR',
        message: 'The request contains invalid data.',
        details: {},
      }),
    );

    renderWithProviders(<FailuresPage />);

    const message = await screen.findByText(
      'The request contains invalid data.',
    );
    // Not dressed up as an outage.
    expect(message.textContent).not.toMatch(/unavailable/i);
  });
});
