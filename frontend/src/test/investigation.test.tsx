/**
 * The failure investigation workspace.
 *
 * The product's central screen. These tests assert the order and separation
 * the documentation requires: what failed, what the AI concluded, how strong
 * the evidence is, what evidence exists AND what is missing, what happened
 * historically, and what a human decided
 * (docs/11_FRONTEND_UI.md sections 20, 24, 29, 50, 55).
 *
 * Each of the page's four reads is independent, so a section whose read
 * failed must show its own error without blanking the page. That resilience
 * is tested here too.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';

import { AppShell } from '../app/AppShell';
import { FailureDetailPage } from '../pages/FailureDetailPage';
import { ApiError } from '../services/apiClient';
import * as api from '../services/api';
import {
  setupUser,
  aiDecision,
  evidenceGroups,
  failure,
  history,
  paginated,
  READINESS,
  quarantineReview,
  renderWithProviders,
  reviewState,
  wrap,
} from './utils';

vi.mock('../services/api');

const mocked = vi.mocked(api);

/** Render the page at its real route so `useParams` resolves. */
function renderDetail() {
  return renderWithProviders(<FailureDetailPage />, {
    route: '/failures/fail-1',
    path: '/failures/:failureId',
  });
}

/**
 * Render the page inside the application shell.
 *
 * The page heading and breadcrumb are the shell's, published to it by the
 * page — so asserting on them requires the shell to be mounted.
 */
function renderInShell() {
  return renderWithProviders(
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/failures/:failureId" element={<FailureDetailPage />} />
      </Route>
    </Routes>,
    { route: '/failures/fail-1' },
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  mocked.getFailure.mockResolvedValue(wrap(failure()));
  mocked.getFailureReview.mockResolvedValue(wrap(reviewState()));
  mocked.getFailureHistory.mockResolvedValue(wrap(history()));
  mocked.listJiraDrafts.mockResolvedValue(paginated([]));
  mocked.fetchReadiness.mockResolvedValue(READINESS as never);
  // Phase 12: the page now reads the stored evidence itself.
  mocked.getFailureEvidence.mockResolvedValue(
    wrap({
      failure_id: 'fail-1',
      total: evidenceGroups().length,
      groups: evidenceGroups(),
      provenance_note: 'Recorded output from the test run.',
    }),
  );
});

describe('what failed', () => {
  it('leads with the test, the run and the error', async () => {
    renderDetail();

    expect(await screen.findByText('What failed')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Checkout_Test' })).toHaveAttribute(
      'href',
      '/test-cases/tc-1',
    );
    expect(
      screen.getByRole('link', { name: 'Checkout Regression — nightly' }),
    ).toHaveAttribute('href', '/test-runs/run-1');
    expect(
      screen.getByText(/expected http 200 but received http 500/i),
    ).toBeInTheDocument();
  });

  it('names the record in the header rather than a generic label', async () => {
    // Regression: the page publishes its title in an effect, and the provider
    // used to clear it immediately afterwards on first mount, leaving a
    // deep-linked detail page showing the section name instead.
    renderInShell();

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Checkout_Test' }),
    ).toBeInTheDocument();
  });

  it('offers a breadcrumb back to the failure list', async () => {
    renderInShell();

    await screen.findByText('What failed');
    const crumbs = screen.getByRole('navigation', { name: 'Breadcrumb' });
    expect(within(crumbs).getByRole('link', { name: 'Failures' })).toHaveAttribute(
      'href',
      '/failures',
    );
  });
});

describe('AI assessment', () => {
  it('shows the classification, the score and what the score means', async () => {
    renderDetail();

    expect(await screen.findByText('AI assessment')).toBeInTheDocument();
    expect(screen.getAllByText('Genuine Functional Defect').length).toBeGreaterThan(0);
    expect(screen.getByText('82')).toBeInTheDocument();
    expect(
      screen.getByText(/not a probability that the assessment is correct/i),
    ).toBeInTheDocument();
  });

  it('separates AI reasoning from the evidence it rests on', async () => {
    renderDetail();

    await screen.findByText('AI assessment');

    // Two distinct provenance labels, each present.
    expect(screen.getAllByText(/ai inference/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/direct evidence/i)).toBeInTheDocument();

    // And the reasoning genuinely sits inside the inference block, not the
    // evidence one.
    const summary = screen.getByText(
      /the checkout endpoint returned an application-level http 500/i,
    );
    expect(summary.closest('.inference-block')).not.toBeNull();
    expect(summary.closest('.evidence-block')).toBeNull();
  });

  it('shows what the AI could not see as prominently as what it could', async () => {
    renderDetail();

    await screen.findByText('AI assessment');
    expect(screen.getByText('Evidence not available')).toBeInTheDocument();
    expect(
      screen.getByText(/no screenshot was captured for this run/i),
    ).toBeInTheDocument();
  });

  it('invites analysis rather than showing an empty card when none exists', async () => {
    mocked.getFailureReview.mockResolvedValue(wrap(reviewState({ ai: null })));
    mocked.getFailure.mockResolvedValue(
      wrap(failure({ analysis_status: 'NOT_ANALYZED' })),
    );

    renderDetail();

    expect(
      await screen.findByText(/this failure has not been analysed yet/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /run ai analysis/i }),
    ).toBeInTheDocument();
  });

  it('says the evidence is preserved when a previous analysis failed', async () => {
    mocked.getFailureReview.mockResolvedValue(wrap(reviewState({ ai: null })));
    mocked.getFailure.mockResolvedValue(wrap(failure({ analysis_status: 'FAILED' })));

    renderDetail();

    expect(
      await screen.findByText(/the last analysis attempt did not complete/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/evidence are preserved/i)).toBeInTheDocument();
  });

  it('warns when the displayed analysis has been superseded', async () => {
    mocked.getFailureReview.mockResolvedValue(
      wrap(reviewState({ ai: aiDecision({ is_current: false }) })),
    );

    renderDetail();

    expect(
      await screen.findByText(/this is not the current analysis for this failure/i),
    ).toBeInTheDocument();
  });

  it('records no classification when the analysis produced none', async () => {
    mocked.getFailureReview.mockResolvedValue(
      wrap(
        reviewState({
          ai: aiDecision({
            status: 'INVALID_OUTPUT',
            classification: null,
            confidence_score: null,
            error_reason: 'The provider response failed validation.',
          }),
          final_classification: null,
        }),
      ),
    );

    renderDetail();

    expect(
      await screen.findByText(/the analysis did not produce a classification/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/failed validation/i)).toBeInTheDocument();
  });

  it('runs an analysis on request and reports the recorded version', async () => {
    const user = setupUser();
    mocked.getFailureReview.mockResolvedValue(wrap(reviewState({ ai: null })));
    mocked.analyzeFailure.mockResolvedValue(
      wrap({ ...aiDecision(), analysis_version: 2 } as never),
    );

    renderDetail();

    await user.click(await screen.findByRole('button', { name: /run ai analysis/i }));

    await waitFor(() => {
      expect(mocked.analyzeFailure).toHaveBeenCalledWith('fail-1');
    });
    expect(await screen.findByText(/ai analysis completed/i)).toBeInTheDocument();
  });

  it('reports an analysis failure without claiming it succeeded', async () => {
    const user = setupUser();
    mocked.getFailureReview.mockResolvedValue(wrap(reviewState({ ai: null })));
    mocked.analyzeFailure.mockRejectedValue(
      new ApiError(503, {
        code: 'AI_NOT_CONFIGURED',
        message: 'AI analysis is not configured.',
        details: {},
      }),
    );

    renderDetail();

    await user.click(await screen.findByRole('button', { name: /run ai analysis/i }));

    expect(
      await screen.findByText(/ai analysis could not be completed/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/ai analysis completed/i)).not.toBeInTheDocument();
  });
});

describe('evidence', () => {
  it('lists what was captured and what was not', async () => {
    renderDetail();

    await screen.findByText('Supporting evidence');
    expect(screen.getByText('What was captured')).toBeInTheDocument();

    const matrix = document.querySelector('.evidence-grid')!;
    // Present in the fixture.
    expect(within(matrix as HTMLElement).getByText('Error message')).toBeInTheDocument();
    expect(within(matrix as HTMLElement).getByText('Stack trace')).toBeInTheDocument();
    // Absent, but still named rather than silently omitted.
    expect(within(matrix as HTMLElement).getByText('Screenshot')).toBeInTheDocument();
    expect(within(matrix as HTMLElement).getAllByText('Not provided').length).toBeGreaterThan(0);
  });

  it('preserves the stack trace exactly and offers a search over it', async () => {
    renderDetail();

    await screen.findByText('Supporting evidence');
    const traceBlock = screen
      .getByRole('button', { name: /copy stack trace/i })
      .closest('.code-block')!;
    expect(traceBlock.querySelector('pre')!.textContent).toContain(
      'CheckoutTest.java:88',
    );
    expect(screen.getByPlaceholderText(/find in trace/i)).toBeInTheDocument();
  });

  it('highlights matching trace lines when searched', async () => {
    const user = setupUser();
    const { container } = renderDetail();

    await screen.findByText('Supporting evidence');
    await user.type(screen.getByPlaceholderText(/find in trace/i), 'ParentRunner');

    await waitFor(() => {
      expect(container.querySelectorAll('.code-line--match').length).toBe(1);
    });
  });

  it('offers a copy control for technical evidence', async () => {
    renderDetail();

    await screen.findByText('Supporting evidence');
    expect(
      screen.getByRole('button', { name: /copy stack trace/i }),
    ).toBeInTheDocument();
  });

  it('states that no screenshot was captured rather than showing a placeholder', async () => {
    renderDetail();

    await screen.findByText('Supporting evidence');

    // Absence is stated once, in the availability matrix, rather than twice.
    const matrix = document.querySelector('.evidence-grid')!;
    const chip = within(matrix as HTMLElement)
      .getByText('Screenshot')
      .closest('.evidence-chip')!;
    expect(chip.className).toContain('evidence-chip--absent');
    // And no actual image element pretends to be the screenshot. (role=img
    // is not usable here: the confidence meter and charts legitimately use
    // it for their accessible descriptions.)
    expect(document.querySelector('img')).toBeNull();
  });

  it('shows the normalized form as derived, without replacing the original', async () => {
    const user = setupUser();
    renderDetail();

    await screen.findByText('What failed');
    await user.click(screen.getByText(/show normalized form/i));

    expect(await screen.findByText(/a derived form used for grouping/i)).toBeInTheDocument();
    // The original message is still on screen.
    expect(
      screen.getByText(/expected http 200 but received http 500/i),
    ).toBeInTheDocument();
  });
});

describe('historical behaviour', () => {
  it('answers whether this has happened before', async () => {
    renderDetail();

    expect(await screen.findByText('Historical behaviour')).toBeInTheDocument();
    expect(screen.getByText(/this test has failed before/i)).toBeInTheDocument();
  });

  it('calls out a first failure as a first failure', async () => {
    mocked.getFailureHistory.mockResolvedValue(
      wrap(
        history({
          comparison: { ...history().comparison, is_first_failure: true },
        }),
      ),
    );

    renderDetail();

    expect(
      await screen.findByText(/first recorded failure of this test/i),
    ).toBeInTheDocument();
  });

  it('renders the execution sequence in the backend order with per-cell labels', async () => {
    renderDetail();

    await screen.findByText('Execution sequence');
    // The fixture order is PASS PASS FAIL PASS FAIL and must not be re-sorted.
    const cells = screen.getAllByTitle(/PASS ·|FAIL ·/);
    expect(cells.map((cell) => cell.title.split(' ·')[0])).toEqual([
      'PASS',
      'PASS',
      'FAIL',
      'PASS',
      'FAIL',
    ]);
  });

  it('describes each execution in text, not colour alone', async () => {
    renderDetail();

    await screen.findByText('Execution sequence');
    expect(screen.getAllByText(/^PASS on /).length).toBe(3);
    expect(screen.getAllByText(/^FAIL on /).length).toBe(2);
  });

  it('reports pass and failure rates from the backend statistics', async () => {
    renderDetail();

    await screen.findByText('Historical behaviour');
    // The API returns percentages already; they must not be scaled again.
    expect(screen.getByText('75.0%')).toBeInTheDocument();
    expect(screen.getByText('25.0%')).toBeInTheDocument();
    expect(screen.queryByText('7500.0%')).not.toBeInTheDocument();
  });
});

describe('context rail', () => {
  it('shows flakiness as persisted values with their engine version', async () => {
    mocked.getFailureReview.mockResolvedValue(
      wrap(
        reviewState({
          flakiness: {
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
          },
        }),
      ),
    );

    renderDetail();

    expect(await screen.findByText('Flakiness')).toBeInTheDocument();
    expect(screen.getByText('48.98')).toBeInTheDocument();
    expect(screen.getByText(/flakiness-1\.0/)).toBeInTheDocument();
    expect(screen.getByText(/not recalculated here/i)).toBeInTheDocument();
  });

  it('says there is no flakiness assessment rather than showing zero', async () => {
    renderDetail();

    expect(await screen.findByText('No flakiness assessment')).toBeInTheDocument();
    expect(
      screen.getByText(/not yet have enough valid executions/i),
    ).toBeInTheDocument();
  });

  it('links a failure pattern to its signature and cluster without claiming a cause', async () => {
    mocked.getFailureReview.mockResolvedValue(
      wrap(
        reviewState({
          pattern: {
            signature_id: 'sig-1',
            signature_key: 'key',
            exception_type: 'AssertionError',
            http_status: 500,
            endpoint: '/api/checkout',
            application_component: 'checkout',
            cluster_id: 'clu-1',
            cluster_name: 'Checkout 500s',
            similarity_score: '0.91',
            cluster_status: 'ACTIVE',
            occurrence_count: 7,
            affected_test_count: 3,
            affected_suite_count: 1,
            affected_environment_count: 2,
            similarity_note:
              'A potential common failure pattern. Similarity does not establish a shared root cause.',
          },
        }),
      ),
    );

    renderDetail();

    expect(await screen.findByText('Failure pattern')).toBeInTheDocument();
    expect(
      screen.getByText(/similarity does not establish a shared root cause/i),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /view signature/i })).toHaveAttribute(
      'href',
      '/failure-signatures/sig-1',
    );
    expect(screen.getByRole('link', { name: /checkout 500s/i })).toHaveAttribute(
      'href',
      '/failure-clusters/clu-1',
    );
  });

  it('shows an open quarantine recommendation with its no-action caveat', async () => {
    mocked.getFailureReview.mockResolvedValue(
      wrap(reviewState({ quarantine: quarantineReview() })),
    );

    renderDetail();

    expect(await screen.findByText('Quarantine review')).toBeInTheDocument();
    expect(
      screen.getByText(/this is a recommendation, not an action taken/i),
    ).toBeInTheDocument();
  });
});

describe('resilience', () => {
  it('shows the page when only the review read failed', async () => {
    mocked.getFailureReview.mockRejectedValue(
      new ApiError(500, { code: 'INTERNAL_ERROR', message: 'Review unavailable.', details: {} }),
    );

    renderDetail();

    // The failure itself still renders.
    expect(await screen.findByText('What failed')).toBeInTheDocument();
    // And the section that failed says so, with a retry.
    expect(screen.getByText('Review unavailable.')).toBeInTheDocument();
  });

  it('shows the page when only the history read failed', async () => {
    mocked.getFailureHistory.mockRejectedValue(
      new ApiError(500, { code: 'INTERNAL_ERROR', message: 'History unavailable.', details: {} }),
    );

    renderDetail();

    expect(await screen.findByText('What failed')).toBeInTheDocument();
    expect(screen.getByText('History unavailable.')).toBeInTheDocument();
  });

  it('offers a way back when the failure itself does not exist', async () => {
    mocked.getFailure.mockRejectedValue(
      new ApiError(404, {
        code: 'FAILURE_NOT_FOUND',
        message: 'The failure does not exist.',
        details: {},
      }),
    );

    renderDetail();

    expect(await screen.findByText('Not found')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to failures/i })).toBeInTheDocument();
  });
});
