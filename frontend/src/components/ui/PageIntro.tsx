/**
 * The introduction block at the top of a screen.
 *
 * Deliberately has no <h1>: the page heading lives in the application header,
 * where it sits beside the breadcrumb trail. Repeating it here would give the
 * document two level-one headings and cost a band of vertical space on every
 * screen — space this product would rather spend on data.
 *
 * The resulting hierarchy is h1 (header) → h2 (card) → h3 (section).
 */

import type { ReactNode } from 'react';

export function PageIntro({
  description,
  actions,
  meta,
}: {
  description?: ReactNode;
  actions?: ReactNode;
  /** Badges or counts belonging to the screen as a whole. */
  meta?: ReactNode;
}) {
  if (!description && !actions && !meta) return null;

  return (
    <div className="page-head">
      <div className="page-head__text">
        {meta ? (
          <div className="row" style={{ marginBottom: description ? 6 : 0 }}>
            {meta}
          </div>
        ) : null}
        {description ? <p className="page-subtitle">{description}</p> : null}
      </div>
      {actions ? <div className="page-head__actions">{actions}</div> : null}
    </div>
  );
}
