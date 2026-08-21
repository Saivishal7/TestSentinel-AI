/**
 * Primary navigation.
 *
 * These are exactly the sections listed in docs/11_FRONTEND_UI.md section 4,
 * with routes from section 62. Nothing is added here that the documentation
 * does not define.
 *
 * `phase` records which implementation phase builds each section, so the
 * foundation build can tell the user honestly what is not yet available
 * instead of showing an empty screen that looks broken.
 */

export interface NavSection {
  /** Route path (docs/11_FRONTEND_UI.md section 62). */
  path: string;
  label: string;
  /** What the screen will do, once implemented. */
  description: string;
  /** Implementation phase from docs/15_IMPLEMENTATION_PLAN.md section 7. */
  phase: string;
}

export const NAV_SECTIONS: readonly NavSection[] = [
  {
    path: '/dashboard',
    label: 'Dashboard',
    description:
      'Automation quality overview: execution summary, failure distribution, and what needs attention.',
    phase: 'Phase 12 — Dashboard and Analytics',
  },
  {
    path: '/test-runs',
    label: 'Test Runs',
    description:
      'Ingested test executions, their results, and navigation into individual failures.',
    phase: 'Phase 4 — Test-Result Ingestion',
  },
  {
    path: '/failures',
    label: 'Failures',
    description:
      'The central triage workspace: failures, classifications, evidence, and AI analysis.',
    phase: 'Phase 7 — AI Failure Analysis',
  },
  {
    path: '/flaky-tests',
    label: 'Flaky Tests',
    description:
      'Tests with unstable historical behaviour, their flakiness metrics, and quarantine recommendations.',
    phase: 'Phase 6 — Flakiness Engine',
  },
  {
    path: '/failure-clusters',
    label: 'Failure Clusters',
    description:
      'Groups of similar failures, surfaced as potential common failure patterns.',
    phase: 'Phase 8 — Failure Signatures and Clustering',
  },
  {
    path: '/suites',
    label: 'Suites',
    description: 'Suite-level health, trends, and recurring failure patterns.',
    phase: 'Phase 12 — Dashboard and Analytics',
  },
  {
    path: '/jira-drafts',
    label: 'Jira Drafts',
    description:
      'AI-generated defect drafts awaiting human review, editing, and explicit approval.',
    phase: 'Phase 10 — Jira Integration',
  },
  {
    path: '/analytics',
    label: 'Analytics',
    description:
      'Failure and flakiness trends, classification distribution, and AI/human agreement.',
    phase: 'Phase 12 — Dashboard and Analytics',
  },
  {
    path: '/integrations',
    label: 'Integrations',
    description: 'Configuration and verified connection state of external systems.',
    phase: 'Phase 10 — Jira Integration',
  },
  {
    path: '/settings',
    label: 'Settings',
    description:
      'AI provider, analysis, flakiness, and application configuration.',
    phase: 'Phase 15 — Demo and Deployment Readiness',
  },
] as const;

export const DEFAULT_ROUTE = '/dashboard';
