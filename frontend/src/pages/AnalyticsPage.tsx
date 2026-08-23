/**
 * Analytics.
 *
 * docs/11_FRONTEND_UI.md section 42 describes failure trends, flakiness
 * trends, classification distribution, suite health and AI/human agreement.
 * None of it can be answered by the current API: the aggregate endpoints
 * (docs/10 section 44) are Phase 12 work and do not exist.
 *
 * So this screen says so, and points at the real data that IS available now.
 * Drawing a plausible-looking chart from a partial page of list results would
 * be exactly the fabrication docs/16 section 9 forbids.
 */

import { PageIntro } from '../components/ui/PageIntro';
import { Card, LinkButton, Note } from '../components/ui/primitives';
import { NotAvailableYet } from '../components/ui/states';

/** What section 42 asks for, and where the equivalent lives today. */
const PLANNED = [
  {
    title: 'Failure trends over time',
    available: 'Per-run failure counts on Test Runs, and each failure record.',
    to: '/test-runs',
  },
  {
    title: 'Flakiness trends',
    available:
      'Current flakiness score, level, recent score and trend for every measured test.',
    to: '/flaky-tests',
  },
  {
    title: 'Classification distribution',
    available: 'The AI classification on each failure detail page.',
    to: '/failures',
  },
  {
    title: 'Suite health',
    available: 'Pass and failure counts per run.',
    to: '/test-runs',
  },
  {
    title: 'Recurring failure patterns',
    available: 'Signatures and clusters, with occurrence and impact counts.',
    to: '/failure-signatures',
  },
  {
    title: 'AI / human agreement',
    available: 'Per-failure agreement, shown beside each recorded human decision.',
    to: '/failures',
  },
];

export function AnalyticsPage() {
  return (
    <div className="stack">
      <PageIntro description="Aggregate views across runs, failures and tests." />

      <Card>
        <NotAvailableYet
          title="Analytics are not available yet"
          message="These views need aggregate endpoints that the API does not expose yet. Nothing is shown here rather than an estimate assembled in the browser."
          requires="Analytics endpoints (docs/10 section 44) — Phase 12"
        />
      </Card>

      <Card
        title="What is available now"
        icon="info"
        subtitle="The underlying data these views will aggregate is already visible per record."
      >
        <ul className="stack stack--tight">
          {PLANNED.map((item) => (
            <li key={item.title} className="row row--between">
              <span className="table__cell-stack">
                <span className="table__primary">{item.title}</span>
                <span className="table__secondary">{item.available}</span>
              </span>
              <LinkButton to={item.to} size="sm" variant="ghost" iconAfter="arrow-right">
                Open
              </LinkButton>
            </li>
          ))}
        </ul>
      </Card>

      <Note icon="shield">
        When these views are built they will derive from stored data only. No
        metric here will ever be estimated, extrapolated or synthesised.
      </Note>
    </div>
  );
}
