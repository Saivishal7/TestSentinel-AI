/**
 * Upload Test Results — ingestion.
 *
 * Follows docs/11_FRONTEND_UI.md sections 14-16.
 *
 * ON PROGRESS
 * -----------
 * docs/11 section 15 lists the ingestion phases (validating, parsing,
 * normalizing, persisting). The backend performs all of them inside one
 * synchronous request and reports the outcome once, so this screen does NOT
 * animate a fake progress bar through those stages — that would be theatre
 * over a request whose real state is simply "in flight". Instead it names the
 * work being done and reports the true per-stage counts the backend returns
 * when the request resolves (Phase 11 brief sections 18, 32).
 *
 * The result is read from the backend's own `status`: COMPLETED and
 * PARTIALLY_COMPLETED are different outcomes and are shown differently.
 */

import { useCallback, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { PageIntro } from '../components/ui/PageIntro';
import { Icon } from '../components/ui/Icon';
import {
  Badge,
  Button,
  Card,
  Field,
  LinkButton,
  Meta,
  MetaList,
  Note,
  TextInput,
} from '../components/ui/primitives';
import { ErrorState } from '../components/ui/states';
import { useToast } from '../components/ui/Toast';
import { ingestTestRun } from '../services/api';
import { formatBytes, humanize, ingestionStatusTone } from '../services/display';
import { useMutation } from '../hooks/useQuery';
import type { IngestionSummary } from '../services/types';

/** Extensions the backend accepts (`app/ingestion/detection.py`). */
const ACCEPTED_EXTENSIONS = ['.xml', '.json'];
const ACCEPT_ATTRIBUTE = '.xml,.json,application/xml,text/xml,application/json';

/** Matches the backend's `MAX_UPLOAD_SIZE_BYTES` default of 25 MB. */
const MAX_SIZE_BYTES = 25 * 1024 * 1024;

export function IngestPage() {
  const navigate = useNavigate();
  const toast = useToast();

  const [file, setFile] = useState<File | null>(null);
  const [runName, setRunName] = useState('');
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestionSummary | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const mutation = useMutation(ingestTestRun);

  /**
   * Client-side checks that only reject what is certainly wrong.
   *
   * The authoritative validation is the backend's content-based format
   * detection; this exists to save a round trip on an obvious mistake, not to
   * duplicate the parser.
   */
  const accept = useCallback((candidate: File): string | null => {
    const name = candidate.name.toLowerCase();
    if (!ACCEPTED_EXTENSIONS.some((extension) => name.endsWith(extension))) {
      return `${candidate.name} is not a supported file type. Upload an XML or JSON test report.`;
    }
    if (candidate.size === 0) {
      return `${candidate.name} is empty.`;
    }
    if (candidate.size > MAX_SIZE_BYTES) {
      return `${candidate.name} is ${formatBytes(candidate.size)}, above the ${formatBytes(MAX_SIZE_BYTES)} limit.`;
    }
    return null;
  }, []);

  const choose = useCallback(
    (candidate: File | null) => {
      setResult(null);
      mutation.reset();
      if (!candidate) {
        setFile(null);
        setLocalError(null);
        return;
      }
      const problem = accept(candidate);
      setLocalError(problem);
      setFile(problem ? null : candidate);
    },
    [accept, mutation],
  );

  const upload = useCallback(async () => {
    if (!file) return;
    try {
      const response = await ingestOnce();
      setResult(response);
      if (response.status === 'PARTIALLY_COMPLETED') {
        toast.push({
          tone: 'warning',
          title: 'Ingestion partially completed',
          message: `${response.parsed_records} record(s) parsed, ${response.failed_to_parse_records} could not be parsed.`,
        });
      } else {
        toast.success(
          'Ingestion completed',
          `${response.total_tests} test result(s) recorded.`,
        );
      }
    } catch {
      // Rendered inline below; the chosen file is kept so the user can retry
      // without picking it again.
    }

    async function ingestOnce() {
      const response = await mutation.run(file!, runName.trim() || null);
      return response.data;
    }
  }, [file, runName, mutation, toast]);

  const reset = () => {
    setFile(null);
    setRunName('');
    setResult(null);
    setLocalError(null);
    mutation.reset();
    if (inputRef.current) inputRef.current.value = '';
  };

  if (result) {
    return (
      <IngestionResult
        summary={result}
        onUploadAnother={reset}
        onOpenRun={() => navigate(`/test-runs/${result.run_id}`)}
      />
    );
  }

  return (
    <div className="stack">
      <PageIntro description="Upload a test-result report. TestSentinel AI parses it, records every execution, and prepares the failures for triage. The file is parsed as data and never executed." />

      <div className="grid grid--investigate">
        <Card title="Upload test results" icon="upload">
          <div className="stack">
            {/*
              The dropzone is a label wrapping a real file input, so it is
              reachable and operable by keyboard exactly like any other file
              control — a div with a click handler would not be.
            */}
            <label
              className={`dropzone${dragging ? ' is-over' : ''}${mutation.isPending ? ' is-disabled' : ''}`}
              onDragOver={(event) => {
                event.preventDefault();
                if (!mutation.isPending) setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                if (mutation.isPending) return;
                choose(event.dataTransfer.files?.[0] ?? null);
              }}
            >
              <input
                ref={inputRef}
                type="file"
                className="sr-only"
                accept={ACCEPT_ATTRIBUTE}
                disabled={mutation.isPending}
                onChange={(event) => choose(event.target.files?.[0] ?? null)}
              />
              <span className="dropzone__icon">
                <Icon name="upload" size={28} />
              </span>
              <span className="dropzone__title">
                {file ? 'Ready to ingest' : 'Drop a test report here'}
              </span>
              <span className="dropzone__hint">
                {file ? 'Choose a different file, or start ingestion below.' : 'or click to choose a file'}
              </span>
              <span className="dropzone__hint">
                Supported formats: JUnit XML, TestNG XML, and JSON test reports
                (max {formatBytes(MAX_SIZE_BYTES)})
              </span>
              {file ? (
                <span className="dropzone__file">
                  <Icon name="file" size={14} />
                  <span className="dropzone__file-name">{file.name}</span>
                  <span className="faint">{formatBytes(file.size)}</span>
                </span>
              ) : null}
            </label>

            {localError ? (
              <div className="inline-error" role="alert">
                <span className="inline-error__icon">
                  <Icon name="alert" size={15} />
                </span>
                <div className="inline-error__body">{localError}</div>
                <Button size="sm" onClick={() => inputRef.current?.click()}>
                  Choose another file
                </Button>
              </div>
            ) : null}

            <Field
              label="Run name (optional)"
              hint="A label for this run. If omitted, the name is taken from the report."
            >
              {({ id, describedBy }) => (
                <TextInput
                  id={id}
                  aria-describedby={describedBy}
                  maxLength={500}
                  value={runName}
                  placeholder="e.g. Checkout regression — nightly"
                  disabled={mutation.isPending}
                  onChange={(event) => setRunName(event.target.value)}
                />
              )}
            </Field>

            <div className="btn-group">
              <Button
                variant="primary"
                icon="upload"
                onClick={() => void upload()}
                disabled={!file}
                loading={mutation.isPending}
              >
                {mutation.isPending ? 'Ingesting…' : 'Start ingestion'}
              </Button>
              {file && !mutation.isPending ? (
                <Button onClick={reset}>Clear</Button>
              ) : null}
            </div>

            {mutation.isPending ? (
              <div role="status" aria-live="polite">
                <Note icon="clock">
                  Validating, detecting the format, parsing, normalising and
                  persisting. This happens in a single request — the result below
                  reports what was actually stored.
                </Note>
              </div>
            ) : null}

            {mutation.error ? (
              <ErrorState
                title="Ingestion could not be completed"
                error={mutation.error}
                inline
                onRetry={() => void upload()}
                retryLabel="Try again"
                action={
                  <Button onClick={() => inputRef.current?.click()}>
                    Choose another file
                  </Button>
                }
              />
            ) : null}
          </div>
        </Card>

        <Card title="What happens next" icon="info">
          <ol className="progress-steps">
            <li className="progress-step">
              <span className="progress-step__marker">1</span>
              The report is validated and its format detected from its content.
            </li>
            <li className="progress-step">
              <span className="progress-step__marker">2</span>
              Every test result is parsed and normalised into an execution record.
            </li>
            <li className="progress-step">
              <span className="progress-step__marker">3</span>
              Failed executions become failure records with their evidence.
            </li>
            <li className="progress-step">
              <span className="progress-step__marker">4</span>
              You review the run, then triage its failures.
            </li>
          </ol>
          <hr className="divider" style={{ margin: 'var(--space-3) 0' }} />
          <p className="text-sm muted">
            AI analysis is not run automatically on upload. You choose which
            failures to analyse, and the original report data is never modified
            by an analysis or a review.
          </p>
        </Card>
      </div>
    </div>
  );
}

/**
 * The ingestion outcome.
 *
 * Reports the backend's own counts. A partial completion is presented as a
 * partial completion, never rounded up to success
 * (docs/11 section 16; section 67).
 */
function IngestionResult({
  summary,
  onUploadAnother,
  onOpenRun,
}: {
  summary: IngestionSummary;
  onUploadAnother: () => void;
  onOpenRun: () => void;
}) {
  const partial = summary.status === 'PARTIALLY_COMPLETED';

  return (
    <div className="stack">
      <PageIntro
        meta={
          <Badge tone={ingestionStatusTone(summary.status)} icon={partial ? 'alert' : 'check'}>
            {humanize(summary.status)}
          </Badge>
        }
        description={
          partial
            ? 'Some records in this report could not be parsed. Everything that parsed successfully has been stored.'
            : 'The report was parsed and stored in full.'
        }
        actions={
          <>
            <Button onClick={onUploadAnother} icon="upload">
              Upload another
            </Button>
            <Button variant="primary" onClick={onOpenRun} iconAfter="arrow-right">
              View test run
            </Button>
          </>
        }
      />

      <div className="grid grid--stats">
        <div className="stat">
          <span className="stat__label">Total Tests</span>
          <span className="stat__value">{summary.total_tests.toLocaleString()}</span>
        </div>
        {/* Coloured only when non-zero: a green 0% or a red 0 mis-signals. */}
        <div className={`stat${summary.passed > 0 ? ' stat--ok' : ''}`}>
          <span className="stat__label">Passed</span>
          <span className="stat__value">{summary.passed.toLocaleString()}</span>
        </div>
        <div className={`stat${summary.failed > 0 ? ' stat--error' : ''}`}>
          <span className="stat__label">Failed</span>
          <span className="stat__value">{summary.failed.toLocaleString()}</span>
        </div>
        <div className="stat">
          <span className="stat__label">Skipped</span>
          <span className="stat__value">{summary.skipped.toLocaleString()}</span>
        </div>
        <div className="stat stat--warn">
          <span className="stat__label">Ready For Triage</span>
          <span className="stat__value">
            {summary.failures_ready_for_analysis.toLocaleString()}
          </span>
        </div>
      </div>

      <div className="grid grid--halves">
        <Card title="Ingested run" icon="runs">
          <MetaList>
            <Meta label="Framework">{summary.framework}</Meta>
            <Meta label="Source format">{summary.source_format}</Meta>
            <Meta label="Suite">{summary.suite_name ?? 'Not provided'}</Meta>
            <Meta label="Run name">{summary.run_name ?? 'Not provided'}</Meta>
            <Meta label="Run status">{humanize(summary.run_status)}</Meta>
            <Meta label="Run id" mono>
              {summary.run_id}
            </Meta>
          </MetaList>
        </Card>

        <Card title="Parsing" icon="file">
          <MetaList>
            <Meta label="Records parsed">{summary.parsed_records.toLocaleString()}</Meta>
            <Meta label="Failed to parse">
              <span
                style={{
                  color:
                    summary.failed_to_parse_records > 0 ? 'var(--warn)' : undefined,
                }}
              >
                {summary.failed_to_parse_records.toLocaleString()}
              </span>
            </Meta>
          </MetaList>

          {summary.issues.length > 0 ? (
            <div style={{ marginTop: 'var(--space-3)' }}>
              <Note tone="warn" icon="alert">
                These records were skipped. Everything else was stored.
              </Note>
              <ul className="stack stack--tight" style={{ marginTop: 'var(--space-2)' }}>
                {summary.issues.map((issue, index) => (
                  <li key={`${issue.location}-${index}`} className="text-sm">
                    <span className="mono">{issue.location}</span>
                    <span className="muted"> — {issue.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </Card>
      </div>

      {summary.failures_ready_for_analysis > 0 ? (
        <Card title="Next step" icon="failures" accent="warn">
          <div className="row row--between">
            <p className="prose" style={{ margin: 0 }}>
              {summary.failures_ready_for_analysis} failure
              {summary.failures_ready_for_analysis === 1 ? '' : 's'} from this run
              {summary.failures_ready_for_analysis === 1 ? ' is' : ' are'} ready for
              triage.
            </p>
            <LinkButton
              to={`/failures?test_run_id=${summary.run_id}`}
              variant="primary"
              icon="failures"
            >
              Triage failures
            </LinkButton>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
