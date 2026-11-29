/**
 * API domain types.
 *
 * These mirror the backend response schemas exactly (backend OpenAPI
 * components). They are transcribed from the generated schema rather than
 * invented, so a field that does not appear here does not exist on the wire.
 *
 * Two conventions carry over from the backend and matter for rendering:
 *
 *  - Decimal values (`flakiness_score`, `failure_rate`, `similarity_score`)
 *    arrive as STRINGS, not numbers. The backend serialises Numeric that way
 *    to avoid float drift. Parse for display only; never re-derive a metric.
 *  - `null` means "not available", never zero. Rendering a null as 0 would
 *    assert a measurement that was never made
 *    (docs/11_FRONTEND_UI.md sections 50, 59).
 */

/* ------------------------------------------------------------------ */
/* Envelopes                                                           */
/* ------------------------------------------------------------------ */

export interface DataResponse<T> {
  data: T;
}

export interface PaginationMeta {
  page: number;
  page_size: number;
  total: number;
}

export interface PaginatedResponse<T> {
  data: T[];
  pagination: PaginationMeta;
}

/* ------------------------------------------------------------------ */
/* Enumerations                                                        */
/* ------------------------------------------------------------------ */

export type ExecutionStatus =
  | 'PASS'
  | 'FAIL'
  | 'SKIPPED'
  | 'BLOCKED'
  | 'ERROR'
  | 'UNKNOWN';

export type TestRunStatus =
  | 'INGESTED'
  | 'PARSING'
  | 'PARSED'
  | 'ANALYSIS_PENDING'
  | 'ANALYZING'
  | 'COMPLETED'
  | 'PARTIALLY_ANALYZED'
  | 'FAILED';

export type AnalysisStatus =
  | 'NOT_ANALYZED'
  | 'PENDING'
  | 'IN_PROGRESS'
  | 'COMPLETED'
  | 'PARTIALLY_COMPLETED'
  | 'FAILED';

export type AIAnalysisStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'FAILED'
  | 'INVALID_OUTPUT'
  | 'CANCELLED';

export type FailureClassification =
  | 'GENUINE_FUNCTIONAL_DEFECT'
  | 'FLAKY_UNSTABLE_TEST'
  | 'ENVIRONMENT_DATA_ISSUE'
  | 'TEST_SCRIPT_ISSUE'
  | 'NEEDS_HUMAN_REVIEW';

/** As above, plus the pre-analysis value stored on the failure row. */
export type FailureType = 'UNCLASSIFIED' | FailureClassification;

export type FailureStatus =
  | 'INGESTED'
  | 'PARSED'
  | 'ANALYSIS_PENDING'
  | 'ANALYZED'
  | 'CLASSIFIED'
  | 'HUMAN_REVIEW'
  | 'RESOLVED'
  | 'OVERRIDDEN'
  | 'ACTION_PENDING'
  | 'ACTIONED';

export type ConfidenceLevel = 'LOW' | 'MEDIUM' | 'HIGH';

export type FlakinessLevel =
  | 'INSUFFICIENT_HISTORY'
  | 'STABLE'
  | 'LOW'
  | 'MODERATE'
  | 'HIGH'
  | 'CRITICAL';

export type FlakinessTrend =
  | 'IMPROVING'
  | 'STABLE'
  | 'WORSENING'
  | 'INSUFFICIENT_DATA';

export type PriorityLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';

export type RecommendationType =
  | 'REVIEW_JIRA_DRAFT'
  | 'QUARANTINE_REVIEW'
  | 'INVESTIGATE_ENVIRONMENT'
  | 'INVESTIGATE_TEST_DATA'
  | 'REVIEW_TEST_SCRIPT'
  | 'COLLECT_ADDITIONAL_EVIDENCE'
  | 'HUMAN_INVESTIGATION';

export type RecommendationStatus = 'OPEN' | 'ACTIONED' | 'DISMISSED';

export type HumanReviewDecision =
  | 'ACCEPT'
  | 'OVERRIDE'
  | 'REJECT'
  | 'NEEDS_MORE_INVESTIGATION';

export type HumanFeedbackType = 'CORRECT' | 'INCORRECT' | 'NEEDS_REVIEW';

export type QuarantineDecision = 'ACCEPT' | 'REJECT' | 'MARK_REVIEWED';

export type QuarantineReviewStatus =
  | 'RECOMMENDED'
  | 'ACCEPTED'
  | 'REJECTED'
  | 'REVIEWED';

export type JiraDraftStatus =
  | 'DRAFT'
  | 'UNDER_REVIEW'
  | 'EDITED'
  | 'APPROVED'
  | 'REJECTED'
  | 'SUBMITTING'
  | 'SUBMITTED'
  | 'FAILED_SUBMISSION';

/*
 * Filter vocabularies for the failure list. Each is the documented state
 * enum for the underlying record plus one value for "no such record", which
 * is how the API expresses them (docs/10 section 16.1).
 */
export type ReviewStatusFilter = 'NOT_REVIEWED' | HumanReviewDecision;

export type JiraStatusFilter = 'NOT_DRAFTED' | JiraDraftStatus;

export type IntegrationType = 'JIRA' | 'JENKINS' | 'AZURE_DEVOPS';

export type IntegrationStatus =
  | 'CONNECTED'
  | 'NOT_CONFIGURED'
  | 'DISCONNECTED'
  | 'ERROR';

export type IngestionStatus =
  | 'UPLOADED'
  | 'VALIDATING'
  | 'PARSING'
  | 'NORMALIZING'
  | 'PERSISTING'
  | 'COMPLETED'
  | 'PARTIALLY_COMPLETED'
  | 'FAILED'
  | 'UNSUPPORTED';

export type EvidenceType =
  | 'ERROR_MESSAGE'
  | 'LOG'
  | 'STACK_TRACE'
  | 'SCREENSHOT'
  | 'TEST_METADATA'
  | 'ENVIRONMENT_METADATA'
  | 'HTTP_RESPONSE'
  | 'ASSERTION_RESULT'
  | 'LOCATOR_ERROR'
  | 'TIMEOUT'
  | 'EXECUTION_METADATA'
  | 'HISTORICAL_RESULT'
  | 'OTHER';

export type FailureClusterStatus = 'ACTIVE' | 'ARCHIVED';

/* ------------------------------------------------------------------ */
/* Shared summaries                                                    */
/* ------------------------------------------------------------------ */

export interface TestSuiteSummary {
  id: string;
  name: string;
  framework: string;
}

export interface TestCaseSummary {
  id: string;
  name: string;
  framework: string;
  suite_id: string | null;
}

export interface TestRunSummary {
  id: string;
  name: string | null;
  external_run_id: string | null;
  framework: string;
  started_at: string | null;
}

export interface EnvironmentSummary {
  id: string;
  name: string;
  environment_type: string | null;
  browser: string | null;
  os: string | null;
}

/* ------------------------------------------------------------------ */
/* Test runs and executions                                            */
/* ------------------------------------------------------------------ */

export interface TestRunListItem {
  id: string;
  name: string | null;
  external_run_id: string | null;
  framework: string;
  source_format: string;
  status: TestRunStatus;
  analysis_status: AnalysisStatus;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  total_tests: number;
  passed_tests: number;
  failed_tests: number;
  skipped_tests: number;
  suite: TestSuiteSummary | null;
  is_demo_data: boolean;
  created_at: string;
}

export interface TestRunDetail extends TestRunListItem {
  ingestion_status: IngestionStatus;
  source_file_name: string | null;
  parser_version: string | null;
  ingested_at: string | null;
  ingestion_error: string | null;
  environment: EnvironmentSummary | null;
  updated_at: string;
}

export interface TestExecutionListItem {
  id: string;
  test_run_id: string;
  test_case_id: string;
  status: ExecutionStatus;
  executed_at: string;
  sequence_index: number;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  has_failure: boolean;
  test_case: TestCaseSummary | null;
  test_run: TestRunSummary | null;
  is_demo_data: boolean;
}

/* ------------------------------------------------------------------ */
/* Test cases                                                          */
/* ------------------------------------------------------------------ */

export interface TestCaseListItem {
  id: string;
  stable_test_identifier: string;
  name: string;
  framework: string;
  automation_type: string | null;
  suite: TestSuiteSummary | null;
  is_demo_data: boolean;
  created_at: string;
}

export interface TestCaseExecutionCounts {
  total_executions: number;
  total_valid_executions: number;
  passed: number;
  failed: number;
  skipped: number;
  blocked: number;
  errored: number;
  unknown: number;
  pass_rate: number | null;
  failure_rate: number | null;
}

export interface TestCaseDetail extends TestCaseListItem {
  test_path: string | null;
  test_class: string | null;
  test_method: string | null;
  description: string | null;
  execution_counts: TestCaseExecutionCounts;
  updated_at: string;
}

/* ------------------------------------------------------------------ */
/* Failures                                                            */
/* ------------------------------------------------------------------ */

export interface FailureListItem {
  id: string;
  test_execution_id: string;
  failure_type: FailureType;
  failure_status: FailureStatus;
  analysis_status: AnalysisStatus;
  severity: PriorityLevel | null;
  exception_type: string | null;
  failure_timestamp: string | null;
  test_case: TestCaseSummary | null;
  test_run: TestRunSummary | null;
  is_demo_data: boolean;
  created_at: string;
}

export interface FailureDetail extends FailureListItem {
  raw_error_message: string | null;
  stack_trace: string | null;
  normalized_error_message: string | null;
  failure_signature_id: string | null;
  failure_cluster_id: string | null;
  test_execution: TestExecutionListItem | null;
  updated_at: string;
}

/* ------------------------------------------------------------------ */
/* Historical intelligence                                             */
/* ------------------------------------------------------------------ */

export interface HistoricalStatistics {
  total_executions: number;
  total_valid_executions: number;
  passed: number;
  failed: number;
  skipped: number;
  blocked: number;
  errored: number;
  unknown: number;
  pass_rate: number | null;
  failure_rate: number | null;
  minimum_valid_executions: number;
  meets_minimum_history: boolean;
}

export interface ExecutionReference {
  id: string;
  status: ExecutionStatus;
  executed_at: string;
  test_run: TestRunSummary | null;
}

export interface HistoricalMilestones {
  first_observed: ExecutionReference | null;
  most_recent: ExecutionReference | null;
  most_recent_pass: ExecutionReference | null;
  most_recent_failure: ExecutionReference | null;
  consecutive_failures: number;
  consecutive_passes: number;
}

export interface HistoricalExecution {
  id: string;
  status: ExecutionStatus;
  executed_at: string;
  sequence_index: number;
  started_at: string | null;
  duration_ms: number | null;
  has_failure: boolean;
  test_run: TestRunSummary | null;
  environment_id: string | null;
  is_demo_data: boolean;
}

export interface HistoricalTimeline {
  window_size: number;
  recent_valid: HistoricalExecution[];
  recent_valid_statuses: ExecutionStatus[];
  recent_all: HistoricalExecution[];
  recent_statistics: HistoricalStatistics;
}

export interface HistoryEvidenceReference {
  id: string;
  evidence_type: EvidenceType;
  is_available: boolean;
  has_file_reference: boolean;
}

export interface HistoricalFailure {
  id: string;
  test_execution_id: string;
  failure_timestamp: string | null;
  executed_at: string;
  failure_type: FailureType;
  exception_type: string | null;
  error_message_excerpt: string | null;
  error_message_truncated: boolean;
  stack_trace_available: boolean;
  test_run: TestRunSummary | null;
  environment: EnvironmentSummary | null;
  framework: string | null;
  source_format: string | null;
  failure_signature_id: string | null;
  evidence: HistoryEvidenceReference[];
  is_demo_data: boolean;
}

export interface ExecutionComparison {
  current: ExecutionReference;
  previous: ExecutionReference | null;
  is_first_execution: boolean;
  status_changed: boolean | null;
  is_first_failure: boolean;
  executions_since_last_pass: number;
  previous_failure: HistoricalFailure | null;
  matches_previous_exception_type: boolean | null;
}

export interface EnvironmentHistory {
  environment: EnvironmentSummary | null;
  statistics: HistoricalStatistics;
  first_executed_at: string;
  last_executed_at: string;
  has_passed: boolean;
  has_failed: boolean;
}

export interface HistoryScope {
  is_demo_data: boolean;
  excluded_executions_in_other_scope: number;
}

export interface RelatedFailureCandidate {
  failure: HistoricalFailure;
  match_reasons: string[];
  match_count: number;
}

export interface FailureHistory {
  failure_id: string;
  test_case: TestCaseSummary;
  scope: HistoryScope;
  statistics: HistoricalStatistics;
  milestones: HistoricalMilestones;
  timeline: HistoricalTimeline;
  comparison: ExecutionComparison;
  environment_history: EnvironmentHistory | null;
  previous_failure_count: number;
  previous_failures: HistoricalFailure[];
  related_candidates: RelatedFailureCandidate[];
}

export interface TestCaseHistory {
  test_case: TestCaseSummary;
  scope: HistoryScope;
  statistics: HistoricalStatistics;
  milestones: HistoricalMilestones;
  timeline: HistoricalTimeline;
  environments: EnvironmentHistory[];
  failure_count: number;
  recent_failures: HistoricalFailure[];
}

/* -------------------------------------------------------------------- */
/* Flakiness (Phase 6 values are authoritative — never recomputed here)  */
/* -------------------------------------------------------------------- */

export interface FlakyTestListItem {
  test_case: TestCaseSummary;
  total_valid_executions: number;
  passed_executions: number;
  failed_executions: number;
  transition_count: number;
  possible_transitions: number;
  failure_rate: string | null;
  flakiness_score: string | null;
  flakiness_level: FlakinessLevel;
  recent_flakiness_score: string | null;
  trend: FlakinessTrend;
  calculation_version: string;
  calculated_at: string;
  is_demo_data: boolean;
}

export interface FlakinessAssessment extends FlakyTestListItem {
  recent_execution_count: number | null;
  recent_transition_count: number | null;
  minimum_valid_executions: number;
  recent_window_size: number;
  is_persisted: boolean;
}

/* ------------------------------------------------------------------ */
/* AI analysis                                                         */
/* ------------------------------------------------------------------ */

export interface SupportingEvidenceRef {
  evidence_id: string;
  evidence_type: string;
  tier: string;
  reason: string;
}

export interface MissingEvidenceRef {
  kind: string;
  reason: string;
}

export interface ContradictionRef {
  description: string;
}

export interface ConfidenceBreakdown {
  base: number;
  evidence_points: number;
  evidence_points_capped: number;
  missing_evidence_penalty: number;
  contradiction_penalty: number;
  historical_only_ceiling_applied: boolean;
  tier_counts: Record<string, number>;
  missing_evidence_count: number;
  contradiction_count: number;
  rubric_version: string | null;
}

export interface RecommendationResponse {
  id: string;
  recommendation_type: RecommendationType;
  title: string | null;
  description: string | null;
  status: RecommendationStatus;
  created_at: string;
}

export interface AIAnalysisListItem {
  id: string;
  failure_id: string;
  analysis_version: number;
  is_current: boolean;
  status: AIAnalysisStatus;
  classification: FailureClassification | null;
  confidence_score: number | null;
  confidence_level: ConfidenceLevel | null;
  model_provider: string | null;
  model_name: string | null;
  prompt_version: string | null;
  error_reason: string | null;
  created_at: string;
  completed_at: string | null;
  is_demo_data: boolean;
}

export interface AIAnalysisDetail extends AIAnalysisListItem {
  confidence_rubric_version: string | null;
  confidence_breakdown: ConfidenceBreakdown | null;
  summary: string | null;
  explanation: string | null;
  historical_context_summary: string | null;
  recommended_action: RecommendationType | null;
  supporting_evidence: SupportingEvidenceRef[];
  missing_evidence: MissingEvidenceRef[];
  contradictions: ContradictionRef[];
  flakiness_context: Record<string, unknown> | null;
  recommendations: RecommendationResponse[];
  started_at: string | null;
}

/* ------------------------------------------------------------------ */
/* Human review, feedback, quarantine                                  */
/* ------------------------------------------------------------------ */

export interface AIDecisionSummary {
  analysis_id: string;
  analysis_version: number;
  is_current: boolean;
  status: AIAnalysisStatus;
  classification: FailureClassification | null;
  confidence_score: number | null;
  confidence_level: ConfidenceLevel | null;
  confidence_rubric_version: string | null;
  confidence_breakdown: ConfidenceBreakdown | null;
  summary: string | null;
  explanation: string | null;
  recommended_action: RecommendationType | null;
  supporting_evidence: SupportingEvidenceRef[];
  missing_evidence: MissingEvidenceRef[];
  contradictions: ContradictionRef[];
  error_reason: string | null;
  created_at: string;
}

export interface HumanReviewResponse {
  id: string;
  failure_id: string;
  analysis_id: string | null;
  analysis_version: number | null;
  decision: HumanReviewDecision;
  final_classification: FailureClassification | null;
  notes: string | null;
  reviewer_id: string | null;
  created_at: string;
  updated_at: string;
  is_demo_data: boolean;
}

export interface HumanFeedbackResponse {
  id: string;
  analysis_id: string;
  failure_id: string;
  feedback_type: HumanFeedbackType;
  correct_classification: FailureClassification | null;
  comment: string | null;
  reviewer_id: string | null;
  created_at: string;
  is_demo_data: boolean;
}

export interface ReviewEvidenceReference {
  evidence_id: string;
  evidence_type: EvidenceType;
  source: string | null;
  is_available: boolean;
  has_inline_content: boolean;
  has_file_reference: boolean;
  content_size_bytes: number | null;
  mime_type: string | null;
  timestamp: string | null;
}

export interface ReviewFlakinessContext {
  total_valid_executions: number;
  passed_executions: number;
  failed_executions: number;
  transition_count: number;
  possible_transitions: number;
  failure_rate: string | null;
  flakiness_score: string | null;
  flakiness_level: FlakinessLevel;
  recent_flakiness_score: string | null;
  trend: FlakinessTrend;
  calculation_version: string;
  calculated_at: string;
}

export interface ReviewPatternContext {
  signature_id: string | null;
  signature_key: string | null;
  exception_type: string | null;
  http_status: number | null;
  endpoint: string | null;
  application_component: string | null;
  cluster_id: string | null;
  cluster_name: string | null;
  similarity_score: string | null;
  cluster_status: string | null;
  occurrence_count: number | null;
  affected_test_count: number | null;
  affected_suite_count: number | null;
  affected_environment_count: number | null;
  similarity_note: string;
}

export interface QuarantineReviewResponse {
  id: string;
  test_case_id: string;
  test_case: TestCaseSummary | null;
  triggering_failure_id: string | null;
  recommendation_id: string | null;
  recommendation_type: RecommendationType | null;
  status: QuarantineReviewStatus;
  reason: string | null;
  flakiness_value: string | null;
  reviewer_id: string | null;
  review_notes: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  is_demo_data: boolean;
  action_note: string;
}

export interface FailureReviewState {
  failure_id: string;
  test_case: TestCaseSummary | null;
  failure_status: FailureStatus;
  has_been_reviewed: boolean;
  ai: AIDecisionSummary | null;
  human: HumanReviewResponse | null;
  final_classification: FailureClassification | null;
  human_agrees_with_ai: boolean | null;
  reviewed_analysis_is_current: boolean | null;
  available_decisions: HumanReviewDecision[];
  history: HumanReviewResponse[];
  feedback: HumanFeedbackResponse[];
  evidence: ReviewEvidenceReference[];
  flakiness: ReviewFlakinessContext | null;
  pattern: ReviewPatternContext | null;
  quarantine: QuarantineReviewResponse | null;
  action_note: string;
}

export interface HumanReviewRequest {
  decision: HumanReviewDecision;
  final_classification?: FailureClassification | null;
  notes?: string | null;
  reviewer_id?: string | null;
  analysis_id?: string | null;
}

export interface HumanFeedbackRequest {
  feedback_type: HumanFeedbackType;
  correct_classification?: FailureClassification | null;
  comment?: string | null;
  reviewer_id?: string | null;
}

export interface QuarantineDecisionRequest {
  decision: QuarantineDecision;
  notes?: string | null;
  reviewer_id?: string | null;
}

/* ------------------------------------------------------------------ */
/* Failure signatures and clusters                                     */
/* ------------------------------------------------------------------ */

export interface PatternCounts {
  occurrence_count: number;
  affected_test_count: number;
  affected_suite_count: number;
  affected_environment_count: number;
  first_seen_at: string | null;
  last_seen_at: string | null;
}

export interface AffectedTestSummary {
  test_case: TestCaseSummary;
  occurrence_count: number;
}

export interface AffectedEnvironmentSummary {
  environment: EnvironmentSummary | null;
  occurrence_count: number;
}

export interface FailureSignatureListItem {
  id: string;
  signature_key: string;
  exception_type: string | null;
  normalized_error_pattern: string | null;
  http_status: number | null;
  endpoint: string | null;
  application_component: string | null;
  counts: PatternCounts;
  is_demo_data: boolean;
  created_at: string;
}

export interface FailureSignatureDetail extends FailureSignatureListItem {
  locator: string | null;
  assertion_pattern: string | null;
  timeout_pattern: string | null;
  environment_indicators: Record<string, unknown> | null;
  affected_tests: AffectedTestSummary[];
  affected_environments: AffectedEnvironmentSummary[];
  cluster_id: string | null;
  similarity_note: string;
  updated_at: string;
}

export interface FailureClusterListItem {
  id: string;
  name: string;
  description: string | null;
  status: FailureClusterStatus;
  representative_signature_id: string | null;
  similarity_score: string | null;
  counts: PatternCounts;
  is_demo_data: boolean;
  created_at: string;
}

export interface FailureClusterDetail extends FailureClusterListItem {
  representative_signature: FailureSignatureListItem | null;
  affected_tests: AffectedTestSummary[];
  affected_environments: AffectedEnvironmentSummary[];
  similarity_note: string;
  updated_at: string;
}

export interface PatternFailureListItem {
  id: string;
  test_execution_id: string;
  failure_type: FailureType;
  exception_type: string | null;
  error_message_excerpt: string | null;
  failure_timestamp: string | null;
  executed_at: string;
  test_case: TestCaseSummary | null;
  test_run: TestRunSummary | null;
  environment: EnvironmentSummary | null;
  is_demo_data: boolean;
}

/* ------------------------------------------------------------------ */
/* Jira                                                                */
/* ------------------------------------------------------------------ */

export interface EvidenceReferenceEntry {
  evidence_id: string;
  evidence_type: string | null;
  source: string | null;
  is_available: boolean;
  file_reference: string | null;
}

export interface JiraIssueResponse {
  id: string;
  jira_draft_id: string;
  failure_id: string;
  external_issue_key: string;
  external_issue_id: string | null;
  jira_project: string | null;
  jira_url_reference: string | null;
  status: string | null;
  external_created_at: string | null;
  created_at: string;
  is_demo_data: boolean;
}

export interface JiraDraftListItem {
  id: string;
  failure_id: string;
  test_case: TestCaseSummary | null;
  title: string | null;
  classification: FailureClassification | null;
  confidence_score: number | null;
  status: JiraDraftStatus;
  approved_by: string | null;
  approved_at: string | null;
  jira_issue_key: string | null;
  created_at: string;
  updated_at: string;
  is_demo_data: boolean;
}

export interface JiraDraftDetail {
  id: string;
  status: JiraDraftStatus;
  title: string | null;
  summary: string | null;
  description: string | null;
  environment: string | null;
  expected_result: string | null;
  actual_result: string | null;
  steps_to_reproduce: string | null;
  failure_id: string;
  analysis_id: string | null;
  test_run_id: string | null;
  recommendation_id: string | null;
  human_review_id: string | null;
  test_case: TestCaseSummary | null;
  test_name: string | null;
  error_message: string | null;
  stack_trace: string | null;
  logs_reference: string | null;
  screenshot_references: EvidenceReferenceEntry[];
  evidence_references: EvidenceReferenceEntry[];
  historical_context: string | null;
  classification: FailureClassification | null;
  confidence_score: number | null;
  approved_by: string | null;
  approved_at: string | null;
  rejected_reason: string | null;
  jira_issue: JiraIssueResponse | null;
  submission_error: string | null;
  can_submit: boolean;
  /**
   * The last attempt ended without Jira confirming or refusing it, so the
   * issue may already exist. The backend refuses a retry unless the reviewer
   * confirms they checked Jira.
   */
  outcome_unconfirmed: boolean;
  is_retryable: boolean | null;
  editable_fields: string[];
  ai_generated_snapshot: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  is_demo_data: boolean;
  draft_note: string;
}

/** Only the fields the backend lists in `editable_fields` may be sent. */
export interface JiraDraftEditRequest {
  title?: string | null;
  summary?: string | null;
  description?: string | null;
  environment?: string | null;
  expected_result?: string | null;
  actual_result?: string | null;
  steps_to_reproduce?: string | null;
}

export interface JiraSubmissionResponse {
  jira_issue_key: string;
  jira_issue_id: string | null;
  jira_url_reference: string | null;
  status: JiraDraftStatus;
  jira_draft_id: string;
  failure_id: string;
  already_submitted: boolean;
}

/* ------------------------------------------------------------------ */
/* Integrations                                                        */
/* ------------------------------------------------------------------ */

export interface IntegrationResponse {
  id: string;
  integration_type: IntegrationType;
  name: string;
  status: IntegrationStatus;
  is_configured: boolean;
  is_verified: boolean;
  /** Non-secret settings only. Credentials never leave the backend. */
  configuration: Record<string, string>;
  last_connection_test_at: string | null;
  last_connection_error: string | null;
  created_at: string;
  updated_at: string;
}

/* ------------------------------------------------------------------ */
/* Ingestion                                                           */
/* ------------------------------------------------------------------ */

export interface ParseIssueItem {
  location: string;
  reason: string;
}

export interface IngestionSummary {
  run_id: string;
  status: IngestionStatus;
  run_status: TestRunStatus;
  framework: string;
  source_format: string;
  suite_name: string | null;
  run_name: string | null;
  total_tests: number;
  passed: number;
  failed: number;
  skipped: number;
  parsed_records: number;
  failed_to_parse_records: number;
  failures_ready_for_analysis: number;
  issues: ParseIssueItem[];
}

/* ------------------------------------------------------------------ */
/* Health                                                              */
/* ------------------------------------------------------------------ */

export interface DependencyReport {
  status: string;
  required: boolean;
  verified: boolean;
  detail: string | null;
}

export interface ReadinessReport {
  status: string;
  app_env: string;
  demo_mode: boolean;
  dependencies: Record<string, DependencyReport>;
}

/* ------------------------------------------------------------------ */
/* Analytics (Phase 12)                                                */
/*                                                                      */
/* Two conventions carry over from the backend and are load-bearing:    */
/*                                                                      */
/*  - A COUNT is a number. Zero means zero.                             */
/*  - A RATE is `string | null` — a Decimal on the wire, and null when  */
/*    the denominator was zero. Null is "not measurable", NOT 0%.       */
/* ------------------------------------------------------------------ */

export interface AnalyticsScope {
  is_demo_data: boolean;
  date_from: string | null;
  date_to: string | null;
  suite_id: string | null;
}

export interface ExecutionSummary {
  total_executions: number;
  passed: number;
  failed: number;
  skipped: number;
  other: number;
  valid_executions: number;
  pass_rate: string | null;
  failure_rate: string | null;
}

export interface ClassificationCount {
  classification: FailureClassification | null;
  total: number;
  human_decided: number;
}

export interface ClassificationDistribution {
  total_failures: number;
  unclassified: number;
  counts: ClassificationCount[];
  source_note: string;
}

export interface BacklogSummary {
  failures_awaiting_analysis: number;
  analyses_failed: number;
  failures_awaiting_review: number;
  quarantine_open: number;
  jira_drafts_open: number;
  jira_drafts_failed_submission: number;
  jira_issues_created: number;
}

export interface FlakinessLevelCount {
  level: FlakinessLevel;
  total: number;
}

export interface FlakinessAnalyticsSummary {
  assessed_tests: number;
  attention_tests: number;
  by_level: FlakinessLevelCount[];
  source_note: string;
}

export interface PatternSummary {
  signature_count: number;
  cluster_count: number;
  recurring_signature_count: number;
  similarity_note: string;
}

export interface AnalysisCoverageSummary {
  failures_total: number;
  failures_analysed: number;
  analysis_coverage_rate: string | null;
  analyses_completed: number;
  reviews_recorded: number;
  human_agreed: number;
  human_overrode: number;
  agreement_rate: string | null;
}

export interface DashboardResponse {
  scope: AnalyticsScope;
  generated_at: string;
  total_runs: number;
  executions: ExecutionSummary;
  total_failures: number;
  classifications: ClassificationDistribution;
  backlog: BacklogSummary;
  flakiness: FlakinessAnalyticsSummary;
  patterns: PatternSummary;
  coverage: AnalysisCoverageSummary;
}

export interface TrendPoint {
  period_start: string;
  runs: number;
  executions: number;
  passed: number;
  failed: number;
  skipped: number;
  failures: number;
  pass_rate: string | null;
  failure_rate: string | null;
}

export interface ClassificationTrendPoint {
  period_start: string;
  counts: ClassificationCount[];
}

export interface TrendResponse {
  scope: AnalyticsScope;
  granularity: string;
  points: TrendPoint[];
  classification_points: ClassificationTrendPoint[];
  gap_note: string;
}

export interface SuiteListItem {
  suite: TestSuiteSummary;
  test_count: number;
}

export interface SuiteHealthResponse {
  scope: AnalyticsScope;
  suite: TestSuiteSummary;
  generated_at: string;
  total_tests: number;
  executions: ExecutionSummary;
  total_failures: number;
  classifications: ClassificationDistribution;
  flakiness: FlakinessAnalyticsSummary;
  tests_requiring_review: number;
  trend: TrendPoint[];
  /** Always null: no scoring formula is documented, so none is invented. */
  health_score: null;
  health_score_note: string;
}

export interface RunComparisonSide {
  run_id: string;
  name: string | null;
  started_at: string | null;
  executions: ExecutionSummary;
}

export interface RunComparisonResponse {
  run_a: RunComparisonSide;
  run_b: RunComparisonSide;
  total_test_change: number;
  new_failures: string[];
  resolved_failures: string[];
  still_failing: string[];
  new_failure_signature_ids: string[];
  pass_rate_change: string | null;
  failure_rate_change: string | null;
}

export type SearchResourceType =
  | 'test_case'
  | 'test_run'
  | 'failure'
  | 'failure_signature'
  | 'failure_cluster'
  | 'jira_issue';

export interface SearchResult {
  resource_type: SearchResourceType;
  id: string;
  title: string;
  subtitle: string | null;
  matched_on: string;
}

export interface SearchResponse {
  query: string;
  total: number;
  results: SearchResult[];
  searched_types: string[];
}

export interface EvidenceItem {
  id: string;
  evidence_type: string;
  source: string | null;
  is_available: boolean;
  has_content: boolean;
  content: string | null;
  content_truncated: boolean;
  content_size_bytes: number | null;
  mime_type: string | null;
  has_file_reference: boolean;
  artifact_retrievable: boolean;
  collected_at: string | null;
}

export interface EvidenceGroup {
  evidence_type: string;
  label: string;
  items: EvidenceItem[];
}

export interface FailureEvidenceResponse {
  failure_id: string;
  total: number;
  groups: EvidenceGroup[];
  provenance_note: string;
}
