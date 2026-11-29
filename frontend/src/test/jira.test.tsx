/**
 * The Jira defect workflow.
 *
 * Jira is the capability with the most ways to mislead a user, so every state
 * is asserted: not configured, configured-but-unverified, verified, draft,
 * edited, approved, submitting, submitted, failed, retryable, indeterminate,
 * and the confirmed key and URL
 * (docs/11_FRONTEND_UI.md sections 37-40; docs/12 sections 6, 9, 27, 43, 52).
 *
 * The invariant underneath all of them: the UI never shows success unless the
 * backend confirmed it, and never shows an issue that does not exist.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';

import { JiraDraftDetailPage } from '../pages/JiraDraftDetailPage';
import { JiraDraftsPage } from '../pages/JiraDraftsPage';
import { ApiError } from '../services/apiClient';
import * as api from '../services/api';
import {
  setupUser,
  integration,
  jiraDraft,
  paginated,
  renderWithProviders,
  wrap,
} from './utils';

vi.mock('../services/api');

const mocked = vi.mocked(api);

/** The submission outcome banner, as distinct from the toast that echoes it. */
function outcomeBanner(): HTMLElement {
  const banner = document.querySelector('.outcome');
  if (!banner) throw new Error('No submission outcome banner is rendered.');
  return banner as HTMLElement;
}

function renderDraft() {
  return renderWithProviders(<JiraDraftDetailPage />, {
    route: '/jira-drafts/draft-1',
    path: '/jira-drafts/:draftId',
  });
}

/** A verified Jira integration, for tests about submission rather than setup. */
const VERIFIED = integration({
  status: 'CONNECTED',
  is_configured: true,
  is_verified: true,
  configuration: {
    base_url: 'https://example.atlassian.net',
    project_key: 'QA',
    issue_type: 'Bug',
  },
  last_connection_test_at: '2026-08-20T12:00:00Z',
});

beforeEach(() => {
  vi.resetAllMocks();
  mocked.getJiraDraft.mockResolvedValue(wrap(jiraDraft()));
  mocked.listIntegrations.mockResolvedValue(paginated([VERIFIED]));
  mocked.listJiraDrafts.mockResolvedValue(paginated([]));
});

/* ================================================================== */
/* 1-3. Connection states                                              */
/* ================================================================== */

describe('connection state', () => {
  it('says Jira is not configured, and that a draft can still be prepared', async () => {
    mocked.listIntegrations.mockResolvedValue(paginated([integration()]));

    renderDraft();

    expect(await screen.findByText(/jira is not configured/i)).toBeInTheDocument();
    expect(
      screen.getByText(/a draft can still be prepared, reviewed and approved/i),
    ).toBeInTheDocument();
  });

  it('never claims a connection when Jira is configured but unverified', async () => {
    mocked.listIntegrations.mockResolvedValue(
      paginated([
        integration({
          status: 'DISCONNECTED',
          is_configured: true,
          is_verified: false,
          configuration: { base_url: 'https://example.atlassian.net', project_key: 'QA' },
        }),
      ]),
    );

    renderDraft();

    expect(
      await screen.findByText(/configuration alone does not prove jira can be reached/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/jira connection verified/i)).not.toBeInTheDocument();
  });

  it('confirms a verified connection with its project', async () => {
    renderDraft();

    expect(await screen.findByText(/jira connection verified/i)).toBeInTheDocument();
    expect(screen.getByText(/for project QA/i)).toBeInTheDocument();
  });
});

/* ================================================================== */
/* 4-6. Draft, edited, approval states                                 */
/* ================================================================== */

describe('draft state', () => {
  it('shows the draft as internal, with no Jira issue yet', async () => {
    renderDraft();

    expect(await screen.findByText('No Jira issue yet')).toBeInTheDocument();
    expect(screen.getByText(/nothing has been sent to jira/i)).toBeInTheDocument();
    expect(screen.getByText('Not approved')).toBeInTheDocument();
  });

  it('states that the draft needs review and explicit approval', async () => {
    renderDraft();

    expect(
      await screen.findByText(/requires human review and explicit approval/i),
    ).toBeInTheDocument();
  });

  it('blocks submission until the backend says it can be submitted', async () => {
    renderDraft();

    expect(await screen.findByRole('button', { name: /submit to jira/i })).toBeDisabled();
    expect(
      screen.getByText(/must be approved before it can be submitted/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/approval is verified by the backend, not by this screen/i),
    ).toBeInTheDocument();
  });

  it('offers only the fields the backend declared editable', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(
      wrap(jiraDraft({ editable_fields: ['summary', 'description'] })),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /^edit$/i }));

    expect(screen.getByLabelText('Summary')).toBeInTheDocument();
    expect(screen.getByLabelText('Description')).toBeInTheDocument();
    // Not declared editable, so not offered.
    expect(screen.queryByLabelText('Environment')).not.toBeInTheDocument();
  });

  it('sends only editable fields when saving', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(
      wrap(jiraDraft({ editable_fields: ['summary'] })),
    );
    mocked.editJiraDraft.mockResolvedValue(wrap(jiraDraft()));

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /^edit$/i }));
    await user.clear(screen.getByLabelText('Summary'));
    await user.type(screen.getByLabelText('Summary'), 'Revised summary');
    await user.click(screen.getByRole('button', { name: /save changes/i }));

    await waitFor(() => {
      expect(mocked.editJiraDraft).toHaveBeenCalledWith('draft-1', {
        summary: 'Revised summary',
      });
    });
  });

  it('warns that editing an approved draft clears its approval', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(
      wrap(
        jiraDraft({
          status: 'APPROVED',
          approved_at: '2026-08-20T12:30:00Z',
          approved_by: 'qa.lead',
          can_submit: true,
        }),
      ),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /^edit$/i }));

    expect(
      screen.getByText(/saving a change clears that approval/i),
    ).toBeInTheDocument();
  });

  it('shows an edited draft as edited', async () => {
    mocked.getJiraDraft.mockResolvedValue(wrap(jiraDraft({ status: 'EDITED' })));

    renderDraft();

    expect(await screen.findByText('Edited')).toBeInTheDocument();
  });
});

describe('approval', () => {
  it('states that approving does not submit', async () => {
    const user = setupUser();
    renderDraft();

    await user.click(await screen.findByRole('button', { name: /approve draft/i }));

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(/it does not submit it/i),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(/nothing is sent to jira by approving/i),
    ).toBeInTheDocument();
  });

  it('records the approver and does not call submit', async () => {
    const user = setupUser();
    mocked.approveJiraDraft.mockResolvedValue(
      wrap(jiraDraft({ status: 'APPROVED', approved_at: '2026-08-20T12:30:00Z' })),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /approve draft/i }));
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByLabelText(/approved by/i), 'qa.lead');
    await user.click(within(dialog).getByRole('button', { name: /^approve$/i }));

    await waitFor(() => {
      expect(mocked.approveJiraDraft).toHaveBeenCalledWith('draft-1', 'qa.lead');
    });
    expect(mocked.submitJiraDraft).not.toHaveBeenCalled();
  });

  it('shows an approved draft with who approved it and when', async () => {
    mocked.getJiraDraft.mockResolvedValue(
      wrap(
        jiraDraft({
          status: 'APPROVED',
          approved_at: '2026-08-20T12:30:00Z',
          approved_by: 'qa.lead',
          can_submit: true,
        }),
      ),
    );

    renderDraft();

    // "Approved" names the lifecycle stage, the status badge and the approval
    // field, so presence is asserted by count rather than uniqueness.
    expect((await screen.findAllByText('Approved')).length).toBeGreaterThan(0);
    expect(screen.getByText(/qa\.lead/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /submit to jira/i })).toBeEnabled();
  });

  it('keeps a rejected draft on record and unsubmittable', async () => {
    mocked.getJiraDraft.mockResolvedValue(
      wrap(
        jiraDraft({
          status: 'REJECTED',
          rejected_reason: 'Duplicate of an existing defect.',
          can_submit: false,
        }),
      ),
    );

    renderDraft();

    expect((await screen.findAllByText(/this draft was rejected/i)).length).toBeGreaterThan(0);
    expect(screen.getByText(/duplicate of an existing defect/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /submit to jira/i })).toBeDisabled();
    expect(screen.queryByRole('button', { name: /^edit$/i })).not.toBeInTheDocument();
  });
});

/* ================================================================== */
/* 7. Preview                                                          */
/* ================================================================== */

describe('submission preview', () => {
  it('shows exactly what would be sent, including the target project', async () => {
    const user = setupUser();
    renderDraft();

    await user.click(
      await screen.findByRole('button', { name: /preview what will be sent/i }),
    );

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(/this is the information that will be sent to jira/i),
    ).toBeInTheDocument();
    expect(within(dialog).getByText('QA')).toBeInTheDocument();
    expect(within(dialog).getByText('Bug')).toBeInTheDocument();
    expect(
      within(dialog).getByText('Summary (Jira issue title)'),
    ).toBeInTheDocument();
  });

  it('shows an unset field as not provided rather than omitting it', async () => {
    const user = setupUser();
    renderDraft();

    await user.click(
      await screen.findByRole('button', { name: /preview what will be sent/i }),
    );

    const dialog = await screen.findByRole('dialog');
    // The fixture has no reproduction steps; an approver must be able to see
    // that, not merely fail to notice it.
    expect(within(dialog).getByText('Steps to reproduce')).toBeInTheDocument();
    expect(within(dialog).getAllByText('Not provided').length).toBeGreaterThan(0);
  });
});

/* ================================================================== */
/* 8-13. Submission outcomes                                           */
/* ================================================================== */

describe('submission', () => {
  const approved = () =>
    jiraDraft({
      status: 'APPROVED',
      approved_at: '2026-08-20T12:30:00Z',
      approved_by: 'qa.lead',
      can_submit: true,
    });

  it('confirms before creating a real issue', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(/creates a real issue in your jira project/i),
    ).toBeInTheDocument();
    expect(within(dialog).getByText(/cannot undo it/i)).toBeInTheDocument();
    expect(mocked.submitJiraDraft).not.toHaveBeenCalled();
  });

  it('warns in advance that a timeout leaves the outcome unknown', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(/if jira does not respond in time, the outcome is unknown/i),
    ).toBeInTheDocument();
  });

  it('reports a confirmed issue with its key and a working link', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));
    mocked.submitJiraDraft.mockResolvedValue(
      wrap({
        jira_issue_key: 'QA-1245',
        jira_issue_id: '10045',
        jira_url_reference: 'https://example.atlassian.net/browse/QA-1245',
        status: 'SUBMITTED',
        jira_draft_id: 'draft-1',
        failure_id: 'fail-1',
        already_submitted: false,
      }),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /submit to jira/i }));

    await screen.findAllByText('Jira issue created');
    const banner = outcomeBanner();
    expect(within(banner).getByText('Jira issue created')).toBeInTheDocument();
    expect(within(banner).getByText('QA-1245')).toBeInTheDocument();
    expect(within(banner).getByRole('link', { name: /open in jira/i })).toHaveAttribute(
      'href',
      'https://example.atlassian.net/browse/QA-1245',
    );
  });

  it('does not claim a new issue when the draft had already been submitted', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));
    mocked.submitJiraDraft.mockResolvedValue(
      wrap({
        jira_issue_key: 'QA-1245',
        jira_issue_id: '10045',
        jira_url_reference: null,
        status: 'SUBMITTED',
        jira_draft_id: 'draft-1',
        failure_id: 'fail-1',
        already_submitted: true,
      }),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /submit to jira/i }));

    expect(
      await screen.findByText(/this draft was already submitted/i),
    ).toBeInTheDocument();
    expect(screen.queryByText('Jira issue created')).not.toBeInTheDocument();
  });

  it('reports a retryable failure as retryable, with the draft preserved', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));
    mocked.submitJiraDraft.mockRejectedValue(
      new ApiError(503, {
        code: 'JIRA_UNAVAILABLE',
        message: 'Jira is currently unavailable.',
        details: {},
      }),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));
    let dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /submit to jira/i }));

    await screen.findAllByText('Jira submission failed');
    const banner = outcomeBanner();
    expect(within(banner).getByText(/approval are preserved/i)).toBeInTheDocument();
    expect(within(banner).getByText('JIRA_UNAVAILABLE')).toBeInTheDocument();
    // Retryable, so no "retrying will not help" note.
    expect(within(banner).queryByText(/retrying will not help/i)).not.toBeInTheDocument();
    expect(
      within(banner).getByRole('button', { name: /retry submission/i }),
    ).toBeInTheDocument();
  });

  it('reports a non-retryable failure as not worth retrying', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));
    mocked.submitJiraDraft.mockRejectedValue(
      new ApiError(502, {
        code: 'JIRA_AUTHENTICATION_FAILED',
        message: 'Jira authentication failed.',
        details: {},
      }),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /submit to jira/i }));

    expect(await screen.findByText(/retrying will not help/i)).toBeInTheDocument();
  });

  it('reports an indeterminate submission as unknown and warns about duplicates', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));
    mocked.submitJiraDraft.mockRejectedValue(
      new ApiError(504, {
        code: 'JIRA_SUBMISSION_INDETERMINATE',
        message: 'Jira did not respond in time.',
        details: {},
      }),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /submit to jira/i }));

    await screen.findAllByText(/did not confirm the outcome/i);
    const banner = outcomeBanner();
    expect(within(banner).getByText(/check jira before retrying/i)).toBeInTheDocument();
    // Neither conclusion the backend did not reach.
    expect(screen.queryByText('Jira issue created')).not.toBeInTheDocument();
    expect(screen.queryByText('Jira submission failed')).not.toBeInTheDocument();
  });

  it('shows a stored failure from an earlier attempt with a retry', async () => {
    mocked.getJiraDraft.mockResolvedValue(
      wrap(
        jiraDraft({
          status: 'FAILED_SUBMISSION',
          approved_at: '2026-08-20T12:30:00Z',
          approved_by: 'qa.lead',
          can_submit: true,
          is_retryable: true,
          submission_error: 'Jira is currently unavailable.',
        }),
      ),
    );

    renderDraft();

    await screen.findAllByText('Jira submission failed');
    expect(
      within(outcomeBanner()).getByRole('button', { name: /retry submission/i }),
    ).toBeInTheDocument();
  });

  it('after a reload, an unconfirmed outcome is shown as unknown, not as a plain failure', async () => {
    // Was: the stored timeout rendered as "Jira submission failed" with a
    // one-click retry - exactly the blind retry that duplicates a defect.
    mocked.getJiraDraft.mockResolvedValue(
      wrap(
        jiraDraft({
          status: 'FAILED_SUBMISSION',
          approved_at: '2026-08-20T12:30:00Z',
          approved_by: 'qa.lead',
          can_submit: true,
          is_retryable: true,
          outcome_unconfirmed: true,
          submission_error:
            'JIRA_SUBMISSION_INDETERMINATE: Jira did not respond in time.',
        }),
      ),
    );

    renderDraft();

    await screen.findAllByText(/did not confirm the outcome/i);
    expect(screen.queryByText('Jira submission failed')).not.toBeInTheDocument();
    const retry = within(outcomeBanner()).getByRole('button', {
      name: /retry submission/i,
    });
    expect(retry).toBeDisabled();
    expect(screen.getByRole('button', { name: /^submit to jira$/i })).toBeDisabled();
  });

  it('sends the retry only after the reviewer confirms they checked Jira', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(
      wrap(
        jiraDraft({
          status: 'FAILED_SUBMISSION',
          approved_at: '2026-08-20T12:30:00Z',
          approved_by: 'qa.lead',
          can_submit: true,
          is_retryable: true,
          outcome_unconfirmed: true,
          submission_error:
            'JIRA_SUBMISSION_INDETERMINATE: Jira did not respond in time.',
        }),
      ),
    );
    mocked.submitJiraDraft.mockResolvedValue(
      wrap({
        jira_issue_key: 'QA-77',
        jira_issue_id: '10077',
        jira_url_reference: 'https://example.atlassian.net/browse/QA-77',
        status: 'SUBMITTED',
        jira_draft_id: 'draft-1',
        failure_id: 'fail-1',
        already_submitted: false,
      }),
    );

    renderDraft();

    await screen.findAllByText(/did not confirm the outcome/i);
    await user.click(
      screen.getByRole('checkbox', { name: /no issue was created by the earlier attempt/i }),
    );
    await user.click(
      within(outcomeBanner()).getByRole('button', { name: /retry submission/i }),
    );
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /submit to jira/i }));

    await waitFor(() =>
      expect(mocked.submitJiraDraft).toHaveBeenCalledWith('draft-1', {
        confirmNoExistingIssue: true,
      }),
    );
    expect((await screen.findAllByText('Jira issue created')).length).toBeGreaterThan(0);
  });

  it('a first submission never claims to have checked Jira', async () => {
    const user = setupUser();
    mocked.getJiraDraft.mockResolvedValue(wrap(approved()));
    mocked.submitJiraDraft.mockResolvedValue(
      wrap({
        jira_issue_key: 'QA-1',
        jira_issue_id: '1',
        jira_url_reference: 'https://example.atlassian.net/browse/QA-1',
        status: 'SUBMITTED',
        jira_draft_id: 'draft-1',
        failure_id: 'fail-1',
        already_submitted: false,
      }),
    );

    renderDraft();

    await user.click(await screen.findByRole('button', { name: /submit to jira/i }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /submit to jira/i }));

    await waitFor(() =>
      expect(mocked.submitJiraDraft).toHaveBeenCalledWith('draft-1', {
        confirmNoExistingIssue: false,
      }),
    );
  });

  it('shows a submitted draft with its confirmed key and link', async () => {
    mocked.getJiraDraft.mockResolvedValue(
      wrap(
        jiraDraft({
          status: 'SUBMITTED',
          approved_at: '2026-08-20T12:30:00Z',
          approved_by: 'qa.lead',
          can_submit: false,
          jira_issue: {
            id: 'ji-1',
            jira_draft_id: 'draft-1',
            failure_id: 'fail-1',
            external_issue_key: 'QA-1245',
            external_issue_id: '10045',
            jira_project: 'QA',
            jira_url_reference: 'https://example.atlassian.net/browse/QA-1245',
            status: 'To Do',
            external_created_at: '2026-08-20T12:40:00Z',
            created_at: '2026-08-20T12:40:00Z',
            is_demo_data: false,
          },
        }),
      ),
    );

    renderDraft();

    expect(await screen.findByText('Confirmed')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /open QA-1245 in jira/i }),
    ).toHaveAttribute('href', 'https://example.atlassian.net/browse/QA-1245');
  });
});

/* ================================================================== */
/* Provenance                                                          */
/* ================================================================== */

describe('provenance is read-only', () => {
  it('shows the records the defect was composed from as links, not fields', async () => {
    renderDraft();

    await screen.findByText('Provenance');
    expect(screen.getByRole('link', { name: /open failure record/i })).toHaveAttribute(
      'href',
      '/failures/fail-1',
    );
    expect(screen.getByRole('link', { name: 'Checkout_Test' })).toHaveAttribute(
      'href',
      '/test-cases/tc-1',
    );
    expect(screen.getByRole('link', { name: 'Open run' })).toHaveAttribute(
      'href',
      '/test-runs/run-1',
    );
  });

  it('shows the AI classification without offering to change it', async () => {
    renderDraft();

    await screen.findByText('Provenance');
    expect(
      screen.getByText(/it is not recalculated for the defect/i),
    ).toBeInTheDocument();
  });

  it('presents the failure evidence read-only', async () => {
    renderDraft();

    expect(
      await screen.findByText(/taken from the failure record — never edited here/i),
    ).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Draft list                                                          */
/* ================================================================== */

describe('draft list', () => {
  it('shows no issue key for a draft that has not been submitted', async () => {
    mocked.listJiraDrafts.mockResolvedValue(
      paginated([
        {
          id: 'draft-1',
          failure_id: 'fail-1',
          test_case: { id: 'tc-1', name: 'Checkout_Test', framework: 'Selenium', suite_id: null },
          title: 'Checkout returns HTTP 500',
          classification: 'GENUINE_FUNCTIONAL_DEFECT',
          confidence_score: 82,
          status: 'DRAFT',
          approved_by: null,
          approved_at: null,
          jira_issue_key: null,
          created_at: '2026-08-20T11:10:00Z',
          updated_at: '2026-08-20T11:10:00Z',
          is_demo_data: false,
        },
      ]),
    );

    renderWithProviders(<JiraDraftsPage />);

    expect(await screen.findByText('Checkout returns HTTP 500')).toBeInTheDocument();
    expect(screen.getByText('None')).toBeInTheDocument();
    expect(screen.getByText('Not approved')).toBeInTheDocument();
  });

  it('explains how drafts come to exist when there are none', async () => {
    renderWithProviders(<JiraDraftsPage />);

    expect(await screen.findByText('No Jira drafts available')).toBeInTheDocument();
    expect(
      screen.getByText(/assessed as a genuine functional defect/i),
    ).toBeInTheDocument();
  });
});
