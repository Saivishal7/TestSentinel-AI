/**
 * Test environment setup.
 *
 * Runs once before every test file. It does three things: register the
 * jest-dom matchers, clean up between tests, and provide the two browser APIs
 * jsdom does not implement that this application genuinely uses.
 */

import '@testing-library/jest-dom/vitest';
import { cleanup, configure } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

/*
 * `findBy*` carries its own 1s timeout, separate from Vitest's test timeout.
 * A screen that mounts, resolves four API reads and then publishes its title
 * to the header can exceed that on a contended machine, which showed up as an
 * intermittent failure rather than a real defect. The assertions still fail
 * fast when something is genuinely absent — this only widens the window.
 */
configure({ asyncUtilTimeout: 5000 });

afterEach(() => {
  cleanup();
});

/**
 * `matchMedia` is absent from jsdom.
 *
 * The shell uses it to decide between a docked sidebar and a drawer, so
 * without it every render throws. The stub reports "does not match" by
 * default; tests that exercise the compact layout override it explicitly, so
 * responsive behaviour is always an assertion rather than an accident.
 */
if (!window.matchMedia) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
}

/**
 * `Element.scrollTo` is absent from jsdom.
 *
 * The shell calls it to reset the content region on navigation. It is
 * behaviour with no assertable output in tests, so a no-op is the honest
 * stand-in.
 */
if (!Element.prototype.scrollTo) {
  Element.prototype.scrollTo = vi.fn() as unknown as Element['scrollTo'];
}

/**
 * Force `matchMedia` to report a compact viewport for one test.
 *
 * Returned so a test can assert the responsive branch rather than hoping the
 * default happens to be right.
 */
export function setViewportMatches(matcher: (query: string) => boolean): void {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: matcher(query),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
}
