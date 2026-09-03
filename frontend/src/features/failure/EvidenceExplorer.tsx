/**
 * The evidence explorer.
 *
 * Phase 11 could only report which evidence EXISTED — the API exposed no way
 * to read it, so logs, HTTP responses and assertion results were counted and
 * then left unopened. docs/10 sections 18 and 19 now back this properly, and
 * the stored content is shown.
 *
 * The honesty rules are unchanged and are the reason this is a component
 * rather than a plain loop:
 *
 *  - Evidence with no stored content says so. It never renders an empty
 *    panel that could be misread as empty output.
 *  - A screenshot appears only when a real artifact can be retrieved. The
 *    backend answers that from the filesystem, and no parser writes one
 *    today, so the truthful state is "referenced but not retrievable".
 *  - Truncated content is labelled as truncated.
 */

import { CodeBlock, evidenceLabel } from '../../components/domain/evidence';
import { Icon } from '../../components/ui/Icon';
import { Badge, Note } from '../../components/ui/primitives';
import { EmptyState, InlineError, LoadingState } from '../../components/ui/states';
import { formatBytes } from '../../services/display';
import type { EvidenceGroup, EvidenceItem } from '../../services/types';

/** Evidence types whose content is prose and should soft-wrap. */
const WRAPPED = new Set([
  'ERROR_MESSAGE',
  'ASSERTION_RESULT',
  'HTTP_RESPONSE',
  'LOCATOR_ERROR',
  'TIMEOUT',
]);

export function EvidenceExplorer({
  groups,
  isLoading,
  error,
  onRetry,
}: {
  groups: EvidenceGroup[];
  isLoading: boolean;
  error: unknown;
  onRetry: () => void;
}) {
  if (isLoading) return <LoadingState label="Loading evidence" />;
  if (error) return <InlineError error={error} onRetry={onRetry} />;

  if (groups.length === 0) {
    return (
      <EmptyState
        inline
        icon="file"
        title="No evidence records"
        message="No evidence was captured for this failure. Nothing is inferred to fill the gap."
      />
    );
  }

  return (
    <div className="stack">
      {groups.map((group) => (
        <div className="stack stack--tight" key={group.evidence_type}>
          <div className="row">
            <span className="meta__label">{group.label}</span>
            {group.items.length > 1 ? (
              <Badge tone="neutral" size="sm">
                {group.items.length}
              </Badge>
            ) : null}
          </div>
          {group.items.map((item) => (
            <EvidenceEntry key={item.id} item={item} label={group.label} />
          ))}
        </div>
      ))}
    </div>
  );
}

function EvidenceEntry({ item, label }: { item: EvidenceItem; label: string }) {
  // A screenshot is the one type where "content" means an image, and no
  // artifact is retrievable today. Say so instead of showing a broken frame.
  if (item.evidence_type === 'SCREENSHOT') {
    return (
      <Note icon="file">
        {item.artifact_retrievable ? (
          <>A screenshot artifact is stored for this failure.</>
        ) : item.has_file_reference ? (
          <>
            A screenshot is referenced for this failure, but the artifact is not
            retrievable, so none is shown.
          </>
        ) : (
          <>No screenshot was captured for this failure.</>
        )}
        {item.source ? (
          <div className="text-sm muted" style={{ marginTop: 2 }}>
            Source: <span className="mono">{item.source}</span>
          </div>
        ) : null}
      </Note>
    );
  }

  if (!item.has_content) {
    return (
      <div className="note">
        <span className="note__icon">
          <Icon name="cross" size={14} />
        </span>
        <div>
          {evidenceLabel(item.evidence_type)} was recorded for this failure, but
          no content was stored with it.
          {item.has_file_reference ? (
            <div className="text-sm muted" style={{ marginTop: 2 }}>
              It references an external artifact that is not retrievable.
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="stack stack--tight">
      <CodeBlock
        label={label}
        content={item.content}
        wrap={WRAPPED.has(item.evidence_type)}
      />
      <div className="row text-sm faint">
        {item.content_size_bytes !== null ? (
          <span>{formatBytes(item.content_size_bytes)} stored</span>
        ) : null}
        {item.source ? <span>· from {item.source}</span> : null}
        {item.content_truncated ? (
          <Badge tone="warn" size="sm">
            Truncated for display
          </Badge>
        ) : null}
      </div>
    </div>
  );
}
