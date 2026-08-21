
# 08 — FLAKINESS ENGINE

## 1. Purpose

This document defines how TestSentinel AI identifies, measures, explains, and tracks flaky / unstable automated tests.

Flakiness is a core capability of TestSentinel AI.

The system must distinguish between:

```text
A test that fails frequently
````

and:

```text
A test that behaves inconsistently across executions
```

A single failure is not sufficient evidence to classify a test as flaky.

The flakiness engine must use historical execution behavior and must remain explainable.

This document must be read together with:

1. `00_PROJECT_CONTEXT.md`
2. `01_PROBLEM_STATEMENT.md`
3. `02_REQUIREMENTS.md`
4. `03_FEATURE_SPECIFICATION.md`
5. `04_USER_WORKFLOWS.md`
6. `05_SYSTEM_ARCHITECTURE.md`
7. `06_DATA_MODEL.md`
8. `07_AI_ARCHITECTURE.md`

---

# 2. Definition of Flakiness

For TestSentinel AI:

> A flaky test is an automated test that produces inconsistent outcomes across substantially similar executions, without sufficient evidence of a consistent underlying application defect.

The key characteristic is:

```text
Same / substantially same test
        ↓
Similar execution conditions
        ↓
Different outcomes across executions
        ↓
PASS ↔ FAIL inconsistency
```

Flakiness is therefore primarily a **historical behavior problem**, not simply a failure-count problem.

---

# 3. What Flakiness Is NOT

The following must not automatically be classified as flaky:

### Case 1 — One failure

```text
Run 1 → PASS
Run 2 → PASS
Run 3 → FAIL
```

This is insufficient evidence.

---

### Case 2 — Consistently failing test

```text
Run 1 → FAIL
Run 2 → FAIL
Run 3 → FAIL
Run 4 → FAIL
```

This indicates a persistent failure, not necessarily flakiness.

The system should investigate other failure categories.

---

### Case 3 — Consistent application defect

```text
Run 1 → FAIL
Run 2 → FAIL
Run 3 → FAIL
```

with the same application error and consistent evidence.

This is more consistent with a genuine defect than a flaky test.

---

### Case 4 — Environment outage

If every test fails because a required service is unavailable:

```text
Service unavailable
       ↓
Multiple tests fail consistently
```

this should not automatically be considered test flakiness.

---

# 4. Canonical Flakiness Model

The flakiness engine operates on the historical execution sequence of a TestCase.

Example:

```text
TestCase:
Checkout_Payment_Test

Execution History:

Run 101 → PASS
Run 102 → PASS
Run 103 → FAIL
Run 104 → PASS
Run 105 → FAIL
Run 106 → PASS
Run 107 → PASS
Run 108 → FAIL
```

The engine analyzes this historical behavior.

---

# 5. Minimum Historical Data

The engine must avoid making strong flakiness claims from extremely small samples.

Default minimum:

```text
Minimum executions required for flakiness evaluation:
5
```

If fewer than 5 valid executions exist:

```text
Flakiness Status:
INSUFFICIENT_HISTORY
```

The system may display the available pass/fail history, but must not make a strong flaky-test determination.

The minimum-history threshold should be configurable.

---

# 6. Valid Executions

Only meaningful execution outcomes should be considered for the primary flakiness calculation.

Valid outcome values:

```text
PASS
FAIL
```

Other statuses such as:

```text
SKIPPED
BLOCKED
UNKNOWN
```

should normally be excluded from the primary pass/fail flakiness calculation.

However, they may remain visible as historical context.

---

# 7. Primary Flakiness Metric

The initial TestSentinel AI flakiness metric should be based on **inconsistent execution behavior** rather than simply calculating failure rate.

The primary metric is:

```text
Flakiness Score =
Number of outcome transitions
-------------------------------- × 100
Number of possible transitions
```

Where an outcome transition occurs when two consecutive valid executions have different outcomes.

Example:

```text
PASS → PASS
```

No transition.

```text
PASS → FAIL
```

One transition.

```text
FAIL → PASS
```

One transition.

---

# 8. Example Flakiness Calculation

Consider:

```text
PASS → FAIL → PASS → PASS → FAIL → PASS
```

There are 6 executions.

Therefore:

```text
Possible transitions = 6 - 1 = 5
```

Transitions:

```text
PASS → FAIL    = 1
FAIL → PASS    = 1
PASS → PASS    = 0
PASS → FAIL    = 1
FAIL → PASS    = 1
```

Total transitions:

```text
4
```

Therefore:

```text
Flakiness Score =
4 / 5 × 100
= 80%
```

This indicates highly inconsistent execution behavior.

---

# 9. Why Failure Rate Alone Is Not Flakiness

Consider:

```text
FAIL
FAIL
FAIL
FAIL
PASS
```

Failure rate:

```text
80%
```

But the test is mostly consistently failing.

Now consider:

```text
PASS
FAIL
PASS
FAIL
PASS
```

Failure rate:

```text
40%
```

but the execution behavior is highly inconsistent.

Therefore:

```text
Failure Rate ≠ Flakiness
```

The system must keep these metrics separate.

---

# 10. Flakiness Levels

The initial system should classify the calculated Flakiness Score as:

```text
0% – 19%      → LOW
20% – 39%     → MODERATE
40% – 59%     → HIGH
60% – 100%    → CRITICAL
```

These thresholds are product-level defaults.

They should be configurable without changing the underlying data model.

---

# 11. Important Qualification

A high transition score alone should not automatically mean that the test itself is responsible.

Example:

```text
PASS → FAIL → PASS → FAIL
```

could result from:

* unstable test code;
* unstable environment;
* intermittent dependency;
* timing issue;
* data collision;
* application instability.

Therefore:

```text
High Flakiness Score
```

means:

> The test exhibits unstable execution behavior.

It does **not** automatically mean:

> The test script is the root cause.

The AI must investigate the evidence and historical context before recommending a specific cause.

---

# 12. Flakiness Confidence

The system should distinguish:

```text
Flakiness Score
```

from:

```text
Confidence in Flakiness Assessment
```

For example:

```text
Flakiness Score:
72%

History:
100 executions

Confidence:
High
```

is stronger than:

```text
Flakiness Score:
75%

History:
5 executions

Confidence:
Low / Moderate
```

The amount of historical evidence should influence confidence.

---

# 13. Historical Sample Size

The engine should display the number of executions used.

Example:

```text
Total Valid Executions:
50

Passed:
38

Failed:
12

Possible Transitions:
49

Transitions:
24

Flakiness Score:
48.98%

Flakiness Level:
HIGH
```

This makes the metric explainable.

---

# 14. Recent Flakiness

The engine should consider recent behavior separately from long-term behavior.

Example:

```text
Last 50 Runs:
Flakiness = 18%

Last 10 Runs:
Flakiness = 60%
```

This indicates that the test may have become unstable recently.

The system should therefore support:

```text
Long-Term Flakiness
```

and:

```text
Recent Flakiness
```

where sufficient history exists.

The exact recent-window size may be configurable.

Recommended initial window:

```text
Last 10 valid executions
```

---

# 15. Flakiness Trend

The system should be able to identify broad trends such as:

```text
IMPROVING
STABLE
WORSENING
INSUFFICIENT_DATA
```

Example:

```text
Previous period:
15% flakiness

Current period:
55% flakiness

Trend:
WORSENING
```

Trend detection should be based on comparable execution windows.

The system must not claim a trend when insufficient historical data exists.

---

# 16. Pass/Fail Sequence

The flakiness view should make the execution sequence understandable.

Example:

```text
Run 101   PASS
Run 102   PASS
Run 103   FAIL
Run 104   PASS
Run 105   FAIL
Run 106   PASS
Run 107   PASS
Run 108   FAIL
```

A compact visual representation may be:

```text
✓ ✓ ✗ ✓ ✗ ✓ ✓ ✗
```

The purpose is to make instability immediately visible.

---

# 17. Consecutive Failure Detection

The engine should also identify consecutive failures.

Example:

```text
PASS → FAIL → FAIL → FAIL → PASS
```

This is different from:

```text
PASS → FAIL → PASS → FAIL → PASS
```

The first indicates a sustained failure period.

The second indicates repeated instability.

Both patterns should be visible to the user.

---

# 18. Consecutive Pass Detection

Similarly:

```text
FAIL → PASS → PASS → PASS → FAIL
```

may indicate that the test is usually stable with occasional failures.

This should be distinguished from a test that alternates continuously.

---

# 19. Failure Frequency

The system should separately calculate:

```text
Failure Rate =
Number of FAIL executions
-------------------------- × 100
Total valid executions
```

Example:

```text
12 failures
50 valid executions

Failure Rate = 24%
```

This must be displayed separately from:

```text
Flakiness Score
```

because the two metrics represent different properties.

---

# 20. Combined Flakiness View

A test's health view may contain:

```text
Test:
Checkout_Payment_Test

Valid Executions:
50

Passes:
38

Failures:
12

Failure Rate:
24%

Flakiness Score:
48.98%

Flakiness Level:
HIGH

Recent Flakiness:
60%

Trend:
WORSENING
```

This gives the QA engineer more useful information than a single number.

---

# 21. Failure Pattern Context

For each failure contributing to flakiness, the system should preserve relevant failure information.

Examples:

```text
Timeout
Element Not Found
Connection Reset
HTTP 500
Database Connection Failure
```

This allows the AI to determine whether the instability has a common signature.

---

# 22. Same Test, Different Failure Causes

A test may fail for different reasons across executions.

Example:

```text
Run 101 → PASS
Run 102 → FAIL → Timeout
Run 103 → PASS
Run 104 → FAIL → HTTP 500
Run 105 → PASS
```

The test may exhibit unstable behavior, but the underlying causes may differ.

The flakiness engine should therefore provide the historical failure information to the AI.

The AI should determine whether:

```text
Same underlying issue
```

or:

```text
Multiple different failure causes
```

better explains the behavior.

---

# 23. Failure Signature Integration

The flakiness engine should use FailureSignature information where available.

Example:

```text
Run 10 → FAIL → Signature A
Run 11 → PASS
Run 12 → FAIL → Signature A
Run 13 → PASS
Run 14 → FAIL → Signature A
```

This is strong evidence of a recurring failure pattern.

However:

```text
Flakiness
+
Same Signature
```

still does not automatically prove the root cause.

---

# 24. Environment Correlation

Flakiness analysis should consider environment information when available.

Example:

```text
Run 101 → PASS → QA
Run 102 → FAIL → QA
Run 103 → PASS → QA
Run 104 → FAIL → Staging
```

The system should not ignore environment differences.

Similarly:

```text
Run 101 → PASS → Chrome 140
Run 102 → FAIL → Chrome 141
Run 103 → PASS → Chrome 140
```

may indicate an environment/browser relationship rather than purely test-script flakiness.

---

# 25. Test Data Correlation

Where test-data metadata is available, the system should consider it.

Example:

```text
Run 101 → PASS → Data Set A
Run 102 → FAIL → Data Set B
Run 103 → PASS → Data Set A
Run 104 → FAIL → Data Set B
```

This may indicate a test-data issue rather than a generic flaky test.

The AI should use this information during failure analysis.

---

# 26. Time-Based Correlation

Where timestamps are available, the system may identify patterns such as:

```text
Failures occur during:
09:00–09:30
```

or:

```text
Failures began after:
Application build 2.7.4
```

The flakiness engine should preserve timestamps and relevant metadata.

It should not claim causation from correlation alone.

---

# 27. Flakiness Recommendation

The system may generate recommendations based on the flakiness assessment.

Examples:

```text
LOW
→ Continue monitoring

MODERATE
→ Review historical failures

HIGH
→ Investigate recurring failure pattern

CRITICAL
→ Consider quarantine/review
```

These are recommendations.

They are not automatic actions.

---

# 28. Quarantine Recommendation

A test may become eligible for quarantine review when:

```text
Flakiness Level = HIGH or CRITICAL
```

and sufficient historical evidence exists.

However:

```text
High flakiness
```

must not automatically disable the test.

The workflow is:

```text
High Flakiness
      ↓
Quarantine Recommendation
      ↓
Human Review
      ↓
Accept / Reject
```

---

# 29. Quarantine Rule

TestSentinel AI does not automatically:

* delete a test;
* modify a test;
* disable a test;
* remove a test from CI/CD.

The system only produces a recommendation unless an explicitly documented human-approved workflow exists.

---

# 30. Flakiness Status

Each TestCase may conceptually have a flakiness status:

```text
INSUFFICIENT_HISTORY
STABLE
LOW
MODERATE
HIGH
CRITICAL
```

`INSUFFICIENT_HISTORY` must be used when there are not enough valid executions.

---

# 31. Stable Test

A test may be considered stable when:

* sufficient history exists;
* outcomes are mostly consistent;
* transition frequency remains low;
* no significant recent instability exists.

Example:

```text
PASS
PASS
PASS
PASS
PASS
PASS
FAIL
PASS
PASS
PASS
```

This may have a low flakiness score despite one failure.

The failure itself must still be investigated separately.

---

# 32. High Flakiness Example

Example:

```text
PASS
FAIL
PASS
FAIL
PASS
FAIL
PASS
FAIL
PASS
FAIL
```

Possible transitions:

```text
9
```

Possible transitions:

```text
9
```

Flakiness:

```text
100%
```

This represents extremely unstable behavior.

The system should flag the test for investigation.

---

# 33. Persistent Failure Example

Example:

```text
FAIL
FAIL
FAIL
FAIL
FAIL
FAIL
FAIL
FAIL
FAIL
FAIL
```

Transitions:

```text
0
```

Flakiness:

```text
0%
```

Failure rate:

```text
100%
```

This is not a flaky test.

It is a consistently failing test.

This distinction is mandatory.

---

# 34. Mixed Pattern Example

Example:

```text
PASS
PASS
FAIL
FAIL
PASS
PASS
PASS
FAIL
PASS
PASS
```

The system should calculate:

* failure rate;
* transition rate;
* recent behavior;
* trend.

The user should be able to inspect the actual sequence.

---

# 35. Recent Window

For recent analysis, use the latest 10 valid PASS/FAIL executions when at least 10 valid executions exist.

If fewer than 10 but at least 5 valid executions exist:

```text
Use all available valid executions
```

If fewer than 5:

```text
INSUFFICIENT_HISTORY
```

---

# 36. Long-Term Window

The long-term calculation should use the available historical valid executions, subject to configured retention limits.

Example:

```text
All available valid executions:
250
```

The engine may calculate long-term flakiness over these executions.

The implementation must avoid loading unbounded history into memory unnecessarily.

---

# 37. Calculation Version

Every persisted flakiness result should record the calculation version.

Example:

```text
calculation_version:
1.0
```

This is important because the calculation methodology may change in future versions.

Historical results should remain interpretable.

---

# 38. Flakiness Result Data

A persisted flakiness result should conceptually contain:

```text
id
test_case_id

total_valid_executions
passed_executions
failed_executions

transition_count
possible_transitions

failure_rate
flakiness_score

flakiness_level

recent_execution_count
recent_transition_count
recent_flakiness_score

trend

calculation_version

calculated_at
```

The exact schema belongs to the database implementation.

---

# 39. Flakiness Calculation Example

Given:

```text
Executions:
PASS
FAIL
PASS
PASS
FAIL
PASS
```

Total valid executions:

```text
6
```

Failures:

```text
2
```

Failure rate:

```text
2 / 6 × 100
= 33.33%
```

Transitions:

```text
PASS → FAIL = 1
FAIL → PASS = 1
PASS → PASS = 0
PASS → FAIL = 1
FAIL → PASS = 1
```

Total transitions:

```text
4
```

Possible transitions:

```text
5
```

Flakiness:

```text
4 / 5 × 100
= 80%
```

Therefore:

```text
Failure Rate:
33.33%

Flakiness:
80%

Flakiness Level:
CRITICAL
```

This demonstrates why the two metrics must remain separate.

---

# 40. Flakiness and AI Classification

The flakiness engine and AI classification engine have different responsibilities.

## Flakiness Engine

Determines:

```text
Does the test exhibit unstable historical behavior?
```

## AI Analysis

Determines:

```text
Why does the failure appear to be happening?
```

Therefore:

```text
High Flakiness
```

does not automatically equal:

```text
Classification = Test-Script Issue
```

The AI must investigate the evidence.

---

# 41. Example: High Flakiness Caused by Environment

History:

```text
Run 1 → PASS
Run 2 → FAIL → Authentication service unavailable
Run 3 → PASS
Run 4 → FAIL → Authentication service unavailable
Run 5 → PASS
```

Flakiness engine:

```text
High Flakiness
```

AI:

```text
Likely Environment / Data Issue
```

This is a valid outcome.

---

# 42. Example: High Flakiness Caused by Test Script

History:

```text
Run 1 → PASS
Run 2 → FAIL → ElementNotFound
Run 3 → PASS
Run 4 → FAIL → ElementNotFound
Run 5 → PASS
```

The AI may determine:

```text
Flaky / Unstable Test
```

with a likely contributing cause:

```text
Test synchronization / locator instability
```

The primary classification and explanatory cause must remain distinguishable.

---

# 43. Example: High Flakiness with Application Instability

History:

```text
Run 1 → PASS
Run 2 → FAIL → HTTP 500
Run 3 → PASS
Run 4 → FAIL → HTTP 500
Run 5 → PASS
```

The AI may determine:

```text
Flaky / Unstable Test
```

or:

```text
Genuine Functional Defect
```

depending on the evidence.

The flakiness engine alone must not make this determination.

---

# 44. Flakiness Dashboard Data

The dashboard may display:

```text
Total Tests
Stable Tests
Low Flakiness
Moderate Flakiness
High Flakiness
Critical Flakiness
Tests Requiring Review
```

Example:

```text
Total Tests:
500

Stable:
420

Low:
35

Moderate:
25

High:
15

Critical:
5
```

These values must be calculated from actual persisted test history in production.

---

# 45. Flaky Test Detail View

When a user opens a flaky test, the system should show:

```text
Test Name

Flakiness Score
Flakiness Level
Failure Rate

Total Executions
Passed
Failed

Recent Flakiness
Trend

Execution Timeline

Failure Patterns

Environment Correlation

Test Data Correlation

Related Failure Signatures

AI Analysis

Recommendation
```

The purpose is to allow the QA engineer to understand why the test was flagged.

---

# 46. Flakiness Explanation

The system should be able to generate an understandable summary such as:

```text
This test failed 12 times in the last 50 valid executions.
Its outcome changed between PASS and FAIL 24 times across
49 possible transitions, resulting in a 48.98% flakiness score.
The recent 10 executions show increased instability.
```

The numerical values must come from the actual calculation engine.

The AI must not invent them.

---

# 47. Numerical Source of Truth

The following values must be generated by deterministic application logic:

```text
Total executions
Pass count
Fail count
Transition count
Possible transitions
Failure rate
Flakiness score
Flakiness level
Recent flakiness
Trend
```

The LLM must not be the authoritative calculator for these metrics.

The AI may explain the metrics.

It must not invent or independently calculate conflicting values.

---

# 48. AI and Flakiness Data Boundary

The AI may receive:

```text
Flakiness Score
Flakiness Level
Failure Rate
Execution History
Transition Pattern
Recent Trend
Failure Signatures
Environment Information
Test Data Information
```

The AI should use these values as structured evidence.

The AI must not replace the deterministic calculation with its own value.

---

# 49. Data Consistency Rule

The same TestCase must produce consistent flakiness calculations when the underlying execution history has not changed.

Given identical:

```text
Execution History
Calculation Version
Configuration
```

the result should be deterministic.

---

# 50. Recalculation

Flakiness should be recalculated when relevant historical data changes.

Possible triggers:

```text
New TestExecution ingested
Execution status corrected
Historical execution removed according to retention policy
Calculation configuration changed
User requests refresh
```

The system should avoid unnecessary recalculation of unrelated tests.

---

# 51. Recalculation Strategy

When a new execution is ingested:

```text
New Execution
      ↓
Identify TestCase
      ↓
Update Historical Sequence
      ↓
Recalculate Flakiness
      ↓
Update Flakiness Result
```

Only affected TestCases need to be recalculated.

---

# 52. Missing Historical Data

If historical execution data is incomplete:

```text
History:
Unknown / incomplete
```

the system must communicate the limitation.

It should not assume that missing executions were PASS or FAIL.

---

# 53. Duplicate Executions

Duplicate source executions must not artificially increase:

* execution count;
* failure count;
* transition count;
* flakiness score.

The ingestion system should identify duplicates before they enter the historical calculation.

---

# 54. Out-of-Order Executions

Execution ordering should be based on reliable timestamps or source execution ordering.

The system must not calculate transitions using arbitrary database insertion order.

Preferred ordering:

```text
Execution Timestamp
```

or a reliable source-provided sequence number where available.

---

# 55. Simultaneous Executions

If the same TestCase runs concurrently, execution ordering should be deterministic.

The implementation should use:

```text
timestamp
+
stable execution identifier
```

where necessary.

The exact implementation belongs in the ingestion/data-layer design.

---

# 56. Environment-Specific Flakiness

Where enough data exists, the system may support environment-specific views.

Example:

```text
QA:
Flakiness = 10%

Staging:
Flakiness = 70%
```

This can help identify environment-related instability.

However, the system should not automatically conclude that the environment is the root cause.

---

# 57. Browser / Platform-Specific Flakiness

Where metadata exists, the system may support breakdowns such as:

```text
Chrome:
High

Firefox:
Low
```

or:

```text
Windows:
High

Linux:
Low
```

This is contextual evidence.

It is not automatic root-cause proof.

---

# 58. Flakiness and Failure Clusters

A flaky test may have failures belonging to one or more FailureClusters.

Example:

```text
Test:
Checkout_Test

Failures:
  5 × Timeout Cluster
  3 × HTTP 500 Cluster
  2 × Locator Cluster
```

This suggests multiple instability patterns.

The AI should consider the distribution of failure types.

---

# 59. Flakiness and Failure Signatures

If repeated failures share the same FailureSignature:

```text
Repeated Failure
       ↓
Same Signature
       ↓
Recurring Pattern
```

the AI should investigate whether the recurring pattern has a common underlying cause.

This should increase explainability but should not be treated as automatic root-cause confirmation.

---

# 60. Flakiness Alerting

The system may flag tests when they cross a configured threshold.

Example:

```text
Flakiness Score >= 60%
```

The test may appear in:

```text
Tests Requiring Attention
```

This is a UI/analytics state.

It does not automatically modify the test.

---

# 61. Flakiness State Changes

Example:

```text
Stable
   ↓
Moderate
   ↓
High
   ↓
Critical
```

The system should preserve historical values where trend analysis requires them.

Example:

```text
Week 1:
12%

Week 2:
20%

Week 3:
43%

Week 4:
68%
```

This indicates worsening instability.

---

# 62. False Positive Prevention

The flakiness engine should avoid flagging tests based solely on:

* one failure;
* very small history;
* duplicate executions;
* skipped executions;
* blocked executions;
* missing historical data.

The engine should prefer:

```text
Insufficient Evidence
```

over:

```text
False Certainty
```

---

# 63. False Negative Consideration

The engine should also avoid assuming that a low flakiness score means the test is completely healthy.

Example:

```text
PASS
PASS
PASS
PASS
FAIL
```

Flakiness may be low, but the single failure could still be:

* a genuine defect;
* an environment issue;
* a test-script issue.

The failure still requires normal failure triage.

---

# 64. Separation of Concerns

The flakiness engine is responsible for:

```text
Historical execution behavior
```

The failure-analysis AI is responsible for:

```text
Likely failure cause
```

The recommendation system is responsible for:

```text
Suggested next action
```

The human is responsible for:

```text
Final consequential decision
```

These responsibilities must not be merged.

---

# 65. Flakiness Engine Output

A conceptual result:

```text
{
    test_case_id,
    total_valid_executions,
    passed_executions,
    failed_executions,
    transition_count,
    possible_transitions,
    failure_rate,
    flakiness_score,
    flakiness_level,
    recent_flakiness_score,
    trend,
    calculation_version,
    calculated_at
}
```

This result should be persisted according to `06_DATA_MODEL.md`.

---

# 66. API Boundary

The flakiness engine should expose application-level functionality.

Possible conceptual operations:

```text
Calculate Flakiness
Get Flakiness
Get Flakiness History
Get Flaky Tests
Refresh Flakiness
```

Exact API endpoint names belong in:

```text
10_API_SPECIFICATION.md
```

---

# 67. UI Boundary

The frontend may display:

```text
Flakiness Score
Flakiness Level
Failure Rate
Execution Sequence
Trend
History
Recommendation
```

The frontend must not independently calculate the authoritative flakiness score.

The backend is the source of truth.

---

# 68. Performance Requirements

The engine should be designed to handle large execution histories without unnecessarily loading every record into application memory.

Where appropriate:

* database queries should filter by TestCase;
* historical windows should be bounded;
* calculations should operate on relevant executions;
* indexes should support timestamp and TestCase queries;
* recalculation should be limited to affected tests.

The exact optimization strategy may be refined during implementation.

Correctness takes priority over premature optimization.

---

# 69. Auditability

For every persisted flakiness result, the system should be able to determine:

```text
Which executions were considered?
What calculation version was used?
When was it calculated?
What configuration/thresholds were used?
```

This makes the metric explainable.

---

# 70. Flakiness Calculation Versioning

If the calculation formula changes in the future:

```text
Version 1.0
```

and:

```text
Version 2.0
```

should remain distinguishable.

Historical results should not silently appear to have been calculated using the new methodology.

---

# 71. Example End-to-End Flakiness Workflow

```text
New Test Run
      ↓
Test Execution Stored
      ↓
Test Result = PASS / FAIL
      ↓
Identify TestCase
      ↓
Retrieve Historical Valid Executions
      ↓
Check Minimum History
      ↓
Calculate Pass/Fail Counts
      ↓
Calculate Transitions
      ↓
Calculate Failure Rate
      ↓
Calculate Flakiness Score
      ↓
Determine Flakiness Level
      ↓
Calculate Recent Flakiness
      ↓
Determine Trend
      ↓
Persist Result
      ↓
Update Dashboard
      ↓
If High/Critical:
    Create Review Signal
      ↓
AI Investigates Failure Causes
      ↓
Human Reviews Recommendation
```

---

# 72. Canonical Example

Given:

```text
Test:
Login_With_Invalid_Credentials

History:

Run 1   PASS
Run 2   PASS
Run 3   FAIL
Run 4   PASS
Run 5   FAIL
Run 6   PASS
Run 7   PASS
Run 8   FAIL
Run 9   PASS
Run 10  FAIL
```

Valid executions:

```text
10
```

Passes:

```text
6
```

Failures:

```text
4
```

Failure rate:

```text
4 / 10 × 100
= 40%
```

Transitions:

```text
PASS → PASS = 0
PASS → FAIL = 1
FAIL → PASS = 1
PASS → FAIL = 1
FAIL → PASS = 1
PASS → PASS = 0
PASS → FAIL = 1
FAIL → PASS = 1
PASS → FAIL = 1
```

Total transitions:

```text
6
```

Possible transitions:

```text
9
```

Flakiness:

```text
6 / 9 × 100
= 66.67%
```

Therefore:

```text
Failure Rate:
40%

Flakiness:
66.67%

Level:
CRITICAL
```

The system should then inspect the failure evidence to determine whether the instability is associated with:

* environment;
* data;
* test script;
* application behavior;
* or multiple causes.

---

# 73. What Claude Must Not Do

Claude must not:

1. Use failure rate as the only flakiness metric.
2. Classify one failure as flaky.
3. Treat every frequently failing test as flaky.
4. Let the LLM calculate the authoritative flakiness score.
5. Automatically disable tests.
6. Automatically modify test scripts.
7. Invent missing historical executions.
8. Treat skipped tests as failures.
9. Count duplicate executions twice.
10. Use arbitrary database insertion order for transitions.
11. Hide the execution sequence from users.
12. Treat high flakiness as proof of a test-script issue.
13. Treat matching failure signatures as guaranteed root cause.
14. Fabricate numerical metrics.
15. Present demo metrics as real production metrics.

---

# 74. Final Flakiness Principle

The core principle of the TestSentinel AI flakiness engine is:

```text
HISTORICAL EXECUTION BEHAVIOR
            ↓
   DETECT INCONSISTENCY
            ↓
     MEASURE FLAKINESS
            ↓
    EXPLAIN THE PATTERN
            ↓
   INVESTIGATE THE CAUSE
            ↓
    RECOMMEND ACTION
            ↓
      HUMAN REVIEW
```

The flakiness engine determines **whether unstable behavior exists**.

The AI determines **what may be causing that behavior**.

The human determines **what action should ultimately be taken**.

This separation is mandatory.

A flaky test is not automatically a bad test script, and a high flakiness score is not proof of a root cause.

The system must remain evidence-driven throughout.

````