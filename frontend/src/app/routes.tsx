/**
 * Route table.
 *
 * Paths follow docs/11_FRONTEND_UI.md section 62. Every documented navigation
 * section resolves to a route so navigation is never broken; sections that
 * are not implemented yet render an explicit placeholder.
 */

import { Navigate, Route, Routes } from 'react-router-dom';

import { AppShell } from './AppShell';
import { DEFAULT_ROUTE, NAV_SECTIONS } from './navigation';
import { DashboardPage } from '../pages/DashboardPage';
import { SectionPlaceholder } from '../pages/SectionPlaceholder';

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to={DEFAULT_ROUTE} replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        {NAV_SECTIONS.filter((section) => section.path !== '/dashboard').map(
          (section) => (
            <Route
              key={section.path}
              path={section.path}
              element={<SectionPlaceholder />}
            />
          ),
        )}
        <Route path="*" element={<SectionPlaceholder />} />
      </Route>
    </Routes>
  );
}
