/**
 * Suites.
 *
 * docs/11_FRONTEND_UI.md section 36 describes a suite detail page with pass
 * rate, flakiness, classification breakdown and trends. The API exposes no
 * suite endpoint at all — suites appear only as a summary embedded in test
 * runs and test cases, and docs/10 section 45 places suite health in Phase 12.
 *
 * Rather than invent a suite list by scraping and de-duplicating the suite
 * summaries off a page of test runs — which would produce a list that is
 * silently incomplete, with counts that are silently wrong — this screen
 * states the position and routes the user to the views that do work.
 */

import { PageIntro } from '../components/ui/PageIntro';
import { Card, LinkButton, Note } from '../components/ui/primitives';
import { NotAvailableYet } from '../components/ui/states';

export function SuitesPage() {
  return (
    <div className="stack">
      <PageIntro description="Suite-level health, trends and recurring failure patterns." />

      <Card>
        <NotAvailableYet
          title="Suite views are not available yet"
          message="The API has no suite endpoint, so a suite list here could only be assembled from whichever runs happened to load — incomplete, with counts that could not be trusted. It is left out until the backend can answer the question properly."
          requires="Suite endpoints (docs/10 section 45) — Phase 12"
        />
      </Card>

      <Card title="Where suite information is available today" icon="info">
        <ul className="stack stack--tight">
          <li className="row row--between">
            <span className="table__cell-stack">
              <span className="table__primary">Runs, with their suite</span>
              <span className="table__secondary">
                Every test run shows the suite it belongs to and its result counts.
              </span>
            </span>
            <LinkButton to="/test-runs" size="sm" variant="ghost" iconAfter="arrow-right">
              Test Runs
            </LinkButton>
          </li>
          <li className="row row--between">
            <span className="table__cell-stack">
              <span className="table__primary">Tests, with their suite</span>
              <span className="table__secondary">
                Each test case records its suite and its full execution history.
              </span>
            </span>
            <LinkButton to="/test-cases" size="sm" variant="ghost" iconAfter="arrow-right">
              Test Cases
            </LinkButton>
          </li>
          <li className="row row--between">
            <span className="table__cell-stack">
              <span className="table__primary">Patterns spanning suites</span>
              <span className="table__secondary">
                Signatures and clusters report how many suites they affect.
              </span>
            </span>
            <LinkButton
              to="/failure-clusters"
              size="sm"
              variant="ghost"
              iconAfter="arrow-right"
            >
              Clusters
            </LinkButton>
          </li>
        </ul>
      </Card>

      <Note icon="info">
        Failures and runs can already be filtered to a single suite by id, so a
        link from anywhere that names a suite carries that filter through.
      </Note>
    </div>
  );
}
