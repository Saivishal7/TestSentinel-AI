
# 06 — DATA MODEL

## 1. Purpose

This document defines the canonical data model for TestSentinel AI.

It describes:

- the major entities in the system;
- the information stored for each entity;
- relationships between entities;
- entity lifecycle and status;
- required and optional information;
- evidence relationships;
- AI analysis history;
- human review and feedback;
- Jira relationships;
- historical test information;
- data integrity rules.

This document must be read together with:

1. `00_PROJECT_CONTEXT.md`
2. `01_PROBLEM_STATEMENT.md`
3. `02_REQUIREMENTS.md`
4. `03_FEATURE_SPECIFICATION.md`
5. `04_USER_WORKFLOWS.md`
6. `05_SYSTEM_ARCHITECTURE.md`

The data model must support the documented product behavior.

Do not introduce entities that do not serve a documented product requirement or workflow.

---

# 2. Data Model Objective

The data model must allow TestSentinel AI to answer:

```text
What test ran?
        ↓
When did it run?
        ↓
What was the result?
        ↓
Why did it fail?
        ↓
What evidence was available?
        ↓
What happened historically?
        ↓
What did the AI conclude?
        ↓
How confident was the AI?
        ↓
What did the AI recommend?
        ↓
What did the human decide?
        ↓
What action was taken?
        ↓
What happened afterward?
````

The model must preserve the complete relationship between the original test execution, its failure, evidence, analysis, human decision, and resulting action.

---

# 3. Core Data Hierarchy

The conceptual hierarchy is:

```text
Test Run
   │
   ├── Test Executions
   │       │
   │       └── Failure
   │              │
   │              ├── Evidence
   │              │
   │              ├── AI Analyses
   │              │
   │              ├── Failure Signature
   │              │
   │              ├── Failure Cluster
   │              │
   │              ├── Human Reviews
   │              │
   │              ├── Recommendations
   │              │
   │              └── Jira Draft / Jira Issue
   │
   └── Run-level metadata
```

Historical intelligence is derived from relationships between executions of the same test and related failures.

---

# 4. Core Entities

The primary entities are:

```text
1. TestRun
2. TestCase
3. TestExecution
4. Failure
5. Evidence
6. FailureSignature
7. FailureCluster
8. AIAnalysis
9. Recommendation
10. HumanReview
11. HumanFeedback
12. QuarantineReview
13. JiraDraft
14. JiraIssue
15. Environment
16. TestSuite
17. Integration
18. AnalysisVersion / AnalysisHistory
```

Not every implementation needs a separate physical database table for every conceptual entity.

The implementation may combine entities where appropriate, provided that the logical relationships and data requirements defined here are preserved.

---

# 5. Entity: TestRun

## 5.1 Purpose

Represents one imported or ingested automated test execution run.

A TestRun is the top-level container for a group of test executions.

Examples:

```text
Run 101
Checkout Regression Suite
Selenium
2026-08-20
```

---

## 5.2 TestRun Information

A TestRun should conceptually contain:

```text
id
external_run_id
name
suite_id
framework
source_format
status
started_at
completed_at
duration
total_tests
passed_tests
failed_tests
skipped_tests
analysis_status
environment_id
source_file_reference
created_at
updated_at
```

Fields may be optional when the source format does not provide them.

---

## 5.3 TestRun Status

Possible conceptual states include:

```text
INGESTED
PARSING
PARSED
ANALYSIS_PENDING
ANALYZING
COMPLETED
PARTIALLY_ANALYZED
FAILED
```

The exact state machine may be refined in the implementation documentation.

The system must not claim that a run was successfully analyzed when analysis has not completed.

---

# 6. Entity: TestSuite

## 6.1 Purpose

Represents a logical collection of automated tests.

Examples:

```text
Checkout Regression Suite
Payment API Suite
Login UI Suite
```

---

## 6.2 TestSuite Information

Conceptually:

```text
id
name
description
framework
owner
environment_id
created_at
updated_at
```

A suite may contain many TestCases.

A TestCase should not be duplicated merely because it appears in multiple TestRuns.

---

# 7. Entity: TestCase

## 7.1 Purpose

Represents the logical automated test itself.

A TestCase is different from a TestExecution.

Example:

```text
TestCase:
Checkout_Payment_ValidCard
```

The same TestCase may execute many times.

---

## 7.2 TestCase Information

Conceptually:

```text
id
stable_test_identifier
name
suite_id
framework
test_path
test_class
test_method
automation_type
description
created_at
updated_at
```

Not every field will exist for every framework.

---

## 7.3 Test Identity

The system must maintain a stable way to recognize the same logical test across multiple executions.

The stable identity should preferably use source/framework information and other reliable identifiers.

The system must avoid creating a completely new TestCase record every time the same test appears in a new TestRun.

---

# 8. Entity: TestExecution

## 8.1 Purpose

Represents one execution of one TestCase within one TestRun.

This is the primary historical unit.

Example:

```text
TestCase:
Checkout_Payment_ValidCard

Execution:
Run 101
Status: PASS
```

The same TestCase may have:

```text
Run 101 → PASS
Run 102 → PASS
Run 103 → FAIL
Run 104 → PASS
```

These are separate TestExecution records associated with the same TestCase.

---

## 8.2 TestExecution Information

Conceptually:

```text
id
test_run_id
test_case_id
status
started_at
completed_at
duration
error_message
stack_trace
stdout
stderr
execution_metadata
environment_id
created_at
```

Possible execution statuses:

```text
PASS
FAIL
SKIPPED
BLOCKED
ERROR
UNKNOWN
```

The exact supported statuses may depend on source format.

---

# 9. Entity: Failure

## 9.1 Purpose

Represents the failure information associated with a failed TestExecution.

A Failure must always maintain a relationship to its originating TestExecution.

Conceptually:

```text
TestExecution
      ↓
   Failure
```

There should not be an orphan failure that cannot be traced back to a test execution.

---

## 9.2 Failure Information

Conceptually:

```text
id
test_execution_id
failure_type
raw_error_message
normalized_error_message
exception_type
stack_trace
failure_timestamp
failure_status
analysis_status
severity
created_at
updated_at
```

`failure_type` should represent the system's classification only after analysis.

Before analysis, the failure may have:

```text
UNCLASSIFIED
```

---

# 10. Failure Classification

The system must support these four primary classifications:

```text
GENUINE_FUNCTIONAL_DEFECT

FLAKY_UNSTABLE_TEST

ENVIRONMENT_DATA_ISSUE

TEST_SCRIPT_ISSUE
```

The system must also support:

```text
NEEDS_HUMAN_REVIEW
```

when evidence is insufficient.

These should be implemented as controlled values rather than arbitrary free-text strings.

The exact display labels may be:

```text
Genuine Functional Defect
Flaky / Unstable Test
Environment / Data Issue
Test-Script Issue
Needs Human Review
```

---

# 11. Entity: Evidence

## 11.1 Purpose

Represents evidence associated with a TestExecution or Failure.

Evidence is one of the most important data concepts in TestSentinel AI.

The system must distinguish actual evidence from AI-generated interpretation.

---

## 11.2 Evidence Types

Supported conceptual evidence types include:

```text
ERROR_MESSAGE
LOG
STACK_TRACE
SCREENSHOT
TEST_METADATA
ENVIRONMENT_METADATA
HTTP_RESPONSE
ASSERTION_RESULT
LOCATOR_ERROR
TIMEOUT
EXECUTION_METADATA
HISTORICAL_RESULT
OTHER
```

---

## 11.3 Evidence Information

Conceptually:

```text
id
failure_id
test_execution_id
type
source
content
file_reference
metadata
timestamp
created_at
```

For large artifacts such as screenshots or log files, the database may store a reference rather than the complete binary content.

---

## 11.4 Evidence Rules

Evidence must be:

* traceable to its source;
* preserved;
* distinguishable from AI inference;
* available for human inspection where appropriate.

The system must never fabricate evidence.

If evidence is unavailable:

```text
available = false
```

or an equivalent representation should be used.

The system must not replace missing evidence with generated content and label it as real evidence.

---

# 12. Entity: Environment

## 12.1 Purpose

Represents the environment in which a TestExecution occurred.

Examples:

```text
QA
UAT
Staging
Browser: Chrome
OS: Windows
API environment: QA
```

---

## 12.2 Environment Information

Conceptually:

```text
id
name
environment_type
browser
browser_version
os
os_version
application_version
build_version
configuration_metadata
created_at
updated_at
```

Only information actually provided by the test source or configured environment should be stored as factual execution metadata.

---

# 13. Entity: FailureSignature

## 13.1 Purpose

Represents a normalized representation of a recurring failure pattern.

A signature helps the system identify similar failures across executions.

---

## 13.2 Signature Information

Conceptually:

```text
id
signature_key
exception_type
normalized_error_pattern
http_status
endpoint
application_component
locator
assertion_pattern
timeout_pattern
environment_indicators
created_at
updated_at
```

A Failure may reference a FailureSignature.

Multiple Failures may share the same FailureSignature.

---

## 13.3 Important Rule

A FailureSignature represents a normalized similarity pattern.

It does NOT automatically represent:

```text
confirmed root cause
```

The system must preserve this distinction.

---

# 14. Entity: FailureCluster

## 14.1 Purpose

Represents a group of failures that appear similar.

A cluster is useful for identifying common failure patterns and reducing repetitive investigation.

---

## 14.2 FailureCluster Information

Conceptually:

```text
id
name
description
representative_signature_id
similarity_score
occurrence_count
affected_test_count
affected_suite_count
status
created_at
updated_at
```

A cluster may contain multiple Failure records.

---

## 14.3 Cluster Rule

A cluster means:

```text
Potential Common Failure Pattern
```

It does not automatically mean:

```text
Confirmed Common Root Cause
```

Root cause must remain an evidence-supported inference.

---

# 15. Entity: AIAnalysis

## 15.1 Purpose

Represents one AI analysis performed on a Failure.

A Failure may have multiple AI analyses over time.

Example:

```text
Failure
   ├── Analysis v1
   ├── Analysis v2
   └── Analysis v3
```

---

## 15.2 AIAnalysis Information

Conceptually:

```text
id
failure_id
analysis_version
model_provider
model_name
prompt_version
classification
confidence
summary
explanation
recommended_action
missing_evidence
historical_context_summary
input_evidence_references
status
created_at
completed_at
```

The exact provider/model fields depend on the AI architecture.

---

# 16. AI Analysis Status

Possible conceptual states:

```text
PENDING
RUNNING
COMPLETED
FAILED
INVALID_OUTPUT
CANCELLED
```

The system must not treat failed AI analysis as a completed classification.

---

# 17. AI Analysis Versioning

AI analysis must be versioned.

If a failure is analyzed again:

```text
Analysis v1
```

must not simply be overwritten by:

```text
Analysis v2
```

Instead:

```text
Failure
 ├── Analysis v1
 └── Analysis v2
```

This preserves historical traceability.

The latest analysis may be marked as current.

---

# 18. AI Confidence

Confidence belongs to the AIAnalysis record.

Conceptually:

```text
classification
confidence
explanation
supporting_evidence
```

must remain associated.

Confidence is not proof of correctness.

A high confidence score must not prevent human review when human review is required.

Conversely, a low confidence score does not by itself force
`NEEDS_HUMAN_REVIEW`. Confidence and human-review status are separate
concepts.

The stored record holds both a score and a level:

```text
confidence_score  integer, 0-100
confidence_level  LOW = 0-39, MEDIUM = 40-69, HIGH = 70-100
```

The two must always agree; the application derives the level from the score.
The score itself is derived by deterministic application logic from the
evidence findings the AI declares, not emitted by the model.

The confidence-generation methodology and its rubric are defined in:

```text
07_AI_ARCHITECTURE.md   sections 27 and 28
```

and must not be reinvented here.

---

# 19. AI Explanation

The stored AI explanation should describe the evidence-backed rationale for the classification.

The system must not store or expose private chain-of-thought as a product requirement.

The product should store/display:

```text
Explanation / Rationale
```

and:

```text
Supporting Evidence
```

rather than relying on unrestricted internal reasoning output.

---

# 20. Entity: Recommendation

## 20.1 Purpose

Represents an action recommended by TestSentinel AI.

---

## 20.2 Recommendation Information

Conceptually:

```text
id
failure_id
analysis_id
type
title
description
priority
status
created_at
updated_at
```

Possible recommendation types:

```text
REVIEW_JIRA_DRAFT
QUARANTINE_REVIEW
INVESTIGATE_ENVIRONMENT
INVESTIGATE_TEST_DATA
REVIEW_TEST_SCRIPT
COLLECT_ADDITIONAL_EVIDENCE
HUMAN_INVESTIGATION
```

A recommendation is not the same as a completed action.

---

# 21. Entity: HumanReview

## 21.1 Purpose

Represents a human decision regarding an AI analysis or recommendation.

---

## 21.2 HumanReview Information

Conceptually:

```text
id
failure_id
analysis_id
reviewer_id
decision
final_classification
notes
created_at
updated_at
```

Possible decisions:

```text
ACCEPT
OVERRIDE
REJECT
NEEDS_MORE_INVESTIGATION
```

The exact values may be refined by the workflow implementation.

---

# 22. Human Decision Rule

The system must preserve both:

```text
AI Decision
```

and:

```text
Human Decision
```

Example:

```text
AI Classification:
Environment / Data Issue

AI Confidence:
82

Human Decision:
Test-Script Issue
```

The AI result must remain historically visible.

The human decision becomes the final reviewed decision where applicable.

---

# 23. Entity: HumanFeedback

## 23.1 Purpose

Represents feedback about whether an AI classification was correct.

---

## 23.2 Feedback Information

Conceptually:

```text
id
analysis_id
failure_id
reviewer_id
feedback_type
correct_classification
comment
created_at
```

Possible feedback:

```text
CORRECT
INCORRECT
NEEDS_REVIEW
```

Human feedback should be stored as historical information.

It may later be used for analytics and AI-quality evaluation.

---

# 24. Entity: QuarantineReview

## 24.1 Purpose

Represents the human review process associated with a flaky-test quarantine recommendation.

---

## 24.2 Information

Conceptually:

```text
id
test_case_id
triggering_failure_id
recommendation_id
status
reason
flakiness_value
reviewer_id
review_notes
created_at
updated_at
```

Possible statuses:

```text
RECOMMENDED
ACCEPTED
REJECTED
REVIEWED
```

---

# 25. Important Quarantine Rule

TestSentinel AI does not automatically modify test code or permanently disable tests.

A quarantine recommendation is an actionable recommendation requiring human review.

The data model must therefore distinguish:

```text
Quarantine Recommended
```

from:

```text
Quarantine Accepted
```

and:

```text
Test Actually Disabled
```

The latter should not be assumed to occur automatically.

---

# 26. Entity: JiraDraft

## 26.1 Purpose

Represents an AI-generated Jira defect draft associated with a failure.

---

## 26.2 JiraDraft Information

Conceptually:

```text
id
failure_id
analysis_id
title
summary
description
environment
test_name
test_run_id
expected_result
actual_result
steps_to_reproduce
error_message
stack_trace
logs_reference
screenshot_references
evidence_references
classification
confidence
status
created_at
updated_at
```

---

# 27. JiraDraft Status

Possible states:

```text
DRAFT
UNDER_REVIEW
EDITED
APPROVED
REJECTED
SUBMITTED
FAILED_SUBMISSION
```

A draft must not automatically become a Jira issue.

---

# 28. Entity: JiraIssue

## 28.1 Purpose

Represents the external Jira issue created from an approved JiraDraft.

---

## 28.2 JiraIssue Information

Conceptually:

```text
id
jira_draft_id
failure_id
external_issue_key
external_issue_id
jira_project
jira_url_reference
status
created_at
updated_at
```

The exact external fields depend on Jira integration.

---

# 29. Jira Relationship

The relationship must remain traceable:

```text
TestExecution
      ↓
Failure
      ↓
AIAnalysis
      ↓
JiraDraft
      ↓
HumanApproval
      ↓
JiraIssue
```

The system should be able to navigate backward from a Jira issue to the original failure.

---

# 30. Entity: Integration

## 30.1 Purpose

Represents the configuration/state of external integrations.

Examples:

```text
Jira
Jenkins
Azure DevOps
```

---

## 30.2 Integration Information

Conceptually:

```text
id
type
name
status
configuration_metadata
last_connection_test
created_at
updated_at
```

Secrets must not be stored as plain application data.

---

# 31. Integration Status

Possible conceptual states:

```text
CONNECTED
NOT_CONFIGURED
DISCONNECTED
ERROR
```

The UI must never represent an integration as connected unless the system has verified the connection.

---

# 32. Entity Relationships

The primary relationships are:

```text
TestSuite
   │
   └────< TestCase
              │
              └────< TestExecution >──── TestRun
                            │
                            └──── Failure
                                   │
              ┌────────────────────┼─────────────────────┐
              │                    │                     │
              ▼                    ▼                     ▼
           Evidence           AIAnalysis          FailureSignature
                                   │                     │
                                   ▼                     ▼
                            Recommendation        FailureCluster
                                   │
                      ┌────────────┼─────────────┐
                      │            │             │
                      ▼            ▼             ▼
                HumanReview   JiraDraft   QuarantineReview
                                   │
                                   ▼
                               JiraIssue
```

Historical intelligence is derived primarily from multiple TestExecution records associated with the same TestCase.

---

# 33. Historical Test Model

Historical analysis must be based on execution history.

Example:

```text
TestCase: Payment_UI_Test

Run 101 → PASS
Run 102 → PASS
Run 103 → FAIL
Run 104 → PASS
Run 105 → FAIL
Run 106 → PASS
```

The system should be able to reconstruct this sequence from persisted TestExecution records.

Historical information should not be stored only as an AI-generated summary.

The underlying executions must remain available.

---

# 34. Flakiness Data

Flakiness-related information may be derived from historical TestExecution data.

Conceptually:

```text
TestCase
   ↓
Historical TestExecutions
   ↓
Flakiness Engine
   ↓
Flakiness Result
```

A flakiness result may conceptually contain:

```text
test_case_id
total_runs
passed_runs
failed_runs
flakiness_value
trend
calculation_version
calculated_at
```

The exact mathematical definition belongs in:

```text
08_FLAKINESS_ENGINE.md
```

Do not hardcode the flakiness formula in the data model.

---

# 35. Derived vs Source Data

The system must distinguish between source data and derived data.

## Source Data

Examples:

```text
Original test result
Original status
Original error
Original logs
Original stack trace
Original screenshot
Original metadata
Original execution timestamp
```

## Derived Data

Examples:

```text
Normalized error
Failure signature
Failure cluster
Flakiness result
AI classification
AI confidence
AI explanation
Recommendation
Suite health metrics
```

The system must never overwrite source data with derived data.

---

# 36. Data Provenance

Important derived information should retain references to its source.

Conceptually:

```text
AI Classification
       ↓
AI Analysis
       ↓
Supporting Evidence IDs
       ↓
Original TestExecution
```

A user should be able to trace an AI conclusion back to the evidence used to support it.

---

# 37. Missing Data

Missing information is valid.

Examples:

```text
Screenshot: unavailable
Stack trace: unavailable
Environment: unavailable
Historical executions: unavailable
```

The data model must allow optional fields.

Missing data must not be represented as fabricated placeholders that look like real evidence.

---

# 38. Duplicate Prevention

The system should avoid duplicate representations of the same source test execution.

Where the source provides a stable execution identifier, it should be used where appropriate.

Where no stable identifier exists, the ingestion system may use a deterministic combination of source metadata to identify likely duplicates.

Duplicate handling must not result in accidental loss of legitimate executions.

---

# 39. Data Integrity Rules

The following rules are mandatory:

1. Every TestExecution must belong to a TestRun.
2. Every TestExecution must reference a TestCase.
3. Every Failure must reference its originating TestExecution.
4. Every AIAnalysis must reference a Failure.
5. Every Recommendation must reference the relevant analysis/failure.
6. Every HumanReview must reference the reviewed analysis/failure.
7. Every JiraDraft must reference the originating failure.
8. Every JiraIssue must reference the JiraDraft that created it.
9. Original evidence must remain preserved.
10. AI analysis must not overwrite original test artifacts.
11. Human decisions must not erase AI decisions.
12. Historical executions must remain available for historical analysis.
13. Derived metrics must be reproducible from underlying data where practical.
14. Missing evidence must remain explicitly missing.
15. Demo data must be distinguishable from real data.
16. External integration state must not be falsely represented.
17. Deleting a derived record must not silently delete source evidence.
18. Relationships between failure, analysis, review, and action must remain traceable.

---

# 40. Deletion and Retention Principle

The default behavior should favor preservation of historical test intelligence.

Deleting a TestRun or TestExecution may affect:

* historical analysis;
* flakiness calculations;
* failure trends;
* AI context;
* Jira traceability.

Therefore, destructive deletion should not be implemented casually.

Where deletion is required, the implementation must define its effect on dependent records.

The detailed retention strategy belongs in the deployment/data-governance documentation.

---

# 41. Demo Data

Demo data may populate the same logical entities used by real data.

Example:

```text
Demo TestRun
Demo TestExecution
Demo Failure
Demo AIAnalysis
Demo JiraDraft
```

Demo records must be clearly identifiable.

Demo data must never be presented as real production test data.

---

# 42. Data Lifecycle

The conceptual lifecycle is:

```text
SOURCE INGESTION
       ↓
TEST RUN
       ↓
TEST EXECUTION
       ↓
FAILURE
       ↓
EVIDENCE
       ↓
AI ANALYSIS
       ↓
RECOMMENDATION
       ↓
HUMAN REVIEW
       ↓
ACTION
       ↓
HISTORICAL RECORD
```

A later stage must not destroy information from an earlier stage.

---

# 43. Re-analysis Data Lifecycle

When a failure is analyzed again:

```text
Failure
  │
  ├── AIAnalysis v1
  │
  ├── AIAnalysis v2
  │
  └── AIAnalysis v3
```

The latest analysis may be marked as current.

Previous analyses must remain available for traceability where practical.

The original evidence remains unchanged.

---

# 44. AI Provider Information

The AIAnalysis record should retain enough information to identify how the analysis was produced.

Where applicable:

```text
provider
model
prompt_version
analysis_version
created_at
```

This supports:

* debugging;
* reproducibility;
* comparison of AI versions;
* historical analysis;
* evaluation.

The actual AI provider architecture belongs in:

```text
07_AI_ARCHITECTURE.md
```

---

# 45. Analytics Data Principle

Dashboard and analytics values should be derived from persisted application data.

Examples:

```text
Total Tests
Passed Tests
Failed Tests
Failure Categories
Flakiness
Genuine Defects
Environment/Data Issues
Test-Script Issues
Review Counts
Jira Drafts
```

The system must not hardcode production metrics.

If demo mode is active, demo metrics may be shown but must be clearly identified as demo data.

---

# 46. Data Model and API Boundary

The database model should not be exposed directly to the frontend.

The backend API should provide application-level response models.

Conceptually:

```text
PostgreSQL
     ↓
Persistence Layer
     ↓
Domain / Application Models
     ↓
API Response Models
     ↓
Frontend
```

The frontend should not depend on raw database table structure.

---

# 47. Data Model and AI Boundary

The AI should not receive arbitrary database dumps.

The application should construct a controlled analysis context from relevant entities.

Conceptually:

```text
Database
   ↓
Relevant Failure
   ↓
Relevant Evidence
   ↓
Relevant Historical Data
   ↓
Relevant Signatures / Patterns
   ↓
AI Analysis Context
   ↓
AI
```

Only relevant and available information should be provided.

---

# 48. Data Model and Human Review Boundary

Human review should reference the specific AI analysis being reviewed.

Example:

```text
Failure F123

AI Analysis A456
Classification: Flaky
Confidence: 91

Human Review R789
Decision: Override
Final Classification: Test-Script Issue
```

This allows the system to preserve the history of the decision.

---

# 49. Canonical Failure Record

A failure investigation should conceptually be reconstructable as:

```text
Failure
│
├── Source Test Execution
│
├── Current Evidence
│
├── Historical Executions
│
├── Failure Signature
│
├── Related Failure Cluster
│
├── AI Analyses
│     ├── Classification
│     ├── Confidence
│     ├── Explanation
│     ├── Evidence References
│     └── Recommendation
│
├── Human Review
│
├── Human Feedback
│
├── Quarantine Review
│
└── Jira Draft / Jira Issue
```

This is the central data relationship of TestSentinel AI.

---

# 50. Data Integrity Example

Consider:

```text
Test:
Checkout_Payment_Test

Run 120:
PASS

Run 121:
FAIL

Run 122:
PASS

Run 123:
FAIL
```

The system should store four separate TestExecution records.

The two failed executions should have their own Failure records.

If both failures have the same normalized failure pattern, they may reference the same FailureSignature.

If the failures are sufficiently similar, they may belong to the same FailureCluster.

A later AI analysis may classify them as:

```text
Flaky / Unstable Test
```

The system must still retain the original PASS/FAIL execution records.

---

# 51. No Fabrication Rule

The data model must never create fake source evidence merely to satisfy a schema.

For example, if a test result contains no screenshot:

Do NOT create:

```text
screenshot = "No screenshot available"
```

and treat it as an actual screenshot artifact.

Instead, represent the absence explicitly.

Likewise, if historical information is unavailable, the system must not create synthetic historical executions and present them as real.

---

# 52. Canonical Data Flow

The canonical data relationship is:

```text
                    TEST RUN
                       │
                       ▼
                TEST EXECUTION
                       │
                       ▼
                    FAILURE
                       │
        ┌──────────────┼──────────────┐
        │              │              │
        ▼              ▼              ▼
     EVIDENCE      HISTORICAL      SIGNATURE
        │              │              │
        └──────────────┼──────────────┘
                       ▼
                  AI ANALYSIS
                       │
                       ▼
                CLASSIFICATION
                       │
                       ▼
                 RECOMMENDATION
                       │
                       ▼
                  HUMAN REVIEW
                       │
          ┌────────────┼─────────────┐
          │            │             │
          ▼            ▼             ▼
        JIRA       QUARANTINE    INVESTIGATION
          │
          ▼
      JIRA ISSUE
```

---

# 53. PostgreSQL Persistence

PostgreSQL is the intended persistent storage system for application data.

The database should persist the core entities and relationships defined in this document.

The implementation should use appropriate:

* primary keys;
* foreign keys;
* indexes;
* constraints;
* timestamps;
* uniqueness rules;
* nullable fields;
* controlled status values.

The exact SQL schema belongs to the implementation phase and must be derived from this logical data model.

---

# 54. Indexing Requirements

The implementation should consider indexes for frequently accessed relationships and queries such as:

```text
test_case_id
test_run_id
failure_id
failure_signature_id
failure_cluster_id
analysis_id
created_at
execution timestamp
classification
analysis status
review status
Jira issue key
```

The final indexing strategy should be based on actual query patterns.

---

# 55. Auditability

Important user and AI actions should be traceable.

At minimum, the system should be able to determine:

```text
Who performed the action?
What action occurred?
Which failure/analysis was affected?
When did it occur?
What was the previous state?
What is the resulting state?
```

This is particularly important for:

* AI analysis;
* classification overrides;
* Jira approval;
* Jira submission;
* quarantine review;
* human feedback.

---

# 56. Source of Truth Rules

The following hierarchy should be maintained:

```text
Original Test Artifact
        ↓
Normalized Representation
        ↓
Derived Analysis
        ↓
Human Decision
```

Original test artifacts are authoritative for what actually occurred during the execution.

AI analysis is authoritative only as a record of what the AI concluded.

Human review is authoritative for the final human decision.

Neither AI nor human decisions should rewrite the original execution evidence.

---

# 57. Architecture Boundary

This document defines the logical data/domain model.

It does not define:

* exact SQL migration files;
* exact ORM implementation;
* API endpoint paths;
* frontend state management;
* AI prompts;
* AI provider-specific implementation;
* exact flakiness formula;
* exact clustering algorithm;
* deployment configuration.

Those details belong in their respective documents.

---

# 58. Implementation Rules for Claude

Before implementing any data-related functionality, Claude must:

1. Read this document.
2. Identify which documented entity is involved.
3. Identify the relationships involved.
4. Preserve source/derived data separation.
5. Preserve historical records.
6. Preserve AI-analysis versioning.
7. Preserve human decisions separately from AI decisions.
8. Avoid creating duplicate test entities.
9. Avoid fabricating missing data.
10. Avoid deleting source evidence when deleting derived information.
11. Keep the database model consistent with the documented workflows.
12. Keep API models separate from raw database structures.
13. Ask for clarification or identify the ambiguity if a required data decision is not defined by the documentation rather than silently inventing product behavior.

The implementation must derive the database schema from this logical model.

---

# 59. Final Data Model Principle

The most important data relationship in TestSentinel AI is:

```text
WHAT ACTUALLY HAPPENED
        ↓
WHAT EVIDENCE EXISTS
        ↓
WHAT HISTORY SHOWS
        ↓
WHAT AI CONCLUDED
        ↓
WHY AI CONCLUDED IT
        ↓
WHAT AI RECOMMENDED
        ↓
WHAT HUMAN DECIDED
        ↓
WHAT ACTION OCCURRED
```

The data model must preserve this chain.

If a future implementation decision breaks this traceability, it must be reconsidered before implementation.

TestSentinel AI is an evidence-driven QA investigation platform.

Its data model must therefore preserve the complete investigation history of every analyzed failure.

```

### One important note

I intentionally left **three things to their own documents** instead of making up details here:

- **exact flakiness formula** → `08_FLAKINESS_ENGINE.md`
- **exact AI architecture/confidence methodology** → `07_AI_ARCHITECTURE.md` (now defined there, sections 27-28)
- **exact SQL/ORM implementation** → implementation phase

That is important. Your documentation should progressively eliminate Claude's ambiguity rather than putting arbitrary technical decisions into the wrong document.
```
