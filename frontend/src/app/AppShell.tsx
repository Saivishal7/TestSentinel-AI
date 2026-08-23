/**
 * Application shell: sidebar, header, routed content.
 *
 * The shell is identical on every screen, which is what makes the product
 * read as one application (docs/11_FRONTEND_UI.md section 5). It also owns
 * the two things that are genuinely global: the toast region and the live
 * system status shown in the header.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';

import { NAV_GROUPS, activeNavItem } from './navigation';
import { usePageMetaValue } from './pageMeta';
import { SystemStatus } from '../features/system/SystemStatus';
import { Icon } from '../components/ui/Icon';
import { IconButton } from '../components/ui/primitives';
import { useMediaQuery } from '../hooks/useUrlFilters';

export function AppShell() {
  const { pathname } = useLocation();
  const { title, crumbs } = usePageMetaValue();
  const isCompact = useMediaQuery('(max-width: 960px)');
  const [navOpen, setNavOpen] = useState(false);
  const mainRef = useRef<HTMLElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  const closeNav = useCallback(() => setNavOpen(false), []);

  // Navigating closes the drawer: leaving it open over the new page would
  // hide the content the user just asked for.
  useEffect(() => {
    setNavOpen(false);
  }, [pathname]);

  // Scroll the content region back to the top on navigation. Without this a
  // detail page opened from halfway down a list starts halfway down itself.
  useEffect(() => {
    mainRef.current?.scrollTo({ top: 0 });
  }, [pathname]);

  // Escape closes the drawer and returns focus to the control that opened it.
  useEffect(() => {
    if (!navOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setNavOpen(false);
        menuButtonRef.current?.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [navOpen]);

  const active = activeNavItem(pathname);

  return (
    <div className="shell">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      {isCompact && navOpen ? (
        <div className="nav-scrim" onClick={closeNav} aria-hidden="true" />
      ) : null}

      <nav
        className={`sidebar${navOpen ? ' sidebar--open' : ''}`}
        aria-label="Primary"
        id="primary-navigation"
      >
        <div className="sidebar__brand">
          <span className="sidebar__mark" aria-hidden="true">
            <Icon name="shield" size={15} />
          </span>
          <span className="sidebar__wordmark">
            <span className="sidebar__name">TestSentinel AI</span>
            <span className="sidebar__tagline">QA Intelligence</span>
          </span>
          {isCompact ? (
            <IconButton
              icon="close"
              label="Close navigation"
              onClick={closeNav}
              className="btn--ghost"
              style={{ marginLeft: 'auto' }}
            />
          ) : null}
        </div>

        <div className="sidebar__nav">
          {NAV_GROUPS.map((group) => (
            <div className="sidebar__group" key={group.label}>
              <h2 className="sidebar__group-label">{group.label}</h2>
              <ul className="sidebar__list">
                {group.items.map((item) => (
                  <li key={item.path}>
                    <NavLink
                      to={item.path}
                      end={item.matchPrefix === undefined}
                      className={() =>
                        active?.path === item.path
                          ? 'sidebar__link is-active'
                          : 'sidebar__link'
                      }
                      // The only unambiguous signal of the current page for
                      // assistive technology; the rail and fill are visual.
                      aria-current={active?.path === item.path ? 'page' : undefined}
                    >
                      <span className="sidebar__link-icon">
                        <Icon name={item.icon} size={15} />
                      </span>
                      <span className="sidebar__link-label">{item.label}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </nav>

      <header className="header">
        {isCompact ? (
          <IconButton
            ref={menuButtonRef}
            icon="menu"
            label="Open navigation"
            className="btn--ghost header__menu-button"
            aria-expanded={navOpen}
            aria-controls="primary-navigation"
            onClick={() => setNavOpen(true)}
          />
        ) : null}

        <div className="header__context">
          {crumbs.length > 0 ? (
            <nav className="header__crumbs" aria-label="Breadcrumb">
              {crumbs.map((crumb, index) => (
                <span key={`${crumb.label}-${index}`} className="row row--tight truncate">
                  {crumb.to ? <Link to={crumb.to}>{crumb.label}</Link> : crumb.label}
                  <span className="header__crumb-sep" aria-hidden="true">
                    /
                  </span>
                </span>
              ))}
            </nav>
          ) : null}
          <h1 className="header__title">{title}</h1>
        </div>

        <span className="header__spacer" />

        <div className="header__actions">
          <SystemStatus />
        </div>
      </header>

      <main className="main" ref={mainRef} id="main-content" tabIndex={-1}>
        <div className="main__inner">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
