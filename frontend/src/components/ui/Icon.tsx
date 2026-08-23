/**
 * Icon set.
 *
 * Hand-drawn inline SVG rather than an icon package: the product needs about
 * twenty glyphs, and a dependency that ships thousands is weight without
 * benefit (Phase 11 brief section 4).
 *
 * Every icon is decorative by default (`aria-hidden`). Meaning lives in the
 * adjacent text or in the control's accessible name — an icon is never the
 * only carrier of information (docs/11_FRONTEND_UI.md section 58).
 */

import type { SVGProps } from 'react';

export type IconName =
  | 'dashboard'
  | 'runs'
  | 'failures'
  | 'flaky'
  | 'cluster'
  | 'signature'
  | 'suite'
  | 'jira'
  | 'analytics'
  | 'integrations'
  | 'settings'
  | 'upload'
  | 'search'
  | 'close'
  | 'menu'
  | 'chevron-right'
  | 'chevron-left'
  | 'chevron-down'
  | 'arrow-right'
  | 'external'
  | 'refresh'
  | 'check'
  | 'cross'
  | 'alert'
  | 'info'
  | 'clock'
  | 'sparkles'
  | 'user-check'
  | 'shield'
  | 'file'
  | 'copy'
  | 'inbox'
  | 'edit'
  | 'send'
  | 'history'
  | 'link';

interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'name'> {
  name: IconName;
  size?: number;
  /** Give a label only when the icon is the sole meaning of a control. */
  label?: string;
}

/** Path data for each glyph, drawn on a 24×24 grid with a 2px stroke. */
const PATHS: Record<IconName, string> = {
  dashboard: 'M3 3h7v8H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 15h7v6H3z',
  runs: 'M4 5h16M4 12h16M4 19h16M8 3v4M16 10v4M11 17v4',
  failures: 'M12 3l9 16H3zM12 9v5M12 17.5v.5',
  flaky: 'M3 17l4-6 4 4 4-8 6 5',
  cluster:
    'M6 7a2 2 0 100-4 2 2 0 000 4zM18 7a2 2 0 100-4 2 2 0 000 4zM12 21a2 2 0 100-4 2 2 0 000 4zM7.5 6L11 15M16.5 6L13 15',
  signature: 'M4 18c3-1 4-11 7-11s3 8 5 8 2-3 4-3M4 21h16',
  suite: 'M4 4h16v5H4zM4 12h7v8H4zM14 12h6v8h-6z',
  jira: 'M12 2l9 9-4.5 4.5L12 11l-4.5 4.5L3 11zM12 13l4.5 4.5L12 22l-4.5-4.5z',
  analytics: 'M4 20V9M10 20V4M16 20v-7M22 20H2',
  integrations:
    'M10 4H6a2 2 0 00-2 2v4M14 4h4a2 2 0 012 2v4M10 20H6a2 2 0 01-2-2v-4M14 20h4a2 2 0 002-2v-4M9 12h6',
  settings:
    'M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 15a1.7 1.7 0 00.3 1.9l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-2.9 1.2v.2a2 2 0 11-4 0v-.1a1.7 1.7 0 00-3-1.2l-.1.1a2 2 0 11-2.8-2.8l.1-.1A1.7 1.7 0 003.4 15H3a2 2 0 010-4h.1a1.7 1.7 0 001.2-3l-.1-.1a2 2 0 112.8-2.8l.1.1A1.7 1.7 0 0010 4.6V4a2 2 0 014 0v.1a1.7 1.7 0 003 1.2l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.9v.1a1.7 1.7 0 001.5 1H21a2 2 0 010 4h-.1a1.7 1.7 0 00-1.5 1z',
  upload: 'M12 16V4M7 9l5-5 5 5M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2',
  search: 'M11 19a8 8 0 100-16 8 8 0 000 16zM21 21l-4.3-4.3',
  close: 'M18 6L6 18M6 6l12 12',
  menu: 'M3 6h18M3 12h18M3 18h18',
  'chevron-right': 'M9 18l6-6-6-6',
  'chevron-left': 'M15 18l-6-6 6-6',
  'chevron-down': 'M6 9l6 6 6-6',
  'arrow-right': 'M5 12h14M13 6l6 6-6 6',
  external: 'M15 3h6v6M10 14L21 3M18 13v6a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h6',
  refresh: 'M21 12a9 9 0 11-3-6.7M21 4v5h-5',
  check: 'M20 6L9 17l-5-5',
  cross: 'M18 6L6 18M6 6l12 12',
  alert: 'M12 9v5M12 17.5v.5M10.3 3.9L2 18a2 2 0 001.7 3h16.6A2 2 0 0022 18L13.7 3.9a2 2 0 00-3.4 0z',
  info: 'M12 21a9 9 0 100-18 9 9 0 000 18zM12 11v5M12 7.5v.5',
  clock: 'M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2',
  sparkles:
    'M12 3l1.9 4.6L18.5 9.5 13.9 11.4 12 16l-1.9-4.6L5.5 9.5l4.6-1.9zM19 15l.9 2.1 2.1.9-2.1.9L19 21l-.9-2.1-2.1-.9 2.1-.9z',
  'user-check': 'M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 11a4 4 0 100-8 4 4 0 000 8zM16 11l2 2 4-4',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4',
  file: 'M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8zM14 2v6h6M8 13h8M8 17h5',
  copy: 'M9 9h10a2 2 0 012 2v10a2 2 0 01-2 2H9a2 2 0 01-2-2V11a2 2 0 012-2zM4 15H3a2 2 0 01-2-2V3a2 2 0 012-2h10a2 2 0 012 2v1',
  inbox:
    'M22 12h-6l-2 3h-4l-2-3H2M5.5 5h13a2 2 0 011.8 1.1l2.5 5A2 2 0 0122 12v6a2 2 0 01-2 2H4a2 2 0 01-2-2v-6a2 2 0 01.2-.9l2.5-5A2 2 0 015.5 5z',
  edit: 'M11 4H5a2 2 0 00-2 2v13a2 2 0 002 2h13a2 2 0 002-2v-6M18.5 2.5a2.1 2.1 0 013 3L12 15l-4 1 1-4z',
  send: 'M22 2L11 13M22 2l-7 20-4-9-9-4z',
  history: 'M3 12a9 9 0 109-9 9 9 0 00-7.6 4.2M3 3v5h5M12 7v5l3.5 2',
  link: 'M10 13a5 5 0 007.5.5l3-3A5 5 0 0013.5 3.5l-1.7 1.7M14 11a5 5 0 00-7.5-.5l-3 3A5 5 0 0010.5 20.5l1.7-1.7',
};

/** Glyphs drawn as filled shapes rather than strokes. */
const FILLED: ReadonlySet<IconName> = new Set<IconName>(['jira', 'sparkles']);

export function Icon({ name, size = 16, label, ...rest }: IconProps) {
  const filled = FILLED.has(name);
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={filled ? 'currentColor' : 'none'}
      stroke={filled ? 'none' : 'currentColor'}
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={label ? undefined : true}
      role={label ? 'img' : undefined}
      aria-label={label}
      focusable="false"
      {...rest}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
