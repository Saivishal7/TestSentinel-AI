/**
 * Route table.
 *
 * Paths follow docs/11_FRONTEND_UI.md section 62. Every screen is directly
 * reachable by URL, and every detail route takes an id so a link to one
 * failure, run, signature, cluster or draft can be shared and reloaded
 * (Phase 11 brief section 48).
 *
 * The static `/test-runs/ingest` is declared before `/test-runs/:runId` for
 * readability; React Router ranks static segments above dynamic ones
 * regardless of order.
 */

import { Navigate, Route, Routes } from 'react-router-dom';

import { AppShell } from './AppShell';
import { DEFAULT_ROUTE } from './navigation';
import { AnalyticsPage } from '../pages/AnalyticsPage';
import { ClusterDetailPage } from '../pages/ClusterDetailPage';
import { ClustersPage } from '../pages/ClustersPage';
import { DashboardPage } from '../pages/DashboardPage';
import { FailureDetailPage } from '../pages/FailureDetailPage';
import { FailuresPage } from '../pages/FailuresPage';
import { FlakyTestsPage } from '../pages/FlakyTestsPage';
import { IngestPage } from '../pages/IngestPage';
import { IntegrationsPage } from '../pages/IntegrationsPage';
import { JiraDraftDetailPage } from '../pages/JiraDraftDetailPage';
import { JiraDraftsPage } from '../pages/JiraDraftsPage';
import { NotFoundPage } from '../pages/NotFoundPage';
import { QuarantinePage } from '../pages/QuarantinePage';
import { SettingsPage } from '../pages/SettingsPage';
import { SignatureDetailPage } from '../pages/SignatureDetailPage';
import { SignaturesPage } from '../pages/SignaturesPage';
import { SuiteHealthPage } from '../pages/SuiteHealthPage';
import { SuitesPage } from '../pages/SuitesPage';
import { TestCaseDetailPage } from '../pages/TestCaseDetailPage';
import { TestCasesPage } from '../pages/TestCasesPage';
import { TestRunDetailPage } from '../pages/TestRunDetailPage';
import { TestRunsPage } from '../pages/TestRunsPage';

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to={DEFAULT_ROUTE} replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />

        <Route path="/test-runs" element={<TestRunsPage />} />
        <Route path="/test-runs/ingest" element={<IngestPage />} />
        <Route path="/test-runs/:runId" element={<TestRunDetailPage />} />

        <Route path="/test-cases" element={<TestCasesPage />} />
        <Route path="/test-cases/:testCaseId" element={<TestCaseDetailPage />} />

        <Route path="/failures" element={<FailuresPage />} />
        <Route path="/failures/:failureId" element={<FailureDetailPage />} />

        <Route path="/flaky-tests" element={<FlakyTestsPage />} />
        <Route path="/quarantine" element={<QuarantinePage />} />

        <Route path="/failure-signatures" element={<SignaturesPage />} />
        <Route
          path="/failure-signatures/:signatureId"
          element={<SignatureDetailPage />}
        />

        <Route path="/failure-clusters" element={<ClustersPage />} />
        <Route path="/failure-clusters/:clusterId" element={<ClusterDetailPage />} />

        <Route path="/jira-drafts" element={<JiraDraftsPage />} />
        <Route path="/jira-drafts/:draftId" element={<JiraDraftDetailPage />} />

        <Route path="/suites" element={<SuitesPage />} />
        <Route path="/suites/:suiteId" element={<SuiteHealthPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/integrations" element={<IntegrationsPage />} />
        <Route path="/settings" element={<SettingsPage />} />

        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
