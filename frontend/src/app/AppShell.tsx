/**
 * Application shell: header + persistent sidebar + routed main content.
 *
 * Layout follows docs/11_FRONTEND_UI.md section 5; the navigation contains
 * exactly the sections listed in section 4.
 */

import { NavLink, Outlet } from 'react-router-dom';

import { NAV_SECTIONS } from './navigation';
import { config } from '../services/config';

export function AppShell() {
  return (
    <div className="app-shell">
      <header className="app-header">
        <span className="app-header__brand">{config.appName}</span>
        <div className="app-header__meta">
          <span>Foundation build</span>
        </div>
      </header>

      <nav className="app-sidebar" aria-label="Primary">
        <ul className="app-sidebar__list">
          {NAV_SECTIONS.map((section) => (
            <li key={section.path}>
              <NavLink
                to={section.path}
                className={({ isActive }) =>
                  isActive ? 'app-sidebar__link is-active' : 'app-sidebar__link'
                }
              >
                {section.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <main className="app-main">
        <div className="app-main__inner">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
