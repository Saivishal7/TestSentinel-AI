/**
 * List screens: data states, filtering, search, pagination.
 *
 * Every list in the product shares one table and one filter pattern, so these
 * tests exercise the failures list as the representative case and add the
 * dashboard for its count-sourcing behaviour
 * (docs/11_FRONTEND_UI.md sections 17, 18, 47, 48, 49;
 *  Phase 11 brief sections 20, 23).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';

import { FailuresPage } from '../pages/FailuresPage';
import { ApiError, NetworkError } from '../services/apiClient';
import * as api from '../services/api';
import {
  setupUser,
  TEST_CASE,
  failure,
  paginated,
  renderWithProviders,
} from './utils';

vi.mock('../services/api');

const mocked = vi.mocked(api);

/** An empty page, for the queries a screen makes that a test does not assert. */
const EMPTY = { data: [], pagination: { page: 1, page_size: 20, total: 0 } };

beforeEach(() => {
  vi.resetAllMocks();
  mocked.listFailures.mockResolvedValue(EMPTY);
  mocked.listTestRuns.mockResolvedValue(EMPTY);
  mocked.listFlakyTests.mockResolvedValue(EMPTY);
  mocked.listJiraDrafts.mockResolvedValue(EMPTY);
  mocked.listQuarantineRecommendations.mockResolvedValue(EMPTY);
});

describe('failure list data states', () => {
  it('shows a table skeleton while loading rather than a blank screen', async () => {
    // A promise that never settles, so the loading state is observable.
    mocked.listFailures.mockReturnValue(new Promise(() => {}));

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByRole('status')).toHaveTextContent(/failures/i);
  });

  it('renders failure rows from the backend response', async () => {
    mocked.listFailures.mockResolvedValue(
      paginated([
        failure(),
        failure({
          id: 'fail-2',
          exception_type: 'TimeoutException',
          test_case: { ...TEST_CASE, id: 'tc-2', name: 'Payment_UI_Test' },
        }),
      ]),
    );

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByText('Checkout_Test')).toBeInTheDocument();
    expect(screen.getByText('Payment_UI_Test')).toBeInTheDocument();
    expect(screen.getByText('AssertionError')).toBeInTheDocument();
    expect(screen.getByText('TimeoutException')).toBeInTheDocument();
  });

  it('offers an empty state that explains how to get data, not just that there is none', async () => {
    renderWithProviders(<FailuresPage />);

    expect(await screen.findByText('No failures recorded')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /upload test results/i }),
    ).toBeInTheDocument();
  });

  it('reports a backend error with its code and a retry', async () => {
    mocked.listFailures.mockRejectedValue(
      new ApiError(500, {
        code: 'INTERNAL_ERROR',
        message: 'The failure list could not be read.',
        details: {},
      }),
    );

    renderWithProviders(<FailuresPage />);

    const alert = await screen.findByRole('alert');
    expect(within(alert).getByText(/could not be read/i)).toBeInTheDocument();
    expect(within(alert).getByText('INTERNAL_ERROR')).toBeInTheDocument();
    expect(within(alert).getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });

  it('says the backend is unreachable when the network fails', async () => {
    mocked.listFailures.mockRejectedValue(
      new NetworkError('The TestSentinel AI backend is unreachable. Check that it is running.'),
    );

    renderWithProviders(<FailuresPage />);

    expect(
      await screen.findByText(/the backend could not be reached/i),
    ).toBeInTheDocument();
  });

  it('retries the request when the retry control is used', async () => {
    const user = setupUser();
    mocked.listFailures.mockRejectedValueOnce(
      new ApiError(503, { code: 'UNAVAILABLE', message: 'Temporarily down.', details: {} }),
    );
    mocked.listFailures.mockResolvedValue(paginated([failure()]));

    renderWithProviders(<FailuresPage />);

    await user.click(await screen.findByRole('button', { name: /retry/i }));

    expect(await screen.findByText('Checkout_Test')).toBeInTheDocument();
  });
});

describe('the classification column', () => {
  it('shows the effective classification a failure carries', async () => {
    mocked.listFailures.mockResolvedValue(
      paginated([failure({ failure_type: 'TEST_SCRIPT_ISSUE' })]),
    );

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByText('Test-Script Issue')).toBeInTheDocument();
  });

  it('says a failure is not classified rather than guessing one', async () => {
    mocked.listFailures.mockResolvedValue(
      paginated([failure({ failure_type: 'UNCLASSIFIED' })]),
    );

    renderWithProviders(<FailuresPage />);

    // Not blank, and not a default classification: the absence is the fact.
    expect(await screen.findByText('Not classified')).toBeInTheDocument();
  });
});

describe('failure list filtering', () => {
  it('sends only filters the backend accepts', async () => {
    const user = setupUser();
    renderWithProviders(<FailuresPage />);

    await screen.findByText('No failures recorded');
    await user.selectOptions(
      screen.getByLabelText(/ai analysis status/i),
      'NOT_ANALYZED',
    );

    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenLastCalledWith(
        expect.objectContaining({ analysis_status: 'NOT_ANALYZED' }),
        expect.anything(),
      );
    });

    // An untouched control sends nothing, so a filter the user did not set
    // never narrows the list behind their back.
    const sent = mocked.listFailures.mock.calls.at(-1)![0]!;
    expect(sent.classification).toBeUndefined();
    expect(sent.review_status).toBeUndefined();
    expect(sent.jira_status).toBeUndefined();
  });

  it('offers the classification filter now that the backend can answer it', async () => {
    // Phase 11 asserted the opposite: nothing wrote failures.failure_type, so
    // offering the control would have produced a list that was wrong rather
    // than filtered. Phase 13 made the column a maintained cache of the
    // effective classification, so the documented filter is now real.
    const user = setupUser();
    renderWithProviders(<FailuresPage />);

    await screen.findByText('No failures recorded');
    await user.selectOptions(
      screen.getByLabelText(/^classification$/i),
      'TEST_SCRIPT_ISSUE',
    );

    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenLastCalledWith(
        expect.objectContaining({ classification: 'TEST_SCRIPT_ISSUE' }),
        expect.anything(),
      );
    });
  });

  it('offers the review and Jira status filters', async () => {
    const user = setupUser();
    renderWithProviders(<FailuresPage />);

    await screen.findByText('No failures recorded');
    await user.selectOptions(
      screen.getByLabelText(/review status/i),
      'NOT_REVIEWED',
    );

    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenLastCalledWith(
        expect.objectContaining({ review_status: 'NOT_REVIEWED' }),
        expect.anything(),
      );
    });

    await user.selectOptions(screen.getByLabelText(/jira status/i), 'NOT_DRAFTED');

    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenLastCalledWith(
        expect.objectContaining({ jira_status: 'NOT_DRAFTED' }),
        expect.anything(),
      );
    });
  });

  it('sends a confidence bound as a number, never as a string', async () => {
    const user = setupUser();
    renderWithProviders(<FailuresPage />);

    await screen.findByText('No failures recorded');
    await user.selectOptions(screen.getByLabelText(/minimum ai confidence/i), '80');

    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenLastCalledWith(
        expect.objectContaining({ confidence_min: 80 }),
        expect.anything(),
      );
    });
  });

  it('reads its initial filter state from the URL, so a filtered view is linkable', async () => {
    renderWithProviders(<FailuresPage />, {
      route: '/failures?analysis_status=FAILED',
    });

    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenCalledWith(
        expect.objectContaining({ analysis_status: 'FAILED' }),
        expect.anything(),
      );
    });
    expect(screen.getByLabelText(/ai analysis status/i)).toHaveValue('FAILED');
  });

  it('shows how many filters are active and clears them all', async () => {
    const user = setupUser();
    renderWithProviders(<FailuresPage />, {
      route: '/failures?analysis_status=FAILED',
    });

    expect(await screen.findByText('1 filter')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /^clear$/i }));

    await waitFor(() => {
      expect(screen.getByLabelText(/ai analysis status/i)).toHaveValue('');
    });
  });

  it('explains a scoped view instead of letting the count look like the whole dataset', async () => {
    renderWithProviders(<FailuresPage />, { route: '/failures?test_run_id=run-1' });

    expect(
      await screen.findByText(/showing failures scoped to one test run/i),
    ).toBeInTheDocument();
  });

  it('offers a different empty state when filters exclude everything', async () => {
    renderWithProviders(<FailuresPage />, {
      route: '/failures?analysis_status=FAILED',
    });

    expect(
      await screen.findByText(/no failures match this selection/i),
    ).toBeInTheDocument();
  });
});

describe('failure list search', () => {
  it('debounces typing instead of firing a request per keystroke', async () => {
    const user = setupUser();
    renderWithProviders(<FailuresPage />);
    await screen.findByText('No failures recorded');

    const initialCalls = mocked.listFailures.mock.calls.length;
    await user.type(screen.getByLabelText(/search failures/i), 'timeout');

    // Seven characters must not become seven searches.
    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenCalledWith(
        expect.objectContaining({ search: 'timeout' }),
        expect.anything(),
      );
    });

    const searchCalls = mocked.listFailures.mock.calls
      .slice(initialCalls)
      .filter((call) => call[0]?.search !== undefined);
    expect(searchCalls.length).toBeLessThan(7);
  });
});

describe('pagination', () => {
  it('summarises the range and total from the backend', async () => {
    mocked.listFailures.mockResolvedValue({
      data: [failure()],
      pagination: { page: 1, page_size: 25, total: 120 },
    });

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByText(/showing 1–25 of 120/i)).toBeInTheDocument();
    expect(screen.getByText(/page 1 of 5/i)).toBeInTheDocument();
  });

  it('disables Previous on the first page', async () => {
    mocked.listFailures.mockResolvedValue({
      data: [failure()],
      pagination: { page: 1, page_size: 25, total: 120 },
    });

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByRole('button', { name: /previous page/i })).toBeDisabled();
  });

  it('requests the next page and reflects it in the URL', async () => {
    const user = setupUser();
    mocked.listFailures.mockResolvedValue({
      data: [failure()],
      pagination: { page: 1, page_size: 25, total: 120 },
    });

    renderWithProviders(<FailuresPage />);

    await user.click(await screen.findByRole('button', { name: /next page/i }));

    await waitFor(() => {
      expect(mocked.listFailures).toHaveBeenLastCalledWith(
        expect.objectContaining({ page: 2 }),
        expect.anything(),
      );
    });
  });

  it('hides page controls when everything fits on one page', async () => {
    mocked.listFailures.mockResolvedValue({
      data: [failure()],
      pagination: { page: 1, page_size: 25, total: 1 },
    });

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByText(/showing 1–1 of 1/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /next page/i })).not.toBeInTheDocument();
  });
});

describe('table rows are navigable', () => {
  it('gives the first cell a real link with an accessible name', async () => {
    mocked.listFailures.mockResolvedValue(paginated([failure()]));

    renderWithProviders(<FailuresPage />);

    const link = await screen.findByRole('link', {
      name: /investigate failure in checkout_test/i,
    });
    expect(link).toHaveAttribute('href', '/failures/fail-1');
  });

  it('gives the table an accessible caption', async () => {
    mocked.listFailures.mockResolvedValue(paginated([failure()]));

    renderWithProviders(<FailuresPage />);

    expect(await screen.findByRole('table', { name: 'Failures' })).toBeInTheDocument();
  });
});

/*
 * The dashboard now reads the Phase 12 aggregate endpoint rather than eight
 * count probes, so its behaviour is covered in analytics.test.tsx alongside
 * the endpoint it consumes.
 */
