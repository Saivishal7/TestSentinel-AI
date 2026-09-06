/**
 * Dashboard and analytics (Phase 12).
 *
 * The properties under test are the ones that make an analytics screen either
 * trustworthy or decorative:
 *
 *  * a rate with no denominator renders as "not measurable", never 0%;
 *  * a period with no executions is absent from the chart, never a zero bar;
 *  * every chart carries the same numbers in a table;
 *  * each section fails independently;
 *  * no suite health score is invented;
 *  * counts drill through to the records that produced them.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, within } from '@testing-library/react';

import { AnalyticsPage } from '../pages/AnalyticsPage';
import { DashboardPage } from '../pages/DashboardPage';
import { SuiteHealthPage } from '../pages/SuiteHealthPage';
import { SuitesPage } from '../pages/SuitesPage';
import { EvidenceExplorer } from '../features/failure/EvidenceExplorer';
import { ApiError } from '../services/apiClient';
import * as api from '../services/api';
import {
  dashboardResponse,
  evidenceGroups,
  paginated,
  renderWithProviders,
  setupUser,
  suiteHealth,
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
  mocked.listTestRuns.mockResolvedValue(EMPTY);
  mocked.listFailures.mockResolvedValue(EMPTY);
  mocked.listSuites.mockResolvedValue(EMPTY);
  mocked.getSuiteHealth.mockResolvedValue(wrap(suiteHealth()));
});

/* ================================================================== */
/* Dashboard                                                           */
/* ================================================================== */

describe('dashboard reads the aggregate endpoint', () => {
  it('uses one dashboard query rather than several count probes', async () => {
    renderWithProviders(<DashboardPage />);

    await screen.findByText('Requires attention');

    expect(mocked.getDashboard).toHaveBeenCalledTimes(1);
    // Phase 11 needed a filtered listFailures call per attention counter;
    // those are now one aggregate. Only the recent-failures list remains.
    expect(mocked.listFailures).toHaveBeenCalledTimes(1);
  });

  it('shows the attention counts the backend reported', async () => {
    renderWithProviders(<DashboardPage />);

    // 12 is both the awaiting-analysis backlog and the total failures, so
    // the assertion is scoped to the card that owns it.
    const card = (await screen.findByText('Awaiting AI analysis')).closest('.stat')!;
    expect(within(card as HTMLElement).getByText('12')).toBeInTheDocument();
  });

  it('drills through to exactly the failures a count came from', async () => {
    renderWithProviders(<DashboardPage />);

    // Phase 13 made analysis_status a maintained column, so these counts can
    // link to the list that produced them instead of to everything.
    expect(
      await screen.findByRole('link', { name: /analyses failed/i }),
    ).toHaveAttribute('href', '/failures?analysis_status=FAILED');
    expect(screen.getByRole('link', { name: /awaiting review/i })).toHaveAttribute(
      'href',
      '/failures?analysis_status=COMPLETED&review_status=NOT_REVIEWED',
    );
  });

  it('leaves a count with no single filter value pointing at the whole list', async () => {
    renderWithProviders(<DashboardPage />);

    const link = await screen.findByRole('link', { name: /awaiting ai analysis/i });
    // This backlog spans NOT_ANALYZED and FAILED. Filtering to either one
    // would show fewer rows than the number on the card claims.
    expect(link).toHaveAttribute('href', '/failures');
  });

  it('renders the classification distribution from real counts', async () => {
    renderWithProviders(<DashboardPage />);

    await screen.findByText('Failure distribution');
    expect(
      screen.getByRole('link', { name: 'Genuine Functional Defect' }),
    ).toBeInTheDocument();
    expect(screen.getByText('Flaky / Unstable Test')).toBeInTheDocument();
  });

  it('states where the classification came from', async () => {
    renderWithProviders(<DashboardPage />);

    expect(
      await screen.findByText(/the human decision where one has been recorded/i),
    ).toBeInTheDocument();
  });
});

describe('a rate with no denominator is not zero', () => {
  it('shows "Not measurable" rather than 0% when nothing ran', async () => {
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

    expect(await screen.findByText('Not measurable')).toBeInTheDocument();
    expect(screen.queryByText('0.0%')).not.toBeInTheDocument();
  });

  it('shows a real measured rate when there is a denominator', async () => {
    renderWithProviders(<DashboardPage />);

    expect(await screen.findByText('52.9%')).toBeInTheDocument();
  });
});

describe('sections fail independently', () => {
  it('keeps the dashboard usable when only the trend fails', async () => {
    mocked.getTrends.mockRejectedValue(
      new ApiError(500, {
        code: 'INTERNAL_ERROR',
        message: 'The trend could not be computed.',
        details: {},
      }),
    );

    renderWithProviders(<DashboardPage />);

    // The failing section reports itself...
    expect(
      await screen.findByText('The trend could not be computed.'),
    ).toBeInTheDocument();
    // ...and everything else still renders.
    expect(screen.getByText('Requires attention')).toBeInTheDocument();
    expect(screen.getByText('Failure distribution')).toBeInTheDocument();
  });

  it('offers a retry on the failed section only', async () => {
    mocked.getTrends.mockRejectedValueOnce(
      new ApiError(503, { code: 'UNAVAILABLE', message: 'Temporarily down.', details: {} }),
    );
    mocked.getTrends.mockResolvedValue(wrap(trendResponse()));
    const user = setupUser();

    renderWithProviders(<DashboardPage />);

    await user.click(await screen.findByRole('button', { name: /retry/i }));

    expect(await screen.findByText(/show the figures as a table/i)).toBeInTheDocument();
  });

  it('keeps the trend when only the aggregate fails', async () => {
    mocked.getDashboard.mockRejectedValue(
      new ApiError(500, {
        code: 'INTERNAL_ERROR',
        message: 'The dashboard aggregate failed.',
        details: {},
      }),
    );

    renderWithProviders(<DashboardPage />);

    // Each section that needed the aggregate reports the failure itself,
    // so the message appears once per affected section.
    expect(
      (await screen.findAllByText('The dashboard aggregate failed.')).length,
    ).toBeGreaterThan(0);
    // And the trend, which reads a different endpoint, still renders.
    expect(screen.getByText('Recent activity')).toBeInTheDocument();
    expect(screen.getByText(/show the figures as a table/i)).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Trend chart                                                         */
/* ================================================================== */

describe('trend chart', () => {
  it('plots only the periods the backend returned', async () => {
    renderWithProviders(<AnalyticsPage />);

    await screen.findByText(/failure and execution trend/i);
    // The fixture has three points with a deliberate gap between them.
    expect(screen.getByText(/3 recorded days/i)).toBeInTheDocument();
  });

  it('says plainly that missing periods are omitted, not zero', async () => {
    renderWithProviders(<AnalyticsPage />);

    expect(
      await screen.findByText(/periods with no recorded executions are omitted/i),
    ).toBeInTheDocument();
  });

  it('offers the same figures as an accessible table', async () => {
    const user = setupUser();
    renderWithProviders(<AnalyticsPage />);

    await user.click(await screen.findByText(/show the figures as a table/i));

    const table = await screen.findByRole('table', { name: /executions per day/i });
    expect(within(table).getByText('Pass rate')).toBeInTheDocument();
  });

  it('marks a period with no valid execution as unmeasurable in the table', async () => {
    const user = setupUser();
    mocked.getTrends.mockResolvedValue(
      wrap(
        trendResponse({
          points: [
            {
              period_start: '2026-05-01T00:00:00Z',
              runs: 1,
              executions: 2,
              passed: 0,
              failed: 0,
              skipped: 2,
              failures: 0,
              // Only skipped executions, so no rate exists.
              pass_rate: null,
              failure_rate: null,
            },
          ],
        }),
      ),
    );

    renderWithProviders(<AnalyticsPage />);
    await user.click(await screen.findByText(/show the figures as a table/i));

    const table = await screen.findByRole('table', { name: /executions per day/i });
    expect(
      within(table).getByTitle(/no pass or fail execution in this period/i),
    ).toBeInTheDocument();
  });

  it('describes the chart for assistive technology', async () => {
    renderWithProviders(<AnalyticsPage />);

    const chart = await screen.findByRole('img', { name: /executions per day/i });
    expect(chart).toBeInTheDocument();
  });

  it('shows an honest empty state when nothing ran in the window', async () => {
    mocked.getTrends.mockResolvedValue(wrap(trendResponse({ points: [] })));

    renderWithProviders(<AnalyticsPage />);

    expect(
      await screen.findByText(/no executions in this window/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/an absence of data, not a result of zero/i),
    ).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Analytics filters                                                   */
/* ================================================================== */

describe('analytics filters live in the URL', () => {
  it('reads the granularity from the query string', async () => {
    renderWithProviders(<AnalyticsPage />, { route: '/analytics?granularity=week' });

    await screen.findByText(/failure and execution trend/i);

    expect(mocked.getTrends).toHaveBeenCalledWith(
      expect.objectContaining({ granularity: 'week' }),
      expect.anything(),
    );
  });

  it('sends a bounded window when one is chosen', async () => {
    const user = setupUser();
    renderWithProviders(<AnalyticsPage />);

    await screen.findByText('Quality state');
    await user.selectOptions(screen.getByLabelText(/time window/i), '7');

    expect(mocked.getDashboard).toHaveBeenLastCalledWith(
      expect.objectContaining({ date_from: expect.any(String) }),
      expect.anything(),
    );
  });

  it('drills from a flakiness level through to the filtered list', async () => {
    renderWithProviders(<AnalyticsPage />);

    await screen.findByText('Quality state');
    const link = screen.getByRole('link', { name: /critical/i });
    expect(link).toHaveAttribute('href', '/flaky-tests?level=CRITICAL');
  });
});

/* ================================================================== */
/* Suite health                                                        */
/* ================================================================== */

describe('suite health', () => {
  it('lists suites with their test counts', async () => {
    mocked.listSuites.mockResolvedValue(
      paginated([
        {
          suite: { id: 'suite-1', name: 'Checkout Regression', framework: 'Selenium' },
          test_count: 12,
        },
      ]),
    );

    renderWithProviders(<SuitesPage />);

    expect(await screen.findByText('Checkout Regression')).toBeInTheDocument();
    expect(screen.getByText('12')).toBeInTheDocument();
  });

  it('reports the documented health components', async () => {
    renderWithProviders(<SuiteHealthPage />, {
      route: '/suites/suite-1',
      path: '/suites/:suiteId',
    });

    await screen.findByText('Classification breakdown');
    expect(screen.getByText('Pass Rate')).toBeInTheDocument();
    expect(screen.getByText('Failure Rate')).toBeInTheDocument();
    expect(screen.getByText('Tests Requiring Review')).toBeInTheDocument();
    expect(screen.getByText('Historical trend')).toBeInTheDocument();
  });

  it('never invents a composite health score', async () => {
    renderWithProviders(<SuiteHealthPage />, {
      route: '/suites/suite-1',
      path: '/suites/:suiteId',
    });

    await screen.findByText('On a composite health score');
    expect(
      screen.getByText(/permits one only when its formula is documented/i),
    ).toBeInTheDocument();
    // No numeric score anywhere on the page.
    expect(screen.queryByText(/health score:/i)).not.toBeInTheDocument();
  });

  it('says on the list page why no score is published', async () => {
    renderWithProviders(<SuitesPage />);

    expect(
      await screen.findByText(/permits one only where its formula is documented/i),
    ).toBeInTheDocument();
  });

  it('offers a way back when the suite does not exist', async () => {
    mocked.getSuiteHealth.mockRejectedValue(
      new ApiError(404, {
        code: 'TEST_SUITE_NOT_FOUND',
        message: 'The test suite does not exist.',
        details: {},
      }),
    );

    renderWithProviders(<SuiteHealthPage />, {
      route: '/suites/missing',
      path: '/suites/:suiteId',
    });

    expect(await screen.findByText('Not found')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to suites/i })).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Evidence explorer                                                   */
/* ================================================================== */

describe('evidence explorer', () => {
  it('renders the stored content exactly', () => {
    const { container } = renderWithProviders(
      <EvidenceExplorer
        groups={evidenceGroups()}
        isLoading={false}
        error={null}
        onRetry={vi.fn()}
      />,
    );

    const blocks = container.querySelectorAll('pre');
    expect(blocks.length).toBeGreaterThan(0);
    expect(
      Array.from(blocks).some((block) =>
        block.textContent?.includes('Connection refused'),
      ),
    ).toBe(true);
  });

  it('says an evidence record has no stored content rather than showing an empty box', () => {
    renderWithProviders(
      <EvidenceExplorer
        groups={[
          {
            evidence_type: 'LOG',
            label: 'Logs',
            items: [
              {
                id: 'ev-empty',
                evidence_type: 'LOG',
                source: null,
                is_available: true,
                has_content: false,
                content: null,
                content_truncated: false,
                content_size_bytes: null,
                mime_type: null,
                has_file_reference: false,
                artifact_retrievable: false,
                collected_at: null,
              },
            ],
          },
        ]}
        isLoading={false}
        error={null}
        onRetry={vi.fn()}
      />,
    );

    expect(screen.getByText(/no content was stored with it/i)).toBeInTheDocument();
  });

  it('never shows a screenshot that cannot be retrieved', () => {
    renderWithProviders(
      <EvidenceExplorer
        groups={[
          {
            evidence_type: 'SCREENSHOT',
            label: 'Screenshot',
            items: [
              {
                id: 'ev-shot',
                evidence_type: 'SCREENSHOT',
                source: 'report',
                is_available: true,
                has_content: false,
                content: null,
                content_truncated: false,
                content_size_bytes: null,
                mime_type: 'image/png',
                has_file_reference: true,
                artifact_retrievable: false,
                collected_at: null,
              },
            ],
          },
        ]}
        isLoading={false}
        error={null}
        onRetry={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/the artifact is not retrievable, so none is shown/i),
    ).toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });

  it('flags truncated content as truncated', () => {
    renderWithProviders(
      <EvidenceExplorer
        groups={[
          {
            evidence_type: 'LOG',
            label: 'Logs',
            items: [
              {
                id: 'ev-long',
                evidence_type: 'LOG',
                source: null,
                is_available: true,
                has_content: true,
                content: 'a lot of log output',
                content_truncated: true,
                content_size_bytes: 999999,
                mime_type: null,
                has_file_reference: false,
                artifact_retrievable: false,
                collected_at: null,
              },
            ],
          },
        ]}
        isLoading={false}
        error={null}
        onRetry={vi.fn()}
      />,
    );

    expect(screen.getByText('Truncated for display')).toBeInTheDocument();
  });

  it('reports an evidence read failure with a retry', () => {
    renderWithProviders(
      <EvidenceExplorer
        groups={[]}
        isLoading={false}
        error={
          new ApiError(500, {
            code: 'INTERNAL_ERROR',
            message: 'Evidence could not be read.',
            details: {},
          })
        }
        onRetry={vi.fn()}
      />,
    );

    expect(screen.getByText('Evidence could not be read.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Truthfulness                                                        */
/* ================================================================== */

describe('analytics never fabricates', () => {
  it('shows no agreement rate before any review exists', async () => {
    renderWithProviders(<AnalyticsPage />, { route: '/analytics' });

    await screen.findByText(/ai and human agreement/i);
    expect(
      screen.getByText(/no human review has been recorded yet/i),
    ).toBeInTheDocument();
  });

  it('reports flakiness as read, not recalculated', async () => {
    renderWithProviders(<AnalyticsPage />);

    expect(
      await screen.findByText(/does not recalculate a flakiness score/i),
    ).toBeInTheDocument();
  });

  it('keeps similarity language away from root cause', async () => {
    renderWithProviders(<AnalyticsPage />);

    const note = await screen.findByText(/potential common failure pattern/i);
    expect(note.textContent).toMatch(/not a confirmed shared cause/i);
  });

  it('renders an empty analytics screen honestly', async () => {
    mocked.getDashboard.mockResolvedValue(
      wrap(
        dashboardResponse({
          total_runs: 0,
          total_failures: 0,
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
          classifications: {
            total_failures: 0,
            unclassified: 0,
            counts: [],
            source_note: 'x',
          },
          flakiness: {
            assessed_tests: 0,
            attention_tests: 0,
            by_level: [],
            source_note: 'y',
          },
        }),
      ),
    );
    mocked.getTrends.mockResolvedValue(wrap(trendResponse({ points: [] })));

    renderWithProviders(<AnalyticsPage />);

    expect(
      await screen.findByText(/no test has enough valid executions/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/no failures recorded/i)).toBeInTheDocument();
  });
});
