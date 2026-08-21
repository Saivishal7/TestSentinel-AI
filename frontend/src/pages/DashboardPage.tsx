/**
 * Dashboard route — foundation build.
 *
 * The real dashboard (execution summary, failure distribution, suite health)
 * is built in Phase 12 and must derive every value from persisted data. Until
 * then this page shows no metrics at all.
 *
 * What it does show is the live backend dependency status, so a developer can
 * see immediately whether the stack is wired up. That is real data from
 * /health/ready, not a placeholder metric
 * (docs/14_DEPLOYMENT_AND_CONFIGURATION.md section 31).
 */

import { BackendStatus } from '../components/BackendStatus';
import { EmptyState } from '../components/states';

export function DashboardPage() {
  return (
    <>
      <h1 className="page-title">Dashboard</h1>
      <p className="page-subtitle">
        Automation quality overview. Metrics appear once test results have been
        ingested and analysed.
      </p>

      <div style={{ display: 'grid', gap: 20 }}>
        <EmptyState
          title="No metrics yet"
          message="Dashboard metrics are built in Phase 12 and are derived from persisted test runs, failures, analyses, and flakiness results. Nothing is shown here until that data exists."
        />

        <section className="panel">
          <h2 className="panel__title">Backend status</h2>
          <BackendStatus />
        </section>
      </div>
    </>
  );
}
