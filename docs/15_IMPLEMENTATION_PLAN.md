# 15 — IMPLEMENTATION PLAN

## 1. Purpose

This document defines the implementation strategy and build sequence for **TestSentinel AI**.

Its purpose is to ensure that the project is implemented as **one coherent, working product**, rather than as a collection of disconnected frontend screens, backend endpoints, AI prompts, or demonstrations.

This document must be read together with all preceding project documentation:

```text
00_PROJECT_CONTEXT.md
01_PROBLEM_STATEMENT.md
02_REQUIREMENTS.md
03_FEATURE_SPECIFICATION.md
04_USER_WORKFLOWS.md
05_SYSTEM_ARCHITECTURE.md
06_DATA_MODEL.md
07_AI_ARCHITECTURE.md
08_FLAKINESS_ENGINE.md
09_INGESTION_AND_PARSING.md
10_API_SPECIFICATION.md
11_FRONTEND_UI.md
12_JIRA_INTEGRATION.md
13_TESTING_AND_ACCEPTANCE.md
14_DEPLOYMENT_AND_CONFIGURATION.md
```

These documents collectively define the product.

This document defines **how the implementation should proceed**.

---

# 2. Primary Implementation Objective

The implementation objective is:

> Build a complete, integrated, reliable, evidence-driven TestSentinel AI platform that satisfies the documented problem, requirements, features, workflows, architecture, data model, AI behavior, ingestion pipeline, user interface, integrations, and acceptance criteria.

The final result must not be:

```text
A collection of mock screens
```

or:

```text
A generic AI chatbot
```

or:

```text
A frontend prototype with fake backend behavior
```

or:

```text
A backend that is disconnected from the UI
```

It must be one connected product.

---

# 3. Source-of-Truth Hierarchy

When making an implementation decision, Claude must use the following authority order:

```text
1. 01_PROBLEM_STATEMENT.md
2. 00_PROJECT_CONTEXT.md
3. 02_REQUIREMENTS.md
4. 03_FEATURE_SPECIFICATION.md
5. 04_USER_WORKFLOWS.md
6. 05_SYSTEM_ARCHITECTURE.md
7. 06_DATA_MODEL.md
8. 07_AI_ARCHITECTURE.md
9. 08_FLAKINESS_ENGINE.md
10. 09_INGESTION_AND_PARSING.md
11. 10_API_SPECIFICATION.md
12. 11_FRONTEND_UI.md
13. 12_JIRA_INTEGRATION.md
14. 13_TESTING_AND_ACCEPTANCE.md
15. 14_DEPLOYMENT_AND_CONFIGURATION.md
```

If two documents appear to conflict:

1. Do not silently choose an interpretation.
2. Check the higher-priority document.
3. Preserve the higher-priority requirement.
4. Identify the inconsistency.
5. Make the minimum implementation change required.
6. Update the affected documentation if a genuine product decision changes.

The management-defined problem statement remains the ultimate source of the product problem and scope.

---

# 4. Documentation-First Rule

Before writing implementation code, Claude must read and understand the relevant documentation.

For a feature, Claude should identify:

```text
Requirement
   ↓
Feature
   ↓
Workflow
   ↓
Architecture
   ↓
Data Model
   ↓
AI / Business Logic
   ↓
API
   ↓
Frontend
   ↓
Testing
```

Claude must not begin coding a feature based only on its name or a short user request.

---

# 5. Repository-First Rule

Before creating or modifying code, Claude must inspect the existing repository.

It must determine:

```text
What already exists?
What is working?
What is incomplete?
What architecture is already implemented?
What data structures already exist?
What dependencies already exist?
What tests already exist?
What configuration already exists?
```

Claude must not unnecessarily replace working code simply because it prefers a different structure.

---

# 6. Existing-Code Preservation

When working in an existing repository:

* preserve working functionality;
* avoid unnecessary rewrites;
* avoid changing unrelated modules;
* avoid removing existing features without a documented reason;
* preserve existing data structures where they remain compatible;
* make incremental changes where practical.

A refactor is justified when it is required for correctness, maintainability, or alignment with the documented architecture.

---

# 7. Implementation Strategy

The recommended build order is:

```text
Phase 0 — Documentation and Repository Review
        ↓
Phase 1 — Project Foundation
        ↓
Phase 2 — Database and Domain Model
        ↓
Phase 3 — Backend Application Foundation
        ↓
Phase 4 — Test-Result Ingestion
        ↓
Phase 5 — Historical Intelligence
        ↓
Phase 6 — Flakiness Engine
        ↓
Phase 7 — AI Failure Analysis
        ↓
Phase 8 — Failure Signatures and Clustering
        ↓
Phase 9 — Human Review
        ↓
Phase 10 — Jira Integration
        ↓
Phase 11 — Frontend Application
        ↓
Phase 12 — Analytics and Dashboard
        ↓
Phase 13 — End-to-End Integration
        ↓
Phase 14 — Testing and Hardening
        ↓
Phase 15 — Demo and Deployment Readiness
```

The exact order inside a phase may change if dependencies require it.

---

# 8. Phase 0 — Documentation and Repository Review

Before implementation:

### Step 1

Read the complete documentation set.

### Step 2

Inspect the repository structure.

### Step 3

Identify:

```text
Frontend
Backend
Database
Existing APIs
Existing components
Existing tests
Configuration
Environment files
Documentation
Assets
```

### Step 4

Create an implementation map showing:

```text
Documented Requirement
      ↓
Implementation Component
      ↓
Status
```

The implementation map may be maintained internally or as project documentation where useful.

### Completion condition

Claude understands:

```text
What the product is
What must be built
What must not be built
What already exists
What remains to be implemented
```

---

# 9. Phase 1 — Project Foundation

Establish the technical foundation.

Expected areas:

```text
Repository structure
Frontend project
Backend project
Configuration system
Environment handling
Database connection
Common application models
Logging
Error handling
Health checks
Development setup
```

The project should be able to start successfully before higher-level features are implemented.

### Completion condition

The application can:

```text
Start backend
Start frontend
Connect to PostgreSQL
Validate configuration
Expose health endpoint
Render base frontend shell
```

---

# 10. Phase 2 — Database and Domain Model

Implement the logical entities from `06_DATA_MODEL.md`.

Core entities should include, where applicable:

```text
TestRun
TestSuite
TestCase
TestExecution
Failure
Evidence
FailureSignature
FailureCluster
AIAnalysis
Recommendation
HumanReview
HumanFeedback
QuarantineReview
JiraDraft
JiraIssue
Environment
Integration
```

Implement:

* primary keys;
* relationships;
* foreign keys;
* required constraints;
* indexes;
* status values;
* timestamps;
* migration support.

### Completion condition

The system can persist and retrieve a complete test run and its executions/failures without relying on mock data.

---

# 11. Phase 3 — Backend Foundation

Implement the FastAPI application structure.

Establish:

```text
API routing
Request validation
Response schemas
Application services
Persistence layer
Error handling
Configuration
Health checks
Dependency management
```

Create clear boundaries between:

```text
API
Application Services
Domain/Data
AI
Integrations
Persistence
```

### Completion condition

The backend can reliably expose basic TestRun, TestCase, TestExecution, and Failure data through documented API contracts.

---

# 12. Phase 4 — Test-Result Ingestion

Implement the ingestion pipeline defined in:

```text
09_INGESTION_AND_PARSING.md
```

Build:

```text
Upload
   ↓
Validation
   ↓
Format Detection
   ↓
Parser Selection
   ↓
Parsing
   ↓
Normalization
   ↓
Validation
   ↓
Persistence
```

Initial supported input families should follow the documented scope.

Do not claim support for formats that have not been implemented and tested.

### Completion condition

A realistic supported test-result file can enter the system and produce:

```text
TestRun
TestCases
TestExecutions
Failures
Evidence
```

with correct relationships.

---

# 13. Phase 5 — Historical Intelligence

Implement historical test execution retrieval.

Support:

```text
Same-test history
Pass/fail sequence
Previous failures
Failure signatures
Relevant historical context
Historical classifications
Human feedback
```

Historical data must be retrieved from persisted records.

Do not create fake historical summaries.

### Completion condition

A failure can be opened and the system can show what happened to the same test in previous executions.

---

# 14. Phase 6 — Flakiness Engine

Implement the deterministic flakiness engine exactly according to:

```text
08_FLAKINESS_ENGINE.md
```

The engine must calculate:

```text
Valid execution count
Pass count
Failure count
Failure rate
Transition count
Possible transitions
Flakiness score
Flakiness level
Recent flakiness
Trend
Calculation version
```

The application code must be the authoritative calculator.

The LLM must never become the authoritative calculator for these metrics.

### Completion condition

The engine passes the documented deterministic flakiness test cases and can provide explainable results for real historical executions.

---

# 15. Phase 7 — AI Failure Analysis

Implement the AI architecture defined in:

```text
07_AI_ARCHITECTURE.md
```

The pipeline must be:

```text
Failure
   ↓
Evidence Preparation
   ↓
Historical Context Retrieval
   ↓
Context Construction
   ↓
AI Provider
   ↓
Structured Output
   ↓
Output Validation
   ↓
AIAnalysis Persistence
```

The AI must support:

```text
Genuine Functional Defect
Flaky / Unstable Test
Environment / Data Issue
Test-Script Issue
Needs Human Review
```

The application must validate AI outputs before accepting them.

### Completion condition

A realistic failure can be analyzed and produces a structured, persisted, evidence-backed result.

---

# 16. AI Provider Abstraction

Implement the AI provider boundary before scattering provider-specific code.

Conceptually:

```text
AIAnalysisService
      ↓
Provider Interface
      ├── Claude Adapter
      └── OpenAI Adapter
```

The active provider should be selected through configuration.

Do not make the whole application dependent on one provider's SDK.

---

# 17. Phase 8 — Failure Signatures and Clustering

Implement:

```text
FailureSignature
FailureCluster
```

according to the documented architecture.

The purpose is to:

```text
Normalize recurring failure patterns
       ↓
Identify similar failures
       ↓
Reduce repetitive investigation
```

Do not treat similarity as confirmed root cause.

### Completion condition

Similar real failures can be grouped and inspected while maintaining traceability back to the individual failures.

---

# 18. Phase 9 — Human Review

Implement human-review workflows for:

```text
AI classification
AI recommendations
Quarantine recommendations
Jira drafts
```

Support:

```text
Accept
Override
Reject
Needs More Investigation
```

The original AI decision must remain stored.

The human decision must be stored separately.

### Completion condition

A QA user can review and override an AI result without modifying the original evidence or erasing the AI analysis.

---

# 19. Phase 10 — Jira Integration

Implement Jira behavior according to:

```text
12_JIRA_INTEGRATION.md
```

The workflow must be:

```text
Genuine Defect
      ↓
Jira Draft
      ↓
Human Review
      ↓
Approval
      ↓
Backend Validation
      ↓
Jira API
      ↓
Issue Created
```

The backend must enforce approval.

The frontend must not be trusted to enforce it.

### Completion condition

A real or controlled test Jira environment can successfully create one correctly linked issue after explicit human approval.

---

# 20. Phase 11 — Frontend Application

Implement the frontend according to:

```text
11_FRONTEND_UI.md
```

Do not begin by making isolated decorative screens.

Build the frontend around actual backend data.

Recommended order:

```text
Application Shell
      ↓
Dashboard
      ↓
Test Runs
      ↓
Failure List
      ↓
Failure Detail
      ↓
Evidence Explorer
      ↓
Test Detail
      ↓
Flaky Tests
      ↓
Clusters
      ↓
Jira Drafts
      ↓
Analytics
      ↓
Integrations
      ↓
Settings
```

### Completion condition

A user can perform the documented workflows entirely through the UI.

---

# 21. Phase 12 — Dashboard and Analytics

Once underlying data is real, implement dashboard and analytics.

Do not build charts first and create data later.

The dashboard must be derived from:

```text
Persisted Test Runs
Persisted Test Executions
Failures
AI Analyses
Flakiness Results
Reviews
Jira Records
```

### Completion condition

Every major dashboard metric can be traced back to real underlying data.

---

# 22. Phase 13 — End-to-End Integration

At this stage, connect the complete chain:

```text
Upload
  ↓
Parse
  ↓
Normalize
  ↓
Persist
  ↓
Historical Retrieval
  ↓
Flakiness
  ↓
AI Analysis
  ↓
Classification
  ↓
Explanation
  ↓
Recommendation
  ↓
Human Review
  ↓
Jira / Quarantine / Investigation
  ↓
Historical Record
  ↓
Analytics
```

This is the most important integration phase.

No major workflow should remain simulated unless explicitly identified as Demo Mode.

---

# 23. Phase 14 — Testing and Hardening

Use:

```text
13_TESTING_AND_ACCEPTANCE.md
```

as the acceptance authority.

Run:

```text
Unit Tests
Integration Tests
API Tests
AI Evaluation Tests
Frontend Tests
Security Tests
End-to-End Tests
Regression Tests
```

Fix defects before moving to final demo hardening.

---

# 24. Phase 15 — Demo and Deployment Readiness

The final stage must validate:

```text
Demo Mode
Seed Data
Startup
Configuration
Environment Variables
Health Checks
UI Navigation
Complete Demo Workflow
Error Handling
External Integration Behavior
```

The demonstration must exercise actual product workflows.

Static screenshots must not substitute for working behavior unless the documentation explicitly states that a particular external system is simulated.

---

# 25. P0 Priority Rule

P0 functionality must be completed and validated before spending significant effort on P1/P2 features.

The P0 feature set includes the documented core capabilities such as:

```text
Dashboard
Test-result ingestion
Framework/format detection
Parsing
Test-run management
Failure identification
AI failure analysis
Four-way classification
Evidence display
Historical test information
Flakiness tracking
Quarantine/review recommendation
Jira defect drafting
Human Jira approval
Test-level health
Suite-level health
PostgreSQL persistence
Error handling
```

P1 and P2 functionality must not destabilize P0.

---

# 26. Feature Implementation Order

Within each feature, use:

```text
1. Domain/Data
2. Backend Service
3. API
4. Tests
5. Frontend
6. Integration
7. Acceptance
```

Do not build an elaborate frontend for functionality whose backend behavior has not been defined.

---

# 27. Vertical-Slice Principle

Where practical, prefer implementing complete vertical slices.

Example:

```text
Failure Analysis Slice

Database
  ↓
Backend Service
  ↓
AI Service
  ↓
API
  ↓
Frontend
  ↓
Tests
```

This is preferable to implementing:

```text
Entire Frontend First
```

followed later by:

```text
Entire Backend
```

because vertical slices expose integration problems earlier.

---

# 28. Build Small, Verify, Then Continue

Claude should work incrementally.

For each major implementation step:

```text
Implement
   ↓
Run Tests
   ↓
Inspect Result
   ↓
Fix Problems
   ↓
Verify
   ↓
Continue
```

Do not make a very large set of unrelated changes and only test at the end.

---

# 29. No Fake Completion

Claude must never mark a feature as complete merely because:

```text
The page renders
```

or:

```text
The endpoint returns 200
```

or:

```text
The AI returned some text
```

A feature is complete only when its documented behavior actually works.

---

# 30. No Hardcoded Intelligence

The application must not simulate intelligence through hardcoded responses.

Incorrect:

```text
If error contains "500":
    return "Genuine Functional Defect"
```

unless this is an explicitly documented deterministic rule within a designed classification layer.

Likewise, do not hardcode:

```text
fake confidence
fake historical data
fake dashboard metrics
fake AI explanations
```

Demo data is permitted only when clearly identified as demo data.

---

# 31. Deterministic vs AI Responsibilities

Claude must maintain the documented responsibility boundaries.

Deterministic application logic should handle:

```text
Parsing
Normalization
Persistence
Status Mapping
Flakiness Calculation
Validation
State Transitions
Authorization
Jira Approval Enforcement
Analytics Aggregation
```

AI should handle:

```text
Failure Analysis
Evidence Interpretation
Classification
Explanation
Recommendation
Jira Draft Language
```

The exact division must remain consistent with the AI architecture.

---

# 32. Backend as Business Rule Authority

The backend must enforce:

```text
Human Approval
State Transitions
Data Validation
Authorization
Integration Permissions
Jira Submission Rules
```

These must not depend on frontend behavior or LLM instructions.

---

# 33. Evidence Preservation During Implementation

Whenever code transforms or processes evidence:

```text
Original Artifact
      ↓
Derived Representation
```

The original must remain preserved.

Normalization, truncation, AI context preparation, or display formatting must not destroy the source artifact.

---

# 34. Historical Data Preservation

Historical records are part of the product's intelligence.

Claude must not casually delete:

```text
Old TestExecutions
Old Failures
Old AI Analyses
Human Feedback
Historical Flakiness Results
```

A schema or logic change that threatens historical traceability must be treated as a serious change.

---

# 35. External Dependency Isolation

External services include:

```text
Claude/OpenAI
Jira
Future CI/CD systems
```

Failures in external services must not unnecessarily destroy internal application data.

The application should preserve work and expose a recoverable error state.

---

# 36. Demo-First Reliability

The complete demonstration path should be reliable enough that it does not depend on uncertain live external services.

Where necessary, controlled demo data or simulated external actions may be used.

However:

```text
Simulation ≠ Real Integration
```

The UI must clearly distinguish them.

---

# 37. Configuration-Driven Behavior

Values that may change between environments should be configurable.

Examples:

```text
AI Provider
AI Model
Database URL
Jira Configuration
Artifact Storage
Flakiness Thresholds
Demo Mode
Debug Mode
API URL
```

Avoid hardcoding environment-specific values.

---

# 38. Dependency Discipline

Claude should avoid adding libraries simply because they are popular or convenient.

Before introducing a dependency:

1. Verify whether the existing stack already supports the requirement.
2. Determine whether the dependency is necessary.
3. Prefer stable, well-supported libraries.
4. Keep dependencies aligned with the documented architecture.
5. Avoid unnecessary infrastructure complexity.

---

# 39. Architecture Change Rule

A significant architectural change must not be introduced silently.

Examples:

```text
Changing database
Changing backend framework
Changing frontend framework
Changing AI orchestration model
Changing persistence strategy
Introducing distributed infrastructure
Changing authentication architecture
```

If such a change becomes necessary:

```text
Identify reason
↓
Evaluate impact
↓
Check documentation
↓
Update relevant documentation
↓
Implement consistently
```

Do not create an undocumented architecture divergence.

---

# 40. Scope Protection

Claude must respect the documented out-of-scope items.

Do not implement:

```text
Test Case Generation
Test Execution
Automatic Test-Script Repair
Automatic Flaky-Test Repair
Automatic Locator Repair
Automatic Assertion Repair
Complete Defect Lifecycle Management
Automatic Retest Orchestration
Production Changes
Autonomous QA Decision-Making
```

unless the documentation is intentionally changed later.

---

# 41. Requirement Traceability

Every major implementation component should be traceable to at least one documented requirement or feature.

Conceptually:

```text
Requirement
    ↓
Feature
    ↓
Workflow
    ↓
Implementation
    ↓
Test
```

If Claude cannot explain why a major component exists, it should reconsider whether the component belongs in the product.

---

# 42. Feature Completion Record

For major features, Claude should maintain a simple implementation state:

```text
NOT_STARTED
IN_PROGRESS
IMPLEMENTED
TESTED
ACCEPTED
```

A feature should not be marked:

```text
ACCEPTED
```

until the relevant acceptance criteria pass.

---

# 43. Documentation Synchronization

If implementation reveals that an existing specification is wrong or incomplete:

1. Do not silently contradict it in code.
2. Identify the discrepancy.
3. Determine whether it is an implementation issue or documentation issue.
4. Preserve the higher-level product intent.
5. Update affected documentation when a genuine decision changes.

Documentation must remain synchronized with the implementation.

---

# 44. Code Quality Requirements

The implementation should prioritize:

```text
Readable code
Modular structure
Clear naming
Type safety where practical
Validation
Error handling
Testability
Maintainability
Observability
Security
```

Do not optimize prematurely.

Correctness and clarity come first.

---

# 45. Error Handling During Development

Unexpected failures should be investigated rather than hidden.

Do not use patterns such as:

```text
except:
    pass
```

to make the application appear stable.

Errors should be handled intentionally and reported appropriately.

---

# 46. Testing During Development

After implementing a meaningful backend feature:

```text
Run unit tests
Run relevant integration tests
Run API tests
```

After implementing a meaningful frontend feature:

```text
Run frontend tests
Verify loading
Verify empty
Verify error
Verify success
```

After changing AI behavior:

```text
Run AI regression tests
Run hallucination tests
Run prompt injection tests
Run classification tests
```

---

# 47. Database Changes During Development

After modifying the data model:

```text
Update model
   ↓
Create migration
   ↓
Apply migration
   ↓
Run data-integrity tests
   ↓
Verify existing functionality
```

Do not directly modify production-like database structure without migration support.

---

# 48. API Changes During Development

When changing an API:

```text
Update schema
   ↓
Update backend
   ↓
Update frontend client
   ↓
Update tests
   ↓
Verify documented contract
```

Avoid silently changing response structures that the frontend depends on.

---

# 49. Frontend Changes During Development

When implementing a screen:

```text
Read Feature
↓
Read Workflow
↓
Read API Contract
↓
Implement UI
↓
Connect Real Data
↓
Add States
↓
Test User Flow
```

Do not build the visual appearance first and connect real functionality later unless used only as an explicitly temporary development scaffold.

---

# 50. AI Prompt Changes

Prompt changes must be treated as implementation changes.

Before finalizing a prompt change:

```text
Run Golden Cases
Run Hallucination Cases
Run Insufficient-Evidence Cases
Run Prompt Injection Cases
```

The safety and structured-output requirements must remain intact.

---

# 51. Model Changes

Changing AI models requires regression testing.

Compare:

```text
Classification
Confidence behavior
Explanation quality
Evidence grounding
Recommendation behavior
```

A model change must not silently remove critical capabilities.

---

# 52. Performance Strategy

Performance optimization should focus on actual bottlenecks.

Priority areas include:

```text
Large file ingestion
Historical queries
Dashboard aggregation
AI context size
Large log handling
Flakiness recalculation
Cluster processing
```

Do not introduce complex distributed infrastructure unless actual requirements justify it.

---

# 53. Security Strategy

Security is part of implementation, not a later optional enhancement.

Claude must protect:

```text
Credentials
Uploaded test data
AI provider keys
Jira credentials
Database credentials
Protected API operations
External integrations
```

All uploaded files must be treated as untrusted input.

---

# 54. Observability Strategy

Important flows should be traceable using identifiers such as:

```text
Run ID
Execution ID
Failure ID
Analysis ID
Draft ID
Jira Issue Key
Request ID
```

Logs should help connect a user-visible action to backend processing.

---

# 55. Final Integration Gate

Before declaring the product implementation complete, execute the complete canonical flow:

```text
Upload Test Result
        ↓
Parse
        ↓
Normalize
        ↓
Persist
        ↓
Identify Failures
        ↓
Retrieve History
        ↓
Calculate Flakiness
        ↓
Analyze Failure
        ↓
Classify
        ↓
Explain
        ↓
Recommend
        ↓
Human Review
        ↓
Jira / Quarantine / Investigation
        ↓
Persist Decision
        ↓
Dashboard / Analytics Updated
```

Every stage must function with real application data.

---

# 56. Final Quality Gate

Before final delivery, Claude must verify:

```text
All P0 features implemented
All critical workflows functional
Database persistence works
Ingestion works
Historical intelligence works
Flakiness engine works
AI analysis works
Human review works
Jira approval works
Frontend is connected to backend
Dashboard uses real data
Error states work
Security rules are respected
Demo flow works
Acceptance tests pass
No critical known defects remain
```

---

# 57. What "Best Project Output" Means

The goal is not to maximize the number of files, components, AI agents, libraries, charts, or technical concepts.

The goal is to maximize:

```text
Correctness
+
Completeness
+
Reliability
+
Explainability
+
Traceability
+
Usability
+
Maintainability
```

A simpler implementation that correctly satisfies the documented product is better than a more complicated implementation that introduces unsupported assumptions.

---

# 58. Claude Decision Framework

Whenever Claude encounters a decision not explicitly specified in the implementation details, use this sequence:

```text
1. Is the decision already defined?
          ↓
        YES → Follow it.
          ↓
        NO

2. Can it be derived safely from the existing architecture?
          ↓
        YES → Choose the simplest consistent option.
          ↓
        NO

3. Does it materially affect product behavior?
          ↓
        YES → Do not silently invent behavior.
               Identify the ambiguity.
          ↓
        NO → Choose a conventional, minimal implementation.
```

When choosing between multiple technically valid solutions, prefer:

```text
Simpler
More maintainable
More testable
More traceable
More consistent with existing architecture
```

---

# 59. Anti-Hallucination Implementation Rules

Claude must not invent:

```text
Requirements
Features
Users
Business Rules
Data
Historical Executions
AI Evidence
Jira Issues
External Integrations
Production Credentials
Metrics
```

Claude may create implementation details that are necessary to realize documented behavior, but those details must not change the intended product behavior.

---

# 60. Conflict Resolution Rule

If Claude discovers:

```text
Documentation says A
Existing code does B
```

Claude must not automatically assume the code is correct.

It should determine whether:

```text
A is the intended product behavior
```

or:

```text
B is an intentional documented evolution
```

The product documentation should remain the authority unless it is explicitly updated.

---

# 61. Do Not Over-Engineer

Claude must avoid unnecessary complexity such as:

```text
Multiple AI agents
Distributed microservices
Complex event buses
Unnecessary vector databases
Unnecessary orchestration frameworks
Kubernetes
Unnecessary background infrastructure
```

unless the documented requirements justify them.

The simplest architecture that satisfies TestSentinel AI's requirements should be preferred.

---

# 62. Do Not Under-Engineer

At the same time, Claude must not replace required product functionality with:

```text
Hardcoded demo values
Static JSON pretending to be a backend
Fake AI responses
Fake analytics
Fake Jira state
UI-only simulations
```

unless the functionality is explicitly part of Demo Mode.

The goal is a real working system.

---

# 63. Integrated Product Rule

Every major feature must connect to the existing product model.

For example:

```text
Ingestion
    ↓
TestExecution
    ↓
Failure
    ↓
Evidence
    ↓
AIAnalysis
    ↓
Recommendation
    ↓
HumanReview
```

The same failure entity should remain the thread connecting the workflow.

Claude must avoid creating isolated duplicate representations of the same concept for different screens.

---

# 64. Final Implementation Sequence

The recommended complete sequence is:

```text
READ DOCUMENTATION
        ↓
INSPECT REPOSITORY
        ↓
ESTABLISH FOUNDATION
        ↓
IMPLEMENT DATABASE
        ↓
IMPLEMENT BACKEND
        ↓
IMPLEMENT INGESTION
        ↓
IMPLEMENT HISTORY
        ↓
IMPLEMENT FLAKINESS
        ↓
IMPLEMENT AI
        ↓
IMPLEMENT SIGNATURES / CLUSTERS
        ↓
IMPLEMENT HUMAN REVIEW
        ↓
IMPLEMENT JIRA
        ↓
IMPLEMENT FRONTEND
        ↓
IMPLEMENT DASHBOARD / ANALYTICS
        ↓
CONNECT COMPLETE WORKFLOW
        ↓
TEST
        ↓
FIX
        ↓
RETEST
        ↓
DEMO HARDENING
        ↓
FINAL ACCEPTANCE
```

---

# 65. Final Principle

TestSentinel AI must be built **from the documentation outward**.

The implementation should not begin with:

```text
"What would be a cool AI feature?"
```

It should begin with:

```text
"What problem is documented?"
        ↓
"What does the system need to accomplish?"
        ↓
"What workflow implements it?"
        ↓
"What architecture supports it?"
        ↓
"What data is required?"
        ↓
"How should AI behave?"
        ↓
"How should the user interact with it?"
        ↓
"How do we verify it?"
```

The final product must remain consistent across all these layers.

The objective is:

> **One integrated, production-quality TestSentinel AI platform whose implementation, behavior, data, AI analysis, frontend, integrations, and tests are all traceable to the documented product requirements.**
