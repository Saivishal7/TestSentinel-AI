/**
 * Not found.
 *
 * A dead end is a UX failure (Phase 11 brief section 37), so this offers the
 * routes a lost user most likely wanted rather than only an apology.
 */

import { useLocation } from 'react-router-dom';

import { usePageMeta } from '../app/pageMeta';
import { PageIntro } from '../components/ui/PageIntro';
import { Card, LinkButton } from '../components/ui/primitives';
import { EmptyState } from '../components/ui/states';

export function NotFoundPage() {
  const { pathname } = useLocation();
  usePageMeta('Page not found');

  return (
    <div className="stack">
      <PageIntro description="That address does not match any screen in TestSentinel AI." />
      <Card>
        <EmptyState
          icon="search"
          title="Page not found"
          message={
            <>
              Nothing is registered at <span className="mono">{pathname}</span>. It
              may be a mistyped link, or an id that no longer exists.
            </>
          }
          action={
            <>
              <LinkButton to="/dashboard" variant="primary" icon="dashboard">
                Go to Dashboard
              </LinkButton>
              <LinkButton to="/failures" icon="failures">
                Browse failures
              </LinkButton>
              <LinkButton to="/test-runs" icon="runs">
                Browse test runs
              </LinkButton>
            </>
          }
        />
      </Card>
    </div>
  );
}
