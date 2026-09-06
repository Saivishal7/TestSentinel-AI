/**
 * Presentation vocabulary.
 *
 * Turns backend enum values into the words the product uses, in one place so
 * the same state never gets two different names on two screens
 * (docs/11_FRONTEND_UI.md section 54).
 *
 * This module formats. It does not decide: no threshold is applied here, no
 * score is computed, no classification is inferred. Every value shown came
 * from the backend.
 *
 * Wording follows docs/11_FRONTEND_UI.md section 34 and the Phase 11 brief
 * section 55 — "AI Assessment" not "Verdict", "Human Decision" not "Final
 * Verdict", "Potential common failure pattern" not "Root cause".
 */

import type {
  AIAnalysisStatus,
  AnalysisStatus,
  ConfidenceLevel,
  ExecutionStatus,
  FailureClassification,
  FailureStatus,
  FailureType,
  FlakinessLevel,
  FlakinessTrend,
  HumanFeedbackType,
  HumanReviewDecision,
  IngestionStatus,
  IntegrationStatus,
  JiraDraftStatus,
  JiraStatusFilter,
  QuarantineReviewStatus,
  RecommendationType,
  ReviewStatusFilter,
  TestRunStatus,
} from './types';

/** Semantic weight of a status, driving colour AND shape/label treatment. */
export type Tone = 'neutral' | 'ok' | 'warn' | 'error' | 'info' | 'accent';

/* ------------------------------------------------------------------ */
/* Generic fallback                                                    */
/* ------------------------------------------------------------------ */

/** SCREAMING_SNAKE_CASE to Title Case, for any value not named below. */
export function humanize(value: string): string {
  return value
    .toLowerCase()
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
}

/* ------------------------------------------------------------------ */
/* Classification                                                      */
/* ------------------------------------------------------------------ */

const CLASSIFICATION_LABELS: Record<FailureClassification, string> = {
  GENUINE_FUNCTIONAL_DEFECT: 'Genuine Functional Defect',
  FLAKY_UNSTABLE_TEST: 'Flaky / Unstable Test',
  ENVIRONMENT_DATA_ISSUE: 'Environment / Data Issue',
  TEST_SCRIPT_ISSUE: 'Test-Script Issue',
  NEEDS_HUMAN_REVIEW: 'Needs Human Review',
};

const CLASSIFICATION_TONES: Record<FailureClassification, Tone> = {
  GENUINE_FUNCTIONAL_DEFECT: 'error',
  FLAKY_UNSTABLE_TEST: 'warn',
  ENVIRONMENT_DATA_ISSUE: 'info',
  TEST_SCRIPT_ISSUE: 'accent',
  NEEDS_HUMAN_REVIEW: 'neutral',
};

/** Short descriptions of what each classification asserts. */
const CLASSIFICATION_MEANINGS: Record<FailureClassification, string> = {
  GENUINE_FUNCTIONAL_DEFECT:
    'The evidence points to a defect in the application under test.',
  FLAKY_UNSTABLE_TEST:
    'The test has behaved inconsistently rather than the application failing.',
  ENVIRONMENT_DATA_ISSUE:
    'The failure is attributed to the environment or test data, not the application.',
  TEST_SCRIPT_ISSUE:
    'The failure is attributed to the automation code itself.',
  NEEDS_HUMAN_REVIEW:
    'The available evidence was not sufficient to attribute the failure.',
};

export const ALL_CLASSIFICATIONS: FailureClassification[] = [
  'GENUINE_FUNCTIONAL_DEFECT',
  'FLAKY_UNSTABLE_TEST',
  'ENVIRONMENT_DATA_ISSUE',
  'TEST_SCRIPT_ISSUE',
  'NEEDS_HUMAN_REVIEW',
];

export function classificationLabel(value: FailureType | null | undefined): string {
  if (!value) return 'Not classified';
  if (value === 'UNCLASSIFIED') return 'Not classified';
  return CLASSIFICATION_LABELS[value];
}

export function classificationTone(value: FailureType | null | undefined): Tone {
  if (!value || value === 'UNCLASSIFIED') return 'neutral';
  return CLASSIFICATION_TONES[value];
}

export function classificationMeaning(
  value: FailureClassification | null | undefined,
): string | null {
  return value ? CLASSIFICATION_MEANINGS[value] : null;
}

/* ------------------------------------------------------------------ */
/* Execution and run status                                            */
/* ------------------------------------------------------------------ */

const EXECUTION_TONES: Record<ExecutionStatus, Tone> = {
  PASS: 'ok',
  FAIL: 'error',
  SKIPPED: 'neutral',
  BLOCKED: 'warn',
  ERROR: 'error',
  UNKNOWN: 'neutral',
};

export function executionTone(value: ExecutionStatus): Tone {
  return EXECUTION_TONES[value] ?? 'neutral';
}

/**
 * A non-colour glyph for each execution status.
 *
 * PASS/FAIL must be distinguishable without colour
 * (docs/11_FRONTEND_UI.md section 58), so the timeline carries a shape as
 * well as a hue.
 */
const EXECUTION_GLYPHS: Record<ExecutionStatus, string> = {
  PASS: '✓',
  FAIL: '✕',
  SKIPPED: '–',
  BLOCKED: '!',
  ERROR: '!',
  UNKNOWN: '?',
};

export function executionGlyph(value: ExecutionStatus): string {
  return EXECUTION_GLYPHS[value] ?? '?';
}

const RUN_STATUS_TONES: Record<TestRunStatus, Tone> = {
  INGESTED: 'neutral',
  PARSING: 'info',
  PARSED: 'neutral',
  ANALYSIS_PENDING: 'warn',
  ANALYZING: 'info',
  COMPLETED: 'ok',
  PARTIALLY_ANALYZED: 'warn',
  FAILED: 'error',
};

export function runStatusTone(value: TestRunStatus): Tone {
  return RUN_STATUS_TONES[value] ?? 'neutral';
}

const ANALYSIS_STATUS_TONES: Record<AnalysisStatus, Tone> = {
  NOT_ANALYZED: 'neutral',
  PENDING: 'warn',
  IN_PROGRESS: 'info',
  COMPLETED: 'ok',
  PARTIALLY_COMPLETED: 'warn',
  FAILED: 'error',
};

export function analysisStatusTone(value: AnalysisStatus): Tone {
  return ANALYSIS_STATUS_TONES[value] ?? 'neutral';
}

export const ALL_ANALYSIS_STATUSES: AnalysisStatus[] = [
  'NOT_ANALYZED',
  'PENDING',
  'IN_PROGRESS',
  'COMPLETED',
  'PARTIALLY_COMPLETED',
  'FAILED',
];

export const ALL_RUN_STATUSES: TestRunStatus[] = [
  'INGESTED',
  'PARSING',
  'PARSED',
  'ANALYSIS_PENDING',
  'ANALYZING',
  'COMPLETED',
  'PARTIALLY_ANALYZED',
  'FAILED',
];

export const ALL_EXECUTION_STATUSES: ExecutionStatus[] = [
  'PASS',
  'FAIL',
  'SKIPPED',
  'BLOCKED',
  'ERROR',
  'UNKNOWN',
];

const AI_ANALYSIS_STATUS_TONES: Record<AIAnalysisStatus, Tone> = {
  PENDING: 'warn',
  RUNNING: 'info',
  COMPLETED: 'ok',
  FAILED: 'error',
  INVALID_OUTPUT: 'error',
  CANCELLED: 'neutral',
};

export function aiAnalysisStatusTone(value: AIAnalysisStatus): Tone {
  return AI_ANALYSIS_STATUS_TONES[value] ?? 'neutral';
}

/* ------------------------------------------------------------------ */
/* Failure lifecycle                                                   */
/* ------------------------------------------------------------------ */

/**
 * Where a failure sits in the triage lifecycle.
 *
 * These are the backend's own FailureStatus values, named for a QA reader.
 * Nothing is collapsed or renamed to imply a state the backend does not have.
 */
const FAILURE_STATUS_LABELS: Record<FailureStatus, string> = {
  INGESTED: 'Ingested',
  PARSED: 'Parsed',
  ANALYSIS_PENDING: 'Awaiting Analysis',
  ANALYZED: 'Analysed',
  CLASSIFIED: 'Classified',
  HUMAN_REVIEW: 'In Human Review',
  RESOLVED: 'Resolved',
  OVERRIDDEN: 'Overridden',
  ACTION_PENDING: 'Action Pending',
  ACTIONED: 'Actioned',
};

const FAILURE_STATUS_TONES: Record<FailureStatus, Tone> = {
  INGESTED: 'neutral',
  PARSED: 'neutral',
  ANALYSIS_PENDING: 'warn',
  ANALYZED: 'info',
  CLASSIFIED: 'info',
  HUMAN_REVIEW: 'warn',
  RESOLVED: 'ok',
  OVERRIDDEN: 'accent',
  ACTION_PENDING: 'warn',
  ACTIONED: 'ok',
};

export function failureStatusLabel(value: FailureStatus): string {
  return FAILURE_STATUS_LABELS[value] ?? humanize(value);
}

export function failureStatusTone(value: FailureStatus): Tone {
  return FAILURE_STATUS_TONES[value] ?? 'neutral';
}

/* ------------------------------------------------------------------ */
/* Confidence                                                          */
/* ------------------------------------------------------------------ */

const CONFIDENCE_TONES: Record<ConfidenceLevel, Tone> = {
  LOW: 'warn',
  MEDIUM: 'info',
  HIGH: 'ok',
};

export function confidenceTone(value: ConfidenceLevel | null | undefined): Tone {
  return value ? CONFIDENCE_TONES[value] : 'neutral';
}

/**
 * What confidence means in this product.
 *
 * Locked in Phase 7: confidence is the strength and consistency of the
 * evidence behind a classification. It is NOT a probability that the
 * classification is correct, and the UI must not let it read as one
 * (docs/07 confidence methodology; Phase 11 brief section 21).
 */
export const CONFIDENCE_MEANING =
  'Evidence strength: how much consistent evidence supports this assessment. ' +
  'It is not a probability that the assessment is correct.';

export const LOW_CONFIDENCE_NOTE =
  'Additional evidence or human review may be useful before acting on this.';

/* ------------------------------------------------------------------ */
/* Flakiness                                                           */
/* ------------------------------------------------------------------ */

const FLAKINESS_LEVEL_LABELS: Record<FlakinessLevel, string> = {
  INSUFFICIENT_HISTORY: 'Insufficient History',
  STABLE: 'Stable',
  LOW: 'Low',
  MODERATE: 'Moderate',
  HIGH: 'High',
  CRITICAL: 'Critical',
};

const FLAKINESS_LEVEL_TONES: Record<FlakinessLevel, Tone> = {
  INSUFFICIENT_HISTORY: 'neutral',
  STABLE: 'ok',
  LOW: 'ok',
  MODERATE: 'warn',
  HIGH: 'error',
  CRITICAL: 'error',
};

export function flakinessLevelLabel(value: FlakinessLevel): string {
  return FLAKINESS_LEVEL_LABELS[value] ?? humanize(value);
}

export function flakinessLevelTone(value: FlakinessLevel): Tone {
  return FLAKINESS_LEVEL_TONES[value] ?? 'neutral';
}

export const ALL_FLAKINESS_LEVELS: FlakinessLevel[] = [
  'INSUFFICIENT_HISTORY',
  'STABLE',
  'LOW',
  'MODERATE',
  'HIGH',
  'CRITICAL',
];

const TREND_TONES: Record<FlakinessTrend, Tone> = {
  IMPROVING: 'ok',
  STABLE: 'neutral',
  WORSENING: 'error',
  INSUFFICIENT_DATA: 'neutral',
};

const TREND_GLYPHS: Record<FlakinessTrend, string> = {
  IMPROVING: '↓',
  STABLE: '→',
  WORSENING: '↑',
  INSUFFICIENT_DATA: '·',
};

export function trendTone(value: FlakinessTrend): Tone {
  return TREND_TONES[value] ?? 'neutral';
}

export function trendGlyph(value: FlakinessTrend): string {
  return TREND_GLYPHS[value] ?? '·';
}

export const ALL_FLAKINESS_TRENDS: FlakinessTrend[] = [
  'IMPROVING',
  'STABLE',
  'WORSENING',
  'INSUFFICIENT_DATA',
];

/**
 * Why a test with many failures is not automatically "flaky".
 *
 * Flakiness measures instability — PASS/FAIL alternation — not failure
 * volume. A test that fails every time is broken, not flaky, and the UI says
 * so rather than letting a high failure count imply instability
 * (docs/08_FLAKINESS_ENGINE.md; Phase 11 brief section 22).
 */
export const FLAKINESS_MEANING =
  'Flakiness measures instability — how often this test alternates between ' +
  'PASS and FAIL. A test that fails consistently scores low here: it is ' +
  'failing, not unstable.';

/* ------------------------------------------------------------------ */
/* Review, feedback, quarantine                                        */
/* ------------------------------------------------------------------ */

const REVIEW_DECISION_LABELS: Record<HumanReviewDecision, string> = {
  ACCEPT: 'Agree with AI assessment',
  OVERRIDE: 'Override classification',
  REJECT: 'Reject AI assessment',
  NEEDS_MORE_INVESTIGATION: 'Needs more investigation',
};

/** The compact form, for a badge on an already-recorded decision. */
const REVIEW_DECISION_SHORT: Record<HumanReviewDecision, string> = {
  ACCEPT: 'Agreed',
  OVERRIDE: 'Overridden',
  REJECT: 'Rejected',
  NEEDS_MORE_INVESTIGATION: 'Investigating',
};

const REVIEW_DECISION_TONES: Record<HumanReviewDecision, Tone> = {
  ACCEPT: 'ok',
  OVERRIDE: 'accent',
  REJECT: 'error',
  NEEDS_MORE_INVESTIGATION: 'warn',
};

const REVIEW_DECISION_HELP: Record<HumanReviewDecision, string> = {
  ACCEPT:
    'Records that you agree with the AI classification. The AI analysis is kept as it is.',
  OVERRIDE:
    'Records your own classification as the authoritative one. The AI analysis is kept unchanged alongside it.',
  REJECT:
    'Records that the AI assessment is wrong without substituting a classification. The failure returns to human review.',
  NEEDS_MORE_INVESTIGATION:
    'Records that more evidence is needed before deciding. The failure stays in human review.',
};

export function reviewDecisionLabel(value: HumanReviewDecision): string {
  return REVIEW_DECISION_LABELS[value] ?? humanize(value);
}

export function reviewDecisionShort(value: HumanReviewDecision): string {
  return REVIEW_DECISION_SHORT[value] ?? humanize(value);
}

export function reviewDecisionTone(value: HumanReviewDecision): Tone {
  return REVIEW_DECISION_TONES[value] ?? 'neutral';
}

export function reviewDecisionHelp(value: HumanReviewDecision): string {
  return REVIEW_DECISION_HELP[value] ?? '';
}

/* ------------------------------------------------------------------ */
/* Failure list filter vocabularies                                    */
/* ------------------------------------------------------------------ */

/*
 * NOT_REVIEWED and NOT_DRAFTED lead each list because "nobody has looked at
 * this yet" is the state a triage screen is usually opened to find.
 */
export const ALL_REVIEW_STATUS_FILTERS: ReviewStatusFilter[] = [
  'NOT_REVIEWED',
  'ACCEPT',
  'OVERRIDE',
  'REJECT',
  'NEEDS_MORE_INVESTIGATION',
];

export const ALL_JIRA_STATUS_FILTERS: JiraStatusFilter[] = [
  'NOT_DRAFTED',
  'DRAFT',
  'UNDER_REVIEW',
  'EDITED',
  'APPROVED',
  'REJECTED',
  'SUBMITTING',
  'SUBMITTED',
  'FAILED_SUBMISSION',
];

export function reviewStatusFilterLabel(value: ReviewStatusFilter): string {
  return value === 'NOT_REVIEWED'
    ? 'Not reviewed'
    : reviewDecisionShort(value);
}

export function jiraStatusFilterLabel(value: JiraStatusFilter): string {
  return value === 'NOT_DRAFTED' ? 'No draft' : humanize(value);
}

const FEEDBACK_LABELS: Record<HumanFeedbackType, string> = {
  CORRECT: 'Correct',
  INCORRECT: 'Incorrect',
  NEEDS_REVIEW: 'Needs Review',
};

const FEEDBACK_TONES: Record<HumanFeedbackType, Tone> = {
  CORRECT: 'ok',
  INCORRECT: 'error',
  NEEDS_REVIEW: 'warn',
};

export function feedbackLabel(value: HumanFeedbackType): string {
  return FEEDBACK_LABELS[value] ?? humanize(value);
}

export function feedbackTone(value: HumanFeedbackType): Tone {
  return FEEDBACK_TONES[value] ?? 'neutral';
}

export const ALL_FEEDBACK_TYPES: HumanFeedbackType[] = [
  'CORRECT',
  'INCORRECT',
  'NEEDS_REVIEW',
];

/**
 * Feedback records a QA judgement about an analysis. It never edits the
 * analysis (docs/11_FRONTEND_UI.md section 41; Phase 11 brief section 27).
 */
export const FEEDBACK_MEANING =
  'This feedback records the QA decision. It does not rewrite the original AI analysis.';

const QUARANTINE_STATUS_LABELS: Record<QuarantineReviewStatus, string> = {
  RECOMMENDED: 'Recommended',
  ACCEPTED: 'Accepted',
  REJECTED: 'Rejected',
  REVIEWED: 'Reviewed',
};

const QUARANTINE_STATUS_TONES: Record<QuarantineReviewStatus, Tone> = {
  RECOMMENDED: 'warn',
  ACCEPTED: 'accent',
  REJECTED: 'neutral',
  REVIEWED: 'info',
};

export function quarantineStatusLabel(value: QuarantineReviewStatus): string {
  return QUARANTINE_STATUS_LABELS[value] ?? humanize(value);
}

export function quarantineStatusTone(value: QuarantineReviewStatus): Tone {
  return QUARANTINE_STATUS_TONES[value] ?? 'neutral';
}

export const ALL_QUARANTINE_STATUSES: QuarantineReviewStatus[] = [
  'RECOMMENDED',
  'ACCEPTED',
  'REJECTED',
  'REVIEWED',
];

/* ------------------------------------------------------------------ */
/* Recommendations                                                     */
/* ------------------------------------------------------------------ */

const RECOMMENDATION_LABELS: Record<RecommendationType, string> = {
  REVIEW_JIRA_DRAFT: 'Review Jira Draft',
  QUARANTINE_REVIEW: 'Quarantine / Review',
  INVESTIGATE_ENVIRONMENT: 'Investigate Environment',
  INVESTIGATE_TEST_DATA: 'Investigate Test Data',
  REVIEW_TEST_SCRIPT: 'Review Test Script',
  COLLECT_ADDITIONAL_EVIDENCE: 'Collect Additional Evidence',
  HUMAN_INVESTIGATION: 'Human Investigation',
};

export function recommendationLabel(
  value: RecommendationType | null | undefined,
): string {
  if (!value) return 'No recommendation';
  return RECOMMENDATION_LABELS[value] ?? humanize(value);
}

/* ------------------------------------------------------------------ */
/* Jira                                                                */
/* ------------------------------------------------------------------ */

const JIRA_DRAFT_LABELS: Record<JiraDraftStatus, string> = {
  DRAFT: 'Draft',
  UNDER_REVIEW: 'Under Review',
  EDITED: 'Edited',
  APPROVED: 'Approved',
  REJECTED: 'Rejected',
  SUBMITTING: 'Submitting',
  SUBMITTED: 'Submitted',
  FAILED_SUBMISSION: 'Submission Failed',
};

const JIRA_DRAFT_TONES: Record<JiraDraftStatus, Tone> = {
  DRAFT: 'neutral',
  UNDER_REVIEW: 'info',
  EDITED: 'info',
  APPROVED: 'accent',
  REJECTED: 'neutral',
  SUBMITTING: 'warn',
  SUBMITTED: 'ok',
  FAILED_SUBMISSION: 'error',
};

export function jiraDraftLabel(value: JiraDraftStatus): string {
  return JIRA_DRAFT_LABELS[value] ?? humanize(value);
}

export function jiraDraftTone(value: JiraDraftStatus): Tone {
  return JIRA_DRAFT_TONES[value] ?? 'neutral';
}

export const ALL_JIRA_DRAFT_STATUSES: JiraDraftStatus[] = [
  'DRAFT',
  'UNDER_REVIEW',
  'EDITED',
  'APPROVED',
  'REJECTED',
  'SUBMITTING',
  'SUBMITTED',
  'FAILED_SUBMISSION',
];

/** Field key to the label used in the draft editor and the preview. */
export const JIRA_FIELD_LABELS: Record<string, string> = {
  title: 'Title',
  summary: 'Summary',
  description: 'Description',
  environment: 'Environment',
  expected_result: 'Expected Result',
  actual_result: 'Actual Result',
  steps_to_reproduce: 'Steps to Reproduce',
};

/* ------------------------------------------------------------------ */
/* Integrations and ingestion                                          */
/* ------------------------------------------------------------------ */

const INTEGRATION_LABELS: Record<IntegrationStatus, string> = {
  CONNECTED: 'Connected',
  NOT_CONFIGURED: 'Not Configured',
  DISCONNECTED: 'Disconnected',
  ERROR: 'Error',
};

const INTEGRATION_TONES: Record<IntegrationStatus, Tone> = {
  CONNECTED: 'ok',
  NOT_CONFIGURED: 'neutral',
  DISCONNECTED: 'warn',
  ERROR: 'error',
};

export function integrationStatusLabel(value: IntegrationStatus): string {
  return INTEGRATION_LABELS[value] ?? humanize(value);
}

export function integrationStatusTone(value: IntegrationStatus): Tone {
  return INTEGRATION_TONES[value] ?? 'neutral';
}

const INGESTION_TONES: Record<IngestionStatus, Tone> = {
  UPLOADED: 'neutral',
  VALIDATING: 'info',
  PARSING: 'info',
  NORMALIZING: 'info',
  PERSISTING: 'info',
  COMPLETED: 'ok',
  PARTIALLY_COMPLETED: 'warn',
  FAILED: 'error',
  UNSUPPORTED: 'error',
};

export function ingestionStatusTone(value: IngestionStatus): Tone {
  return INGESTION_TONES[value] ?? 'neutral';
}

/* ------------------------------------------------------------------ */
/* Values                                                              */
/* ------------------------------------------------------------------ */

/** Placeholder for a value the backend did not provide. Never "0". */
export const NOT_AVAILABLE = '—';

/**
 * Format a decimal that arrived as a string.
 *
 * The value is displayed, never recomputed. A null means the backend did not
 * produce the measurement and is shown as unavailable, not as zero.
 */
export function formatDecimal(
  value: string | number | null | undefined,
  digits = 2,
): string {
  if (value === null || value === undefined || value === '') return NOT_AVAILABLE;
  const parsed = typeof value === 'number' ? value : Number.parseFloat(value);
  if (!Number.isFinite(parsed)) return NOT_AVAILABLE;
  return parsed.toFixed(digits);
}

/**
 * A rate, formatted as a percentage.
 *
 * Every rate the API returns is ALREADY a percentage on a 0–100 scale —
 * `pass_rate: 50` means 50%, on the historical statistics, the test-case
 * execution counts and the flakiness results alike. So this formats the
 * number and appends the sign; it must never scale it. (An earlier helper
 * assumed a 0–1 ratio and multiplied by 100, which printed "5000.0%".)
 */
export function formatPercent(
  value: string | number | null | undefined,
  digits = 1,
): string {
  const formatted = formatDecimal(value, digits);
  return formatted === NOT_AVAILABLE ? NOT_AVAILABLE : `${formatted}%`;
}

export function formatInteger(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return NOT_AVAILABLE;
  }
  return value.toLocaleString();
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return NOT_AVAILABLE;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return NOT_AVAILABLE;
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return NOT_AVAILABLE;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return NOT_AVAILABLE;
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
  });
}

/** "3 minutes ago" style, for recency at a glance. Absolute time stays too. */
export function formatRelative(value: string | null | undefined): string {
  if (!value) return NOT_AVAILABLE;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return NOT_AVAILABLE;

  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return 'just now';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  return formatDate(value);
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return NOT_AVAILABLE;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  const remainder = Math.round(seconds % 60);
  return `${minutes}m ${remainder}s`;
}

export function formatBytes(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return NOT_AVAILABLE;
  }
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

/** A shortened identifier for dense tables. The full value stays in `title`. */
export function shortId(value: string | null | undefined): string {
  if (!value) return NOT_AVAILABLE;
  return value.length <= 8 ? value : value.slice(0, 8);
}
