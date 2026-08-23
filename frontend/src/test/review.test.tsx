/**
 * Human review, feedback and quarantine.
 *
 * The authority hierarchy is the thing under test: evidence is source data,
 * the AI assessment is advisory, the human decision is authoritative — and
 * recording a human decision must never edit or replace the AI analysis
 * (docs/11_FRONTEND_UI.md sections 41, 53; docs/09 review rules).
 *
 * The quarantine tests exist for one sentence in particular: accepting a
 * recommendation does NOT disable the test anywhere.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';

import { QuarantinePanel } from '../features/quarantine/QuarantinePanel';
import { ReviewPanel } from '../features/review/ReviewPanel';
import { ApiError } from '../services/apiClient';
import * as api from '../services/api';
import {
  setupUser,
  aiDecision,
  quarantineReview,
  renderWithProviders,
  reviewState,
  wrap,
} from './utils';

vi.mock('../services/api');

const mocked = vi.mocked(api);

beforeEach(() => {
  vi.resetAllMocks();
});

/* ================================================================== */
/* Human review                                                        */
/* ================================================================== */

describe('AI and human decisions are presented side by side', () => {
  it('labels the AI conclusion advisory and the human one authoritative', () => {
    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    expect(screen.getByText(/ai assessment · advisory/i)).toBeInTheDocument();
    expect(screen.getByText(/human decision · authoritative/i)).toBeInTheDocument();
  });

  it('shows the human decision as pending before anyone has reviewed', () => {
    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    expect(screen.getByText('Pending')).toBeInTheDocument();
    expect(screen.getByText(/no human review has been recorded yet/i)).toBeInTheDocument();
  });

  it('keeps the AI classification visible after a human overrides it', () => {
    renderWithProviders(
      <ReviewPanel
        failureId="fail-1"
        state={reviewState({
          has_been_reviewed: true,
          human: {
            id: 'hr-1',
            failure_id: 'fail-1',
            analysis_id: 'an-1',
            analysis_version: 1,
            decision: 'OVERRIDE',
            final_classification: 'TEST_SCRIPT_ISSUE',
            notes: 'The locator changed.',
            reviewer_id: 'qa.lead',
            created_at: '2026-08-20T12:00:00Z',
            updated_at: '2026-08-20T12:00:00Z',
            is_demo_data: false,
          },
          final_classification: 'TEST_SCRIPT_ISSUE',
          human_agrees_with_ai: false,
        })}
        onChanged={vi.fn()}
      />,
    );

    // Both conclusions remain on screen: the human decision is recorded
    // alongside the AI analysis, never in place of it.
    expect(screen.getByText('Genuine Functional Defect')).toBeInTheDocument();
    expect(screen.getAllByText('Test-Script Issue').length).toBeGreaterThan(0);
    expect(
      screen.getByText(/the original ai analysis is unchanged and remains on record/i),
    ).toBeInTheDocument();
  });

  it('reports agreement using the backend comparison, not its own', () => {
    renderWithProviders(
      <ReviewPanel
        failureId="fail-1"
        state={reviewState({
          has_been_reviewed: true,
          human: {
            id: 'hr-1',
            failure_id: 'fail-1',
            analysis_id: 'an-1',
            analysis_version: 1,
            decision: 'ACCEPT',
            final_classification: null,
            notes: null,
            reviewer_id: null,
            created_at: '2026-08-20T12:00:00Z',
            updated_at: '2026-08-20T12:00:00Z',
            is_demo_data: false,
          },
          human_agrees_with_ai: true,
        })}
        onChanged={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/the human decision agrees with the ai assessment/i),
    ).toBeInTheDocument();
  });

  it('warns when the review was recorded against a superseded analysis', () => {
    renderWithProviders(
      <ReviewPanel
        failureId="fail-1"
        state={reviewState({ reviewed_analysis_is_current: false })}
        onChanged={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/recorded against an earlier analysis version/i),
    ).toBeInTheDocument();
  });
});

describe('recording a review', () => {
  it('offers exactly the decisions the backend said are available', async () => {
    const user = setupUser();
    renderWithProviders(
      <ReviewPanel
        failureId="fail-1"
        state={reviewState({ available_decisions: ['ACCEPT', 'REJECT'] })}
        onChanged={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('button', { name: /review this failure/i }));

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByLabelText(/agree with ai assessment/i)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/reject ai assessment/i)).toBeInTheDocument();
    expect(
      within(dialog).queryByLabelText(/override classification/i),
    ).not.toBeInTheDocument();
  });

  it('requires a classification only when overriding', async () => {
    const user = setupUser();
    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    await user.click(screen.getByRole('button', { name: /review this failure/i }));
    const dialog = await screen.findByRole('dialog');

    // Accept needs nothing else.
    await user.click(within(dialog).getByLabelText(/agree with ai assessment/i));
    expect(within(dialog).queryByLabelText(/your classification/i)).not.toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: /record decision/i })).toBeEnabled();

    // Override does, and stays blocked until one is chosen.
    await user.click(within(dialog).getByLabelText(/override classification/i));
    expect(within(dialog).getByLabelText(/your classification/i)).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: /record decision/i })).toBeDisabled();
  });

  it('does not force a note or a reviewer name', async () => {
    const user = setupUser();
    mocked.submitReview.mockResolvedValue(wrap({ id: 'hr-1' } as never));

    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    await user.click(screen.getByRole('button', { name: /review this failure/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByLabelText(/agree with ai assessment/i));
    await user.click(within(dialog).getByRole('button', { name: /record decision/i }));

    await waitFor(() => {
      expect(mocked.submitReview).toHaveBeenCalledWith('fail-1', {
        decision: 'ACCEPT',
        final_classification: null,
        notes: null,
        reviewer_id: null,
        analysis_id: 'an-1',
      });
    });
  });

  it('confirms before overriding, and says what will and will not happen', async () => {
    const user = setupUser();
    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    await user.click(screen.getByRole('button', { name: /review this failure/i }));
    let dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByLabelText(/override classification/i));
    await user.selectOptions(
      within(dialog).getByLabelText(/your classification/i),
      'TEST_SCRIPT_ISSUE',
    );
    await user.click(within(dialog).getByRole('button', { name: /record decision/i }));

    dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(/override the ai classification\?/i),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(/no test is disabled or quarantined/i),
    ).toBeInTheDocument();
    // Nothing has been sent while the confirmation is open.
    expect(mocked.submitReview).not.toHaveBeenCalled();
  });

  it('sends the override only after it is confirmed', async () => {
    const user = setupUser();
    mocked.submitReview.mockResolvedValue(wrap({ id: 'hr-1' } as never));
    const onChanged = vi.fn();

    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={onChanged} />,
    );

    await user.click(screen.getByRole('button', { name: /review this failure/i }));
    let dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByLabelText(/override classification/i));
    await user.selectOptions(
      within(dialog).getByLabelText(/your classification/i),
      'TEST_SCRIPT_ISSUE',
    );
    await user.click(within(dialog).getByRole('button', { name: /record decision/i }));

    dialog = await screen.findByRole('dialog');
    await user.click(
      within(dialog).getByRole('button', { name: /override classification/i }),
    );

    await waitFor(() => {
      expect(mocked.submitReview).toHaveBeenCalledWith(
        'fail-1',
        expect.objectContaining({
          decision: 'OVERRIDE',
          final_classification: 'TEST_SCRIPT_ISSUE',
        }),
      );
    });
    expect(onChanged).toHaveBeenCalled();
  });

  it('keeps the typed text when the request fails', async () => {
    const user = setupUser();
    mocked.submitReview.mockRejectedValue(
      new ApiError(409, {
        code: 'INVALID_STATE_TRANSITION',
        message: 'This failure cannot be reviewed in its current state.',
        details: {},
      }),
    );

    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    await user.click(screen.getByRole('button', { name: /review this failure/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByLabelText(/agree with ai assessment/i));
    await user.type(within(dialog).getByLabelText(/notes/i), 'Checked the logs.');
    await user.click(within(dialog).getByRole('button', { name: /record decision/i }));

    expect(
      await within(dialog).findByText(/cannot be reviewed in its current state/i),
    ).toBeInTheDocument();
    // The dialog stays open with the reviewer's text intact.
    expect(within(dialog).getByLabelText(/notes/i)).toHaveValue('Checked the logs.');
  });

  it('shows the append-only decision history', () => {
    renderWithProviders(
      <ReviewPanel
        failureId="fail-1"
        state={reviewState({
          has_been_reviewed: true,
          history: [
            {
              id: 'hr-1',
              failure_id: 'fail-1',
              analysis_id: 'an-1',
              analysis_version: 1,
              decision: 'NEEDS_MORE_INVESTIGATION',
              final_classification: null,
              notes: 'Waiting on logs.',
              reviewer_id: 'qa.eng',
              created_at: '2026-08-20T12:00:00Z',
              updated_at: '2026-08-20T12:00:00Z',
              is_demo_data: false,
            },
          ],
        })}
        onChanged={vi.fn()}
      />,
    );

    expect(screen.getByText(/decision history \(1\)/i)).toBeInTheDocument();
    expect(
      screen.getByText(/recording a new decision never erases an earlier one/i),
    ).toBeInTheDocument();
  });
});

describe('feedback on an analysis', () => {
  it('states that feedback does not rewrite the analysis', async () => {
    const user = setupUser();
    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    await user.click(screen.getByRole('button', { name: /give feedback/i }));

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(/does not rewrite the original ai analysis/i),
    ).toBeInTheDocument();
  });

  it('offers a correction only when the feedback says the analysis was wrong', async () => {
    const user = setupUser();
    renderWithProviders(
      <ReviewPanel failureId="fail-1" state={reviewState()} onChanged={vi.fn()} />,
    );

    await user.click(screen.getByRole('button', { name: /give feedback/i }));
    const dialog = await screen.findByRole('dialog');

    await user.click(within(dialog).getByLabelText('Correct'));
    expect(
      within(dialog).queryByLabelText(/what should it have been/i),
    ).not.toBeInTheDocument();

    await user.click(within(dialog).getByLabelText('Incorrect'));
    expect(
      within(dialog).getByLabelText(/what should it have been/i),
    ).toBeInTheDocument();
  });

  it('submits feedback against the analysis it belongs to', async () => {
    const user = setupUser();
    mocked.submitFeedback.mockResolvedValue(wrap({ id: 'fb-1' } as never));

    renderWithProviders(
      <ReviewPanel
        failureId="fail-1"
        state={reviewState({ ai: aiDecision({ analysis_id: 'an-9' }) })}
        onChanged={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('button', { name: /give feedback/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByLabelText('Correct'));
    await user.click(within(dialog).getByRole('button', { name: /record feedback/i }));

    await waitFor(() => {
      expect(mocked.submitFeedback).toHaveBeenCalledWith(
        'an-9',
        expect.objectContaining({ feedback_type: 'CORRECT' }),
      );
    });
  });
});

/* ================================================================== */
/* Quarantine                                                          */
/* ================================================================== */

describe('quarantine review', () => {
  it('states that this is a recommendation, not an action taken', () => {
    renderWithProviders(
      <QuarantinePanel review={quarantineReview()} onChanged={vi.fn()} />,
    );

    expect(
      screen.getByText(/this is a recommendation, not an action taken/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/does not disable or quarantine the test/i),
    ).toBeInTheDocument();
  });

  it('shows why it was recommended and the flakiness value at that time', () => {
    renderWithProviders(
      <QuarantinePanel review={quarantineReview()} onChanged={vi.fn()} />,
    );

    expect(screen.getByText('High historical instability')).toBeInTheDocument();
    expect(screen.getByText('68.00')).toBeInTheDocument();
  });

  it('confirms an acceptance and repeats that no test is disabled', async () => {
    const user = setupUser();
    renderWithProviders(
      <QuarantinePanel review={quarantineReview()} onChanged={vi.fn()} />,
    );

    await user.click(screen.getByRole('button', { name: /^accept$/i }));

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(/does not disable, skip or mute the test/i),
    ).toBeInTheDocument();
    expect(mocked.decideQuarantine).not.toHaveBeenCalled();
  });

  it('records the decision only after confirmation', async () => {
    const user = setupUser();
    mocked.decideQuarantine.mockResolvedValue(wrap(quarantineReview({ status: 'ACCEPTED' })));
    const onChanged = vi.fn();

    renderWithProviders(
      <QuarantinePanel review={quarantineReview()} onChanged={onChanged} />,
    );

    await user.click(screen.getByRole('button', { name: /^accept$/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(
      within(dialog).getByRole('button', { name: /accept recommendation/i }),
    );

    await waitFor(() => {
      expect(mocked.decideQuarantine).toHaveBeenCalledWith('qr-1', {
        decision: 'ACCEPT',
        notes: null,
        reviewer_id: null,
      });
    });
    expect(onChanged).toHaveBeenCalled();
  });

  it('hides the decision controls once a decision has been recorded', () => {
    renderWithProviders(
      <QuarantinePanel
        review={quarantineReview({ status: 'ACCEPTED', reviewer_id: 'qa.lead' })}
        onChanged={vi.fn()}
      />,
    );

    expect(screen.queryByRole('button', { name: /^accept$/i })).not.toBeInTheDocument();
    expect(
      screen.getByText(/already been decided and is kept on record/i),
    ).toBeInTheDocument();
  });

  it('shows the persisted flakiness that justified the recommendation', () => {
    renderWithProviders(
      <QuarantinePanel
        review={quarantineReview()}
        flakiness={{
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
        }}
        onChanged={vi.fn()}
      />,
    );

    expect(screen.getByText('Authoritative flakiness')).toBeInTheDocument();
    expect(screen.getByText('48.98')).toBeInTheDocument();
    // Transitions beside failure rate: instability is not failure volume.
    expect(screen.getByText('Transitions')).toBeInTheDocument();
    expect(screen.getByText('11')).toBeInTheDocument();
  });
});
