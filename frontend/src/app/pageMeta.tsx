/**
 * Page context for the application header.
 *
 * The header shows where the user is, including the name of the entity on a
 * detail page — "Checkout_Test" rather than a generic "Failure". A detail
 * page knows that name only after its data arrives, so it publishes the
 * context here and the header consumes it
 * (docs/11_FRONTEND_UI.md section 5; Phase 11 brief section 9).
 */

import type { ReactNode } from 'react';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react';
import { useLocation } from 'react-router-dom';

import { activeNavItem } from './navigation';

export interface Crumb {
  label: string;
  to?: string;
}

export interface PageMeta {
  title: string;
  crumbs: Crumb[];
}

interface PageMetaStore extends PageMeta {
  setMeta: (meta: PageMeta | null) => void;
}

const PageMetaContext = createContext<PageMetaStore | null>(null);

export function PageMetaProvider({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();

  /*
   * The published title is stored together with the path it was published
   * for, and is ignored once the path changes.
   *
   * The obvious alternative — clearing the override in an effect keyed on
   * pathname — is wrong, because child effects run before parent effects. On
   * first mount the page publishes its title and the provider then
   * immediately clears it, so deep-linking to a detail page left the header
   * showing the section name instead of the record's own. Deriving from the
   * stored path has no ordering to get wrong.
   */
  const [override, setOverride] = useState<{ pathname: string; meta: PageMeta } | null>(
    null,
  );

  const setMeta = useCallback(
    (meta: PageMeta | null) => {
      setOverride(meta === null ? null : { pathname, meta });
    },
    [pathname],
  );

  const fallbackTitle = activeNavItem(pathname)?.title ?? 'TestSentinel AI';
  const active = override?.pathname === pathname ? override.meta : null;

  const value = useMemo<PageMetaStore>(
    () => ({
      title: active?.title ?? fallbackTitle,
      crumbs: active?.crumbs ?? [],
      setMeta,
    }),
    [active, fallbackTitle, setMeta],
  );

  // Keep the browser tab in step with the page, so open tabs are
  // distinguishable and history entries are meaningful.
  useEffect(() => {
    document.title =
      value.title === 'TestSentinel AI'
        ? 'TestSentinel AI'
        : `${value.title} · TestSentinel AI`;
  }, [value.title]);

  return <PageMetaContext.Provider value={value}>{children}</PageMetaContext.Provider>;
}

export function usePageMetaValue(): PageMeta {
  const context = useContext(PageMetaContext);
  return context ?? { title: 'TestSentinel AI', crumbs: [] };
}

/**
 * Publish this page's header context.
 *
 * `crumbs` is stringified for the dependency comparison so a caller can pass
 * a fresh array literal on every render without causing an update loop.
 */
export function usePageMeta(title: string | null, crumbs: Crumb[] = []): void {
  const context = useContext(PageMetaContext);
  const setMeta = context?.setMeta;
  const crumbKey = JSON.stringify(crumbs);

  const publish = useCallback(() => {
    if (!setMeta || title === null) return;
    setMeta({ title, crumbs: JSON.parse(crumbKey) as Crumb[] });
  }, [setMeta, title, crumbKey]);

  useEffect(publish, [publish]);
}
