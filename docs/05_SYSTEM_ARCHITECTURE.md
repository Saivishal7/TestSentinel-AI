
# 05 — SYSTEM ARCHITECTURE

## 1. Purpose

This document defines the system architecture of TestSentinel AI.

It explains how the major components of the platform interact, how test data moves through the system, how AI analysis is performed, how historical intelligence is retrieved, and how user actions affect the system.

This document must be read together with:

1. `00_PROJECT_CONTEXT.md`
2. `01_PROBLEM_STATEMENT.md`
3. `02_REQUIREMENTS.md`
4. `03_FEATURE_SPECIFICATION.md`
5. `04_USER_WORKFLOWS.md`

These documents collectively define the intended product.

The architecture must implement the documented product behavior.

Do not introduce architectural components merely because they are technically interesting.

---

# 2. Architectural Objective

TestSentinel AI is not a generic AI chatbot.

It is a structured software quality intelligence platform.

The architecture must support the following core lifecycle:

```text
Test Results
     ↓
Ingestion
     ↓
Parsing
     ↓
Normalization
     ↓
Persistent Storage
     ↓
Failure Detection
     ↓
Historical Retrieval
     ↓
Evidence Collection
     ↓
AI Failure Analysis
     ↓
Classification
     ↓
Explanation
     ↓
Recommendation
     ↓
Human Review
     ↓
Action
     ↓
Historical Record
     ↓
Analytics
````

The architecture must preserve traceability throughout this lifecycle.

---

# 3. High-Level Architecture

The system should be organized into the following logical layers:

```text
┌──────────────────────────────────────────────────────┐
│                    USER INTERFACE                    │
│                                                      │
│ Dashboard | Test Runs | Failures | Analytics        │
│ Evidence | Flakiness | Clusters | Jira | Settings   │
└──────────────────────────┬───────────────────────────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────┐
│                    APPLICATION API                   │
│                                                      │
│ Test Run Management                                  │
│ Failure Management                                   │
│ Analysis Requests                                    │
│ Historical Queries                                   │
│ Review / Feedback                                    │
│ Jira Actions                                         │
│ Analytics                                            │
└──────────────────────────┬───────────────────────────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────┐
│                 APPLICATION SERVICES                 │
│                                                      │
│ Ingestion Service                                    │
│ Parsing Service                                      │
│ Normalization Service                                │
│ Failure Detection Service                            │
│ Historical Intelligence Service                      │
│ Flakiness Service                                    │
│ Signature / Clustering Service                       │
│ AI Analysis Service                                  │
│ Recommendation Service                               │
│ Review / Feedback Service                            │
│ Jira Integration Service                             │
│ Analytics Service                                    │
└───────────────┬──────────────────────┬───────────────┘
                │                      │
                ▼                      ▼
┌──────────────────────────┐   ┌────────────────────────┐
│       DATA LAYER         │   │       AI LAYER         │
│                          │   │                        │
│ Test Runs               │   │ Evidence Preparation   │
│ Test Executions         │   │ Historical Context     │
│ Failures                │   │ Prompt Construction    │
│ Evidence                │   │ AI Classification      │
│ Signatures              │   │ Explanation Generation │
│ Clusters                │   │ Recommendation         │
│ Reviews                 │   │ Structured Output      │
│ Jira Records            │   │                        │
│ Analytics               │   │                        │
└──────────────────────────┘   └────────────────────────┘
```

The exact technology used for each logical component must be defined in the technology-stack and implementation documents.

---

# 4. Core Architectural Principles

## 4.1 Evidence First

AI analysis must be based on actual available evidence.

The system must not generate evidence that does not exist.

---

## 4.2 Separation of Evidence and Inference

The architecture must maintain a distinction between:

```text
Observed Evidence
        ↓
Derived / Normalized Information
        ↓
AI Inference
        ↓
Human Decision
```

These must not be stored or presented as if they were the same thing.

---

## 4.3 Human-in-the-Loop

AI recommendations are advisory.

Human users remain responsible for consequential actions such as:

* Jira defect approval;
* classification correction;
* quarantine/review decisions.

The architecture must support explicit human decisions.

---

## 4.4 Immutable Source Evidence

Original test artifacts must be preserved.

AI analysis must never modify or replace:

* original test result;
* original logs;
* original stack trace;
* original screenshot;
* original execution metadata.

AI-generated information must be stored separately.

---

## 4.5 Traceability

Every AI analysis must be traceable to:

```text
Analysis
   ↓
Failure
   ↓
Test Execution
   ↓
Evidence
   ↓
Historical Context
```

A user should be able to understand which information contributed to the analysis.

---

## 4.6 Explicit Uncertainty

The system must allow uncertainty.

If evidence is insufficient, the system must not force a confident classification.

The architecture must support:

```text
Needs Human Review
```

as a legitimate outcome.

---

## 4.7 Provider Independence

AI-specific implementation should be isolated behind an application-level AI service interface.

The rest of the application should not directly depend on provider-specific SDK calls.

Conceptually:

```text
Application
     ↓
AI Analysis Service
     ↓
AI Provider Adapter
     ↓
LLM Provider
```

This allows the AI provider to be changed without rewriting the entire application.

---

# 5. Major System Components

## 5.1 Frontend

The frontend is responsible for:

* displaying system information;
* receiving user input;
* uploading test results;
* displaying test runs;
* displaying failures;
* displaying AI analysis;
* displaying evidence;
* displaying historical information;
* displaying flakiness;
* displaying clusters;
* displaying Jira drafts;
* collecting human decisions;
* displaying analytics;
* displaying integration state.

The frontend must not contain core business logic that belongs to the backend.

---

# 6. API / Application Layer

The application API is the primary communication boundary between the frontend and backend services.

It should expose operations conceptually related to:

```text
Test Runs
Failures
Analysis
Evidence
History
Flakiness
Clusters
Reviews
Jira
Analytics
Settings
```

The API must validate requests before passing them to application services.

The API should return structured responses.

The frontend must not directly access the database.

---

# 7. Ingestion Architecture

TestSentinel AI initially uses test-result ingestion as a primary entry point.

The ingestion pipeline is:

```text
Uploaded File
      ↓
Input Validation
      ↓
Format Detection
      ↓
Framework Detection
      ↓
Parser Selection
      ↓
Parsing
      ↓
Normalization
      ↓
Validation
      ↓
Persistent Storage
      ↓
Ingestion Summary
```

---

# 8. Parser Architecture

The parser system must be extensible.

Conceptually:

```text
                    Parser Interface
                          │
        ┌─────────────────┼─────────────────┐
        │                 │                 │
        ▼                 ▼                 ▼
    JUnit Parser     TestNG Parser     Newman Parser
        │                 │                 │
        └─────────────────┼─────────────────┘
                          ▼
                 Normalized Test Model
```

Each parser is responsible for converting a supported source format into the common internal representation.

The rest of the system should operate on the normalized representation rather than depending directly on source-specific formats.

---

# 9. Normalized Test Model

Different test frameworks may produce different formats.

TestSentinel AI must normalize them into a common internal model.

Conceptually:

```text
Test Run
 ├── Run Metadata
 ├── Framework
 ├── Suite
 ├── Environment
 └── Test Executions
       ├── Test Identity
       ├── Status
       ├── Duration
       ├── Error
       ├── Logs
       ├── Stack Trace
       ├── Screenshots
       └── Metadata
```

This normalized representation becomes the foundation for:

* failure analysis;
* historical comparison;
* flakiness detection;
* signatures;
* clustering;
* analytics.

---

# 10. Failure Detection Architecture

After normalization, the system identifies failed test executions.

Conceptually:

```text
Normalized Test Executions
          ↓
Status Evaluation
          ↓
Failed Executions
          ↓
Failure Records
```

A failure record should retain a reference to its source test execution.

Failure analysis must not be performed on detached data that loses its relationship with the original execution.

---

# 11. Evidence Architecture

Evidence is associated with the specific test execution/failure from which it originated.

Conceptually:

```text
Failure
  │
  ├── Error Message
  ├── Logs
  ├── Stack Trace
  ├── Screenshot
  ├── Test Metadata
  ├── Environment Metadata
  └── Historical References
```

Evidence may be incomplete.

The architecture must support missing evidence.

Example:

```text
Screenshot: unavailable
Stack Trace: available
Logs: available
Error Message: available
```

The absence of evidence must never result in fabricated content.

---

# 12. Historical Intelligence Architecture

Historical intelligence is a core component of TestSentinel AI.

The current failure should be analyzed in the context of relevant historical executions.

Conceptually:

```text
Current Failure
      ↓
Identify Test
      ↓
Retrieve Historical Executions
      ↓
Retrieve Similar Failures
      ↓
Retrieve Failure Signatures
      ↓
Retrieve Related Patterns
      ↓
Build Historical Context
```

Historical retrieval should prioritize relevant information.

The system should not blindly provide every historical record to the AI.

---

# 13. AI Analysis Architecture

AI analysis should be implemented as a structured pipeline.

```text
Failure
   ↓
Evidence Preparation
   ↓
Historical Context Preparation
   ↓
Analysis Input Construction
   ↓
AI Model
   ↓
Structured Output Validation
   ↓
Analysis Record
```

The AI should receive only information that actually exists in the system.

---

# 14. AI Input Contract

The AI analysis layer may receive:

```text
Current Test Result
Failure Information
Error Message
Logs
Stack Trace
Screenshot Information
Test Metadata
Environment Information
Historical Executions
Failure Signatures
Related Failure Patterns
```

Not every failure will contain every field.

Missing information must be explicitly represented.

The AI must never be instructed to assume missing evidence.

---

# 15. AI Output Contract

The AI analysis service should produce a structured result conceptually containing:

```text
Classification
Confidence
Summary
Explanation / Rationale
Supporting Evidence References
Historical Context References
Recommended Action
Missing Evidence
```

The output must be machine-readable before being presented to the frontend.

The application must validate the AI output.

Invalid or incomplete AI responses must not silently become valid application state.

---

# 16. Classification Architecture

The classification system must support these four primary categories:

```text
Genuine Functional Defect
Flaky / Unstable Test
Environment / Data Issue
Test-Script Issue
```

The system must also support:

```text
Needs Human Review
```

when evidence is insufficient.

Classification should be treated as an AI analysis result, not as a replacement for the original failure data.

---

# 17. Confidence Architecture

Confidence is associated with an AI classification.

The system must preserve:

```text
Classification
+
Confidence
+
Supporting Evidence
+
Explanation
```

Confidence must not be treated as proof of correctness.

A high confidence score does not eliminate the need for human review where the workflow requires it.

Confidence is derived by deterministic application logic from the evidence
findings the AI declares. The LLM does not emit the authoritative score. The
confidence-generation methodology, the 0-100 range, the LOW/MEDIUM/HIGH bands
and the derivation rubric are defined in `07_AI_ARCHITECTURE.md` sections 27
and 28.

Confidence and `Needs Human Review` are separate signals: a low score does not
by itself force that outcome.

---

# 18. Flakiness Architecture

Flakiness analysis operates primarily on historical test execution behavior.

Conceptually:

```text
Test Execution History
        ↓
Pass/Fail Sequence
        ↓
Historical Pattern Analysis
        ↓
Flakiness Calculation
        ↓
Flakiness Classification
        ↓
Recommendation
```

The flakiness system must distinguish:

```text
Frequent Failure
```

from:

```text
Unstable / Flaky Behavior
```

The exact flakiness formula, thresholds, and minimum data requirements must be defined in the dedicated AI/analytics specification.

---

# 19. Failure Signature Architecture

Failure signatures normalize recurring failure characteristics.

Conceptually:

```text
Raw Failure
     ↓
Normalization
     ↓
Signature Extraction
     ↓
Normalized Failure Signature
```

Possible signature attributes include:

* exception type;
* error-message pattern;
* HTTP status;
* endpoint;
* application component;
* locator;
* assertion mismatch;
* timeout pattern.

A signature represents a normalized failure pattern.

It does not automatically represent a confirmed root cause.

---

# 20. Failure Clustering Architecture

Failure clustering groups failures with similar characteristics.

Conceptually:

```text
Failure Records
      ↓
Signature / Feature Extraction
      ↓
Similarity Analysis
      ↓
Clusters
      ↓
Cluster Summary
```

A cluster represents similarity.

It must not automatically be interpreted as a confirmed common root cause.

The UI and AI explanation must preserve this distinction.

---

# 21. Recommendation Architecture

Recommendations are derived from the classification and supporting evidence.

Conceptually:

```text
Classification
      +
Evidence
      +
Historical Context
      ↓
Recommended Action
```

Examples:

```text
Genuine Defect
    → Review Jira Draft

Flaky / Unstable
    → Quarantine / Review

Environment / Data
    → Investigate Environment / Data

Test-Script Issue
    → Review Automation Script

Insufficient Evidence
    → Human Investigation / Collect Evidence
```

Recommendations are not equivalent to completed actions.

---

# 22. Human Review Architecture

Human review occurs after AI analysis.

```text
AI Analysis
     ↓
User Review
     ↓
 ┌───────────────┬───────────────┐
 │               │               │
 ▼               ▼               ▼
Accept         Override        Needs Review
 │               │               │
 └───────────────┴───────────────┘
                 ↓
          Final Human Decision
```

The system must preserve both:

```text
AI Decision
```

and:

```text
Human Decision
```

The human decision must not silently overwrite the historical AI result.

---

# 23. Jira Architecture

Jira integration must be isolated from the core failure-analysis pipeline.

Conceptually:

```text
Failure Analysis
      ↓
Likely Genuine Defect
      ↓
Jira Draft
      ↓
Human Review
      ↓
Approval
      ↓
Jira Integration Service
      ↓
Jira
      ↓
Issue Reference
```

The failure analysis must remain useful even if Jira is unavailable.

Jira failure must not destroy the analysis or source evidence.

The relationship between:

```text
Failure
    ↕
Jira Draft
    ↕
Jira Issue
```

must be preserved.

---

# 24. Analytics Architecture

Analytics should be derived from persisted application data.

Examples include:

* pass rate;
* failure rate;
* flakiness;
* failure-category distribution;
* recurring failures;
* suite health;
* historical trends;
* human/AI agreement.

Analytics must never use fabricated or placeholder values in production.

Demo-mode values must be explicitly identified as demo data.

---

# 25. Data Flow

The canonical end-to-end data flow is:

```text
                 TEST RESULT
                      │
                      ▼
                 INGESTION
                      │
                      ▼
                  PARSER
                      │
                      ▼
                NORMALIZER
                      │
                      ▼
               TEST RUN DATA
                      │
                      ▼
              FAILURE DETECTION
                      │
                      ▼
              FAILURE RECORD
                      │
             ┌────────┴────────┐
             │                 │
             ▼                 ▼
        CURRENT EVIDENCE   HISTORICAL DATA
             │                 │
             └────────┬────────┘
                      ▼
                AI ANALYSIS
                      │
                      ▼
                 CLASSIFIER
                      │
                      ▼
               EXPLANATION
                      │
                      ▼
              RECOMMENDATION
                      │
                      ▼
                HUMAN REVIEW
                      │
          ┌───────────┼───────────┐
          │           │           │
          ▼           ▼           ▼
        JIRA      QUARANTINE   INVESTIGATE
          │           │           │
          └───────────┴───────────┘
                      │
                      ▼
               HISTORICAL RECORD
                      │
                      ▼
                  ANALYTICS
```

---

# 26. Separation of Responsibilities

The architecture must maintain clear boundaries.

## Frontend

Responsible for:

* presentation;
* user interaction;
* navigation;
* displaying API data;
* collecting user decisions.

## API Layer

Responsible for:

* request validation;
* authentication/authorization where applicable;
* API contracts;
* routing requests to application services.

## Application Services

Responsible for:

* business rules;
* workflows;
* orchestration;
* state transitions.

## Ingestion/Parsing

Responsible for:

* reading external test results;
* detecting formats;
* parsing;
* normalization.

## AI Service

Responsible for:

* preparing AI context;
* calling the configured AI provider;
* validating structured AI responses;
* returning analysis results.

## Persistence Layer

Responsible for:

* storing source data;
* storing normalized data;
* storing AI results;
* storing human decisions;
* storing integration references;
* maintaining relationships.

## Integration Layer

Responsible for:

* Jira;
* future CI/CD integrations;
* external system communication.

No external integration should contain core product logic.

---

# 27. Failure Isolation

A failure in one subsystem should not unnecessarily destroy information from another subsystem.

Examples:

### AI unavailable

The test result remains stored.

### Jira unavailable

The Jira draft remains stored.

### Screenshot unavailable

Other evidence remains available.

### Historical retrieval unavailable

Current evidence may still be analyzed, but the system must indicate that historical context was unavailable.

### Parser failure

The system must not create misleading incomplete test records.

---

# 28. Persistence Principle

Important product state must be persisted.

This includes, where applicable:

```text
Original Test Runs
Test Executions
Failures
Evidence Metadata
AI Analyses
Classifications
Confidence
Recommendations
Failure Signatures
Failure Clusters
Flakiness Results
Human Reviews
Human Feedback
Quarantine Decisions
Jira Drafts
Jira References
```

The detailed database schema belongs in the dedicated data-model document.

---

# 29. Re-analysis Architecture

AI re-analysis must create a new analysis result rather than modifying the original evidence.

Conceptually:

```text
Failure
  │
  ├── Analysis v1
  │
  ├── Analysis v2
  │
  └── Analysis v3
```

Previous analysis records should remain traceable.

New evidence may be incorporated into a later analysis.

The original test artifacts must remain unchanged.

---

# 30. Demo Mode Architecture

Demo Mode is allowed to use preloaded realistic data.

However:

```text
Demo Data ≠ Production Data
```

Demo data must be clearly identified.

The demo should exercise the same application workflows as much as possible.

It must not merely display static screenshots pretending to represent working features.

The preferred demonstration flow is:

```text
Demo Run
   ↓
Analyze
   ↓
Dashboard
   ↓
Genuine Defect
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

---

# 31. Security and Trust Boundaries

The architecture must treat the following as sensitive system boundaries:

```text
Uploaded Test Data
        ↓
Application Backend
        ↓
AI Provider
        ↓
External Integrations
```

Credentials, API keys, and secrets must never be hardcoded into source code or exposed through the frontend.

External integration credentials must be handled through secure configuration.

The frontend must never directly contain secret API credentials.

---

# 32. Observability

The application should provide sufficient logging to understand system failures.

Logs should distinguish between:

```text
Ingestion Errors
Parsing Errors
AI Errors
Database Errors
Integration Errors
Application Errors
```

Logs must not expose secrets or sensitive credentials.

Application errors shown to users should be understandable.

Internal technical details should be available through appropriate server-side logging rather than exposed indiscriminately to users.

---

# 33. Error Handling Architecture

All major workflows must have explicit error states.

Conceptually:

```text
Operation
   ↓
Success ───────────────→ Continue Workflow
   │
   └── Failure ────────→ Preserve Existing Data
                            ↓
                       Record Error
                            ↓
                       Inform User
                            ↓
                       Allow Recovery
```

An error must not silently produce a successful-looking result.

---

# 34. Architecture Constraints

The implementation must follow these constraints:

1. Do not bypass the normalized test model.
2. Do not allow the frontend to directly manipulate persistence.
3. Do not couple core business logic directly to a specific external integration.
4. Do not couple the entire application directly to one AI provider.
5. Do not overwrite original test evidence.
6. Do not convert AI inference into confirmed fact.
7. Do not create Jira issues without the required human approval.
8. Do not automatically quarantine or disable tests without the documented human workflow.
9. Do not fabricate missing evidence.
10. Do not fabricate analytics.
11. Do not create duplicate representations of the same test execution unnecessarily.
12. Preserve relationships between source execution, failure, analysis, review, and resulting action.

---

# 35. Architecture Decision Boundary

This document defines the logical architecture.

The following documents must define the implementation-level details:

```text
Technology Stack
Database Schema
AI Architecture
API Specification
Ingestion / Parser Specification
Frontend UI Specification
Jira Integration Specification
Testing / Acceptance Specification
Deployment Specification
```

Do not invent implementation details that belong to those documents unless they have already been explicitly established.

If a future implementation decision conflicts with this architecture, the conflict must be identified before implementation.

---

# 36. Canonical Architecture Rule

The system must always preserve the following relationship:

```text
SOURCE DATA
    ↓
NORMALIZED DATA
    ↓
EVIDENCE
    ↓
HISTORICAL CONTEXT
    ↓
AI ANALYSIS
    ↓
CLASSIFICATION
    ↓
EXPLANATION
    ↓
RECOMMENDATION
    ↓
HUMAN DECISION
    ↓
ACTION
    ↓
HISTORICAL RECORD
```

No layer should silently skip the information needed to maintain traceability.

---

# 37. Final Architectural Principle

TestSentinel AI should be implemented as a modular, evidence-driven quality intelligence system.

The architecture must make it possible to answer:

```text
Where did this failure come from?
        ↓
What evidence do we have?
        ↓
What happened historically?
        ↓
What does the AI believe?
        ↓
Why does it believe that?
        ↓
How confident is it?
        ↓
What should the user do?
        ↓
What did the human decide?
        ↓
What happened after that?
```

If the architecture cannot answer these questions reliably, the implementation does not satisfy the intended architecture of TestSentinel AI.

````

