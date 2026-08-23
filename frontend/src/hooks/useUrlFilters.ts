/**
 * Filter, search and pagination state, kept in the URL.
 *
 * The URL is the single source of truth for what a list screen is showing, so
 * a filtered view can be linked, bookmarked, refreshed and reached with the
 * browser's back button without losing state
 * (docs/11_FRONTEND_UI.md sections 48, 62; Phase 11 brief section 48).
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

export interface UrlFilters {
  /** Current value of one parameter, or '' when unset. */
  get: (key: string) => string;
  getNumber: (key: string, fallback: number) => number;
  /** Set (or clear, when the value is empty) one parameter. Resets page. */
  set: (key: string, value: string) => void;
  /** Set several parameters at once. Resets page unless `page` is included. */
  setMany: (values: Record<string, string>) => void;
  /** Remove every filter except those listed in `keep`. */
  clear: (keep?: string[]) => void;
  page: number;
  setPage: (page: number) => void;
  /** How many filters (excluding paging and search) are active. */
  activeCount: (keys: string[]) => number;
}

export function useUrlFilters(): UrlFilters {
  const [params, setParams] = useSearchParams();

  const get = useCallback((key: string) => params.get(key) ?? '', [params]);

  const getNumber = useCallback(
    (key: string, fallback: number) => {
      const raw = params.get(key);
      if (raw === null) return fallback;
      const parsed = Number.parseInt(raw, 10);
      return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
    },
    [params],
  );

  const setMany = useCallback(
    (values: Record<string, string>) => {
      setParams(
        (previous) => {
          const next = new URLSearchParams(previous);
          for (const [key, value] of Object.entries(values)) {
            if (value === '') next.delete(key);
            else next.set(key, value);
          }
          // Changing a filter invalidates the current offset: page 4 of the
          // old result set is meaningless against the new one.
          if (!('page' in values)) next.delete('page');
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const set = useCallback(
    (key: string, value: string) => setMany({ [key]: value }),
    [setMany],
  );

  const clear = useCallback(
    (keep: string[] = []) => {
      setParams(
        (previous) => {
          const next = new URLSearchParams();
          for (const key of keep) {
            const value = previous.get(key);
            if (value) next.set(key, value);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const page = getNumber('page', 1);
  const setPage = useCallback(
    (value: number) => setMany({ page: value <= 1 ? '' : String(value) }),
    [setMany],
  );

  const activeCount = useCallback(
    (keys: string[]) => keys.filter((key) => (params.get(key) ?? '') !== '').length,
    [params],
  );

  return useMemo(
    () => ({ get, getNumber, set, setMany, clear, page, setPage, activeCount }),
    [get, getNumber, set, setMany, clear, page, setPage, activeCount],
  );
}

/**
 * Delay a rapidly changing value.
 *
 * Used for search inputs so typing does not fire one request per keystroke
 * (Phase 11 brief section 34).
 */
export function useDebounced<T>(value: T, delayMs = 350): T {
  const [debounced, setDebounced] = useState(value);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);

  return debounced;
}

/**
 * Track a CSS media query.
 *
 * Layout should be done in CSS wherever it can be; this exists for the cases
 * where behaviour genuinely differs — the mobile navigation is a dismissible
 * drawer rather than a permanently mounted sidebar.
 */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia(query).matches;
  });

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const list = window.matchMedia(query);
    const onChange = (event: MediaQueryListEvent) => setMatches(event.matches);
    setMatches(list.matches);
    list.addEventListener('change', onChange);
    return () => list.removeEventListener('change', onChange);
  }, [query]);

  return matches;
}
