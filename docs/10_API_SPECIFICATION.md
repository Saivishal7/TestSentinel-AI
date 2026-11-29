# 10 — API SPECIFICATION

## 1. Purpose

This document defines the application programming interface (API) contract for TestSentinel AI.

It describes how the frontend and other application components communicate with the backend.

The API must expose the documented product capabilities without exposing raw database structures or provider-specific AI implementation details.

This document must be read together with:

1. `00_PROJECT_CONTEXT.md`
2. `01_PROBLEM_STATEMENT.md`
3. `02_REQUIREMENTS.md`
4. `03_FEATURE_SPECIFICATION.md`
5. `04_USER_WORKFLOWS.md`
6. `05_SYSTEM_ARCHITECTURE.md`
7. `06_DATA_MODEL.md`
8. `07_AI_ARCHITECTURE.md`
9. `08_FLAKINESS_ENGINE.md`
10. `09_INGESTION_AND_PARSING.md`

The backend API should be implemented using the documented backend technology direction:

```text
Python
FastAPI
PostgreSQL
```

---

# 2. API Design Principles

The API must follow these principles:

1. Return structured data.
2. Validate all incoming requests.
3. Never expose raw database credentials or secrets.
4. Never expose provider-specific AI implementation details unnecessarily.
5. Preserve relationships between entities.
6. Return clear error responses.
7. Do not silently perform consequential actions.
8. Do not allow the frontend to bypass backend business rules.
9. Preserve source data and historical records.
10. Use consistent response structures.
11. Make long-running operations representable as explicit states.
12. Keep API behavior consistent with the documented workflows.

---

# 3. API Responsibilities

The API is responsible for:

```text
Test Run Management
Failure Management
Evidence Retrieval
AI Analysis
Historical Intelligence
Flakiness
Failure Signatures
Failure Clusters
Human Review
Human Feedback
Quarantine Review
Jira Drafts
Jira Submission
Suite Health
Dashboard Analytics
Search and Filtering
Integration Status
```

The API is not responsible for:

* directly rendering UI;
* directly calling the database from the frontend;
* allowing the AI to bypass business rules;
* executing uploaded test files;
* modifying test scripts;
* automatically making production changes.

---

# 4. API Base Structure

The exact deployment URL is configuration-dependent.

Conceptually:

```text
/api/v1
```

should be used as the versioned API prefix.

Example:

```text
GET /api/v1/test-runs
```

API versioning should allow future API changes without breaking existing clients.

---

# 5. Standard Response Structure

Successful responses should be structured consistently.

For a single resource:

```text
{
  "data": { ... }
}
```

For a collection:

```text
{
  "data": [ ... ],
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total": 100
  }
}
```

The exact response implementation may use a different structure, but it must remain consistent across endpoints.

---

# 6. Standard Error Structure

Errors should return a consistent structure conceptually equivalent to:

```text
{
  "error": {
    "code": "INVALID_REQUEST",
    "message": "The uploaded file is not a supported test-result format.",
    "details": {}
  }
}
```

The API must distinguish between:

```text
Validation Error
Not Found
Conflict
Unauthorized / Forbidden
Processing Error
External Integration Error
Internal Error
```

The API must not expose sensitive internal stack traces to normal users.

---

# 7. HTTP Status Codes

Use appropriate status codes.

Conceptually:

```text
200 OK
201 Created
202 Accepted
204 No Content
400 Bad Request
401 Unauthorized
403 Forbidden
404 Not Found
409 Conflict
422 Unprocessable Entity
500 Internal Server Error
502 Bad Gateway
503 Service Unavailable
```

Long-running analysis operations may return `202 Accepted` when processing asynchronously.

---

# 8. Test Run APIs

## 8.1 List Test Runs

```text
GET /api/v1/test-runs
```

Purpose:

Return imported test runs.

Supported query parameters may include:

```text
page
page_size
suite_id
framework
status
analysis_status
date_from
date_to
search
```

Response should contain:

```text
Run ID
Run Name
Suite
Framework
Date/Time
Total Tests
Passed
Failed
Skipped
Analysis Status
Overall Health
```

---

# 9. Get Test Run

```text
GET /api/v1/test-runs/{run_id}
```

Returns complete run-level information.

Response should include:

```text
Run Summary
Suite Information
Framework
Execution Timing
Test Counts
Analysis Status
Failure Summary
Historical Comparison where available
```

The user must be able to navigate from the run to its test executions and failures.

---

# 10. Get Test Run Executions

```text
GET /api/v1/test-runs/{run_id}/executions
```

Returns executions belonging to a specific run.

Supported filters may include:

```text
status
test_case_id
failure_only
search
```

---

# 11. Create Test Run via Ingestion

```text
POST /api/v1/test-runs/ingest
```

Purpose:

Upload and ingest a supported test-result file.

Input:

```text
multipart/form-data
```

Possible metadata:

```text
file
source_type
environment_id
run_name
```

The backend must validate the file before processing.

---

# 12. Ingestion Response

A successful synchronous ingestion may return:

```text
{
  "data": {
    "run_id": "...",
    "status": "COMPLETED",
    "total_tests": 100,
    "passed": 80,
    "failed": 15,
    "skipped": 5
  }
}
```

If ingestion is asynchronous:

```text
{
  "data": {
    "job_id": "...",
    "status": "PARSING"
  }
}
```

The API must not claim completion before ingestion has actually completed.

---

# 13. Ingestion Job Status

If asynchronous processing is used:

```text
GET /api/v1/ingestion/{job_id}
```

Response should expose:

```text
Status
Progress where available
Run ID where created
Parsed Count
Failed Count
Error Information
```

Possible statuses:

```text
UPLOADED
VALIDATING
PARSING
NORMALIZING
PERSISTING
COMPLETED
PARTIALLY_COMPLETED
FAILED
UNSUPPORTED
```

---

# 14. Test Case APIs

## 14.1 List Test Cases

```text
GET /api/v1/test-cases
```

Possible filters:

```text
suite_id
framework
search
flakiness_level
```

---

## 14.2 Get Test Case

```text
GET /api/v1/test-cases/{test_case_id}
```

Response should include:

```text
Test Information
Suite
Framework
Execution Count
Pass Count
Failure Count
Pass Rate
Failure Rate
Flakiness
Historical Trend
Related Failure Signatures
Human Feedback
Quarantine Status
Related Jira Issues
```

---

# 15. Test Case Execution History

```text
GET /api/v1/test-cases/{test_case_id}/executions
```

Returns chronological execution history.

Example:

```text
Run 101 → PASS
Run 102 → PASS
Run 103 → FAIL
Run 104 → PASS
```

This endpoint is important for historical intelligence and flakiness visualization.

---

# 16. Failure APIs

## 16.1 List Failures

```text
GET /api/v1/failures
```

Supported filters:

```text
classification
framework
suite_id
test_case_id
date_from
date_to
confidence_min
confidence_max
flakiness_level
analysis_status
review_status
jira_status
failure_signature_id
cluster_id
```

Search may include:

```text
test name
error message
failure signature
run ID
Jira issue key
suite
```

---

# 17. Get Failure

```text
GET /api/v1/failures/{failure_id}
```

Response should provide the complete failure investigation context:

```text
Failure
Test Execution
Test Case
Test Run
Classification
Confidence
AI Summary
AI Explanation
Supporting Evidence
Historical Context
Failure Signature
Failure Cluster
Recommendation
Human Review
Jira Draft
Jira Issue
```

This is the primary API backing the Failure Detail page.

---

# 18. Failure Evidence API

```text
GET /api/v1/failures/{failure_id}/evidence
```

Returns evidence associated with the failure.

Evidence should be grouped or typed:

```text
Error
Logs
Stack Trace
Screenshot
Metadata
HTTP Response
Assertion
Historical Evidence
```

The API must distinguish actual evidence from derived AI interpretation.

---

# 19. Retrieve Individual Evidence

```text
GET /api/v1/evidence/{evidence_id}
```

Returns metadata and available content/reference for a specific evidence record.

Large artifacts may be returned through a secure artifact-reference mechanism rather than embedding the entire artifact in the API response.

---

# 20. Analyze Failure

```text
POST /api/v1/failures/{failure_id}/analyze
```

Purpose:

Request AI failure analysis.

The backend must:

1. validate the failure;
2. collect available evidence;
3. retrieve relevant historical context;
4. construct AI context;
5. call the AI service;
6. validate structured AI output;
7. persist the AI analysis;
8. return the analysis state.

---

# 21. Analysis Response

A completed analysis should conceptually return:

```text
{
  "id": "...",
  "failure_id": "...",
  "status": "COMPLETED",
  "classification": "FLAKY_UNSTABLE_TEST",
  "confidence": 91,
  "summary": "...",
  "explanation": "...",
  "supporting_evidence": [...],
  "historical_context": [...],
  "recommended_action": "...",
  "missing_evidence": [...]
}
```

The exact JSON schema must remain consistent with `07_AI_ARCHITECTURE.md`.

---

# 22. Asynchronous AI Analysis

If AI analysis is asynchronous:

```text
POST /api/v1/failures/{failure_id}/analyze
```

may return:

```text
202 Accepted
```

with:

```text
job_id
failure_id
status
```

The frontend may then poll:

```text
GET /api/v1/analysis/{analysis_id}
```

or use a documented background-job mechanism.

The API must not block unnecessarily for long-running model operations.

---

# 23. Get Analysis

```text
GET /api/v1/analysis/{analysis_id}
```

Returns:

```text
Analysis Status
Classification
Confidence
Summary
Explanation
Supporting Evidence References
Historical Context
Recommendation
Missing Evidence
Provider/Model Metadata where appropriate
```

---

# 24. Analysis History

```text
GET /api/v1/failures/{failure_id}/analyses
```

Returns all persisted analyses for that failure.

Example:

```text
Analysis v1
Analysis v2
Analysis v3
```

The latest analysis may be marked as current.

Previous analyses must remain traceable.

---

# 25. Re-analysis

```text
POST /api/v1/failures/{failure_id}/reanalyze
```

Purpose:

Create a new AI analysis without overwriting previous analysis history.

Possible request fields:

```text
reason
```

The backend must create a new analysis version.

---

# 26. Classification APIs

The system may expose classification information through the failure API.

It should not expose arbitrary free-text primary classifications.

Allowed values:

```text
GENUINE_FUNCTIONAL_DEFECT
FLAKY_UNSTABLE_TEST
ENVIRONMENT_DATA_ISSUE
TEST_SCRIPT_ISSUE
NEEDS_HUMAN_REVIEW
```

---

# 27. Human Review API

## 27.1 Submit Review

```text
POST /api/v1/failures/{failure_id}/review
```

Request may contain:

```text
decision
final_classification
notes
```

Possible decisions:

```text
ACCEPT
OVERRIDE
REJECT
NEEDS_MORE_INVESTIGATION
```

The backend must preserve the original AI analysis.

---

# 28. Human Feedback API

```text
POST /api/v1/analysis/{analysis_id}/feedback
```

Possible feedback:

```text
CORRECT
INCORRECT
NEEDS_REVIEW
```

Optional fields:

```text
correct_classification
comment
```

Feedback must be persisted.

---

# 29. Flakiness APIs

## 29.1 Get Test Flakiness

```text
GET /api/v1/test-cases/{test_case_id}/flakiness
```

Response:

```text
Total Valid Executions
Passed
Failed
Failure Rate
Transition Count
Possible Transitions
Flakiness Score
Flakiness Level
Recent Flakiness
Trend
Calculation Version
Calculated At
```

The backend is the authoritative source for these values.

The frontend must not calculate its own conflicting flakiness score.

---

# 30. List Flaky Tests

```text
GET /api/v1/flakiness/tests
```

Possible filters:

```text
level
min_score
max_score
suite_id
framework
trend
```

The endpoint should return tests requiring attention.

---

# 31. Refresh Flakiness

```text
POST /api/v1/test-cases/{test_case_id}/flakiness/refresh
```

This recalculates the flakiness result using the documented flakiness engine.

The API must use the deterministic application calculation.

The LLM must not be the authoritative calculator.

---

# 32. Failure Signature APIs

## 32.1 List Signatures

```text
GET /api/v1/failure-signatures
```

Possible filters:

```text
application_component
exception_type
http_status
endpoint
```

---

## 32.2 Get Signature

```text
GET /api/v1/failure-signatures/{signature_id}
```

Response should include:

```text
Signature Information
Occurrence Count
Affected Tests
Affected Suites
Related Failures
Potential Pattern Information
```

The API must not label a signature as a confirmed root cause unless the evidence supports such a statement.

---

# 33. Failure Cluster APIs

## 33.1 List Clusters

```text
GET /api/v1/failure-clusters
```

Possible filters:

```text
suite_id
date_from
date_to
```

---

## 33.2 Get Cluster

```text
GET /api/v1/failure-clusters/{cluster_id}
```

Response should contain:

```text
Cluster Identifier
Representative Failure
Occurrence Count
Affected Tests
Affected Suites
Common Evidence
Similarity Information
Related Failures
```

Cluster similarity must not be represented as guaranteed root cause.

---

# 34. Quarantine APIs

## 34.1 List Recommendations

```text
GET /api/v1/quarantine/recommendations
```

Possible filters:

```text
status
suite_id
test_case_id
flakiness_level
```

---

## 34.2 Create Recommendation

Normally this should be created by application logic based on the flakiness workflow.

The frontend should not directly fabricate a quarantine recommendation.

---

# 35. Review Quarantine Recommendation

```text
POST /api/v1/quarantine/{review_id}
```

Request:

```text
decision
notes
```

Possible decisions:

```text
ACCEPT
REJECT
MARK_REVIEWED
```

This action records a human review.

It does not automatically modify the underlying test.

---

# 36. Jira Draft APIs

## 36.1 Generate Jira Draft

```text
POST /api/v1/failures/{failure_id}/jira-draft
```

The backend should only generate a draft when the failure is appropriate for defect drafting.

The generated draft must use available evidence.

---

# 37. Get Jira Draft

```text
GET /api/v1/jira-drafts/{draft_id}
```

Response should include:

```text
Summary
Description
Expected Result
Actual Result
Steps to Reproduce
Environment
Evidence
Classification
Confidence
Status
```

---

# 38. Edit Jira Draft

```text
PATCH /api/v1/jira-drafts/{draft_id}
```

Supported editable fields may include:

```text
summary
description
environment
expected_result
actual_result
steps_to_reproduce
```

The backend must validate editable fields.

---

# 39. Approve Jira Draft

```text
POST /api/v1/jira-drafts/{draft_id}/approve
```

This records explicit human approval.

Approval alone does not necessarily imply Jira submission unless the product workflow explicitly combines those actions.

---

# 40. Reject Jira Draft

```text
POST /api/v1/jira-drafts/{draft_id}/reject
```

Optional:

```text
reason
```

The original analysis and failure remain preserved.

---

# 41. Submit Jira Draft

```text
POST /api/v1/jira-drafts/{draft_id}/submit
```

The backend must enforce:

```text
Human Approval = true
```

before performing the external Jira operation.

The API must never rely only on frontend UI state for this security/business rule.

Optional request body:

```text
{
  "confirm_no_existing_issue": false,
  "confirmed_by": null
}
```

The body matters only after an attempt whose outcome Jira never confirmed
(a timeout, or a connection lost after the request was sent). Such a draft
reports `outcome_unconfirmed: true`, and a further submit is refused with
`409 JIRA_SUBMISSION_OUTCOME_UNCONFIRMED` unless
`confirm_no_existing_issue` is `true` - the reviewer's statement that they
checked Jira and no issue exists. Approval is still required in every case.

Further refusals, all `409`, none of which contacts Jira:

```text
JIRA_APPROVAL_REQUIRED                not approved, or approval cleared by an edit
JIRA_SUBMISSION_IN_PROGRESS           another submit is running
JIRA_SUBMISSION_OUTCOME_UNCONFIRMED   see above
JIRA_DEMO_SUBMISSION_BLOCKED          demo draft, or DEMO_MODE is on
```

---

# 42. Jira Submission Result

Successful submission should return:

```text
{
  "data": {
    "jira_issue_key": "PROJ-1245",
    "jira_issue_id": "...",
    "status": "CREATED"
  }
}
```

The created Jira issue must remain linked to:

```text
JiraDraft
Failure
AIAnalysis
```

---

# 43. Jira Failure

If Jira submission fails:

```text
Submission
    ↓
External Error
    ↓
JiraDraft status = FAILED_SUBMISSION
    ↓
Failure analysis remains preserved
```

The API should return a clear integration error.

The user should be able to retry.

---

# 44. Dashboard API

```text
GET /api/v1/dashboard
```

The dashboard API should return actual persisted/calculated values such as:

```text
Total Runs
Total Tests
Passed
Failed
Skipped
Failure Categories
Pass Rate
Failure Rate
Flakiness
Tests Requiring Review
Recent Failures
Recent Jira Drafts
Recent Quarantine Recommendations
Suite Health
```

Production dashboard values must never be hardcoded.

---

# 45. Suite Health API

```text
GET /api/v1/suites/{suite_id}/health
```

Response may contain:

```text
Total Tests
Pass Rate
Failure Rate
Flakiness
Genuine Defects
Environment/Data Issues
Test-Script Issues
Tests Requiring Review
Historical Trend
```

A health score may be returned only if the documented scoring logic has been implemented.

---

# 46. Run Comparison API

```text
GET /api/v1/test-runs/compare
```

Required parameters:

```text
run_a
run_b
```

Response:

```text
Total Test Changes
New Failures
Resolved Failures
Pass Rate Change
Failure Rate Change
New Failure Signatures
Flakiness Changes
```

---

# 47. Search API

A unified search endpoint may be provided:

```text
GET /api/v1/search
```

Possible query:

```text
q
type
```

Searchable information may include:

```text
Test Name
Suite
Error Message
Failure Signature
Run ID
Jira Issue Key
```

The search system must return only the relevant resource references.

---

# 48. Filtering and Pagination

Collection endpoints should support pagination.

Conceptually:

```text
?page=1&page_size=20
```

Responses should provide:

```text
page
page_size
total
```

Where appropriate, cursor-based pagination may be used for large datasets.

The frontend must not request unlimited records by default.

---

# 49. Integration Status API

```text
GET /api/v1/integrations
```

Returns configured integrations such as:

```text
Jira
Jenkins
Azure DevOps
```

Status may be:

```text
CONNECTED
NOT_CONFIGURED
DISCONNECTED
ERROR
```

---

# 50. Test Integration Connection

```text
POST /api/v1/integrations/{integration_id}/test
```

The backend should attempt a safe connectivity check.

It should update connection state accordingly.

The API must not claim connected status without verification.

---

# 51. Health API

The application should expose a basic health endpoint:

```text
GET /health
```

Possible response:

```text
{
  "status": "healthy"
}
```

A more detailed internal health endpoint may check:

```text
Database
AI Provider Configuration
Storage
External Integrations
```

Sensitive information must not be exposed publicly.

---

# 52. API Authentication and Authorization

Authentication and authorization must be handled by the backend.

The exact authentication mechanism may be defined in the deployment/security documentation.

The frontend must never bypass backend authorization.

Actions that require authorization include:

```text
Jira submission
Configuration changes
Integration management
Human review
Potential administrative operations
```

---

# 53. API Validation

Every API endpoint must validate:

* required fields;
* field types;
* allowed enum values;
* string lengths;
* identifier formats;
* pagination limits;
* file constraints;
* state transitions.

Invalid requests must return structured validation errors.

---

# 54. State Transition Enforcement

The backend must enforce valid state transitions.

Example:

A Jira draft in:

```text
REJECTED
```

must not be submitted directly.

A Jira draft must transition through the documented approval workflow.

Similarly, an analysis in:

```text
FAILED
```

must not be returned as if it were:

```text
COMPLETED
```

---

# 55. Idempotency

Operations that may be retried should be designed to avoid accidental duplicate side effects.

This is particularly important for:

```text
Test-result ingestion
Jira submission
```

For external side effects such as Jira creation, the backend should use appropriate idempotency protection where practical.

---

# 56. AI Provider Isolation

The API must not expose provider-specific request formats.

The frontend should request:

```text
POST /api/v1/failures/{failure_id}/analyze
```

rather than:

```text
POST /api/v1/claude
POST /api/v1/openai
```

The backend AI service determines which provider is configured.

---

# 57. No Raw Database Exposure

The API must not simply serialize database rows blindly.

The backend should use application/API schemas that expose only intended fields.

For example:

```text
Database Model
     ↓
Application Model
     ↓
API Response Model
```

This prevents accidental leakage of:

* internal fields;
* secrets;
* internal provider data;
* storage paths;
* database implementation details.

---

# 58. API and Source Evidence

The API must preserve the difference between:

```text
source evidence
```

and:

```text
AI interpretation
```

Example:

```text
Evidence:
HTTP 500 returned.

AI Explanation:
The failure is more consistent with an application defect.
```

These should not be merged into one field that loses provenance.

---

# 59. API and Human Decisions

When a human overrides an AI classification, the API must preserve both.

Example:

```text
AI:
FLAKY_UNSTABLE_TEST

Human:
TEST_SCRIPT_ISSUE
```

The API response may expose:

```text
ai_classification
final_classification
review_status
```

rather than overwriting the AI result.

---

# 60. API and Historical Data

Historical data endpoints must use the persisted TestExecution records as the source of truth.

The API must not rely only on AI-generated historical summaries.

Users should be able to navigate from a summary to underlying executions.

---

# 61. API Error Examples

## Invalid File

```text
400 / 422
```

```text
{
  "error": {
    "code": "UNSUPPORTED_FORMAT",
    "message": "The uploaded file format is not supported."
  }
}
```

---

## Failure Not Found

```text
404
```

```text
{
  "error": {
    "code": "FAILURE_NOT_FOUND",
    "message": "The requested failure does not exist."
  }
}
```

---

## AI Failure

```text
503
```

or an application-specific processing response:

```text
{
  "error": {
    "code": "AI_ANALYSIS_FAILED",
    "message": "AI analysis could not be completed. The failure record has been preserved."
  }
}
```

---

Implemented AI error responses carry the specific cause in `code`, an
actionable `message`, and `details.retryable`:

```text
503  AI_NOT_CONFIGURED              not retryable
502  AI_PROVIDER_AUTH_FAILED        not retryable
502  AI_PROVIDER_MODEL_NOT_FOUND    not retryable
502  AI_PROVIDER_REQUEST_REJECTED   not retryable
503  AI_PROVIDER_RATE_LIMITED       retryable
503  AI_PROVIDER_UNAVAILABLE        retryable
503  AI_PROVIDER_REFUSED            retryable
504  AI_PROVIDER_TIMEOUT            retryable
422  AI_INVALID_OUTPUT              retryable
422  AI_OUTPUT_TRUNCATED            not retryable
```

The attempt is persisted as a FAILED or INVALID_OUTPUT analysis before the
error is returned.

---

## Jira Not Configured

```text
409 / 503
```

```text
{
  "error": {
    "code": "JIRA_NOT_CONFIGURED",
    "message": "Jira integration is not configured."
  }
}
```

---

# 62. API and Long-Running Operations

The following may be asynchronous:

```text
Large file ingestion
AI analysis
Large historical analysis
Clustering
Large-scale recalculation
Jira operations where appropriate
```

The application should expose explicit status rather than leaving clients waiting indefinitely.

---

# 63. API Security Rules

The API must:

1. Validate all input.
2. Authenticate protected operations.
3. Authorize actions server-side.
4. Never expose secrets.
5. Never execute uploaded files.
6. Protect sensitive artifacts.
7. Avoid logging credentials.
8. Sanitize error messages.
9. Prevent unauthorized Jira submission.
10. Prevent unauthorized data modification.

---

# 64. API and Demo Mode

Demo Mode may use the same APIs as real data where practical.

For example:

```text
GET /api/v1/dashboard
GET /api/v1/failures
GET /api/v1/test-cases/{id}/flakiness
```

may return seeded demo data when Demo Mode is explicitly active.

Demo mode must be clearly distinguishable from production data.

The API must not silently mix demo records with real records.

---

# 65. API and Empty States

Valid empty results must not be treated as errors.

Example:

```text
GET /api/v1/test-runs
```

when no runs exist should return:

```text
{
  "data": [],
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total": 0
  }
}
```

The frontend can then display:

```text
No test runs yet.
Upload a test result to begin.
```

---

# 66. API and Error Recovery

When a processing operation fails:

```text
Original Data
     ↓
Preserved
     ↓
Error State Returned
     ↓
Retry Possible
```

The API must not delete valid existing data merely because a later processing operation failed.

---

# 67. API Documentation

The FastAPI implementation should generate OpenAPI documentation.

The API schemas should be explicit enough that the generated documentation communicates:

* request format;
* response format;
* required fields;
* optional fields;
* enum values;
* error responses.

The generated documentation must remain consistent with this specification.

---

# 68. API Contract Principle

The API should expose **business capabilities**, not database internals.

Good:

```text
POST /api/v1/failures/{failure_id}/analyze
```

Bad:

```text
POST /api/v1/ai_analysis_table
```

Good:

```text
GET /api/v1/test-cases/{test_case_id}/flakiness
```

Bad:

```text
GET /api/v1/flakiness_results?test_case_id=...
```

The API should describe what the application does, not how the database happens to store it.

---

# 69. Canonical API Workflow

The main application workflow through the API is:

```text
UPLOAD
  ↓
POST /test-runs/ingest
  ↓
TEST RUN CREATED
  ↓
GET /test-runs/{id}
  ↓
FAILURES FOUND
  ↓
GET /failures
  ↓
GET /failures/{id}
  ↓
POST /failures/{id}/analyze
  ↓
GET /analysis/{id}
  ↓
USER REVIEWS
  ↓
POST /failures/{id}/review
  ↓
IF GENUINE DEFECT
  ↓
POST /failures/{id}/jira-draft
  ↓
PATCH /jira-drafts/{id}
  ↓
POST /jira-drafts/{id}/approve
  ↓
POST /jira-drafts/{id}/submit
  ↓
JIRA ISSUE
```

For flaky tests:

```text
GET /test-cases/{id}/flakiness
  ↓
Quarantine Recommendation
  ↓
GET /quarantine/recommendations
  ↓
POST /quarantine/{id}
```

---

# 70. API Implementation Rules for Claude

Before implementing an API endpoint, Claude must determine:

1. Which documented feature does the endpoint support?
2. Which workflow does it belong to?
3. Which entities does it read?
4. Which entities does it create or update?
5. What validation is required?
6. What states are allowed?
7. Does it create an external side effect?
8. Does that side effect require human approval?
9. What happens if the operation fails?
10. How is the action traced back to the originating failure or test execution?

Claude must not invent endpoints merely to make the frontend easier to build.

Every endpoint must support an actual documented product capability.

---

# 71. Final API Principle

The TestSentinel AI API exists to expose the product's actual workflows through reliable application boundaries.

The central API relationship is:

```text
USER ACTION
     ↓
API
     ↓
APPLICATION SERVICE
     ↓
DOMAIN LOGIC
     ↓
DATABASE / AI / INTEGRATION
     ↓
VALIDATED RESULT
     ↓
API RESPONSE
     ↓
USER
```

The API must enforce business rules, preserve data integrity, maintain traceability, and prevent the frontend or AI layer from bypassing documented product behavior.

The API should make the TestSentinel AI workflow reliable and explicit:

```text
INGEST
  ↓
NORMALIZE
  ↓
STORE
  ↓
ANALYZE
  ↓
CLASSIFY
  ↓
EXPLAIN
  ↓
RECOMMEND
  ↓
REVIEW
  ↓
ACT
  ↓
TRACK HISTORY
```

The implementation must remain consistent with all preceding project documents.
