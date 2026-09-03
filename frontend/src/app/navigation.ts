/**
 * Primary navigation.
 *
 * The sections are the ones listed in docs/11_FRONTEND_UI.md section 4, with
 * routes from section 62. Three entries beyond that list are included because
 * each is a documented product capability with a backend endpoint behind it,
 * not an invented menu item:
 *
 *   Upload Results     docs/11 section 14 (the ingestion screen)
 *   Test Cases         docs/11 sections 35, 62 (route and detail page)
 *   Failure Signatures docs/11 sections 33, 62 (route and detail page)
 *   Quarantine         docs/11 section 32 (quarantine review)
 *
 * Grouping follows the investigation workflow — what ran, what failed, what
 * the evidence says, what to do — rather than mirroring the API surface.
 */

import type { IconName } from '../components/ui/Icon';

export interface NavItem {
  path: string;
  label: string;
  icon: IconName;
  /** Used as the page's default title and in the document title. */
  title: string;
  /** Matches child routes too, so a detail page keeps its parent active. */
  matchPrefix?: string;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV_GROUPS: readonly NavGroup[] = [
  {
    label: 'Overview',
    items: [
      { path: '/dashboard', label: 'Dashboard', icon: 'dashboard', title: 'Dashboard' },
    ],
  },
  {
    label: 'Testing',
    items: [
      {
        path: '/test-runs',
        label: 'Test Runs',
        icon: 'runs',
        title: 'Test Runs',
        matchPrefix: '/test-runs',
      },
      {
        path: '/test-runs/ingest',
        label: 'Upload Results',
        icon: 'upload',
        title: 'Upload Test Results',
      },
      {
        path: '/test-cases',
        label: 'Test Cases',
        icon: 'file',
        title: 'Test Cases',
        matchPrefix: '/test-cases',
      },
      {
        path: '/suites',
        label: 'Suites',
        icon: 'suite',
        title: 'Suites',
        matchPrefix: '/suites',
      },
    ],
  },
  {
    label: 'Triage',
    items: [
      {
        path: '/failures',
        label: 'Failures',
        icon: 'failures',
        title: 'Failures',
        matchPrefix: '/failures',
      },
      {
        path: '/quarantine',
        label: 'Quarantine',
        icon: 'shield',
        title: 'Quarantine Review',
      },
      {
        path: '/jira-drafts',
        label: 'Jira Drafts',
        icon: 'jira',
        title: 'Jira Drafts',
        matchPrefix: '/jira-drafts',
      },
    ],
  },
  {
    label: 'Intelligence',
    items: [
      { path: '/flaky-tests', label: 'Flaky Tests', icon: 'flaky', title: 'Flaky Tests' },
      {
        path: '/failure-signatures',
        label: 'Failure Signatures',
        icon: 'signature',
        title: 'Failure Signatures',
        matchPrefix: '/failure-signatures',
      },
      {
        path: '/failure-clusters',
        label: 'Failure Clusters',
        icon: 'cluster',
        title: 'Failure Clusters',
        matchPrefix: '/failure-clusters',
      },
      { path: '/analytics', label: 'Analytics', icon: 'analytics', title: 'Analytics' },
    ],
  },
  {
    label: 'System',
    items: [
      {
        path: '/integrations',
        label: 'Integrations',
        icon: 'integrations',
        title: 'Integrations',
      },
      { path: '/settings', label: 'Settings', icon: 'settings', title: 'Settings' },
    ],
  },
] as const;

export const DEFAULT_ROUTE = '/dashboard';

export const ALL_NAV_ITEMS: readonly NavItem[] = NAV_GROUPS.flatMap(
  (group) => group.items,
);

/**
 * The navigation item a path belongs to.
 *
 * Longest prefix wins, so /test-runs/ingest resolves to Upload Results rather
 * than to Test Runs.
 */
export function activeNavItem(pathname: string): NavItem | undefined {
  let best: NavItem | undefined;
  for (const item of ALL_NAV_ITEMS) {
    const exact = item.path === pathname;
    const prefixed =
      item.matchPrefix !== undefined &&
      (pathname === item.matchPrefix || pathname.startsWith(`${item.matchPrefix}/`));
    if (!exact && !prefixed) continue;
    if (!best || item.path.length > best.path.length) best = item;
  }
  return best;
}
