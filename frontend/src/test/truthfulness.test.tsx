/**
 * Truthfulness invariants.
 *
 * These are the product's non-negotiable rules, not UI preferences. Each one
 * is a rule the documentation states explicitly, and each is easy to break
 * accidentally with a `?? 0` or a cheerful default. That is exactly why they
 * are regression-tested here rather than left to review.
 *
 * References: docs/11_FRONTEND_UI.md sections 28, 34, 44, 50, 51, 52, 59, 67;
 *             docs/12 sections 6, 9, 43, 61.4; docs/16 section 9.
 */

import { describe, expect, it } from 'vitest';
import { screen } from '@testing-library/react';

import {
  ClassificationBadge,
  ConfidenceIndicator,
  FlakinessBadge,
  ReviewStateIndicator,
} from '../components/domain/indicators';
import {
  EvidenceMatrix,
  ScreenshotReference,
  CodeBlock,
} from '../components/domain/evidence';
import {
  JiraConnectionNote,
  SubmissionOutcomeView,
} from '../features/jira/JiraLifecycle';
import { StatCard } from '../components/ui/primitives';
import {
  ALL_CLASSIFICATIONS,
  CONFIDENCE_MEANING,
  FLAKINESS_MEANING,
  NOT_AVAILABLE,
  classificationLabel,
} from '../services/display';
import { integration, renderWithProviders } from './utils';

describe('a missing measurement is never rendered as zero', () => {
  it('shows confidence as unavailable when the backend returned null', () => {
    renderWithProviders(<ConfidenceIndicator score={null} level={null} />);

    expect(screen.getByText(NOT_AVAILABLE)).toBeInTheDocument();
    // The dash is the whole point: a null confidence rendered as "0" would
    // assert the weakest possible evidence rather than no measurement.
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });

  it('describes an absent confidence to assistive technology as absent', () => {
    renderWithProviders(<ConfidenceIndicator score={null} level={null} />);

    expect(
      screen.getByRole('img', { name: /evidence strength not available/i }),
    ).toBeInTheDocument();
  });

  it('shows a stat card as unavailable rather than zero when value is null', () => {
    renderWithProviders(<StatCard label="Quarantine recommendations" value={null} />);

    expect(screen.getByText('Not available')).toBeInTheDocument();
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });

  it('still shows a real zero, because zero is a genuine measurement', () => {
    renderWithProviders(<StatCard label="Analyses failed" value={0} />);

    expect(screen.getByText('0')).toBeInTheDocument();
    expect(screen.queryByText('Not available')).not.toBeInTheDocument();
  });
});

describe('confidence is evidence strength, not probability of correctness', () => {
  it('states what the score means alongside the number', () => {
    renderWithProviders(<ConfidenceIndicator score={82} level="HIGH" />);

    expect(screen.getByText('82')).toBeInTheDocument();
    expect(screen.getByText('HIGH')).toBeInTheDocument();
    expect(
      screen.getByText(/not a probability that the assessment is correct/i),
    ).toBeInTheDocument();
  });

  it('suggests further review at low confidence without demanding it', () => {
    renderWithProviders(<ConfidenceIndicator score={31} level="LOW" />);

    const note = screen.getByText(/additional evidence or human review/i);
    expect(note).toBeInTheDocument();
    // "may be useful" — low confidence alone must not make review mandatory.
    expect(note.textContent).toMatch(/may be useful/i);
    expect(note.textContent).not.toMatch(/required|mandatory|must/i);
  });
});

describe('absent evidence is shown as absent', () => {
  it('marks a screenshot that does not exist as unavailable', () => {
    renderWithProviders(<ScreenshotReference reference={null} available={false} />);

    expect(
      screen.getByText(/no screenshot is available for this failure/i),
    ).toBeInTheDocument();
    // No <img> may be rendered: a placeholder shown as the real artifact is
    // precisely what docs/11 section 28 forbids.
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });

  it('says a stack trace was not captured rather than rendering an empty block', () => {
    renderWithProviders(
      <CodeBlock
        label="Stack trace"
        content={null}
        emptyMessage="No stack trace was captured for this failure."
      />,
    );

    expect(
      screen.getByText(/no stack trace was captured for this failure/i),
    ).toBeInTheDocument();
  });

  it('lists evidence kinds that are missing instead of omitting them', () => {
    renderWithProviders(
      <EvidenceMatrix
        items={[
          {
            evidence_type: 'ERROR_MESSAGE',
            is_available: true,
            has_inline_content: true,
            has_file_reference: false,
            content_size_bytes: 128,
          },
        ]}
      />,
    );

    // Present.
    expect(screen.getByText('Error message')).toBeInTheDocument();
    // Absent, but still named — silence would read as "not applicable".
    expect(screen.getByText('Screenshot')).toBeInTheDocument();
    expect(screen.getAllByText('Not provided').length).toBeGreaterThan(0);
  });
});

describe('preserved technical content', () => {
  it('renders an error message exactly as the backend supplied it', () => {
    const message = 'Expected HTTP 200 but received HTTP 500 from /api/checkout';
    const { container } = renderWithProviders(
      <CodeBlock label="Error message" content={message} wrap />,
    );

    const block = container.querySelector('pre');
    expect(block).not.toBeNull();
    expect(block!.textContent).toContain(message);
  });

  it('preserves every line of a multi-line trace', () => {
    const trace = 'line one\nline two\nline three';
    const { container } = renderWithProviders(
      <CodeBlock label="Stack trace" content={trace} />,
    );

    const block = container.querySelector('pre')!;
    expect(block.textContent).toContain('line one');
    expect(block.textContent).toContain('line two');
    expect(block.textContent).toContain('line three');
    expect(screen.getByText('3 lines')).toBeInTheDocument();
  });
});

describe("the product's own vocabulary avoids overclaiming", () => {
  it('never calls a classification a verdict, or a pattern a root cause', () => {
    // The label table is the single source of the words the UI uses, so
    // asserting on it catches an overclaiming label wherever it is rendered.
    const labels = ALL_CLASSIFICATIONS.map(classificationLabel).join(' | ');

    expect(labels).not.toMatch(/verdict|root cause|proven|certain|guaranteed/i);
    expect(labels).toContain('Needs Human Review');
  });

  it('describes flakiness as instability rather than failure volume', () => {
    expect(FLAKINESS_MEANING).toMatch(/instability/i);
    expect(FLAKINESS_MEANING).toMatch(/failing, not unstable/i);
  });

  it('describes confidence as evidence strength rather than probability', () => {
    expect(CONFIDENCE_MEANING).toMatch(/evidence strength/i);
    expect(CONFIDENCE_MEANING).toMatch(/not a probability/i);
  });
});

describe('configured is not connected', () => {
  it('never says Connected when Jira is configured but unverified', () => {
    renderWithProviders(
      <JiraConnectionNote
        integration={integration({
          status: 'DISCONNECTED',
          is_configured: true,
          is_verified: false,
          configuration: { base_url: 'https://example.atlassian.net', project_key: 'QA' },
        })}
        isLoading={false}
      />,
    );

    expect(
      screen.getByText(/configured but the connection has not been verified/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/connection verified/i)).not.toBeInTheDocument();
  });

  it('says Jira is not configured when it is not', () => {
    renderWithProviders(
      <JiraConnectionNote integration={integration()} isLoading={false} />,
    );

    expect(screen.getByText(/jira is not configured/i)).toBeInTheDocument();
  });

  it('confirms verification only once the backend verified it', () => {
    renderWithProviders(
      <JiraConnectionNote
        integration={integration({
          status: 'CONNECTED',
          is_configured: true,
          is_verified: true,
          configuration: { project_key: 'QA' },
          last_connection_test_at: '2026-08-20T12:00:00Z',
        })}
        isLoading={false}
      />,
    );

    expect(screen.getByText(/jira connection verified/i)).toBeInTheDocument();
  });
});

describe('success requires backend confirmation', () => {
  it('reports a confirmed issue with the key Jira returned', () => {
    renderWithProviders(
      <SubmissionOutcomeView
        outcome={{
          kind: 'confirmed',
          key: 'QA-1245',
          url: 'https://example.atlassian.net/browse/QA-1245',
          alreadySubmitted: false,
        }}
      />,
    );

    expect(screen.getByText('Jira issue created')).toBeInTheDocument();
    expect(screen.getByText('QA-1245')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /open in jira/i })).toHaveAttribute(
      'href',
      'https://example.atlassian.net/browse/QA-1245',
    );
  });

  it('does not claim a new issue when the draft was already submitted', () => {
    renderWithProviders(
      <SubmissionOutcomeView
        outcome={{
          kind: 'confirmed',
          key: 'QA-1245',
          url: null,
          alreadySubmitted: true,
        }}
      />,
    );

    expect(screen.getByText(/already submitted/i)).toBeInTheDocument();
    expect(screen.getByText(/no new issue was created/i)).toBeInTheDocument();
    expect(screen.queryByText('Jira issue created')).not.toBeInTheDocument();
  });

  it('reports an indeterminate submission as unknown, not as success or failure', () => {
    renderWithProviders(
      <SubmissionOutcomeView
        outcome={{
          kind: 'indeterminate',
          message: 'Jira did not respond in time.',
        }}
      />,
    );

    expect(screen.getByText(/did not confirm the outcome/i)).toBeInTheDocument();
    expect(screen.getByText(/check jira before retrying/i)).toBeInTheDocument();
    // Neither of the two conclusions the backend did not reach.
    expect(screen.queryByText(/jira issue created/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/submission failed/i)).not.toBeInTheDocument();
  });

  it('states that a failed submission preserved the draft and its approval', () => {
    renderWithProviders(
      <SubmissionOutcomeView
        outcome={{
          kind: 'failed',
          message: 'Jira is currently unavailable.',
          code: 'JIRA_UNAVAILABLE',
          retryable: true,
        }}
      />,
    );

    expect(screen.getByText('Jira submission failed')).toBeInTheDocument();
    expect(screen.getByText(/approval are preserved/i)).toBeInTheDocument();
    expect(screen.getByText('JIRA_UNAVAILABLE')).toBeInTheDocument();
  });

  it('says plainly that retrying will not help a non-retryable failure', () => {
    renderWithProviders(
      <SubmissionOutcomeView
        outcome={{
          kind: 'failed',
          message: 'Jira authentication failed.',
          code: 'JIRA_AUTHENTICATION_FAILED',
          retryable: false,
        }}
      />,
    );

    expect(screen.getByText(/retrying will not help/i)).toBeInTheDocument();
  });
});

describe('AI and human conclusions stay visually distinct', () => {
  it('labels an AI classification as an AI assessment', () => {
    renderWithProviders(
      <ClassificationBadge value="FLAKY_UNSTABLE_TEST" origin="ai" />,
    );

    expect(screen.getByTitle(/ai assessment/i)).toBeInTheDocument();
    expect(screen.getByText('Flaky / Unstable Test')).toBeInTheDocument();
  });

  it('labels a human classification as authoritative', () => {
    renderWithProviders(
      <ClassificationBadge value="TEST_SCRIPT_ISSUE" origin="human" />,
    );

    expect(screen.getByTitle(/human decision — authoritative/i)).toBeInTheDocument();
  });

  it('renders an unclassified failure as not classified, not as a verdict', () => {
    renderWithProviders(<ClassificationBadge value="UNCLASSIFIED" />);

    expect(screen.getByText('Not classified')).toBeInTheDocument();
  });

  it('shows an unreviewed failure as not reviewed', () => {
    renderWithProviders(<ReviewStateIndicator hasBeenReviewed={false} />);

    expect(screen.getByText('Not reviewed')).toBeInTheDocument();
  });

  it('shows the recorded human decision once one exists', () => {
    renderWithProviders(
      <ReviewStateIndicator hasBeenReviewed decision="OVERRIDE" />,
    );

    expect(screen.getByText('Overridden')).toBeInTheDocument();
  });
});

describe('flakiness measures instability, not failure volume', () => {
  it('explains the distinction wherever a flakiness level is shown', () => {
    renderWithProviders(<FlakinessBadge level="HIGH" score="48.98" />);

    const badge = screen.getByTitle(/failing, not unstable/i);
    expect(badge).toBeInTheDocument();
    expect(badge.textContent).toContain('High');
  });
});
