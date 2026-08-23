/**
 * Application shell: navigation, routing, responsive drawer, accessibility.
 *
 * Covers the behaviours a keyboard or screen-reader user depends on, and the
 * responsive branch that only runs on a narrow viewport
 * (docs/11_FRONTEND_UI.md sections 5, 57, 58; Phase 11 brief sections 8, 21,
 * 22).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';

import { AppShell } from '../app/AppShell';
import { activeNavItem, ALL_NAV_ITEMS, NAV_GROUPS } from '../app/navigation';
import { AppRoutes } from '../app/routes';
import { setupUser, renderWithProviders } from './utils';
import { setViewportMatches } from './setup';

// The shell mounts SystemStatus, which reads /health/ready on mount. It is
// stubbed so shell tests exercise the shell rather than the network.
vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>(
    '../services/api',
  );
  return {
    ...actual,
    fetchReadiness: vi.fn(async () => (await import('./utils')).READINESS),
    listTestRuns: vi.fn(async () => ({
      data: [],
      pagination: { page: 1, page_size: 20, total: 0 },
    })),
    listFailures: vi.fn(async () => ({
      data: [],
      pagination: { page: 1, page_size: 20, total: 0 },
    })),
    listFlakyTests: vi.fn(async () => ({
      data: [],
      pagination: { page: 1, page_size: 20, total: 0 },
    })),
    listJiraDrafts: vi.fn(async () => ({
      data: [],
      pagination: { page: 1, page_size: 20, total: 0 },
    })),
    listQuarantineRecommendations: vi.fn(async () => ({
      data: [],
      pagination: { page: 1, page_size: 20, total: 0 },
    })),
  };
});

/** Render the shell with a trivial routed child. */
function renderShell(route = '/dashboard') {
  return renderWithProviders(
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/dashboard" element={<p>Dashboard content</p>} />
        <Route path="/failures" element={<p>Failures content</p>} />
        <Route path="/failures/:failureId" element={<p>Failure detail content</p>} />
        <Route path="/test-runs" element={<p>Runs content</p>} />
        <Route path="/test-runs/ingest" element={<p>Ingest content</p>} />
      </Route>
    </Routes>,
    { route },
  );
}

describe('navigation structure', () => {
  it('renders every documented navigation section', () => {
    renderShell();

    const nav = screen.getByRole('navigation', { name: 'Primary' });
    for (const item of ALL_NAV_ITEMS) {
      expect(within(nav).getByRole('link', { name: item.label })).toBeInTheDocument();
    }
  });

  it('groups navigation under headings rather than one flat list', () => {
    renderShell();

    const nav = screen.getByRole('navigation', { name: 'Primary' });
    for (const group of NAV_GROUPS) {
      expect(within(nav).getByText(group.label)).toBeInTheDocument();
    }
  });

  it('marks the current page with aria-current, not colour alone', () => {
    renderShell('/failures');

    const link = screen.getByRole('link', { name: 'Failures' });
    expect(link).toHaveAttribute('aria-current', 'page');

    // Exactly one item may claim to be the current page.
    const current = screen
      .getAllByRole('link')
      .filter((element) => element.getAttribute('aria-current') === 'page');
    expect(current).toHaveLength(1);
  });

  it('keeps the parent section active on a detail route', () => {
    renderShell('/failures/fail-1');

    expect(screen.getByRole('link', { name: 'Failures' })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });

  it('resolves the most specific match, so Upload Results wins over Test Runs', () => {
    // Both '/test-runs' (as a prefix) and '/test-runs/ingest' (exactly) match;
    // the longer path must win or the sidebar highlights the wrong row.
    expect(activeNavItem('/test-runs/ingest')?.label).toBe('Upload Results');
    expect(activeNavItem('/test-runs')?.label).toBe('Test Runs');
    expect(activeNavItem('/test-runs/run-1')?.label).toBe('Test Runs');
  });

  it('navigates when a section is clicked', async () => {
    const user = setupUser();
    renderShell('/dashboard');

    expect(screen.getByText('Dashboard content')).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: 'Failures' }));

    expect(await screen.findByText('Failures content')).toBeInTheDocument();
  });
});

describe('page context in the header', () => {
  it('shows the section title as the page heading', () => {
    renderShell('/failures');

    expect(screen.getByRole('heading', { level: 1, name: 'Failures' })).toBeInTheDocument();
  });

  it('uses exactly one level-one heading', () => {
    renderShell('/failures');

    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
  });
});

describe('accessibility landmarks', () => {
  it('offers a skip link to the main content', () => {
    renderShell();

    const skip = screen.getByRole('link', { name: /skip to main content/i });
    expect(skip).toHaveAttribute('href', '#main-content');
    expect(document.getElementById('main-content')).not.toBeNull();
  });

  it('exposes a main landmark', () => {
    renderShell();

    expect(screen.getByRole('main')).toBeInTheDocument();
  });

  it('names the primary navigation landmark', () => {
    renderShell();

    expect(screen.getByRole('navigation', { name: 'Primary' })).toBeInTheDocument();
  });
});

describe('responsive navigation', () => {
  beforeEach(() => {
    // Report a narrow viewport, so the shell takes its drawer branch.
    setViewportMatches((query) => query.includes('max-width: 960px'));
  });

  it('hides the drawer until it is opened', () => {
    renderShell();

    const nav = screen.getByRole('navigation', { name: 'Primary' });
    expect(nav.className).not.toContain('sidebar--open');

    const menu = screen.getByRole('button', { name: /open navigation/i });
    expect(menu).toHaveAttribute('aria-expanded', 'false');
    expect(menu).toHaveAttribute('aria-controls', 'primary-navigation');
  });

  it('opens the drawer from the header control', async () => {
    const user = setupUser();
    renderShell();

    await user.click(screen.getByRole('button', { name: /open navigation/i }));

    await waitFor(() => {
      expect(
        screen.getByRole('navigation', { name: 'Primary' }).className,
      ).toContain('sidebar--open');
    });
    expect(screen.getByRole('button', { name: /open navigation/i })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
  });

  it('closes the drawer with its close control', async () => {
    const user = setupUser();
    renderShell();

    await user.click(screen.getByRole('button', { name: /open navigation/i }));
    await user.click(screen.getByRole('button', { name: /close navigation/i }));

    await waitFor(() => {
      expect(
        screen.getByRole('navigation', { name: 'Primary' }).className,
      ).not.toContain('sidebar--open');
    });
  });

  it('closes the drawer on Escape and returns focus to the control that opened it', async () => {
    const user = setupUser();
    renderShell();

    const menu = screen.getByRole('button', { name: /open navigation/i });
    await user.click(menu);
    await user.keyboard('{Escape}');

    await waitFor(() => {
      expect(
        screen.getByRole('navigation', { name: 'Primary' }).className,
      ).not.toContain('sidebar--open');
    });
    // Focus must not be stranded on a control that no longer exists.
    expect(menu).toHaveFocus();
  });

  it('closes the drawer after navigating, so it does not cover the new page', async () => {
    const user = setupUser();
    renderShell('/dashboard');

    await user.click(screen.getByRole('button', { name: /open navigation/i }));
    await user.click(screen.getByRole('link', { name: 'Failures' }));

    expect(await screen.findByText('Failures content')).toBeInTheDocument();
    await waitFor(() => {
      expect(
        screen.getByRole('navigation', { name: 'Primary' }).className,
      ).not.toContain('sidebar--open');
    });
  });
});

describe('unknown routes', () => {
  it('renders a not-found page with a way back rather than a blank screen', async () => {
    renderWithProviders(<AppRoutes />, { route: '/no-such-page' });

    expect(
      await screen.findByRole('heading', { level: 1, name: /page not found/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /go to dashboard/i })).toBeInTheDocument();
  });

  it('redirects the index route to the dashboard', async () => {
    renderWithProviders(<AppRoutes />, { route: '/' });

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Dashboard' }),
    ).toBeInTheDocument();
  });
});
