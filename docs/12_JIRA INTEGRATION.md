````markdown
# 12 — JIRA INTEGRATION

## 1. Purpose

This document defines how TestSentinel AI integrates with Jira for human-reviewed defect creation.

The Jira integration exists to reduce the manual effort required to create high-quality defect reports from failures that TestSentinel AI has classified as likely genuine functional defects.

The integration must remain human-controlled.

The system must never silently create Jira defects.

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
11. `10_API_SPECIFICATION.md`
12. `11_FRONTEND_UI.md`

---

# 2. Integration Objective

The Jira workflow is:

```text
Test Failure
    ↓
AI Analysis
    ↓
Likely Genuine Functional Defect
    ↓
Jira Draft
    ↓
Human Review / Edit
    ↓
Explicit Approval
    ↓
Jira API
    ↓
Jira Issue Created
    ↓
Issue Reference Stored
````

The integration must preserve the relationship between the Jira issue and the original TestSentinel AI failure.

---

# 3. What Jira Integration Is NOT

The Jira integration must not:

* automatically create a defect for every failed test;
* create Jira issues for flaky tests by default;
* create Jira issues for environment/data failures by default;
* create Jira issues for test-script problems by default;
* bypass human approval;
* invent defect information;
* modify the original test failure;
* become the system of record for the original test execution.

TestSentinel AI remains the system of record for the failure-analysis process.

Jira is an external action and tracking destination.

---

# 4. Supported Jira Workflow

The canonical flow is:

```text
Failure
   ↓
Analysis
   ↓
Classification
   ↓
Jira Draft Generation
   ↓
Draft Review
   ↓
Draft Edit
   ↓
Human Approval
   ↓
Jira Submission
   ↓
Issue Created
```

A user may reject the draft before submission.

A user may also edit the draft before approving it.

---

# 5. Eligibility for Jira Drafting

The primary Jira-drafting workflow is intended for:

```text
GENUINE_FUNCTIONAL_DEFECT
```

A Jira draft should not automatically be generated for:

```text
FLAKY_UNSTABLE_TEST
ENVIRONMENT_DATA_ISSUE
TEST_SCRIPT_ISSUE
```

unless a separately documented product workflow explicitly supports such action.

If the classification is:

```text
NEEDS_HUMAN_REVIEW
```

the system should not automatically generate a genuine-defect Jira draft.

---

# 6. Jira Integration States

The integration itself may have:

```text
CONNECTED
NOT_CONFIGURED
DISCONNECTED
ERROR
```

The application must never display:

```text
CONNECTED
```

unless the connection has been successfully verified.

---

# 7. Jira Configuration

The Jira integration may require:

```text
Jira Base URL
Jira Project
Authentication Configuration
Default Issue Type
Optional Default Labels
Optional Default Priority
```

Credentials and secrets must not be hardcoded.

Secrets must be stored securely according to the deployment configuration.

The frontend must not receive or display raw secrets.

---

# 8. Authentication

The implementation must support the authentication method appropriate to the configured Jira environment.

The exact authentication mechanism may depend on the deployment.

The integration layer should isolate authentication from the rest of the application.

Conceptually:

```text
JiraIntegrationService
        ↓
JiraAuthentication
        ↓
Jira REST API
```

The rest of TestSentinel AI should not contain Jira-specific authentication logic.

---

# 9. Connection Test

The system should provide a way to test Jira connectivity.

Conceptually:

```text
User
  ↓
Test Connection
  ↓
Backend
  ↓
Jira
  ↓
Connection Result
```

Possible outcomes:

```text
Connected
Authentication Failed
Project Not Found
Permission Denied
Jira Unavailable
Configuration Invalid
```

The system must report the actual result.

---

# 10. Jira Project Configuration

The selected Jira project should be validated before issue creation.

The system should verify that:

* the project exists;
* the configured user/token has permission;
* the project supports the configured issue type;
* required Jira fields can be populated.

The application must not assume that every Jira project has the same fields.

---

# 11. Jira Issue Type

The default issue type may be:

```text
Bug
```

However, the implementation should allow the configured Jira project to determine the valid issue type where necessary.

The system must validate the issue type before submission.

---

# 12. Jira Draft Entity

The Jira draft belongs to TestSentinel AI.

The draft should be stored before external submission.

Conceptually:

```text
Failure
   ↓
AIAnalysis
   ↓
JiraDraft
```

This allows the user to review and edit the draft without immediately affecting Jira.

---

# 13. Jira Draft Fields

The draft may contain:

```text
Summary
Description
Test Name
Test Run
Environment
Expected Result
Actual Result
Steps to Reproduce
Error Message
Stack Trace
Relevant Logs
Screenshot References
Failure Evidence
AI Classification
AI Confidence
Historical Context
```

Only information supported by actual evidence should be populated.

---

# 14. Jira Draft Generation

The AI may generate a draft using:

```text
Current Failure
Evidence
Historical Context
AI Classification
AI Explanation
Recommended Action
```

The draft-generation process must remain grounded in the actual failure record.

The AI must not invent information merely to make the Jira ticket look complete.

---

# 15. Missing Jira Information

When required information is unavailable, the draft should explicitly indicate that the information is unavailable.

Example:

```text
Steps to Reproduce:
Not available from the captured test evidence.
```

The system must not fabricate reproduction steps.

Similarly:

```text
Expected Result:
Not explicitly captured in the source evidence.
```

must be preferred over an invented expected result.

---

# 16. Jira Summary

The summary should be concise and descriptive.

Example:

```text
Checkout fails with HTTP 500 during payment processing
```

The summary should be derived from actual failure information.

Avoid:

```text
Critical backend problem discovered
```

when the evidence does not support that wording.

---

# 17. Jira Description

The description should organize the failure information clearly.

A conceptual structure is:

```text
Description

Observed Behavior:
...

Expected Behavior:
...

Environment:
...

Test:
...

Test Run:
...

Failure Evidence:
...

Historical Context:
...

AI Assessment:
...
```

The exact formatting may be refined during implementation.

---

# 18. Reproduction Steps

Reproduction steps must be derived from available evidence.

The system may use:

* captured test steps;
* test metadata;
* automation information;
* relevant execution details.

If reliable steps are unavailable, the system must state that they were not captured.

Never fabricate a sequence of actions and present it as a verified reproduction procedure.

---

# 19. Expected Result

The expected result must come from:

* test assertions;
* captured test metadata;
* documented test information;
* other reliable source evidence.

The AI must not invent expected behavior.

---

# 20. Actual Result

The actual result should be grounded in:

* error message;
* application response;
* assertion output;
* stack trace;
* logs;
* screenshot;
* execution data.

The actual result should reflect what the system observed rather than what the AI assumes.

---

# 21. Evidence References

The Jira draft should retain references to relevant evidence where appropriate.

Examples:

```text
Error Message
Stack Trace
Log Reference
Screenshot Reference
Failure ID
Test Run ID
```

The original evidence remains stored in TestSentinel AI.

Jira should receive the appropriate representation or attachment according to the configured integration.

---

# 22. Screenshot Attachments

If the original failure contains a screenshot and the Jira integration supports attachments, the application may attach it to the Jira issue.

The system must:

* use the actual captured screenshot;
* maintain the source relationship;
* report attachment failures;
* avoid claiming attachment success unless Jira confirms it.

If no screenshot exists, no screenshot should be fabricated.

---

# 23. Log Attachments

Where appropriate, relevant log files may be attached to Jira.

The application should avoid attaching excessively large or irrelevant logs.

The system should preserve the original logs in TestSentinel AI even when a selected portion is sent to Jira.

---

# 24. Stack Trace

The Jira draft may include the relevant stack trace in the description or attachment.

The system should avoid unnecessarily dumping unrelated stack frames.

However, the complete original stack trace must remain available in TestSentinel AI.

---

# 25. Human Review

Before Jira submission, the user must be able to:

```text
View Draft
Edit Draft
Inspect Evidence
Inspect AI Analysis
Inspect Historical Context
Approve
Reject
Return for Investigation
```

The human must remain in control.

---

# 26. Jira Approval Rule

Jira submission must require explicit backend-verifiable human approval.

The backend must enforce:

```text
draft.status = APPROVED
```

or the equivalent documented approval state.

The frontend must not be trusted as the enforcement mechanism.

Example:

```text
Frontend:
"Approved"

Backend:
Verify approval state

Only then:
Submit to Jira
```

---

# 27. Jira Submission

The submission flow is:

```text
Approved Jira Draft
       ↓
Validate Draft
       ↓
Validate Jira Configuration
       ↓
Authenticate
       ↓
Create Jira Issue
       ↓
Attach Supported Evidence
       ↓
Store Jira Reference
       ↓
Update Draft Status
```

---

# 28. Submission Validation

Before calling Jira, the backend should validate:

```text
Draft exists
Draft belongs to correct failure
Draft is approved
Required Jira fields exist
Jira integration is configured
Jira project is valid
Issue type is valid
Authentication is available
```

If validation fails, Jira must not be called.

---

# 29. Jira Issue Creation

After successful creation, the system should store:

```text
Jira Issue Key
Jira Issue ID
Jira Project
Jira URL/reference
Creation Timestamp
Current Integration Status
```

Example:

```text
Jira Issue Created

PROJ-1245
```

---

# 30. Traceability

The following relationship must remain available:

```text
Jira Issue
     ↓
Jira Draft
     ↓
Failure
     ↓
Test Execution
     ↓
Test Run
```

A user should be able to navigate from the Jira record in TestSentinel AI back to the original failure.

---

# 31. Jira Issue Retrieval

Where supported, the application may retrieve basic Jira issue information.

Conceptually:

```text
GET /api/v1/jira-issues/{id}
```

The retrieved information may include:

```text
Issue Key
Status
Summary
Project
URL
Created At
Updated At
```

The integration should not attempt to replicate complete Jira lifecycle management unless explicitly required.

---

# 32. Jira Status Synchronization

Status synchronization may be supported where required.

However, TestSentinel AI is not intended to become a full Jira replacement.

The initial integration should focus on:

```text
Draft
Approval
Creation
Issue Reference
Basic Status
```

Full Jira lifecycle management is out of scope unless separately documented.

---

# 33. Jira Submission Failure

If Jira submission fails:

```text
Jira Draft
    ↓
Submission Attempt
    ↓
Failure
    ↓
FAILED_SUBMISSION
```

The system must preserve:

* Jira draft;
* original failure;
* AI analysis;
* human approval;
* submission error.

The user should be able to retry.

---

# 34. Idempotency

The integration must avoid accidental duplicate Jira issues caused by retries.

Before creating a new Jira issue, the backend should determine whether a Jira issue has already been successfully created for the same approved Jira draft.

If an existing relationship is found, the system should return the existing Jira issue instead of creating an unintended duplicate.

---

# 35. Duplicate Prevention

The system should preserve the relationship:

```text
One approved Jira Draft
        ↓
At most one intended Jira Issue
```

unless the product explicitly supports duplicate issue creation.

Retries after uncertain network failures must be handled carefully.

Implemented behaviour: a failure is treated as uncertain whenever the create
request may have reached Jira - a timeout, a dropped connection or a broken
response after sending. Only a failure to connect at all is treated as
definitely not sent. An uncertain attempt leaves the draft in
`FAILED_SUBMISSION` with `outcome_unconfirmed = true`, and the backend refuses
a retry until the reviewer confirms they checked Jira and found no issue. The
application does not search Jira for the issue itself, because it has no
reliable identifier to search for.

---

# 36. Permission Errors

If the configured Jira account cannot create an issue:

```text
Jira Submission Failed

Reason:
Permission denied for the configured Jira project.
```

The draft must remain preserved.

The system must not silently mark the issue as created.

---

# 37. Invalid Project

If the project is invalid:

```text
Jira Project Not Found
```

The draft remains available.

The user should be able to correct the configuration and retry.

---

# 38. Invalid Issue Type

If the configured issue type is unavailable:

```text
Configured Jira issue type is not available
for this project.
```

The system must not submit the issue using an arbitrary fallback type unless explicitly configured.

Implemented behaviour: both the connection test and every submission read the
project first and compare `JIRA_ISSUE_TYPE` with the issue types the project
offers. A missing type fails with `JIRA_ISSUE_TYPE_UNAVAILABLE`, naming the
available types, and no issue is created.

---

# 39. Jira Unavailable

If Jira is temporarily unavailable:

```text
Jira is currently unavailable.

The Jira draft and approval have been preserved.

Retry when the integration is available.
```

No failure-analysis data should be lost.

---

# 40. Jira Authentication Failure

If authentication fails:

```text
Jira authentication failed.

Check the integration credentials/configuration.
```

The frontend must not display secrets.

The backend logs must not expose authentication tokens.

---

# 41. Secret Handling

Jira credentials must never be:

* hardcoded;
* stored in frontend source code;
* displayed in the UI;
* returned in normal API responses;
* written into ordinary logs.

Use secure environment/configuration mechanisms.

---

# 42. Jira Web URLs

When the Jira issue is created successfully, TestSentinel AI may provide a link/reference to the issue.

Example:

```text
PROJ-1245
[Open in Jira]
```

The application must use the actual Jira URL returned/generated from the configured Jira instance.

It must not construct fake URLs.

---

# 43. Jira API Isolation

Jira API calls must be encapsulated within the Jira integration service.

The architecture should be:

```text
Application Service
       ↓
Jira Integration Service
       ↓
Jira REST API
```

Core failure-analysis logic must not contain direct Jira-specific API calls.

---

# 44. Jira and Demo Mode

Demo Mode must not require a live Jira connection.

A demo may contain seeded Jira draft data.

Example:

```text
Demo Jira Draft
Status: APPROVED
Demo Issue: DEMO-1245
```

However, demo records must be explicitly identified as demo data.

A demo Jira issue must never be presented as a real externally created Jira issue.

---

# 45. Demo Jira Submission

The demo may simulate the Jira submission workflow.

Example:

```text
Approve Draft
      ↓
Demo Submission
      ↓
Demo Jira Issue Created
```

The UI must clearly identify this as demo behavior.

It must not falsely claim that Jira was contacted if no external Jira request occurred.

Implemented behaviour: a demo draft is never sent to a real Jira project, and
no submission is made at all while `DEMO_MODE=true`
(`JIRA_DEMO_SUBMISSION_BLOCKED`). Simulated demo submission is not
implemented.

---

# 46. Jira and AI

The AI may generate:

```text
Summary
Description
Expected Result
Actual Result
Steps to Reproduce
Supporting Context
```

The AI does not control:

```text
Approval
Jira Credentials
Project Permissions
Actual Submission
Issue Creation Confirmation
```

These are application/integration responsibilities.

---

# 47. Jira and Human Feedback

If a user rejects or edits a Jira draft, the system should preserve the interaction.

Example:

```text
AI Draft
    ↓
Human Edited
    ↓
Approved
```

The final submitted Jira issue should reflect the human-approved version.

The original AI-generated draft should remain traceable where required.

---

# 48. Jira Draft Versioning

Where practical, draft edits should be traceable.

Conceptually:

```text
Draft v1 — AI Generated
Draft v2 — Human Edited
Draft v3 — Final Approved
```

The exact implementation may use an audit/history mechanism rather than separate visible records.

The important requirement is that the final human-approved version is distinguishable from the original AI-generated content.

---

# 49. Jira Integration Logging

The system should record integration events such as:

```text
Connection Tested
Authentication Attempted
Draft Submitted
Issue Created
Attachment Uploaded
Submission Failed
Retry Attempted
```

Logs must not contain secrets.

---

# 50. Jira Integration Metrics

The system may track:

```text
Drafts Generated
Drafts Approved
Drafts Rejected
Issues Created
Submission Failures
Average Submission Time
```

These should be derived from actual persisted integration events.

---

# 51. Jira API Error Mapping

The integration layer should convert Jira-specific errors into understandable application-level errors.

For example:

```text
Jira 401
    ↓
AUTHENTICATION_FAILED

Jira 403
    ↓
PERMISSION_DENIED

Jira 404
    ↓
PROJECT_OR_RESOURCE_NOT_FOUND

Jira 429
    ↓
RATE_LIMITED

Jira 5xx
    ↓
JIRA_UNAVAILABLE
```

The exact mapping may be expanded as required.

---

# 52. Retry Policy

Retries should be used carefully.

Suitable cases may include temporary:

```text
Network failure
Jira 5xx
Timeout
Rate limiting where retry-after information is available
```

Retries should not be blindly used for:

```text
Invalid credentials
Permission denied
Invalid project
Invalid issue type
Invalid request
```

The application must avoid creating duplicate issues during retries.

---

# 53. Jira Attachment Failure

If issue creation succeeds but an attachment fails, the final state must reflect the partial result accurately.

Example:

```text
Jira Issue:
Created

Screenshot Attachment:
Failed

Log Attachment:
Created
```

The application must not report:

```text
All evidence attached successfully
```

when that is not true.

---

# 54. Jira Integration and Data Integrity

Jira failure must never delete:

* TestRun;
* TestExecution;
* Failure;
* Evidence;
* AIAnalysis;
* HumanReview;
* JiraDraft.

External integration failure is separate from failure-analysis persistence.

---

# 55. Jira Integration and Out-of-Scope Boundary

The initial Jira integration does not include:

```text
Complete Jira project management
Complete Jira workflow automation
Automatic issue assignment unless explicitly configured
Automatic sprint management
Automatic retest management
Complete Jira lifecycle synchronization
Autonomous defect closure
```

Only documented capabilities should be implemented.

---

# 56. Security Requirements

The Jira integration must:

1. Protect credentials.
2. Validate permissions.
3. Verify configuration.
4. Prevent unauthorized submission.
5. Protect Jira URLs and identifiers where access restrictions apply.
6. Avoid logging secrets.
7. Validate external responses.
8. Handle external failures safely.
9. Prevent unintended duplicate issues.
10. Preserve application data when Jira is unavailable.

---

# 57. API Boundary

The frontend should interact with TestSentinel AI's backend API.

The frontend should not directly call Jira.

Correct:

```text
React
  ↓
FastAPI
  ↓
Jira Integration Service
  ↓
Jira
```

Incorrect:

```text
React
  ↓
Jira API
```

This protects credentials and keeps business rules server-side.

---

# 58. Jira Integration Endpoints

The application may expose conceptually:

```text
GET  /api/v1/integrations
POST /api/v1/integrations/{id}/test

POST /api/v1/failures/{id}/jira-draft
GET  /api/v1/jira-drafts
GET  /api/v1/jira-drafts/{id}
PATCH /api/v1/jira-drafts/{id}

POST /api/v1/jira-drafts/{id}/approve
POST /api/v1/jira-drafts/{id}/reject
POST /api/v1/jira-drafts/{id}/submit
```

Exact endpoint contracts are defined by `10_API_SPECIFICATION.md`.

---

# 59. Jira Workflow State Model

Conceptually:

```text
AI Analysis
    ↓
DRAFT
    ↓
UNDER_REVIEW
    ↓
 ┌───────────────┐
 │               │
 ▼               ▼
REJECTED       APPROVED
                  ↓
              SUBMITTING
                  ↓
          ┌───────┴────────┐
          │                │
          ▼                ▼
       CREATED       FAILED_SUBMISSION
```

A rejected draft must not be submitted.

A failed submission may be retried.

---

# 60. Final Jira Integration Workflow

The canonical workflow is:

```text
                    FAILURE
                       |
                       v
                 AI ANALYSIS
                       |
                       v
          GENUINE FUNCTIONAL DEFECT
                       |
                       v
                JIRA DRAFT
                       |
                       v
                HUMAN REVIEW
                       |
              +--------+--------+
              |                 |
              v                 v
           REJECT            APPROVE
                                |
                                v
                         BACKEND VALIDATION
                                |
                                v
                          JIRA REST API
                                |
                       +--------+--------+
                       |                 |
                       v                 v
                    SUCCESS            FAILURE
                       |                 |
                       v                 v
                 JIRA ISSUE       RETRY / FIX
                       |
                       v
                 TRACEABILITY
```

---

# 61. What Claude Must Not Do

Claude must not:

1. Create Jira issues automatically after AI analysis.
2. Skip human approval.
3. Trust frontend approval without backend verification.
4. Invent Jira issue keys.
5. Invent Jira URLs.
6. Invent Jira statuses.
7. Pretend Jira is connected.
8. Hardcode credentials.
9. Expose credentials to the frontend.
10. Create duplicate Jira issues during retries.
11. Claim evidence was attached when attachment failed.
12. Invent missing defect information.
13. Create defects for every test failure.
14. Treat AI classification as proof of a genuine defect.
15. Replace the original failure with Jira information.
16. Make Jira the source of truth for TestSentinel AI failure history.
17. Implement full Jira lifecycle management unless explicitly required.

---

# 62. Implementation Rules for Claude

Before implementing Jira functionality, Claude must determine:

1. What failure is being acted upon?
2. What AI analysis supports the action?
3. Is the failure eligible for Jira drafting?
4. Does a Jira draft already exist?
5. Has the draft been reviewed?
6. Has explicit human approval been recorded?
7. Is Jira configured?
8. Is the connection valid?
9. Does the configured project support the required issue type?
10. Has an issue already been created for this draft?
11. What happens if the external call fails?
12. How will the Jira issue remain linked to the original failure?

If any required information is missing, the system should fail safely rather than guessing.

---

# 63. Final Principle

Jira is an external action layer for TestSentinel AI.

The fundamental relationship is:

```text
TEST FAILURE
    ↓
AI ANALYSIS
    ↓
EVIDENCE-BACKED DEFECT ASSESSMENT
    ↓
JIRA DRAFT
    ↓
HUMAN APPROVAL
    ↓
JIRA
```

The purpose of the integration is to reduce defect-reporting effort while preserving human control, evidence traceability, and data integrity.

TestSentinel AI must never turn an uncertain AI conclusion into an externally submitted defect without the required human decision.

```
```
