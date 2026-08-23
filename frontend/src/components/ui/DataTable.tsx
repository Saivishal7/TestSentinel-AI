/**
 * Dense data table with pagination.
 *
 * QA data is tabular and high-volume, so this is the workhorse of the
 * product. It handles its own loading, empty and error states, keeps its
 * header sticky, and scrolls sideways inside its own container so the page
 * body never does (docs/11_FRONTEND_UI.md sections 47, 48; Phase 11 brief
 * sections 12, 36).
 */

import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';

import { Icon } from './Icon';
import { Button } from './primitives';
import { ErrorState, TableSkeleton } from './states';
import type { PaginationMeta } from '../../services/types';

export interface Column<T> {
  key: string;
  header: ReactNode;
  render: (row: T) => ReactNode;
  /** Right-aligned, tabular numerals. */
  numeric?: boolean;
  /** Hidden below this viewport width, to keep narrow screens readable. */
  hideBelow?: 'sm' | 'md' | 'lg';
  width?: string;
}

interface DataTableProps<T> {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  /** Where clicking the row navigates. Omit for a non-interactive table. */
  rowHref?: (row: T) => string;
  /** Marks a row as needing attention (adds a rail, not only a colour). */
  rowAttention?: (row: T) => boolean;
  /** Accessible name for the row link, e.g. "Open failure Checkout_Test". */
  rowLabel?: (row: T) => string;
  isLoading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  empty?: ReactNode;
  caption: string;
  pagination?: PaginationMeta;
  onPageChange?: (page: number) => void;
  /** Shown while a refresh runs over already-visible rows. */
  isFetching?: boolean;
}

const HIDE_CLASS: Record<NonNullable<Column<unknown>['hideBelow']>, string> = {
  sm: 'hide-below-sm',
  md: 'hide-below-md',
  lg: 'hide-below-lg',
};

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  rowHref,
  rowAttention,
  rowLabel,
  isLoading = false,
  error,
  onRetry,
  empty,
  caption,
  pagination,
  onPageChange,
  isFetching = false,
}: DataTableProps<T>) {
  const navigate = useNavigate();

  if (isLoading) {
    return <TableSkeleton columns={Math.min(columns.length, 6)} label={caption} />;
  }
  if (error && rows.length === 0) {
    return <ErrorState error={error} onRetry={onRetry} inline />;
  }
  if (rows.length === 0) {
    return <>{empty}</>;
  }

  return (
    <>
      <div className="table-wrap" style={{ opacity: isFetching ? 0.65 : 1 }}>
        <table className="table">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr>
              {columns.map((column) => (
                <th
                  key={column.key}
                  scope="col"
                  className={[
                    column.numeric ? 'table__num' : '',
                    column.hideBelow ? HIDE_CLASS[column.hideBelow] : '',
                  ]
                    .filter(Boolean)
                    .join(' ')}
                  style={column.width ? { width: column.width } : undefined}
                >
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const href = rowHref?.(row);
              return (
                <tr
                  key={rowKey(row)}
                  className={[
                    href ? 'is-clickable' : '',
                    rowAttention?.(row) ? 'is-attention' : '',
                  ]
                    .filter(Boolean)
                    .join(' ')}
                  // The cell in the first column carries a real link, which is
                  // what keyboard and screen-reader users follow. This handler
                  // only adds the convenience of clicking anywhere in the row.
                  onClick={
                    href
                      ? (event) => {
                          if (event.defaultPrevented) return;
                          const target = event.target as HTMLElement;
                          if (target.closest('a,button,input,select,textarea')) return;
                          navigate(href);
                        }
                      : undefined
                  }
                >
                  {columns.map((column, index) => {
                    const content = column.render(row);
                    return (
                      <td
                        key={column.key}
                        className={[
                          column.numeric ? 'table__num' : '',
                          column.hideBelow ? HIDE_CLASS[column.hideBelow] : '',
                        ]
                          .filter(Boolean)
                          .join(' ')}
                      >
                        {index === 0 && href ? (
                          <a
                            className="table__link"
                            href={href}
                            aria-label={rowLabel?.(row)}
                            onClick={(event) => {
                              // Let modifier-clicks open a new tab natively.
                              if (
                                event.metaKey ||
                                event.ctrlKey ||
                                event.shiftKey ||
                                event.button !== 0
                              ) {
                                return;
                              }
                              event.preventDefault();
                              navigate(href);
                            }}
                          >
                            {content}
                          </a>
                        ) : (
                          content
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {pagination && onPageChange ? (
        <Pagination meta={pagination} onPageChange={onPageChange} />
      ) : null}
    </>
  );
}

export function Pagination({
  meta,
  onPageChange,
}: {
  meta: PaginationMeta;
  onPageChange: (page: number) => void;
}) {
  const { page, page_size: pageSize, total } = meta;
  const lastPage = Math.max(1, Math.ceil(total / Math.max(pageSize, 1)));
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(page * pageSize, total);

  return (
    <nav className="pagination" aria-label="Pagination">
      <span className="pagination__summary">
        {total === 0
          ? 'No results'
          : `Showing ${first.toLocaleString()}–${last.toLocaleString()} of ${total.toLocaleString()}`}
      </span>
      {lastPage > 1 ? (
        <div className="pagination__controls">
          <Button
            size="sm"
            onClick={() => onPageChange(page - 1)}
            disabled={page <= 1}
            aria-label="Previous page"
          >
            <Icon name="chevron-left" size={12} />
            Previous
          </Button>
          <span className="pagination__position" aria-live="polite">
            Page {page} of {lastPage}
          </span>
          <Button
            size="sm"
            onClick={() => onPageChange(page + 1)}
            disabled={page >= lastPage}
            aria-label="Next page"
          >
            Next
            <Icon name="chevron-right" size={12} />
          </Button>
        </div>
      ) : null}
    </nav>
  );
}
