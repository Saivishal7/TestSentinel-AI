# 04 — USER WORKFLOWS

## Purpose

This document defines how users interact with **TestSentinel AI** from start to finish.

The workflows in this document are the intended behavioral contract of the product. They describe the sequence of user actions, system processing, AI analysis, outputs, human decisions, and resulting state changes.

This document must be read together with:

1. `00_PROJECT_CONTEXT.md` — overall project context and boundaries
2. `01_PROBLEM_STATEMENT.md` — authoritative problem definition
3. `02_REQUIREMENTS.md` — functional and non-functional requirements
4. `03_FEATURE_SPECIFICATION.md` — detailed feature behavior

If any implementation idea conflicts with these documents, do **not** invent new behavior. Treat the earlier project documents and especially the problem statement as authoritative.

---

# 1. Core Product Workflow

The central TestSentinel AI workflow is:

```text
Test Execution / Test Evidence
        ↓
Ingestion
        ↓
Parsing & Normalization
        ↓
Failure Detection
        ↓
Historical Context Retrieval
        ↓
Evidence Correlation
        ↓
AI Failure Analysis
        ↓
Failure Classification
        ↓
Confidence + Explanation
        ↓
Recommended Action
        ↓
Human Review
        ↓
Optional Jira Defect / Action
        ↓
Dashboard + Historical Learning
```

The system must preserve the distinction between:

* what was actually observed,
* what historical evidence shows,
* what the AI inferred,
* what action is recommended,
* and what the human ultimately approved.

The AI must never present an inference as a confirmed fact.

---

# 2. Primary User Roles

## 2.1 QA / Test Engineer

The primary operational user.

Typical goals:

* inspect failed test executions;
* understand why a test failed;
* determine whether the failure is a genuine defect, flaky test, environment/data issue, or test-script issue;
* review AI reasoning and supporting evidence;
* investigate recurring failures;
* review or approve suggested actions;
* create or approve Jira defect drafts when appropriate.

---

## 2.2 QA Lead / Test Manager

Typical goals:

* monitor overall test health;
* identify recurring failures and flaky tests;
* understand failure distribution;
* identify high-risk areas;
* review unresolved or repeatedly occurring failures;
* monitor trends across test suites and executions.

---

## 2.3 Developer / Engineering User

Typical goals:

* understand failures assigned to the application;
* inspect evidence behind a suspected product defect;
* see reproducible failure information;
* review the AI-generated defect summary;
* use the evidence to accelerate debugging.

---

## 2.4 Administrator

Responsible for system-level configuration and integrations where applicable.

Typical goals:

* configure supported test-result sources;
* configure integrations;
* manage system settings;
* monitor system health;
* manage access where required.

---

# 3. Workflow A — Ingest Test Execution Results

## Goal

Allow TestSentinel AI to receive automated test execution data and convert it into a standardized internal representation.

## User Flow

```text
User selects/imports test execution
        ↓
System validates input
        ↓
System identifies test framework/source
        ↓
System parses available execution data
        ↓
System extracts failed test cases
        ↓
System extracts failure evidence
        ↓
System normalizes the data
        ↓
Execution becomes available for analysis
```

## Inputs

Depending on the supported source, the execution may contain:

* test case name;
* test suite;
* execution status;
* execution timestamp;
* duration;
* error message;
* stack trace;
* logs;
* screenshots;
* environment information;
* test data information;
* browser/platform information;
* build/release information;
* framework information;
* test execution metadata.

The system must tolerate incomplete evidence.

Missing evidence must be explicitly represented as unavailable rather than fabricated.

## Expected Outcome

Every ingested execution receives a normalized internal representation.

A failed test becomes eligible for failure analysis.

---

# 4. Workflow B — Analyze a Failed Test

## Goal

Determine the most likely reason for a test failure using the available evidence and historical context.

## User Flow

```text
User opens failed test
        ↓
System displays failure summary
        ↓
System collects available evidence
        ↓
System retrieves relevant historical executions
        ↓
System compares current failure with historical patterns
        ↓
AI analyzes evidence
        ↓
AI determines likely failure category
        ↓
AI generates confidence
        ↓
AI explains reasoning
        ↓
AI recommends next action
        ↓
User reviews result
```

## Analysis Inputs

The analysis should use available evidence such as:

* current test result;
* error message;
* stack trace;
* execution logs;
* screenshots;
* test metadata;
* environment metadata;
* test-data metadata where available;
* previous executions of the same test;
* similar historical failures;
* known failure patterns.

The AI should use evidence relevant to the current failure rather than relying only on the test name or error text.

---

# 5. Workflow C — Failure Classification

TestSentinel AI classifies failures into the defined categories.

## Category 1 — Genuine Defect

The evidence indicates that the application/product itself is likely responsible for the failure.

Example pattern:

```text
Test fails
↓
Same behavior reproduced across executions
↓
Environment appears healthy
↓
Failure occurs at application assertion
↓
Historical evidence does not indicate normal flakiness
↓
AI classifies as likely Genuine Defect
```

The result should include:

* classification;
* confidence;
* supporting evidence;
* explanation;
* recommended action.

---

## Category 2 — Flaky / Unstable Test

The evidence indicates inconsistent test behavior without sufficient evidence of a consistent application defect.

Example pattern:

```text
Same test
↓
Pass
↓
Fail
↓
Pass
↓
Fail
↓
Similar inconsistent behavior across executions
↓
AI identifies possible flakiness
```

The system should surface relevant historical behavior and indicate why the test appears unstable.

The system should support the workflow for reviewing and potentially quarantining repeatedly flaky tests where that capability is defined by the product requirements.

---

## Category 3 — Environment / Test Data Issue

The evidence indicates that the failure is likely caused by the execution environment, infrastructure, configuration, dependency, or test data rather than the application logic.

Examples may include:

* unavailable service;
* infrastructure failure;
* configuration mismatch;
* database connectivity issue;
* invalid or unavailable test data;
* authentication/environment problem;
* dependency outage.

The AI must distinguish evidence-supported environment/data issues from unsupported assumptions.

---

## Category 4 — Test-Script Issue

The evidence indicates that the automation itself is likely responsible.

Examples may include:

* incorrect locator;
* outdated selector;
* invalid assertion;
* timing/wait problem;
* broken test logic;
* automation-script mismatch with the application.

The result should explain what evidence points toward the test script.

---

# 6. Workflow D — View AI Analysis

When the analysis is complete, the user should receive an understandable failure-analysis result.

The analysis view should communicate:

```text
Failure
Classification
Confidence
Why the AI classified it this way
Supporting evidence
Historical pattern
Recommended action
Human decision
```

The explanation should answer:

1. **What failed?**
2. **What is the likely cause?**
3. **What evidence supports that conclusion?**
4. **Has this happened before?**
5. **What should the user do next?**

The interface must not expose unsupported reasoning as certainty.

Use language such as:

* "Likely caused by..."
* "Evidence suggests..."
* "Historical executions indicate..."
* "Insufficient evidence to determine..."

when certainty is not justified.

---

# 7. Workflow E — Historical Failure Investigation

## Goal

Allow users to understand whether the current failure is isolated or part of an existing pattern.

## User Flow

```text
User opens failed test
        ↓
System retrieves historical executions
        ↓
System identifies similar failures
        ↓
System compares outcomes
        ↓
System summarizes historical pattern
        ↓
User reviews previous failures
```

Historical information may include:

* previous execution status;
* previous failure messages;
* previous classifications;
* frequency of occurrence;
* timestamps;
* environment information;
* previous AI analyses;
* previous human decisions;
* related actions.

The system should make recurring patterns visible rather than forcing the user to manually inspect every previous execution.

---

# 8. Workflow F — Flakiness Investigation

## Goal

Help the user identify and understand unstable tests.

## User Flow

```text
User opens flakiness view
        ↓
System identifies tests with repeated inconsistent outcomes
        ↓
System calculates/displays historical behavior
        ↓
User selects a test
        ↓
System shows pass/fail history
        ↓
System shows relevant failure patterns
        ↓
AI summarizes likely flakiness indicators
        ↓
User reviews evidence
        ↓
User decides whether further action is required
```

The system must distinguish between:

**"This test is failing frequently"**

and:

**"This test is demonstrably flaky."**

Frequency alone is not sufficient evidence of flakiness.

---

# 9. Workflow G — Human Review

AI analysis is advisory.

For consequential actions, the human remains in control.

## User Flow

```text
AI analysis completed
        ↓
User reviews classification
        ↓
User reviews evidence
        ↓
User reviews recommendation
        ↓
User accepts / rejects / overrides
        ↓
System records human decision
```

The user must be able to disagree with the AI.

A human override should not be treated as an error in the system. It is an important feedback and audit event.

The system should preserve:

* AI classification;
* AI confidence;
* AI recommendation;
* human decision;
* human override where applicable;
* timestamp;
* relevant execution reference.

---

# 10. Workflow H — Jira Defect Draft

## Goal

Convert a confirmed/suitable genuine defect analysis into an actionable Jira defect draft without blindly creating tickets.

## User Flow

```text
Failure analyzed
        ↓
AI identifies likely genuine defect
        ↓
AI prepares defect draft
        ↓
User reviews draft
        ↓
User edits if necessary
        ↓
User explicitly approves
        ↓
Jira action is performed
        ↓
System records resulting Jira reference/status
```

The defect draft may contain:

* concise title;
* description;
* observed behavior;
* expected behavior where available;
* reproduction information;
* relevant error;
* relevant logs/evidence;
* environment/build information;
* AI classification;
* confidence;
* supporting evidence.

The system must not invent reproduction steps, expected behavior, logs, or other facts that were not available.

If required information is unavailable, the draft must clearly indicate that it is unavailable.

---

# 11. Workflow I — User Overrides AI Classification

## Goal

Allow the human to correct an incorrect or uncertain AI classification.

## User Flow

```text
AI classifies failure
        ↓
User reviews evidence
        ↓
User disagrees
        ↓
User selects correct classification
        ↓
System records override
        ↓
Final state reflects human decision
```

Example:

```text
AI:
Environment / Test Data Issue
Confidence: 71%

Human:
Test-Script Issue

Final decision:
Test-Script Issue
```

The original AI decision must remain traceable.

The system must never silently replace the AI result with the human result.

---

# 12. Workflow J — Dashboard / Quality Health

## Goal

Provide an aggregated view of testing health rather than requiring users to inspect failures individually.

The dashboard should surface information such as:

* total executions;
* pass/fail distribution;
* failure categories;
* recurring failures;
* flaky tests;
* unresolved failures;
* likely genuine defects;
* environment/data failures;
* test-script failures;
* failure trends;
* quality-health indicators.

## User Flow

```text
User opens dashboard
        ↓
System loads latest available execution data
        ↓
System calculates/loads quality metrics
        ↓
User sees aggregated health
        ↓
User selects a metric
        ↓
System drills down into relevant failures
```

Every aggregated metric should be traceable back to underlying executions.

---

# 13. Workflow K — Failure Drill-Down

Dashboard information should lead to the underlying evidence.

Example:

```text
Dashboard
  ↓
"23 Flaky Tests"
  ↓
Flakiness list
  ↓
Select Test
  ↓
Execution history
  ↓
Specific failed execution
  ↓
Evidence
  ↓
AI analysis
```

The user should not lose context when moving from an aggregate metric to an individual failure.

---

# 14. Workflow L — Incomplete Evidence

Test failures will not always contain complete information.

Example:

```text
Test failed
↓
No screenshot available
↓
Logs available
↓
Stack trace unavailable
↓
Historical executions available
```

TestSentinel AI must continue analysis using the evidence that exists.

The system must explicitly identify missing evidence.

It must never:

* fabricate missing logs;
* invent screenshots;
* invent historical executions;
* invent environment details;
* claim certainty unsupported by evidence.

If evidence is insufficient, the correct result may be:

```text
Classification: Unable to determine confidently
Confidence: Low
Reason: Insufficient diagnostic evidence
Recommended action: Collect additional evidence / review manually
```

---

# 15. Workflow M — Multiple Similar Failures

When multiple failures appear related, the system should help the user identify the common pattern.

Example:

```text
Failure A ─┐
Failure B ─┼──> Similar error/pattern
Failure C ─┘
             ↓
       Correlated evidence
             ↓
      AI identifies likely
        common cause
```

The system should avoid treating every failed test as an independent defect when evidence indicates a shared underlying cause.

For example, several tests failing because the same dependent service is unavailable should be surfaced as a related environment/dependency problem rather than automatically generating multiple independent application defects.

---

# 16. Workflow N — End-to-End Typical Scenario

This is the canonical demonstration workflow for TestSentinel AI.

### Step 1 — Test Execution

An automated test suite runs.

Several tests pass and several tests fail.

### Step 2 — Ingestion

TestSentinel AI receives the execution results and available evidence.

### Step 3 — Failure Detection

The system identifies failed tests.

### Step 4 — Evidence Collection

For each failure, the system collects available:

* error information;
* logs;
* stack traces;
* screenshots;
* metadata;
* historical executions.

### Step 5 — Historical Retrieval

The system searches previous executions for the same or related tests and failure patterns.

### Step 6 — AI Analysis

The AI analyzes current and historical evidence.

### Step 7 — Classification

Each failure receives a likely category:

```text
Genuine Defect
Flaky / Unstable
Environment / Test Data
Test-Script Issue
```

### Step 8 — Explanation

The system explains why the classification was made.

### Step 9 — Recommendation

The system recommends an appropriate next action.

Examples:

```text
Investigate application defect
Review/quarantine flaky test
Check environment/test data
Repair automation script
Collect additional evidence
```

### Step 10 — Human Review

The QA engineer reviews the result.

### Step 11 — Action

If appropriate, the user approves a Jira defect draft or performs another recommended action.

### Step 12 — Historical Record

The system stores the analysis and final human decision for future investigation and trend analysis.

---

# 17. State Model

A failure should move through explicit states rather than being treated as a single static record.

Conceptually:

```text
INGESTED
   ↓
PARSED
   ↓
ANALYSIS_PENDING
   ↓
ANALYZED
   ↓
CLASSIFIED
   ↓
HUMAN_REVIEW
   ↓
RESOLVED / OVERRIDDEN / ACTION_PENDING
   ↓
ACTIONED
```

Not every failure must pass through every state.

For example, a failure with insufficient evidence may remain in a review state rather than receiving a forced classification.

---

# 18. AI Decision Boundaries

The AI is responsible for:

* analyzing evidence;
* identifying patterns;
* retrieving relevant historical context;
* proposing a classification;
* assigning confidence;
* explaining the evidence;
* recommending an action;
* generating structured drafts where supported.

The AI is **not** responsible for:

* pretending uncertain conclusions are facts;
* silently modifying source evidence;
* inventing missing information;
* automatically declaring an application defect without evidence;
* automatically creating high-consequence external actions without required human approval;
* overriding explicit human decisions.

---

# 19. Traceability Requirement

Every AI conclusion should be traceable to the information used to produce it.

Conceptually:

```text
Conclusion
    ↓
Reasoning / explanation
    ↓
Supporting evidence
    ↓
Current execution
    ↓
Historical executions where applicable
```

A user should be able to understand where an AI classification came from.

This traceability is a core product behavior, not merely a debugging feature.

---

# 20. Error and Recovery Workflows

## 20.1 Invalid Input

```text
User provides unsupported/invalid input
        ↓
System validates
        ↓
System explains the problem
        ↓
User corrects input
```

No partial or fabricated execution should be created.

---

## 20.2 Analysis Failure

```text
Analysis requested
        ↓
AI/processing failure
        ↓
System records failure
        ↓
User receives understandable error
        ↓
User can retry or review manually
```

The system must not display an invented classification when analysis fails.

---

## 20.3 External Integration Failure

If Jira or another external dependency is unavailable:

```text
Analysis remains available
        ↓
External action cannot complete
        ↓
System clearly reports integration failure
        ↓
Analysis/draft is preserved
        ↓
User can retry later
```

A temporary integration failure must not destroy the underlying failure analysis.

---

# 21. UX Principles for All Workflows

The implementation should follow these principles:

1. **Evidence before conclusion.**
2. **Human review for consequential decisions.**
3. **No fabricated information.**
4. **Explicit uncertainty.**
5. **Traceability from dashboard → failure → evidence → AI result.**
6. **Historical context should be visible when relevant.**
7. **The user should understand why the AI reached its conclusion.**
8. **Failures should not automatically become Jira defects.**
9. **Incomplete evidence should degrade confidence rather than cause hallucination.**
10. **The system should preserve both AI decisions and human decisions.**
11. **The same failure should remain consistently identifiable across executions.**
12. **The workflow should remain useful even when external integrations are unavailable.**

---

# 22. Implementation Guidance for Claude

When implementing TestSentinel AI, use these workflows as behavioral contracts.

Do not implement only the UI appearance of a workflow. Implement the underlying state transitions and data relationships required to make the workflow real.

For every workflow, determine:

* required input;
* validation;
* processing;
* AI involvement;
* stored state;
* output;
* user decision;
* error state;
* traceability requirements.

Do not invent additional product workflows simply because they are technically interesting.

If an implementation decision is not explicitly defined:

1. Check `00_PROJECT_CONTEXT.md`.
2. Check `01_PROBLEM_STATEMENT.md`.
3. Check `02_REQUIREMENTS.md`.
4. Check `03_FEATURE_SPECIFICATION.md`.
5. Check this workflow document.
6. Prefer the smallest implementation consistent with the documented product behavior.
7. If ambiguity materially affects architecture or product behavior, surface the ambiguity instead of silently inventing a requirement.

The objective is to build **TestSentinel AI as documented**, not to build a generic AI testing platform.

---

# 23. Canonical Product Loop

The entire product can be reduced to this core loop:

```text
OBSERVE
  ↓
UNDERSTAND
  ↓
CORRELATE
  ↓
CLASSIFY
  ↓
EXPLAIN
  ↓
RECOMMEND
  ↓
HUMAN REVIEW
  ↓
ACT
  ↓
LEARN FROM HISTORY
```

This loop represents the central user experience and should remain intact throughout implementation.
