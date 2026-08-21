````markdown
# TestSentinel AI — Project Context

## 1. Project Identity

**Project Name:** TestSentinel AI

**Product Type:** AI-powered automated test failure triage and quality intelligence platform.

**Primary Objective:**  
TestSentinel AI analyzes failures produced by automated software test executions and helps QA (Quality Assurance) teams determine the most likely cause of each failure, supported by available evidence and historical test behavior.

The system is designed to reduce manual failure-triage effort, reduce false-positive defects sent to developers, identify chronically flaky tests, and accelerate the creation of genuine defect reports.

---

## 2. Core Problem

Modern QA teams execute large automated test suites using tools such as UFT (Unified Functional Testing), Selenium, and API testing frameworks.

A test failure does not necessarily mean that the application contains a defect.

A failed test may be caused by:

- A genuine functional defect in the application
- A flaky or unstable test
- An environment or test-data problem
- A test-script problem such as a broken locator or outdated assertion

QA engineers currently spend significant time manually examining:

- Failure logs
- Error messages
- Stack traces
- Screenshots
- Test execution metadata
- Previous pass/fail results
- Repeated failure patterns

This creates:

- High manual triage effort
- False-positive defects reported to developers
- Flaky tests that remain unnoticed
- Reduced trust in automated test suites
- Delays in creating genuine defect reports
- Difficulty identifying which tests or suites need maintenance

TestSentinel AI is intended to solve this failure-triage problem.

---

## 3. Product Vision

TestSentinel AI should act as an intelligent QA failure-triage assistant.

Its central question is:

> **"A test failed. What most likely caused the failure, what evidence supports that conclusion, how confident is the system, and what should QA do next?"**

The platform should convert raw automated test failures into:

**Evidence → Analysis → Classification → Explanation → Recommendation → QA Action**

The system is **advisory and human-in-the-loop**. It assists QA engineers but does not replace their final judgment.

---

## 4. Core Workflow

The intended end-to-end workflow is:

```text
Automated Test Execution
        |
        v
Test Results / Logs / Screenshots / Stack Traces
        |
        v
TestSentinel AI Ingestion
        |
        v
Framework Detection + Parsing
        |
        v
Normalized Test Result
        |
        v
Historical Test Data Retrieval
        |
        v
Failure Evidence Analysis
        |
        v
AI Failure Classification
        |
        +----------------------+----------------------+----------------------+
        |                      |                      |
        v                      v                      v
Genuine Functional       Flaky / Unstable       Environment / Data
Defect                   Test                   Issue
        |                      |                      |
        v                      v                      v
Jira Defect Draft        Quarantine / Review    Review Recommendation
        |
        v
QA Review / Approval
        |
        v
Jira Submission
````

Test-script issues are also a primary classification and follow the same analysis and review workflow.

---

## 5. Required Failure Classifications

Every failure with sufficient evidence should be classified into one of these four categories.

### 5.1 Genuine Functional Defect

The application under test is likely behaving incorrectly.

Examples:

* Incorrect business logic
* Incorrect application response
* Incorrect calculation
* Application returns an unexpected error
* UI displays incorrect behavior
* Expected functionality does not work

Example:

```text
Expected:
Order should be successfully placed.

Actual:
Checkout returns HTTP 500.

Historical behavior:
The test was previously stable and passing.

Likely classification:
Genuine Functional Defect
```

---

### 5.2 Flaky / Unstable Test

The test behaves inconsistently across multiple executions and there is insufficient evidence of a consistent application defect.

Example:

```text
PASS
PASS
FAIL
PASS
FAIL
PASS
PASS
FAIL
```

Potential indicators include:

* Repeated pass/fail transitions
* Intermittent timeouts
* Timing or synchronization problems
* Race conditions
* Non-deterministic behavior
* Unstable dependencies
* Poor test isolation

**Important:** A single failure must not automatically be classified as flaky. Flakiness should be determined using historical execution behavior and evidence of instability.

For flaky tests, TestSentinel AI should recommend **quarantine/review** rather than treating the failure as a genuine application defect.

The system must not automatically rewrite or fix the test.

---

### 5.3 Environment / Data Issue

The failure is likely caused by the environment, infrastructure, external dependency, configuration, or test data rather than the application's functional behavior.

Examples:

* Connection timeout
* Database unavailable
* Service unavailable
* HTTP 503 caused by unavailable infrastructure
* DNS/network failure
* Authentication service unavailable
* Missing test data
* Invalid environment configuration
* External dependency failure

These failures should generally not be raised as application defects without appropriate evidence.

---

### 5.4 Test-Script Issue

The automated test itself is likely incorrect, outdated, or broken.

Examples:

* Broken Selenium locator
* Element cannot be found because a locator is outdated
* Outdated assertion
* Incorrect expected value in the test
* Test references a removed UI element
* Incorrect test configuration

Example:

```text
Test expects:
"Order Successful"

Application displays:
"Order Placed Successfully"

Likely classification:
Outdated Test Assertion
```

The system should identify and explain the likely issue but must not automatically modify the test script.

---

## 6. Evidence Used for AI Analysis

The AI should use available evidence such as:

* Failure logs
* Error messages
* Stack traces
* Screenshots
* Test name
* Test status
* Execution timestamp
* Test duration
* Framework information
* Environment information
* Test metadata
* Historical pass/fail patterns
* Previous failure signatures
* Similar failures from other tests
* HTTP status codes
* Exception types
* Assertion differences
* Locator-related errors
* Timeout patterns

The AI must distinguish between:

1. **Observed evidence**
2. **Inference based on evidence**
3. **Recommendation**

The system must never invent missing logs, screenshots, stack traces, historical results, or reproduction steps.

If the available evidence is insufficient for a reliable classification, the system should clearly communicate that limitation and recommend human review.

---

## 7. AI Output Requirements

For every analyzed failure, the system should provide, where sufficient evidence exists:

### Classification

One of:

* Genuine Functional Defect
* Flaky / Unstable Test
* Environment / Data Issue
* Test-Script Issue

### Confidence

A clearly labeled AI-derived confidence score or confidence level.

### Explanation

A concise explanation of why the failure received the classification.

### Supporting Evidence

Specific evidence from the available test artifacts and historical data.

### Historical Context

Relevant previous behavior of the same test.

### Recommended Action

The next appropriate QA action.

Example:

```text
Classification:
Flaky / Unstable Test

Confidence:
High

Why:
The test has failed 6 times in its last 30 executions,
while passing the remaining executions. The failures show
the same intermittent timeout signature.

Supporting Evidence:
- 6 failures in 30 executions
- Repeated pass/fail transitions
- Same timeout signature
- No consistent application error detected

Recommended Action:
Quarantine for review and investigate test synchronization.
```

---

## 8. Historical Intelligence

Historical test execution data is a core component of TestSentinel AI.

For each test, the platform should be able to analyze:

* Total executions
* Passed executions
* Failed executions
* Pass rate
* Failure rate
* Historical pass/fail sequence
* Failure frequency
* Repeated failure signatures
* Recent behavior
* Flakiness trend
* Previous AI classifications
* Previous human QA corrections or confirmations

Historical information should be used to improve the analysis of current failures.

A test that consistently fails is different from a test that alternates unpredictably between PASS and FAIL.

---

## 9. Flakiness Tracking

TestSentinel AI must track test stability over multiple executions.

The platform should provide test-level and suite-level metrics such as:

* Total runs
* Passed runs
* Failed runs
* Pass rate
* Failure rate
* Flakiness metric
* Recent instability
* Historical trend
* Number of quarantine/review recommendations

The exact mathematical definition and implementation of the flakiness metric will be specified separately in:

`08_FLAKINESS_ENGINE.md`

The implementation must not incorrectly equate every failure with flakiness.

The purpose of flakiness tracking is to identify tests that repeatedly behave inconsistently and therefore reduce confidence in the automation suite.

---

## 10. Quarantine / Review Recommendation

When historical behavior provides sufficient evidence that a test is unstable, TestSentinel AI should flag it for:

**Quarantine / Review**

The system should explain:

* Why the test appears flaky
* Historical failure frequency
* Relevant failure pattern
* Common failure signature
* Recommended next action

The system must not automatically:

* Delete the test
* Disable the test permanently
* Rewrite the test
* Modify the test code
* Claim that the test has been fixed

The platform only identifies and recommends.

---

## 11. Jira Defect Drafting

For failures classified as genuine functional defects, TestSentinel AI should generate a structured Jira defect draft.

The draft should contain, where available:

* Title
* Summary
* Description
* Test name
* Test run identifier
* Environment
* Expected result
* Actual result
* Reproduction steps
* Error message
* Relevant stack trace
* Relevant logs
* Screenshot references
* Failure evidence
* AI classification
* AI confidence
* Relevant historical context

Reproduction steps should be derived from available failure information. The AI must not invent steps that are unsupported by the provided evidence.

### Required Jira workflow

```text
Failure
   |
   v
AI Analysis
   |
   v
Genuine Functional Defect
   |
   v
Jira Draft Generated
   |
   v
QA Reviews / Edits
   |
   +------ Reject / Modify
   |
   +------ Approve
              |
              v
        Jira Issue Created
```

**Human approval is mandatory before Jira submission.**

TestSentinel AI must not silently create Jira defects.

---

## 12. Failure Patterns and Clustering

TestSentinel AI should identify recurring failure signatures where possible.

A failure signature may be based on combinations of:

* Exception type
* Error message
* HTTP status
* Stack trace characteristics
* Endpoint
* Application component
* Locator
* Assertion mismatch
* Timeout pattern
* Environment indicators

Similar failures may be grouped into failure clusters.

Example:

```text
Failure Cluster:
Payment Service HTTP 500

Affected Tests:
14

Occurrences:
31
```

This helps QA identify when many failed tests may be related to a common underlying issue.

Failure clustering is an enhancement to the core triage capability and must remain focused on reducing investigation effort and failure noise.

---

## 13. Suite Health

TestSentinel AI should provide health information for both individual tests and complete test suites.

Useful suite-health indicators include:

* Pass rate
* Failure rate
* Flakiness
* Genuine defect count
* Environment/data issue count
* Test-script issue count
* Tests recommended for quarantine/review
* Recurring failure patterns
* Historical trends

A suite health score may be provided if it is based on clearly defined and documented metrics.

The health dashboard should help QA leads identify which suites require attention or maintenance.

---

## 14. Target Users

### QA Testers

Use the system to:

* Upload test results
* Investigate failures
* Review AI classifications
* Inspect evidence
* Review historical behavior
* Review Jira drafts
* Approve or reject recommendations
* Provide feedback on AI classifications

### QA Leads

Use the system to:

* Monitor suite health
* Identify flaky tests
* Track trends
* Identify recurring failure patterns
* Prioritize automation maintenance
* Review overall triage performance

### Developers

Benefit from:

* Fewer false-positive defects
* Better defect descriptions
* Reproduction steps
* Relevant evidence
* Clear failure context

---

## 15. Supported Test Result Sources

The initial system should support structured or parseable results from:

### UFT

UFT = Unified Functional Testing.

Possible source formats include structured UFT / ALM (Application Lifecycle Management) exports.

### Selenium

Possible sources include:

* JUnit XML
* TestNG XML
* Structured Selenium reports
* Selenium logs

### API Testing

Possible sources include:

* Postman
* Newman
* REST-assured
* JSON reports
* Structured API test logs

The parser architecture must be modular so additional testing frameworks can be added later without redesigning the core triage engine.

---

## 16. Normalized Test Representation

Because different frameworks produce different result formats, TestSentinel AI should normalize supported inputs into a common internal representation.

Conceptually, a normalized test result may contain:

```text
Test Run
    |
    +-- Test Case
          |
          +-- Test Name
          +-- Framework
          +-- Status
          +-- Timestamp
          +-- Duration
          +-- Error Message
          +-- Stack Trace
          +-- Logs
          +-- Screenshot
          +-- Environment
          +-- Metadata
```

The detailed schema will be defined in the system architecture and database documentation.

---

## 17. Product Dashboard

The dashboard should provide actionable information rather than only decorative charts.

It should allow QA users to understand:

* Total tests executed
* Total failures
* Failure category distribution
* Genuine defects
* Flaky tests
* Environment/data issues
* Test-script issues
* Tests recommended for quarantine/review
* Suite health
* Flakiness trends
* Recurring failure clusters
* Recent test runs

Users should be able to navigate from high-level metrics to individual failure analysis.

---

## 18. Expected Business Outcomes

TestSentinel AI should achieve the following outcomes:

### Reduced manual triage time

QA spends less time manually inspecting repetitive failures.

### Fewer false-positive defects

Development teams receive fewer invalid defects caused by flaky tests or environment issues.

### Earlier flaky-test detection

Chronically unstable tests are surfaced before they significantly damage trust in automation.

### Faster defect creation

Genuine failures receive structured Jira drafts with relevant evidence and reproduction information.

### Improved automation-suite reliability

QA leads can identify which tests and suites require maintenance.

### Historical organizational intelligence

Past failure patterns and QA feedback are retained and can be used in future analysis.

---

## 19. Management-Defined Scope

### In Scope

* Ingestion of automated test execution results
* UFT result ingestion
* Selenium result ingestion
* API test result ingestion
* JSON/XML/log parsing
* Failure classification
* Genuine defect identification
* Flaky-test identification
* Environment/data issue identification
* Test-script issue identification
* Historical pass/fail analysis
* Flakiness tracking
* Quarantine/review recommendation
* Per-test and per-suite reporting
* AI-generated Jira defect drafts
* Human confirmation before Jira submission

### Out of Scope

* Test case generation
* Test execution
* Automatic test-script repair
* Automatic flaky-test repair
* Automatic rewriting of locators or assertions
* Complete defect lifecycle management
* Automatic retest orchestration
* Production changes
* Autonomous QA decision-making

These scope boundaries must be respected throughout development.

---

## 20. Key Assumptions

The system assumes:

1. Test frameworks provide structured or parseable logs/results.
2. Failure artifacts contain enough information for useful analysis.
3. Historical execution data is available for at least several cycles when flakiness analysis is required.
4. Environment/data issues can often be inferred from recognizable failure patterns.
5. QA reviews AI-generated defect drafts before submission.
6. External integrations such as Jira require appropriate credentials and configuration.
7. The system may not always have enough evidence for a definitive classification.
8. The AI must explicitly communicate uncertainty when evidence is insufficient.
9. Historical data should improve context, but historical correlation must not be treated as absolute proof of root cause.

---

## 21. Technology Direction

The management-provided technology direction is:

### Frontend

React.js

### Backend

Python with FastAPI.

### AI

Claude API and/or OpenAI API for:

* Failure analysis
* Failure classification
* Explanation generation
* Defect draft generation

The AI provider should ideally be abstracted behind a service interface so the underlying model can be changed without redesigning the application.

### Storage

PostgreSQL for persistent application data, including:

* Test runs
* Test cases
* Test results
* Failure records
* Historical executions
* Classifications
* Flakiness information
* AI analysis
* Human feedback
* Jira information

### Integrations

Potential integrations include:

* Jira REST API
* Atlassian MCP where appropriate
* Jenkins
* Azure DevOps

The detailed technology and architecture decisions will be defined in later documentation.

---

## 22. AI Safety and Reliability Rules

The AI must follow these rules:

1. Never invent evidence.
2. Never invent historical test results.
3. Never invent screenshots or logs.
4. Never invent reproduction steps.
5. Never claim to have accessed an external system unless the system actually provided that access.
6. Clearly distinguish evidence from inference.
7. Clearly communicate uncertainty.
8. Use historical behavior when available.
9. Do not classify a test as flaky solely because it failed once.
10. Do not automatically modify test scripts.
11. Do not automatically create Jira defects without human approval.
12. Do not make production changes.
13. Preserve traceability between AI decisions and their supporting evidence.

When evidence is insufficient, the system should prefer:

**"Insufficient evidence — Human Review Required"**

over an unsupported confident classification.

---

## 23. Human-in-the-Loop Principle

TestSentinel AI is an assistant, not an autonomous replacement for QA engineers.

The system should make it easier for QA to make decisions by providing:

**Evidence + Historical Context + AI Analysis + Recommendation**

The final decision remains with the authorized human user.

Important actions such as Jira submission must require explicit user confirmation.

---

## 24. Product Quality Expectations

TestSentinel AI must be developed as a coherent software product, not merely as a collection of UI screens or an LLM chatbot.

The final application should prioritize:

* Correct functionality
* Reliable data flow
* Clear architecture
* Maintainable code
* Modular components
* Secure handling of credentials
* Real persistence
* Proper API validation
* Meaningful error handling
* Good user experience
* Explainable AI results
* Testability
* Observability
* Integration readiness
* Professional visual design

Demo data may be provided for demonstrations, but it must be clearly separated from real user data and must never be presented as real production data.

---

## 25. Definition of a Successful Product

A successful TestSentinel AI implementation should allow a QA user to:

1. Upload or ingest a realistic automated test execution result.
2. Parse supported test-result data.
3. Identify failed tests.
4. Retrieve historical information for relevant tests.
5. Analyze logs, stack traces, screenshots, and metadata where available.
6. Classify failures into the four required categories when sufficient evidence exists.
7. Understand why the AI made the classification.
8. View supporting evidence.
9. View an AI confidence indication.
10. Identify flaky tests using historical behavior.
11. View flakiness trends.
12. Receive quarantine/review recommendations for unstable tests.
13. Generate a Jira defect draft for genuine functional defects.
14. Review and edit the draft.
15. Explicitly approve Jira submission.
16. View test-level and suite-level health.
17. Identify recurring failure patterns.
18. Preserve historical failure information for future analysis.
19. Provide human feedback on AI classifications.
20. Use the platform without requiring the AI to execute or modify the underlying tests.

---

## 26. Final Product Definition

TestSentinel AI is:

> **An AI-powered test failure triage and quality intelligence platform that ingests automated test execution results, analyzes failure evidence and historical behavior, classifies failures as genuine functional defects, flaky/unstable tests, environment/data issues, or test-script issues, explains the reasoning behind its decision, tracks test and suite health over time, recommends quarantine for unstable tests, and generates human-reviewable Jira defect drafts for genuine failures.**

The central value proposition is:

```text
Raw Automated Test Failures
            |
            v
     TestSentinel AI
            |
            v
Evidence + Historical Intelligence
            |
            v
    AI Failure Analysis
            |
            v
Explainable Classification
            |
            +------------------+------------------+
            |                  |                  |
            v                  v                  v
      Genuine Defect       Flaky Test       Environment /
            |                  |              Data / Script
            v                  v                  |
       Jira Draft        Quarantine /             v
            |               Review              Review
            v
       QA Approval
```

**The purpose of the product is not simply to detect failures. It is to reduce the amount of human effort required to understand failures and help QA teams make faster, better, evidence-backed decisions.**

---

## 27. Instructions for AI Development Agents

Any AI coding agent working on TestSentinel AI must read and understand this document before making implementation decisions.

The agent must:

* Treat this document as the authoritative high-level product context.
* Preserve the management-defined scope.
* Not invent requirements.
* Not remove mandatory requirements.
* Not introduce unrelated features.
* Not make major architectural decisions based only on assumptions.
* Refer to the detailed documents in `/docs` for implementation-specific requirements.
* Keep all components consistent with the overall product vision.
* Maintain the human-in-the-loop requirement.
* Maintain the four required failure classifications.
* Preserve evidence traceability.
* Avoid fabricated AI outputs.
* Avoid hardcoded production credentials.
* Keep demo functionality clearly separated from real integrations.
* Update implementation documentation when significant architectural or functional changes are made.

Before implementing a feature, the agent should determine:

1. What requirement does the feature satisfy?
2. Which documented workflow does it belong to?
3. What data does it consume?
4. What data does it produce?
5. Which existing components does it interact with?
6. How will it affect the end-to-end product?
7. Does it remain within the defined scope?

The objective is to build **one integrated, production-quality TestSentinel AI platform**, not a collection of disconnected demonstrations.

```
```
