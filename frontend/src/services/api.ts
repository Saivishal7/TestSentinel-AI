/**
 * Backend API surface.
 *
 * One function per documented endpoint, grouped by resource. Every path and
 * every query parameter here exists in the backend's OpenAPI schema — a
 * filter the backend does not accept is not offered by the UI, because a
 * control that silently does nothing is worse than no control at all.
 *
 * Business rules are NOT reimplemented here. Eligibility, approval,
 * classification, flakiness and clustering are decided by the backend; this
 * layer only transports.
 *
 * Reference: docs/10_API_SPECIFICATION.md; docs/11_FRONTEND_UI.md sections
 *            59, 64, 65
 */

import { LONG_TIMEOUT_MS, apiClient } from './apiClient';
import type { QueryValue } from './apiClient';
import type {
  AIAnalysisDetail,
  DashboardResponse,
  EvidenceItem,
  FailureEvidenceResponse,
  RunComparisonResponse,
  SearchResourceType,
  SearchResponse,
  SuiteHealthResponse,
  SuiteListItem,
  TrendResponse,
  AIAnalysisListItem,
  DataResponse,
  FailureClusterDetail,
  FailureClusterListItem,
  FailureDetail,
  FailureHistory,
  FailureListItem,
  FailureReviewState,
  FailureSignatureDetail,
  FailureSignatureListItem,
  FlakinessAssessment,
  FlakyTestListItem,
  HumanFeedbackRequest,
  HumanFeedbackResponse,
  HumanReviewRequest,
  HumanReviewResponse,
  IngestionSummary,
  IntegrationResponse,
  JiraDraftDetail,
  JiraDraftEditRequest,
  JiraDraftListItem,
  JiraIssueResponse,
  JiraSubmissionResponse,
  PaginatedResponse,
  PatternFailureListItem,
  QuarantineDecisionRequest,
  QuarantineReviewResponse,
  ReadinessReport,
  TestCaseDetail,
  TestCaseHistory,
  TestCaseListItem,
  TestExecutionListItem,
  TestRunDetail,
  TestRunListItem,
} from './types';

const V1 = '/api/v1';

/** Options every read shares. */
export interface ReadOptions {
  signal?: AbortSignal;
}

export interface PageParams {
  page?: number;
  page_size?: number;
}

type Query = Record<string, QueryValue>;

/* ------------------------------------------------------------------ */
/* Health                                                              */
/* ------------------------------------------------------------------ */

/**
 * The endpoint answers 503 when a required dependency is down but still
 * returns a complete report. That is a meaningful answer, not a transport
 * failure, so 503 is accepted and parsed.
 */
export function fetchReadiness(options: ReadOptions = {}): Promise<ReadinessReport> {
  return apiClient.get<ReadinessReport>('/health/ready', {
    signal: options.signal,
    acceptStatuses: [503],
  });
}

/* ------------------------------------------------------------------ */
/* Test runs, executions, ingestion                                    */
/* ------------------------------------------------------------------ */

export interface TestRunFilters extends PageParams {
  suite_id?: string;
  framework?: string;
  status?: string;
  analysis_status?: string;
  date_from?: string;
  date_to?: string;
  search?: string;
}

export function listTestRuns(
  filters: TestRunFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<TestRunListItem>> {
  return apiClient.get(`${V1}/test-runs`, { query: filters as Query, ...options });
}

export function getTestRun(
  runId: string,
  options: ReadOptions = {},
): Promise<DataResponse<TestRunDetail>> {
  return apiClient.get(`${V1}/test-runs/${runId}`, options);
}

export interface RunExecutionFilters extends PageParams {
  status?: string;
  test_case_id?: string;
  failure_only?: boolean;
}

export function listRunExecutions(
  runId: string,
  filters: RunExecutionFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<TestExecutionListItem>> {
  return apiClient.get(`${V1}/test-runs/${runId}/executions`, {
    query: filters as Query,
    ...options,
  });
}

/**
 * Upload a report. Synchronous on the backend: the resolved summary describes
 * what was actually persisted, so nothing here needs to poll or guess
 * (docs/10_API_SPECIFICATION.md section 12).
 */
export function ingestTestRun(
  file: File,
  runName: string | null,
  options: ReadOptions = {},
): Promise<DataResponse<IngestionSummary>> {
  const form = new FormData();
  form.append('file', file);
  if (runName) form.append('run_name', runName);
  return apiClient.upload(`${V1}/test-runs/ingest`, form, {
    timeoutMs: LONG_TIMEOUT_MS,
    ...options,
  });
}

/* ------------------------------------------------------------------ */
/* Test cases                                                          */
/* ------------------------------------------------------------------ */

export interface TestCaseFilters extends PageParams {
  suite_id?: string;
  framework?: string;
  search?: string;
}

export function listTestCases(
  filters: TestCaseFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<TestCaseListItem>> {
  return apiClient.get(`${V1}/test-cases`, { query: filters as Query, ...options });
}

export function getTestCase(
  testCaseId: string,
  options: ReadOptions = {},
): Promise<DataResponse<TestCaseDetail>> {
  return apiClient.get(`${V1}/test-cases/${testCaseId}`, options);
}

export function listTestCaseExecutions(
  testCaseId: string,
  params: PageParams & { newest_first?: boolean } = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<TestExecutionListItem>> {
  return apiClient.get(`${V1}/test-cases/${testCaseId}/executions`, {
    query: params as Query,
    ...options,
  });
}

export function getTestCaseHistory(
  testCaseId: string,
  params: { failure_limit?: number } = {},
  options: ReadOptions = {},
): Promise<DataResponse<TestCaseHistory>> {
  return apiClient.get(`${V1}/test-cases/${testCaseId}/history`, {
    query: params as Query,
    ...options,
  });
}

export function getTestCaseFlakiness(
  testCaseId: string,
  options: ReadOptions = {},
): Promise<DataResponse<FlakinessAssessment>> {
  return apiClient.get(`${V1}/test-cases/${testCaseId}/flakiness`, options);
}

/* ------------------------------------------------------------------ */
/* Failures                                                            */
/* ------------------------------------------------------------------ */

/**
 * The documented failure filter set (docs/10 section 16.1, docs/11 section
 * 18). Phase 13 completed the backend side of this list; every key below is
 * one the API actually applies, so nothing here is accepted and ignored.
 */
export interface FailureFilters extends PageParams {
  classification?: string;
  analysis_status?: string;
  review_status?: string;
  jira_status?: string;
  confidence_min?: number;
  confidence_max?: number;
  flakiness_level?: string;
  failure_signature_id?: string;
  cluster_id?: string;
  test_case_id?: string;
  test_run_id?: string;
  suite_id?: string;
  framework?: string;
  date_from?: string;
  date_to?: string;
  search?: string;
}

export function listFailures(
  filters: FailureFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<FailureListItem>> {
  return apiClient.get(`${V1}/failures`, { query: filters as Query, ...options });
}

export function getFailure(
  failureId: string,
  options: ReadOptions = {},
): Promise<DataResponse<FailureDetail>> {
  return apiClient.get(`${V1}/failures/${failureId}`, options);
}

export function getFailureHistory(
  failureId: string,
  params: { failure_limit?: number } = {},
  options: ReadOptions = {},
): Promise<DataResponse<FailureHistory>> {
  return apiClient.get(`${V1}/failures/${failureId}/history`, {
    query: params as Query,
    ...options,
  });
}

export function listFailureAnalyses(
  failureId: string,
  options: ReadOptions = {},
): Promise<PaginatedResponse<AIAnalysisListItem>> {
  return apiClient.get(`${V1}/failures/${failureId}/analyses`, options);
}

/** Runs a new analysis. Waits on an external provider, so the long timeout. */
export function analyzeFailure(
  failureId: string,
): Promise<DataResponse<AIAnalysisDetail>> {
  return apiClient.post(`${V1}/failures/${failureId}/analyze`, undefined, {
    timeoutMs: LONG_TIMEOUT_MS,
  });
}

export function reanalyzeFailure(
  failureId: string,
): Promise<DataResponse<AIAnalysisDetail>> {
  return apiClient.post(`${V1}/failures/${failureId}/reanalyze`, undefined, {
    timeoutMs: LONG_TIMEOUT_MS,
  });
}

export function getAnalysis(
  analysisId: string,
  options: ReadOptions = {},
): Promise<DataResponse<AIAnalysisDetail>> {
  return apiClient.get(`${V1}/analysis/${analysisId}`, options);
}

/* ------------------------------------------------------------------ */
/* Human review and feedback                                           */
/* ------------------------------------------------------------------ */

export function getFailureReview(
  failureId: string,
  options: ReadOptions = {},
): Promise<DataResponse<FailureReviewState>> {
  return apiClient.get(`${V1}/failures/${failureId}/review`, options);
}

export function submitReview(
  failureId: string,
  body: HumanReviewRequest,
): Promise<DataResponse<HumanReviewResponse>> {
  return apiClient.post(`${V1}/failures/${failureId}/review`, body);
}

export function submitFeedback(
  analysisId: string,
  body: HumanFeedbackRequest,
): Promise<DataResponse<HumanFeedbackResponse>> {
  return apiClient.post(`${V1}/analysis/${analysisId}/feedback`, body);
}

export function listFeedback(
  analysisId: string,
  options: ReadOptions = {},
): Promise<PaginatedResponse<HumanFeedbackResponse>> {
  return apiClient.get(`${V1}/analysis/${analysisId}/feedback`, options);
}

/* ------------------------------------------------------------------ */
/* Quarantine review                                                   */
/* ------------------------------------------------------------------ */

export interface QuarantineFilters extends PageParams {
  status?: string;
  test_case_id?: string;
  suite_id?: string;
  flakiness_level?: string;
  is_demo_data?: boolean;
}

export function listQuarantineRecommendations(
  filters: QuarantineFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<QuarantineReviewResponse>> {
  return apiClient.get(`${V1}/quarantine/recommendations`, {
    query: filters as Query,
    ...options,
  });
}

export function getQuarantineReview(
  reviewId: string,
  options: ReadOptions = {},
): Promise<DataResponse<QuarantineReviewResponse>> {
  return apiClient.get(`${V1}/quarantine/${reviewId}`, options);
}

export function decideQuarantine(
  reviewId: string,
  body: QuarantineDecisionRequest,
): Promise<DataResponse<QuarantineReviewResponse>> {
  return apiClient.post(`${V1}/quarantine/${reviewId}`, body);
}

/* ------------------------------------------------------------------ */
/* Flakiness                                                           */
/* ------------------------------------------------------------------ */

export interface FlakinessFilters extends PageParams {
  level?: string;
  trend?: string;
  min_score?: number;
  max_score?: number;
  suite_id?: string;
  framework?: string;
  search?: string;
}

export function listFlakyTests(
  filters: FlakinessFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<FlakyTestListItem>> {
  return apiClient.get(`${V1}/flakiness/tests`, {
    query: filters as Query,
    ...options,
  });
}

/* ------------------------------------------------------------------ */
/* Failure signatures and clusters                                     */
/* ------------------------------------------------------------------ */

export interface SignatureFilters extends PageParams {
  exception_type?: string;
  http_status?: number;
  endpoint?: string;
  application_component?: string;
  search?: string;
}

export function listSignatures(
  filters: SignatureFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<FailureSignatureListItem>> {
  return apiClient.get(`${V1}/failure-signatures`, {
    query: filters as Query,
    ...options,
  });
}

export function getSignature(
  signatureId: string,
  options: ReadOptions = {},
): Promise<DataResponse<FailureSignatureDetail>> {
  return apiClient.get(`${V1}/failure-signatures/${signatureId}`, options);
}

export function listSignatureFailures(
  signatureId: string,
  params: PageParams = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<PatternFailureListItem>> {
  return apiClient.get(`${V1}/failure-signatures/${signatureId}/failures`, {
    query: params as Query,
    ...options,
  });
}

export interface ClusterFilters extends PageParams {
  status?: string;
  suite_id?: string;
  date_from?: string;
  date_to?: string;
  search?: string;
}

export function listClusters(
  filters: ClusterFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<FailureClusterListItem>> {
  return apiClient.get(`${V1}/failure-clusters`, {
    query: filters as Query,
    ...options,
  });
}

export function getCluster(
  clusterId: string,
  options: ReadOptions = {},
): Promise<DataResponse<FailureClusterDetail>> {
  return apiClient.get(`${V1}/failure-clusters/${clusterId}`, options);
}

export function listClusterFailures(
  clusterId: string,
  params: PageParams = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<PatternFailureListItem>> {
  return apiClient.get(`${V1}/failure-clusters/${clusterId}/failures`, {
    query: params as Query,
    ...options,
  });
}

/* ------------------------------------------------------------------ */
/* Jira                                                                */
/* ------------------------------------------------------------------ */

export interface JiraDraftFilters extends PageParams {
  status?: string;
  failure_id?: string;
  test_case_id?: string;
  is_demo_data?: boolean;
}

export function listJiraDrafts(
  filters: JiraDraftFilters = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<JiraDraftListItem>> {
  return apiClient.get(`${V1}/jira-drafts`, { query: filters as Query, ...options });
}

export function getJiraDraft(
  draftId: string,
  options: ReadOptions = {},
): Promise<DataResponse<JiraDraftDetail>> {
  return apiClient.get(`${V1}/jira-drafts/${draftId}`, options);
}

export function createJiraDraft(
  failureId: string,
): Promise<DataResponse<JiraDraftDetail>> {
  return apiClient.post(`${V1}/failures/${failureId}/jira-draft`);
}

export function editJiraDraft(
  draftId: string,
  body: JiraDraftEditRequest,
): Promise<DataResponse<JiraDraftDetail>> {
  return apiClient.patch(`${V1}/jira-drafts/${draftId}`, body);
}

export function approveJiraDraft(
  draftId: string,
  approvedBy: string | null,
): Promise<DataResponse<JiraDraftDetail>> {
  return apiClient.post(`${V1}/jira-drafts/${draftId}/approve`, {
    approved_by: approvedBy,
  });
}

export function rejectJiraDraft(
  draftId: string,
  body: { reason?: string | null; rejected_by?: string | null },
): Promise<DataResponse<JiraDraftDetail>> {
  return apiClient.post(`${V1}/jira-drafts/${draftId}/reject`, body);
}

/**
 * Submit an approved draft.
 *
 * The backend re-verifies approval from stored state — this call cannot
 * bypass it, and a rejected promise always means no confirmed issue
 * (docs/12 sections 27, 43).
 */
/**
 * Submit an approved draft.
 *
 * `confirmNoExistingIssue` is only meaningful after an attempt whose outcome
 * Jira never confirmed: it records that the reviewer checked Jira and found no
 * issue. The backend refuses such a retry without it.
 */
export function submitJiraDraft(
  draftId: string,
  options: { confirmNoExistingIssue?: boolean } = {},
): Promise<DataResponse<JiraSubmissionResponse>> {
  return apiClient.post(
    `${V1}/jira-drafts/${draftId}/submit`,
    options.confirmNoExistingIssue ? { confirm_no_existing_issue: true } : undefined,
    { timeoutMs: LONG_TIMEOUT_MS },
  );
}

export function getJiraIssue(
  issueId: string,
  options: ReadOptions = {},
): Promise<DataResponse<JiraIssueResponse>> {
  return apiClient.get(`${V1}/jira-issues/${issueId}`, options);
}

/* ------------------------------------------------------------------ */
/* Integrations                                                        */
/* ------------------------------------------------------------------ */

export function listIntegrations(
  options: ReadOptions = {},
): Promise<PaginatedResponse<IntegrationResponse>> {
  return apiClient.get(`${V1}/integrations`, options);
}

export function testIntegration(
  integrationId: string,
): Promise<DataResponse<IntegrationResponse>> {
  return apiClient.post(`${V1}/integrations/${integrationId}/test`, undefined, {
    timeoutMs: LONG_TIMEOUT_MS,
  });
}

/* ------------------------------------------------------------------ */
/* Analytics (Phase 12)                                                */
/*                                                                      */
/* Paths are the ones docs/10_API_SPECIFICATION.md names. Each is a     */
/* focused aggregate rather than one "everything" endpoint, so a screen */
/* fetches only the sections it renders and a slow section cannot hold  */
/* up the rest of the page.                                             */
/* ------------------------------------------------------------------ */

export interface DashboardParams {
  date_from?: string;
  date_to?: string;
}

export function getDashboard(
  params: DashboardParams = {},
  options: ReadOptions = {},
): Promise<DataResponse<DashboardResponse>> {
  return apiClient.get(`${V1}/dashboard`, { query: params as Query, ...options });
}

export interface TrendParams extends DashboardParams {
  granularity?: 'day' | 'week';
  suite_id?: string;
}

export function getTrends(
  params: TrendParams = {},
  options: ReadOptions = {},
): Promise<DataResponse<TrendResponse>> {
  return apiClient.get(`${V1}/dashboard/trends`, {
    query: params as Query,
    ...options,
  });
}

export function listSuites(
  params: { search?: string } = {},
  options: ReadOptions = {},
): Promise<PaginatedResponse<SuiteListItem>> {
  return apiClient.get(`${V1}/suites`, { query: params as Query, ...options });
}

export function getSuiteHealth(
  suiteId: string,
  options: ReadOptions = {},
): Promise<DataResponse<SuiteHealthResponse>> {
  return apiClient.get(`${V1}/suites/${suiteId}/health`, options);
}

export function compareRuns(
  runA: string,
  runB: string,
  options: ReadOptions = {},
): Promise<DataResponse<RunComparisonResponse>> {
  return apiClient.get(`${V1}/test-runs/compare`, {
    query: { run_a: runA, run_b: runB },
    ...options,
  });
}

export interface SearchParams {
  q: string;
  type?: SearchResourceType;
  limit?: number;
  [key: string]: QueryValue;
}

export function search(
  params: SearchParams,
  options: ReadOptions = {},
): Promise<DataResponse<SearchResponse>> {
  return apiClient.get(`${V1}/search`, { query: params as Query, ...options });
}

export function getFailureEvidence(
  failureId: string,
  options: ReadOptions = {},
): Promise<DataResponse<FailureEvidenceResponse>> {
  return apiClient.get(`${V1}/failures/${failureId}/evidence`, options);
}

export function getEvidence(
  evidenceId: string,
  options: ReadOptions = {},
): Promise<DataResponse<EvidenceItem>> {
  return apiClient.get(`${V1}/evidence/${evidenceId}`, options);
}
