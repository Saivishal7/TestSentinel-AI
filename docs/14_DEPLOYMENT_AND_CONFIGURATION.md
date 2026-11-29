**Next document: `14_DEPLOYMENT_AND_CONFIGURATION.md`**

````markdown
# 14 — DEPLOYMENT AND CONFIGURATION

## 1. Purpose

This document defines how TestSentinel AI is configured, started, deployed, and operated across development, demo, testing, and production-like environments.

It defines:

- environment structure;
- required services;
- environment variables;
- secrets;
- local development;
- database configuration;
- AI provider configuration;
- Jira configuration;
- frontend/backend communication;
- Demo Mode;
- startup requirements;
- health checks;
- deployment expectations;
- configuration validation;
- failure behavior.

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
13. `12_JIRA_INTEGRATION.md`
14. `13_TESTING_AND_ACCEPTANCE.md`

---

# 2. Technology Direction

The documented technology direction is:

```text
Frontend:
React.js

Backend:
Python + FastAPI

Database:
PostgreSQL

AI:
Claude API and/or OpenAI API

External Integration:
Jira REST API

Future Integration Readiness:
Jenkins
Azure DevOps
````

The implementation must remain consistent with these decisions unless a later architectural decision explicitly changes them.

---

# 3. Environment Model

TestSentinel AI should conceptually support:

```text
Development
Testing
Demo
Production-like
```

Each environment must have its own configuration.

The application must not assume that development configuration is suitable for production.

---

# 4. Local Development Architecture

The local development environment should conceptually contain:

```text
┌───────────────────────────────┐
│        React Frontend         │
│                               │
│       localhost:<port>        │
└───────────────┬───────────────┘
                │
                ▼
┌───────────────────────────────┐
│        FastAPI Backend        │
│                               │
│       localhost:<port>        │
└───────────────┬───────────────┘
                │
        ┌───────┴────────┐
        │                │
        ▼                ▼
┌───────────────┐  ┌───────────────┐
│  PostgreSQL   │  │ AI Provider   │
│               │  │ Claude/OpenAI │
└───────────────┘  └───────────────┘
                         │
                         ▼
                  ┌─────────────┐
                  │    Jira     │
                  │   Optional  │
                  └─────────────┘
```

---

# 5. Backend Configuration

The FastAPI backend should read configuration from environment variables or a secure configuration mechanism.

Configuration must not be hardcoded into source code.

The backend should validate required configuration at startup.

---

# 6. Frontend Configuration

The frontend may require configuration such as:

```text
API Base URL
Application Environment
Demo Mode Flag
Public Application Configuration
```

Frontend configuration must never contain private secrets.

The frontend must never contain:

```text
AI API Key
Jira Secret
Database Password
Private Authentication Token
```

---

# 7. Required Environment Variables

The exact variable names may be finalized during implementation, but the configuration should conceptually include:

```text
DATABASE_URL

AI_PROVIDER
AI_MODEL

ANTHROPIC_API_KEY
OPENAI_API_KEY

JIRA_BASE_URL
JIRA_PROJECT_KEY
JIRA_AUTHENTICATION_CONFIGURATION

APP_ENV
DEMO_MODE

FRONTEND_BASE_URL
BACKEND_BASE_URL
```

Only the variables relevant to the selected environment/provider need to be configured.

Implemented names (see `backend/.env.example` for the full annotated list):

```text
AI:    AI_PROVIDER, AI_MODEL, ANTHROPIC_API_KEY | OPENAI_API_KEY | GEMINI_API_KEY,
       AI_REQUEST_TIMEOUT_SECONDS (default 90), AI_MAX_OUTPUT_TOKENS (default 16000)

Jira:  JIRA_BASE_URL, JIRA_PROJECT_KEY, JIRA_USER_EMAIL, JIRA_API_TOKEN,
       JIRA_ISSUE_TYPE (default Bug), JIRA_REQUEST_TIMEOUT_SECONDS (default 30)
```

`JIRA_AUTHENTICATION_CONFIGURATION` is realised as `JIRA_USER_EMAIL` plus
`JIRA_API_TOKEN` (Jira Cloud basic authentication with an API token). A blank
key or token counts as missing, and a `JIRA_BASE_URL` that is not an absolute
http(s) site address counts as not configured.

An Anthropic API key comes from the Anthropic Console and is billed to that
organization. A Claude.ai, Claude Pro or Claude Code subscription does not
provide one.

---

# 8. AI Provider Configuration

TestSentinel AI should support a configurable AI provider.

Conceptually:

```text
AI_PROVIDER=anthropic
```

or:

```text
AI_PROVIDER=openai
```

or:

```text
AI_PROVIDER=gemini
```

The application should select the appropriate provider adapter.

The rest of the application must not depend directly on provider-specific implementation.

Each provider reads its own key. A key belonging to one provider must never
satisfy another:

```text
anthropic  ->  ANTHROPIC_API_KEY
openai     ->  OPENAI_API_KEY
gemini     ->  GEMINI_API_KEY
```

Gemini is reached through Google's OpenAI-compatible endpoint
(`https://generativelanguage.googleapis.com/v1beta/openai/`) and therefore
adds no dependency beyond the OpenAI SDK the project already requires. It sits
behind the same provider abstraction as the others, which is the extension
point 07_AI_ARCHITECTURE.md section 6 describes.

---

# 9. AI Model Configuration

The model should be configurable.

Example:

```text
AI_MODEL=<configured-model>
```

The application must not hardcode a model name throughout the codebase.

Changing the configured model should not require rewriting application logic.

---

# 10. AI Provider Validation

At startup, the backend should validate AI configuration.

Example:

```text
AI Provider:
Configured

AI API Key:
Available

Model:
Configured
```

If AI is not configured:

```text
AI:
Not Configured
```

The application may still start if AI is an optional runtime dependency, but AI-related operations must clearly report that analysis is unavailable.

---

# 11. Multiple AI Providers

Only one provider may be active for a given environment unless explicitly designed otherwise.

Conceptually:

```text
AIService
   ↓
Configured Provider
   ↓
Configured Model
```

Provider switching must occur through configuration rather than scattered code changes.

---

# 12. Database Configuration

PostgreSQL is the primary persistent database.

The backend should receive the connection information through secure configuration.

Conceptually:

```text
DATABASE_URL
```

The exact connection-string format belongs to the deployment environment.

---

# 13. Database Startup

The backend must verify database connectivity during startup or health checking.

If the database is unavailable:

```text
Database:
Unavailable
```

The application must not falsely report a healthy state if the database is required for the current operation.

---

# 14. Database Migrations

Database schema changes must use explicit migrations.

The project should not rely on automatically dropping and recreating production data.

Migrations must preserve existing information unless a documented destructive migration is intentionally performed.

---

# 15. Initial Database Setup

A new environment should support a clear setup process:

```text
Create Database
      ↓
Apply Migrations
      ↓
Create Required Configuration
      ↓
Optional Seed Demo Data
      ↓
Start Backend
      ↓
Start Frontend
```

The exact commands belong in the project README/developer documentation.

---

# 16. Demo Mode

Demo Mode is a first-class environment capability.

It should provide realistic preloaded data for demonstration purposes.

Example:

```text
DEMO_MODE=true
```

When enabled, the system may load seeded:

```text
Test Runs
Test Cases
Failures
Evidence
AI Analyses
Flakiness Results
Failure Clusters
Jira Drafts
```

---

# 17. Demo Data Separation

Demo data must be distinguishable from real data.

The system must never silently mix:

```text
Demo Data
```

with:

```text
Real User/Test Data
```

Possible implementation mechanisms include:

```text
Environment separation
Database namespace
Explicit demo flag
Record-level demo marker
```

The implementation may choose the most appropriate mechanism.

---

# 18. Demo Jira Behavior

Demo Mode must not require a live Jira system for the basic product demonstration.

Where Jira submission is simulated, the UI must clearly state that the action is a demo simulation.

For example:

```text
Demo Jira Issue Created

DEMO-1245
```

The system must never claim that a real Jira issue was created when no external Jira call occurred.

---

# 19. Production-Like Configuration

Production-like environments must:

* use real PostgreSQL persistence;
* use secure secrets;
* disable debug behavior;
* use explicit environment configuration;
* protect administrative operations;
* validate integrations;
* avoid demo data unless explicitly enabled.

---

# 20. Debug Mode

Debug mode should be configurable.

Example:

```text
DEBUG=false
```

Production-like environments should not expose:

* full stack traces to users;
* SQL errors;
* API credentials;
* internal file paths;
* sensitive configuration;
* raw provider responses.

Detailed information may remain in controlled server-side logs.

---

# 21. Secret Management

Secrets must be supplied through secure configuration.

Examples:

```text
AI API Keys
Jira credentials
Database credentials
Authentication secrets
```

Secrets must never be committed to source control.

The repository should contain:

```text
.env.example
```

containing placeholders only.

Example:

```text
ANTHROPIC_API_KEY=
OPENAI_API_KEY=
GEMINI_API_KEY=
DATABASE_URL=
JIRA_BASE_URL=
```

No real secrets should be committed.

---

# 22. Environment Files

Local development may use:

```text
.env
```

The repository should contain:

```text
.env.example
```

The actual `.env` should be excluded from source control.

---

# 23. Configuration Validation

The backend should validate configuration at startup.

Validation should identify:

```text
Missing Required Variable
Invalid Value
Invalid URL
Missing Database Configuration
Missing AI Configuration
Invalid Jira Configuration
```

Example:

```text
Configuration Status

Database:      OK
AI Provider:   OK
Jira:          NOT CONFIGURED
Demo Mode:     OFF
```

---

# 24. Configuration Failure

If a required dependency is missing:

```text
Application Startup
      ↓
Configuration Validation
      ↓
Missing Required Configuration
      ↓
Clear Error
      ↓
Application Does Not Pretend to Be Fully Operational
```

The application should not silently substitute fabricated or fake production behavior.

---

# 25. Optional Integrations

Jira may be optional for basic failure triage.

If Jira is not configured:

```text
Failure analysis:
Available

Historical intelligence:
Available

Flakiness:
Available

Jira submission:
Unavailable
```

The absence of Jira must not break unrelated product functionality.

---

# 26. Future CI/CD Integrations

The architecture should remain ready for:

```text
Jenkins
Azure DevOps
```

However, the initial application may use file upload as the primary ingestion mechanism.

The system must not claim live CI/CD integration unless it is actually implemented and configured.

---

# 27. Application Startup Sequence

The backend startup should conceptually perform:

```text
1. Load configuration
2. Validate configuration
3. Initialize logging
4. Initialize database connection
5. Initialize application services
6. Initialize configured AI provider
7. Initialize optional integrations
8. Register API routes
9. Start FastAPI application
```

A failure in an optional integration should not unnecessarily prevent the core application from starting.

---

# 28. Startup Status

The system should make it possible to determine:

```text
Application
Database
AI Provider
Jira
Storage
```

status.

Example:

```text
Application:    Healthy
Database:       Healthy
AI:             Configured
Jira:            Not Configured
Storage:        Healthy
```

The system must not expose secrets through status endpoints.

---

# 29. Health Check

The backend should expose:

```text
GET /health
```

The basic health response may indicate:

```text
healthy
```

A deeper internal health check may report:

```text
Database
AI Configuration
Storage
Jira
```

The public health endpoint should not expose sensitive information.

---

# 30. Readiness vs Liveness

Where deployment complexity requires it, the backend may separate:

```text
Liveness
```

from:

```text
Readiness
```

Liveness answers:

> Is the application process running?

Readiness answers:

> Is the application ready to serve the required functionality?

The implementation may provide separate endpoints where appropriate.

---

# 31. Frontend Startup

The frontend should:

```text
Start
 ↓
Load Public Configuration
 ↓
Connect to Backend
 ↓
Validate Backend Availability
 ↓
Render Application
```

If the backend is unavailable:

```text
TestSentinel AI backend is unavailable.

Please try again later.
```

The frontend must not show fabricated dashboard data as a fallback.

---

# 32. API URL Configuration

The frontend API base URL must be configurable.

Example conceptually:

```text
VITE_API_BASE_URL
```

The exact variable name may be chosen during implementation.

The frontend must not hardcode a production URL throughout individual components.

---

# 33. CORS Configuration

The backend should explicitly configure Cross-Origin Resource Sharing (CORS).

Only approved frontend origins should be allowed in production-like environments.

Development may use a broader local configuration.

CORS must not be configured as unrestricted wildcard access in a secure production environment unless explicitly justified.

---

# 34. File Storage

The application may need storage for:

```text
Uploaded test-result artifacts
Screenshots
Logs
Other large evidence artifacts
```

The exact storage mechanism may initially be:

```text
Local development storage
```

and later:

```text
Object storage / managed storage
```

The storage implementation should be abstracted where practical.

Database records should maintain references to stored artifacts.

---

# 35. Artifact Storage Rules

Artifacts must:

* remain linked to the originating Failure/TestExecution;
* remain accessible to authorized users;
* not be executed;
* not be silently modified;
* have controlled storage paths;
* not expose arbitrary filesystem paths to the frontend.

---

# 36. Local Artifact Storage

For local development, a controlled directory may be used.

Example:

```text
storage/
  test-results/
  screenshots/
  logs/
```

The actual directory structure may differ.

The application must not write uploaded files into arbitrary user-controlled filesystem locations.

---

# 37. Artifact Naming

Uploaded files should not rely solely on the original filename for storage identity.

A safe internal identifier should be used.

Example:

```text
artifact_id
```

The original filename may be stored as metadata.

---

# 38. Resource Limits

The application should define configurable limits for:

```text
Maximum upload size
Maximum log size
Maximum screenshot size
Maximum analysis context
Maximum API page size
Request timeout
AI request timeout
```

The exact values should be environment-configurable.

---

# 39. Timeout Configuration

Timeouts should exist for external operations such as:

```text
Database requests
AI requests
Jira requests
Artifact operations
```

An external timeout must produce an explicit failure state.

The system must not wait indefinitely.

---

# 40. Retry Configuration

Retry policies should exist only where appropriate.

Suitable retry candidates:

```text
Temporary AI provider failure
Temporary Jira failure
Temporary network failure
Rate limiting
```

Retries should not be used to hide permanent configuration errors.

---

# 41. Logging

The backend should maintain structured application logs.

Important categories include:

```text
Application
Ingestion
Parsing
AI
Database
Jira
Authentication
Configuration
Security
```

Logs should help developers determine what failed without exposing secrets.

---

# 42. Sensitive Logging Rules

Never log:

```text
API Keys
Passwords
Authentication Tokens
Database Passwords
Private Credentials
Full Sensitive Request Bodies
```

where unnecessary.

Sensitive test evidence should only be logged when necessary and appropriate.

---

# 43. AI Logging

AI logs may contain:

```text
Analysis ID
Provider
Model
Prompt Version
Status
Latency
Error Type
```

Do not log secrets.

Do not unnecessarily log full sensitive test artifacts.

---

# 44. Jira Logging

Jira logs may contain:

```text
Draft ID
Failure ID
Operation
Jira Project
Issue Key
Status
Latency
Error Type
```

Do not log:

```text
Authentication Tokens
Passwords
Authorization Headers
```

---

# 45. Database Connection Handling

The backend should use connection pooling where appropriate.

Database connections must be released correctly.

The application must handle database connection failures gracefully.

---

# 46. Background Processing

Long-running tasks may be processed asynchronously.

Candidates include:

```text
Large test-result parsing
AI failure analysis
Large-scale flakiness recalculation
Failure clustering
Large historical aggregation
```

The architecture may use a task queue/background worker mechanism if required.

The initial implementation should not introduce unnecessary distributed infrastructure unless workload requires it.

---

# 47. Deployment Simplicity

The initial deployment should prioritize:

```text
Simple
Reproducible
Documented
Reliable
```

over unnecessary infrastructure complexity.

The implementation should not introduce Kubernetes or a multi-service distributed architecture unless required by the actual project needs.

---

# 48. Containerization

The project may be containerized for reproducible development/deployment.

A conceptual setup may contain:

```text
Frontend
Backend
PostgreSQL
```

Jira and AI providers remain external services.

The exact container setup belongs to implementation/deployment files.

---

# 49. Local Development with Containers

If Docker is used, the developer should be able to conceptually perform:

```text
Start Services
   ↓
PostgreSQL Ready
   ↓
Backend Ready
   ↓
Frontend Ready
   ↓
Open Application
```

The exact commands must be documented in the project README.

---

# 50. Database Initialization in Demo Mode

Demo mode may automatically initialize seed data in a development/demo environment.

The seed process must:

* be repeatable;
* be deterministic;
* not destroy real data;
* clearly identify seeded records as demo data.

---

# 51. Deployment Environments and External Services

The application may depend on:

```text
PostgreSQL
AI Provider
Jira
```

These dependencies must be explicitly configured.

The application must clearly indicate which integrations are unavailable.

---

# 52. Offline Demo Capability

The core demonstration should minimize dependence on live external services.

Where possible:

```text
Demo Data
+
Precomputed/controlled analysis data
+
Demo Jira behavior
```

should allow the principal workflow to be demonstrated reliably.

The demo must remain clearly identified as demo mode.

---

# 53. Production Data Protection

Production-like environments must:

* protect uploaded artifacts;
* protect credentials;
* restrict administrative endpoints;
* use secure transport;
* protect database access;
* prevent accidental demo seeding;
* prevent accidental use of development credentials.

---

# 54. HTTPS

Production-like deployments should use HTTPS.

The frontend should communicate with the backend through secure transport.

External Jira and AI communication should use secure HTTPS endpoints.

---

# 55. Environment-Specific Behavior

Development may allow:

```text
Debug logging
Local database
Local artifact storage
Demo mode
Relaxed CORS for local frontend
```

Production-like environments should use:

```text
Debug disabled
Secure database
Secure artifact storage
Restricted CORS
Secure secrets
Real integrations
```

Configuration should determine behavior.

Code should not contain environment-specific secrets.

---

# 56. Configuration Precedence

The final configuration mechanism should have a predictable precedence order.

For example:

```text
Environment Variables
        ↓
Validated Application Configuration
        ↓
Application Services
```

The exact mechanism may be implemented using a configuration library appropriate to FastAPI/Python.

---

# 57. Configuration Schema

Configuration should be strongly typed where practical.

Conceptually:

```text
AppConfig
 ├── app
 ├── database
 ├── ai
 ├── jira
 ├── storage
 ├── security
 └── demo
```

Invalid configuration should fail validation rather than silently falling back to unsafe defaults.

---

# 58. Safe Defaults

Defaults may be used where they are safe.

Examples:

```text
Demo Mode = false
Debug = false for production-like environments
```

Unsafe defaults must not be used for:

```text
Credentials
Secrets
Production endpoints
Database passwords
```

---

# 59. Demo Safety

The application must protect against accidentally performing real external actions from demo mode.

For example:

```text
DEMO_MODE=true
```

should prevent accidental real Jira submission unless explicitly designed otherwise and clearly confirmed.

---

# 60. Environment Indicator

The UI should optionally show:

```text
DEMO
DEVELOPMENT
TEST
PRODUCTION
```

where useful.

This is particularly important for Demo Mode.

---

# 61. Deployment Startup Order

Where multiple services are used:

```text
PostgreSQL
     ↓
Backend
     ↓
Frontend
```

The backend must not assume the database is instantly ready.

It should perform appropriate connection/retry/readiness handling.

---

# 62. Graceful Shutdown

The backend should release:

* database connections;
* background tasks;
* file resources;
* external clients.

The application should shut down cleanly.

---

# 63. Data Backup

Production-like PostgreSQL data should be backed up according to the deployment environment.

The backup strategy must protect:

```text
Test Runs
Test Executions
Failures
Evidence Metadata
AI Analyses
Human Reviews
Jira Relationships
Historical Intelligence
```

The exact backup provider/process may be defined separately.

---

# 64. Disaster Recovery Principle

The system should be designed so that loss of one external service does not destroy the core TestSentinel AI history.

For example:

```text
Jira unavailable
```

must not result in loss of:

```text
Failure
AIAnalysis
Evidence
JiraDraft
```

---

# 65. Upgrade Principle

Application upgrades should not silently destroy persisted data.

Before upgrading:

```text
Backup
   ↓
Migration
   ↓
Application Upgrade
   ↓
Validation
```

The project should preserve migration history.

---

# 66. Configuration Documentation

A developer should be able to understand:

```text
What variables are required?
Which are optional?
Which services are external?
Which credentials are needed?
How is Demo Mode enabled?
How is the database configured?
How is the AI provider selected?
How is Jira configured?
```

without reading source code.

---

# 67. Environment Example

A conceptual development configuration may look like:

```text
APP_ENV=development
DEBUG=true
DEMO_MODE=false

DATABASE_URL=<local-postgresql>

AI_PROVIDER=anthropic
AI_MODEL=<configured-model>
ANTHROPIC_API_KEY=<secret>

JIRA_BASE_URL=<optional>
JIRA_PROJECT_KEY=<optional>
JIRA_AUTHENTICATION_CONFIGURATION=<secret>

FRONTEND_BASE_URL=<frontend-url>
BACKEND_BASE_URL=<backend-url>
```

This is an example only.

Actual secret values must never be committed.

---

# 68. Production Example

A conceptual production-like configuration:

```text
APP_ENV=production
DEBUG=false
DEMO_MODE=false

DATABASE_URL=<secure-production-database>

AI_PROVIDER=<configured-provider>
AI_MODEL=<configured-model>
AI_API_KEY=<secure-secret>

JIRA_BASE_URL=<secure-jira>
JIRA_PROJECT_KEY=<configured-project>
JIRA_AUTHENTICATION_CONFIGURATION=<secure-secret>
```

Actual secret values must be supplied securely.

---

# 69. Configuration Validation Example

At startup, the application may present/log:

```text
TestSentinel AI Configuration

Application:
OK

Database:
Connected

AI Provider:
Configured

AI Model:
Configured

Jira:
Connected

Demo Mode:
OFF
```

If Jira is optional:

```text
Jira:
Not Configured

Status:
Core Application Available
Jira Actions Unavailable
```

---

# 70. Operational Error Example

If the AI key is missing:

```text
Configuration Error

AI Provider:
Configured

AI Credential:
Missing

AI analysis is unavailable until the required credential
is configured.
```

The application must not silently use a fake AI response.

---

# 71. Operational Error Example — Database

If PostgreSQL is unavailable:

```text
Database unavailable.

TestSentinel AI cannot access persistent application data.
Please verify the database configuration and availability.
```

---

# 72. Operational Error Example — Jira

If Jira is unavailable:

```text
Jira integration unavailable.

Failure analysis remains available.
Jira submission can be retried after the integration is restored.
```

---

# 73. Deployment Validation

After deployment, validate:

```text
Frontend loads
Backend responds
Database connection works
Test ingestion works
Failure retrieval works
AI configuration works
Flakiness works
Jira connection works where configured
Demo mode works where enabled
```

---

# 74. Smoke Test

Every deployment should perform a basic smoke test:

```text
1. Open application.
2. Check backend health.
3. Verify database connection.
4. Load dashboard.
5. Load test runs.
6. Load a known failure.
7. Verify evidence.
8. Verify AI analysis where configured.
9. Verify flakiness data.
10. Verify Jira integration status.
```

---

# 75. Deployment Failure Rules

If a critical dependency fails:

```text
Do not report deployment as healthy.
Do not display fabricated metrics.
Do not silently fall back to fake data.
Do not create fake AI results.
Do not pretend Jira is operational.
```

The system must report the actual state.

---

# 76. Monitoring

The deployment should monitor at least:

```text
Application Health
API Errors
Database Availability
AI Failures
Ingestion Failures
Jira Failures
Response Times
Background Job Failures
Storage Errors
```

The exact monitoring platform may be decided later.

---

# 77. Observability

Important operations should have traceable identifiers where practical:

```text
Request ID
Run ID
Failure ID
Analysis ID
Jira Draft ID
Jira Issue Key
```

This allows developers to trace a user-visible problem across services.

---

# 78. Deployment Security Rules

Claude must never:

1. Commit secrets.
2. Hardcode credentials.
3. Expose database passwords.
4. Expose AI API keys.
5. Expose Jira tokens.
6. Enable unsafe debug behavior in production.
7. Allow unrestricted CORS in production without justification.
8. Execute uploaded test-result files.
9. Treat uploaded artifacts as executable instructions.
10. Seed demo data into a real environment accidentally.

---

# 79. Documentation and Developer Experience

The final repository should provide a clear developer setup path.

A developer should be able to determine:

```text
1. Required prerequisites
2. Environment variables
3. Database setup
4. Migration commands
5. Backend startup
6. Frontend startup
7. Demo Mode setup
8. Test execution
```

These commands should be documented in the project README.

---

# 80. Implementation Rules for Claude

Before implementing deployment/configuration behavior, Claude must determine:

1. Which environment is being configured?
2. Which services are required?
3. Which services are optional?
4. Which variables are secrets?
5. What happens if a dependency is unavailable?
6. How is the configuration validated?
7. How does Demo Mode remain isolated?
8. How are migrations applied?
9. How are uploaded artifacts stored?
10. How is the application health verified?

Claude must not invent production infrastructure unnecessarily.

The simplest reliable deployment architecture that satisfies the documented requirements should be preferred.

---

# 81. Final Deployment Principle

TestSentinel AI must be:

```text
Configurable
Reproducible
Secure
Observable
Recoverable
```

The deployment architecture must preserve the same product principle as the rest of the system:

```text
REAL DATA
    ↓
REAL PROCESSING
    ↓
REAL PERSISTENCE
    ↓
REAL AI ANALYSIS
    ↓
REAL HUMAN DECISION
    ↓
REAL EXTERNAL ACTION
```

Where a real external dependency is unavailable, the system must clearly communicate that state rather than pretending that the operation succeeded.

Demo behavior may simulate external services, but it must always be clearly identified as demo behavior.

The deployment and configuration layer must support reliable operation without changing the documented product behavior.

```
```
