*IMPORTANT IMPLEMENTATION RULE

This document defines the intended frontend behavior and user experience of TestSentinel AI.

Before implementing any frontend screen:
1. Read the relevant requirements, feature specification, user workflow, system architecture, data model, AI architecture, and API specification.
2. Treat this document as the UI/UX source of truth.
3. Do not invent screens, workflows, metrics, states, or actions that are not supported by the project documentation.
4. Do not implement frontend-only business logic that belongs in the backend.
5. Do not fabricate data, AI results, evidence, integration status, or analytics.
6. Preserve the distinction between source evidence, AI inference, and human decisions.
7. When documentation is ambiguous, do not silently invent product behavior. Identify the ambiguity and follow the most authoritative preceding document.

# 11 — FRONTEND UI SPECIFICATION

## 1. Purpose

This document defines the user interface (UI) structure and interaction behavior of TestSentinel AI.

It describes:

- the application navigation;
- major screens;
- page responsibilities;
- information displayed;
- user actions;
- states;
- relationships between screens;
- evidence presentation;
- AI analysis presentation;
- human review interactions;
- dashboard behavior;
- responsive behavior.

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

The frontend must implement the documented workflows.

It must not introduce unrelated product functionality.

---

# 2. Frontend Technology

The management-defined frontend technology is:

```text
React.js
````

The frontend communicates with the backend through the documented API.

The frontend must not directly access PostgreSQL or external AI providers.

Architecture:

```text
React Frontend
      ↓
FastAPI Backend
      ↓
Application Services
      ↓
Database / AI / Integrations
```

---

# 3. Product UI Principle

TestSentinel AI should feel like a professional QA investigation platform.

It must not feel like:

```text
A generic AI chatbot
```

The primary interaction should be:

```text
See Failure
      ↓
Understand Failure
      ↓
Inspect Evidence
      ↓
Understand History
      ↓
Review AI Analysis
      ↓
Take Appropriate Action
```

The interface should prioritize clarity, traceability, and actionable information over decorative UI.

---

# 4. Primary Navigation

The primary navigation should conceptually contain:

```text
Dashboard
Test Runs
Failures
Flaky Tests
Failure Clusters
Suites
Jira Drafts
Analytics
Integrations
Settings
```

Navigation should remain consistent throughout the application.

The current page should be clearly identifiable.

The exact visual arrangement may be implemented as a sidebar, top navigation, or another professional layout, provided all required sections remain easily accessible.

---

# 5. Application Shell

The application should have a consistent shell containing:

```text
┌────────────────────────────────────────────────────┐
│ TestSentinel AI                         User / Menu│
├───────────────┬────────────────────────────────────┤
│               │                                    │
│ Navigation    │          Main Content               │
│               │                                    │
│ Dashboard     │                                    │
│ Test Runs     │                                    │
│ Failures      │                                    │
│ Flaky Tests   │                                    │
│ Clusters      │                                    │
│ Suites        │                                    │
│ Jira Drafts   │                                    │
│ Analytics     │                                    │
│ Integrations  │                                    │
│ Settings      │                                    │
│               │                                    │
└───────────────┴────────────────────────────────────┘
```

The shell should remain visually consistent across all major screens.

---

# 6. Global UI Principles

The UI must:

1. Clearly distinguish evidence from AI inference.
2. Clearly distinguish AI decisions from human decisions.
3. Clearly distinguish real data from demo data.
4. Show processing states.
5. Show meaningful errors.
6. Preserve navigation context.
7. Avoid overwhelming users with unnecessary information.
8. Make important actions obvious.
9. Provide drill-down from summaries to underlying records.
10. Never present unavailable information as if it exists.

---

# 7. Dashboard

## 7.1 Purpose

The Dashboard is the primary entry point.

It should immediately answer:

```text
What happened?
Why does it matter?
What requires attention?
```

---

## 7.2 Dashboard Layout

Conceptually:

```text
┌───────────────────────────────────────────────────────┐
│ TestSentinel AI                                      │
│ Automation Quality Overview                          │
├───────────────────────────────────────────────────────┤
│ Total Runs │ Tests │ Passed │ Failed │ Flaky         │
├───────────────────────────────────────────────────────┤
│                                                       │
│ Failure Distribution         Recent Failure Trend     │
│                                                       │
├───────────────────────────────────────────────────────┤
│ Tests Requiring Attention                            │
│                                                       │
├───────────────────────────────────────────────────────┤
│ Recent Test Runs                                     │
└───────────────────────────────────────────────────────┘
```

---

# 8. Dashboard Metrics

The dashboard should display:

```text
Total Test Runs
Total Tests
Passed Tests
Failed Tests
Skipped Tests
Failure Rate
Pass Rate
Flakiness
Genuine Defects
Environment/Data Issues
Test-Script Issues
Tests Requiring Review
```

Metrics must come from backend data.

The frontend must not invent values.

---

# 9. Failure Distribution

Display the distribution of:

```text
Genuine Functional Defect
Flaky / Unstable Test
Environment / Data Issue
Test-Script Issue
Needs Human Review
```

Selecting a category should navigate to the relevant filtered failure list.

---

# 10. Recent Failure Trend

The dashboard may show a time-based trend for:

```text
Failures
Pass Rate
Flakiness
Genuine Defects
```

The visualization should be useful for identifying changes over time.

Charts must not imply precision that the underlying data does not support.

---

# 11. Tests Requiring Attention

The dashboard should surface actionable items such as:

```text
High/Critical Flakiness
Unreviewed Failures
Likely Genuine Defects
Failed AI Analyses
Pending Jira Drafts
Quarantine Recommendations
```

Each item should provide a navigation path to the underlying resource.

---

# 12. Test Run List

Screen:

```text
Test Runs
```

The page should contain:

```text
Search
Filters
Test Run Table
Pagination
```

Table columns may include:

```text
Run ID
Suite
Framework
Date/Time
Total
Passed
Failed
Skipped
Analysis Status
Health
```

Selecting a row opens the Test Run Detail page.

---

# 13. Test Run Detail

The Test Run Detail page should contain:

```text
Run Summary
Suite
Framework
Environment
Execution Time
Test Counts
Failure Distribution
Test Execution List
Analysis Status
```

The user should be able to navigate from:

```text
Test Run
   ↓
Test Execution
   ↓
Failure
```

---

# 14. Test Run Ingestion UI

The ingestion page should provide:

```text
Upload Test Result
Drag and Drop
File Selection
Optional Metadata
Start Ingestion
```

Example:

```text
┌──────────────────────────────────────┐
│ Upload Test Results                  │
│                                      │
│   Drop file here                     │
│   or                                 │
│   [Choose File]                      │
│                                      │
│ Supported formats: XML, JSON         │
│                                      │
│ [Start Ingestion]                    │
└──────────────────────────────────────┘
```

---

# 15. Ingestion Progress

During processing, display meaningful status:

```text
Uploading
Validating
Detecting Format
Parsing
Normalizing
Persisting
Completed
```

Do not show a generic endless spinner without explaining the current state.

---

# 16. Ingestion Result

After successful ingestion:

```text
Ingestion Completed

Framework: Selenium
Format: JUnit XML
Suite: Checkout Regression

Total Tests: 250
Passed: 214
Failed: 31
Skipped: 5

[View Test Run]
[Analyze Failures]
```

For partial completion:

```text
Ingestion Partially Completed

Parsed: 247
Failed to Parse: 3

[View Details]
```

---

# 17. Failure List

The Failure page is a central operational screen.

Each failure should display:

```text
Test Name
Suite
Framework
Classification
Confidence
Flakiness
Severity/Priority where available
Timestamp
Analysis Status
Recommended Action
Review Status
```

Example:

```text
Checkout_Test
Genuine Functional Defect
Confidence: 96
Action: Review Jira Draft
```

---

# 18. Failure Filters

Filters should support:

```text
Classification
Framework
Suite
Test Name
Date
Confidence
Flakiness
Analysis Status
Review Status
Jira Status
```

Filtering must be performed using backend API parameters where appropriate.

The frontend should not download the entire dataset merely to filter it locally.

---

# 19. Failure Search

Search should support:

```text
Test Name
Error Message
Failure Signature
Run ID
Jira Issue Key
Suite
```

Search results should clearly indicate the type of resource returned.

---

# 20. Failure Detail Page

This is the primary investigation workspace.

Conceptually:

```text
┌──────────────────────────────────────────────────────────┐
│ Failure Header                                          │
│ Test | Suite | Run | Timestamp                          │
├──────────────────────────────────────────────────────────┤
│ Classification                    Confidence             │
├──────────────────────────────────────────────────────────┤
│ AI Summary                                               │
├──────────────────────────────────────────────────────────┤
│ Why This Classification?                                │
├──────────────────────────────────────────────────────────┤
│ Supporting Evidence                                     │
│ Logs | Stack Trace | Screenshot | Metadata               │
├──────────────────────────────────────────────────────────┤
│ Historical Test Behavior                                │
├──────────────────────────────────────────────────────────┤
│ Failure Signature / Related Failures                    │
├──────────────────────────────────────────────────────────┤
│ Recommended Action                                      │
├──────────────────────────────────────────────────────────┤
│ Human Review                                             │
├──────────────────────────────────────────────────────────┤
│ Actions                                                  │
└──────────────────────────────────────────────────────────┘
```

The page should allow the user to investigate without navigating away unnecessarily.

---

# 21. Failure Classification Card

The classification should be visually prominent.

Example:

```text
GENUINE FUNCTIONAL DEFECT

Confidence: 96 / 100

Evidence-backed AI classification
```

The UI must not imply that confidence means certainty.

For low confidence:

```text
NEEDS HUMAN REVIEW

Confidence: Low

Insufficient evidence to determine the likely cause.
```

---

# 22. AI Summary

The AI summary should be concise.

It should answer:

```text
What likely happened?
```

Avoid displaying long AI-generated paragraphs when a short explanation communicates the result effectively.

---

# 23. AI Explanation

The explanation section should answer:

```text
Why did the AI classify it this way?
```

Example:

```text
The checkout request returned an application-level HTTP 500.
The same test has historically passed in the same environment,
making an application defect more likely than an environment failure.
```

---

# 24. Evidence vs Inference

The UI must make the distinction visually obvious.

Example:

```text
DIRECT EVIDENCE

HTTP 500 returned by checkout endpoint.

AI INFERENCE

The current failure is more consistent with an
application defect than an environment failure.
```

Evidence and AI inference should never appear as one indistinguishable block.

---

# 25. Evidence Explorer

The Evidence Explorer should support:

```text
Error Message
Logs
Stack Trace
Screenshots
HTTP Response
Assertions
Metadata
Historical Results
Failure Signatures
Related Failures
```

Use appropriate presentation for each type.

---

# 26. Log Viewer

Logs should be displayed in a readable format.

Features may include:

```text
Timestamp
Log Level
Message
Search
Expand/Collapse
```

Large logs may use virtualization or pagination.

The UI must preserve the original log content.

---

# 27. Stack Trace Viewer

Display:

```text
Exception Type
Exception Message
Stack Frames
Relevant Application Frames
```

Where source information is available, it may be displayed.

The UI should make long stack traces navigable.

---

# 28. Screenshot Viewer

If screenshots exist:

```text
[Screenshot]
```

The user should be able to inspect the actual artifact.

If unavailable:

```text
Screenshot unavailable
```

Do not generate or display a fake placeholder as though it were an actual screenshot.

---

# 29. Historical Test Timeline

Display chronological execution behavior.

Example:

```text
Run 101   ✓ PASS
Run 102   ✓ PASS
Run 103   ✕ FAIL
Run 104   ✓ PASS
Run 105   ✕ FAIL
Run 106   ✓ PASS
```

Selecting an execution should open its details.

This is one of the primary interfaces for understanding flakiness.

---

# 30. Flakiness Page

The Flaky Tests page should display:

```text
Test Name
Total Executions
Passed
Failed
Failure Rate
Flakiness Score
Flakiness Level
Recent Flakiness
Trend
Recommendation
```

Example:

```text
Payment_UI_Test

Runs: 50
Pass: 38
Fail: 12

Failure Rate: 24%
Flakiness: 48.98%
Level: HIGH

Trend: WORSENING

Recommendation:
Quarantine / Review
```

All numerical values must come from the backend.

---

# 31. Flakiness Detail

The detail page should include:

```text
Flakiness Summary
Historical Execution Sequence
Recent Window
Long-Term Window
Failure Signatures
Environment Correlation
Test Data Correlation where available
AI Failure Analysis
Recommendation
Quarantine Review
```

The user should be able to understand why the test was considered unstable.

---

# 32. Quarantine Review UI

When a quarantine recommendation exists:

```text
QUARANTINE / REVIEW RECOMMENDED

Reason:
High historical instability

Flakiness:
68%

Evidence:
Repeated PASS/FAIL transitions

[Accept]
[Reject]
[Mark Reviewed]
```

The UI must make clear that this is a recommendation.

It must not imply that the test has already been disabled.

---

# 33. Failure Signature Page

Display:

```text
Failure Signature
Representative Error
Exception Type
HTTP Status
Endpoint
Application Component
Occurrences
Affected Tests
Affected Suites
```

Users should be able to navigate to the failures associated with the signature.

---

# 34. Failure Cluster Page

Display:

```text
Cluster Name
Representative Failure
Occurrence Count
Affected Tests
Affected Suites
Common Evidence
Similarity
Related Failures
```

Use wording such as:

```text
Potential Common Failure Pattern
```

Do not display:

```text
Confirmed Root Cause
```

unless supported by evidence and explicitly represented as such.

---

# 35. Test Detail Page

The Test Detail page should include:

```text
Test Information
Suite
Framework
Execution History
Pass/Fail Pattern
Failure Rate
Flakiness
Failure History
Failure Signatures
AI Classifications
Human Feedback
Quarantine Status
Related Jira Issues
```

This page should provide a longitudinal view of one automated test.

---

# 36. Suite Detail Page

The Suite Detail page should include:

```text
Suite Information
Total Tests
Pass Rate
Failure Rate
Flakiness
Genuine Defects
Environment/Data Issues
Test-Script Issues
Tests Requiring Review
Failure Trends
Recurring Failure Patterns
```

Users should be able to drill down to individual tests.

---

# 37. Jira Drafts Page

The Jira Drafts page should display:

```text
Draft ID
Failure
Test
Classification
Status
Created At
Jira Issue Key where available
```

Possible statuses:

```text
Draft
Under Review
Edited
Approved
Rejected
Submitted
Failed Submission
```

---

# 38. Jira Draft Review

The Jira draft review page should contain:

```text
AI-generated Draft
Evidence
AI Classification
Confidence
Historical Context
Editable Fields
Approval Controls
```

The user should be able to edit supported fields before approval.

---

# 39. Jira Approval UI

Before submission:

```text
This Jira defect was generated from the failure analysis.

Please review the information before submission.

[Approve]
[Reject]
[Edit]
```

After approval:

```text
Approved

[Submit to Jira]
```

The frontend must not directly submit to Jira without the backend verifying approval.

---

# 40. Jira Submission Result

On success:

```text
Jira Issue Created

PROJ-1245

[Open Jira Issue]
```

On failure:

```text
Jira submission failed.

The defect draft and failure analysis have been preserved.

[Retry]
```

---

# 41. Human Review UI

The user should be able to indicate:

```text
Correct
Incorrect
Needs Review
```

For an override:

```text
AI Classification:
Environment / Data Issue

Your Classification:
[ Test-Script Issue ]

Reason:
[ optional ]
```

The final human decision must remain visibly distinct from the AI decision.

---

# 42. Analytics Page

Analytics should provide deeper views into:

```text
Failure Trends
Flakiness Trends
Classification Distribution
Suite Health
Failure Signatures
Failure Clusters
AI/Human Agreement
Jira Draft Activity
```

Analytics must derive from actual stored data.

---

# 43. Search and Navigation

Search should provide fast navigation between:

```text
Tests
Runs
Failures
Signatures
Clusters
Jira Issues
```

Selecting a result should take the user directly to the relevant detail view.

---

# 44. Integration Page

The Integrations page should display:

```text
Jira
Jenkins
Azure DevOps
```

Each integration should show:

```text
Connected
Not Configured
Disconnected
Error
```

Example:

```text
Jira
Connected

Jenkins
Not Configured

Azure DevOps
Not Configured
```

The UI must never display a false connected state.

---

# 45. Settings Page

Settings may contain:

```text
AI Provider Configuration
Analysis Settings
Flakiness Configuration
Integration Configuration
Application Preferences
```

Sensitive credentials must not be displayed in plain text.

Administrative settings should be protected appropriately.

---

# 46. Demo Mode UI

Demo Mode must be clearly visible.

Example:

```text
DEMO MODE
```

The application should make it obvious that displayed data is seeded demonstration data.

The user should be able to demonstrate the complete workflow:

```text
Demo Run
  ↓
Failures
  ↓
AI Analysis
  ↓
Evidence
  ↓
Jira Draft
  ↓
Flaky Test
  ↓
Historical Pattern
  ↓
Quarantine Recommendation
  ↓
Failure Cluster
```

The demo must use functional application workflows rather than static screenshots.

---

# 47. Empty States

Every major page must have a useful empty state.

Examples:

### No Test Runs

```text
No test runs yet.

Upload a supported test result to begin.

[Upload Test Result]
```

### No Failures

```text
No failures found for this selection.
```

### No Flaky Tests

```text
No tests currently meet the configured flakiness attention threshold.
```

### No Jira Drafts

```text
No Jira drafts available.
```

---

# 48. Loading States

The UI must display meaningful loading states for:

```text
Dashboard Loading
Test Run Loading
Ingestion
Parsing
AI Analysis
Historical Retrieval
Flakiness Calculation
Jira Operations
Analytics
Search
```

Loading states should identify the operation where practical.

Example:

```text
Analyzing failure...

Collecting evidence
Retrieving historical context
Running AI analysis
Validating result
```

---

# 49. Error States

Errors should be understandable.

Example:

```text
AI analysis could not be completed.

Your test failure and evidence are preserved.

[Retry Analysis]
```

Another:

```text
Jira is not configured.

Configure Jira before submitting a defect.

[Configure Integration]
```

Avoid generic:

```text
Something went wrong.
```

when a useful explanation is available.

---

# 50. Partial Data States

The UI must handle incomplete evidence.

Example:

```text
Evidence Available:
Logs ✓
Stack Trace ✓
Screenshot —
Environment —
```

Use clear labels:

```text
Unavailable
Not Provided
Not Analyzed
```

rather than implying missing data was analyzed.

---

# 51. Confidence UI

Confidence should be displayed clearly but responsibly.

Example:

```text
Confidence
91 / 100
High
```

The interface should include subtle context that confidence represents an AI assessment, not certainty.

For low confidence:

```text
Low Confidence

Additional evidence or human review is recommended.
```

---

# 52. Recommended Action UI

Recommendations should be clearly separated from completed actions.

Example:

```text
Recommended Action

Review Jira Draft
```

not:

```text
Jira Issue Created
```

unless the issue was actually created.

Likewise:

```text
Quarantine / Review Recommended
```

must not become:

```text
Test Quarantined
```

unless the actual human-approved action occurred.

---

# 53. AI vs Human State

Where a human has reviewed an analysis, show both:

```text
AI Decision
    Flaky / Unstable Test

Human Decision
    Test-Script Issue
```

The user should understand that the final classification changed through human review.

---

# 54. Status Badges

The UI should use consistent status indicators across the application.

Examples:

```text
PASS
FAIL
SKIPPED
PENDING
RUNNING
COMPLETED
FAILED
REVIEW REQUIRED
APPROVED
REJECTED
CONNECTED
NOT CONFIGURED
```

Status terminology should remain consistent across pages.

---

# 55. Visual Hierarchy

The UI should prioritize information in this order:

```text
1. Current Problem / Failure
2. Classification
3. Confidence
4. Explanation
5. Evidence
6. Historical Context
7. Recommended Action
8. Human Decision
9. Supporting Details
```

The most important information should not be buried below decorative charts.

---

# 56. Professional QA-Oriented Design

The product should visually communicate:

* trust;
* reliability;
* evidence;
* engineering quality;
* actionable intelligence.

Avoid making the interface look like a consumer chatbot.

Avoid excessive animations.

Avoid decorative AI effects that distract from the actual failure-analysis workflow.

---

# 57. Responsive Design

The application should support:

```text
Desktop
Laptop
Tablet
```

The primary target is desktop because TestSentinel AI is a QA engineering platform.

Tables and investigation screens should remain usable on smaller screens through:

* horizontal scrolling;
* responsive layouts;
* collapsible sections;
* adaptive cards.

---

# 58. Accessibility

The frontend should support:

* keyboard navigation;
* readable contrast;
* semantic controls;
* accessible labels;
* visible focus states;
* alternative text for meaningful images;
* accessible tables and status indicators.

Color must not be the only way to communicate PASS/FAIL or status.

---

# 59. Frontend Data Rules

The frontend must never:

* fabricate metrics;
* calculate authoritative flakiness independently;
* invent AI classification;
* fabricate evidence;
* assume Jira is connected;
* claim an action succeeded without backend confirmation.

The backend API is the source of truth.

---

# 60. Frontend and Demo Data

Demo data should be clearly marked.

Example:

```text
DEMO MODE
```

The UI must not present seeded demo metrics as live production metrics.

---

# 61. Navigation Flow

The canonical navigation flow is:

```text
Dashboard
    ↓
Test Runs
    ↓
Run Detail
    ↓
Failure
    ↓
Failure Detail
    ↓
Evidence
    ↓
Historical Test
    ↓
AI Analysis
    ↓
Recommended Action
    ↓
Human Review
    ↓
Jira / Quarantine / Investigation
```

Alternative entry points such as Flaky Tests or Failure Clusters should still connect back to the same underlying entities.

---

# 62. URL / Route Structure

The frontend should use predictable routes conceptually such as:

```text
/
 /dashboard
 /test-runs
 /test-runs/:id
 /test-cases
 /test-cases/:id
 /failures
 /failures/:id
 /flaky-tests
 /failure-signatures
 /failure-signatures/:id
 /failure-clusters
 /failure-clusters/:id
 /suites
 /suites/:id
 /jira-drafts
 /jira-drafts/:id
 /analytics
 /integrations
 /settings
```

Exact route naming may be adjusted during implementation but should remain intuitive and consistent.

---

# 63. Frontend Component Structure

The UI should use reusable components for recurring patterns such as:

```text
MetricCard
StatusBadge
ClassificationBadge
ConfidenceIndicator
EvidencePanel
LogViewer
StackTraceViewer
ExecutionTimeline
FailureTable
TestRunTable
FilterBar
SearchBar
EmptyState
LoadingState
ErrorState
ReviewPanel
JiraDraftPanel
```

Components should be reusable rather than duplicated across pages.

---

# 64. Frontend State Management

Frontend state should distinguish between:

```text
Server State
UI State
Form State
```

Server data should come from the API.

The frontend should avoid maintaining independent copies of authoritative application state that can become inconsistent.

---

# 65. Frontend API Integration

API communication should be centralized through a reusable client/service layer.

Avoid scattering raw HTTP calls throughout UI components.

Conceptually:

```text
React Component
      ↓
Frontend API Service
      ↓
FastAPI
```

---

# 66. Action Confirmation

Actions with meaningful consequences should use appropriate confirmation.

Examples:

```text
Submit Jira Issue
Accept Quarantine Recommendation
Reject Jira Draft
Override AI Classification
```

The UI should clearly explain what will happen.

---

# 67. No False Success

A frontend action should show success only after the backend confirms success.

Example:

```text
[Submit to Jira]
        ↓
Backend request
        ↓
Jira confirms creation
        ↓
"Jira Issue Created"
```

The frontend must not show success simply because the button was clicked.

---

# 68. Frontend Error Recovery

For recoverable errors, provide a next action.

Examples:

```text
AI Analysis Failed
[Retry]

Jira Submission Failed
[Retry]

Integration Not Configured
[Configure]

Invalid Upload
[Choose Another File]
```

---

# 69. Frontend and Traceability

Where AI conclusions are displayed, the user should be able to navigate to their supporting evidence.

Example:

```text
AI Classification
      ↓
Supporting Evidence
      ↓
Evidence Detail
      ↓
Original Test Execution
```

Traceability must be visible in the interface.

---

# 70. Frontend Implementation Rules for Claude

Before implementing a screen, Claude must determine:

1. Which documented feature does the screen represent?
2. Which user workflow does it implement?
3. Which API endpoints supply its data?
4. Which entities are displayed?
5. Which actions are available?
6. Which actions require backend approval?
7. What are the loading states?
8. What are the empty states?
9. What are the error states?
10. How does the user navigate to underlying evidence?
11. Is the displayed information real, derived, AI-generated, or demo data?

Claude must not create UI screens merely because they look useful.

Every screen must support a documented product capability.

---

# 71. Final Frontend Principle

TestSentinel AI's frontend should make the QA investigation process obvious:

```text
SEE
 ↓
UNDERSTAND
 ↓
VERIFY
 ↓
DECIDE
 ↓
ACT
```

The interface should transform complex automated test failures into an understandable investigation experience.

The primary screen should not ask:

```text
"What would you like to ask the AI?"
```

The primary experience should instead show:

```text
"What failed?"
"Why did it likely fail?"
"What evidence supports this?"
"What happened historically?"
"What should QA review next?"
```

The frontend is successful when a QA engineer can move from:

```text
Raw Test Failure
```

to:

```text
Evidence-backed Understanding
```

and then to:

```text
Human-controlled Action
```

without losing traceability or context.
