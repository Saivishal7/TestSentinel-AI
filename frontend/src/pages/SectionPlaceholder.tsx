/**
 * Placeholder for a documented navigation section that is not built yet.
 *
 * This deliberately shows no metrics, no sample rows, and no mock data. It
 * states plainly that the screen is not implemented and which phase builds
 * it, because fabricated content presented as real is precisely what
 * docs/16_CLAUDE_DEVELOPMENT_RULES.md section 9 forbids.
 *
 * Each of these is replaced by the real screen in its own phase.
 */

import { useLocation } from 'react-router-dom';

import { EmptyState } from '../components/states';
import { NAV_SECTIONS } from '../app/navigation';

export function SectionPlaceholder() {
  const { pathname } = useLocation();
  const section = NAV_SECTIONS.find((candidate) => candidate.path === pathname);

  if (!section) {
    return (
      <EmptyState
        title="Page not found"
        message={`No TestSentinel AI section is registered at ${pathname}.`}
      />
    );
  }

  return (
    <>
      <h1 className="page-title">{section.label}</h1>
      <p className="page-subtitle">{section.description}</p>
      <EmptyState
        title="Not implemented yet"
        message={`This screen is built in ${section.phase}. No data is shown here because none exists yet — nothing on this page is simulated.`}
      />
    </>
  );
}
