/**
 * Ingestion, patterns and integrations.
 *
 * Three smaller workflows with one shared theme: each has a documented way to
 * mislead, and each is tested against it.
 *
 *  - Ingestion must not invent progress the synchronous backend does not
 *    report, and must not round a partial completion up to success
 *    (docs/11 sections 15, 16).
 *  - Signatures and clusters must read as potential patterns, never as
 *    confirmed causes (docs/11 section 34).
 *  - Integrations must never show a false connected state (docs/11 section 44).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';

import { ClustersPage } from '../pages/ClustersPage';
import { FlakyTestsPage } from '../pages/FlakyTestsPage';
import { IngestPage } from '../pages/IngestPage';
import { IntegrationsPage } from '../pages/IntegrationsPage';
import { SignaturesPage } from '../pages/SignaturesPage';
import { SuitesPage } from '../pages/SuitesPage';
import { ApiError } from '../services/apiClient';
import * as api from '../services/api';
import {
  setupUser,
  flakyTest,
  integration,
  paginated,
  renderWithProviders,
  wrap,
} from './utils';

vi.mock('../services/api');

const mocked = vi.mocked(api);
const EMPTY = { data: [], pagination: { page: 1, page_size: 20, total: 0 } };

beforeEach(() => {
  vi.resetAllMocks();
  mocked.listSignatures.mockResolvedValue(EMPTY);
  mocked.listClusters.mockResolvedValue(EMPTY);
  mocked.listFlakyTests.mockResolvedValue(EMPTY);
  mocked.listIntegrations.mockResolvedValue(EMPTY);
});

/* ================================================================== */
/* Ingestion                                                           */
/* ================================================================== */

/** Build a File the way the browser would hand one to the input. */
function reportFile(name = 'results.xml', content = '<testsuite/>') {
  return new File([content], name, { type: 'application/xml' });
}

describe('upload workflow', () => {
  it('names the supported formats before anything is chosen', () => {
    renderWithProviders(<IngestPage />);

    expect(screen.getByText(/junit xml, testng xml/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /start ingestion/i })).toBeDisabled();
  });

  it('rejects an unsupported file type without contacting the backend', async () => {
    const { container } = renderWithProviders(<IngestPage />);

    // Dropped rather than picked: the file input carries an `accept` filter,
    // so an unsupported file can realistically only arrive this way.
    const dropzone = container.querySelector('.dropzone') as HTMLElement;
    fireEvent.drop(dropzone, {
      dataTransfer: { files: [new File(['x'], 'notes.txt', { type: 'text/plain' })] },
    });

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /not a supported file type/i,
    );
    expect(mocked.ingestTestRun).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /start ingestion/i })).toBeDisabled();
  });

  it('accepts a supported file and enables ingestion', async () => {
    const user = setupUser();
    const { container } = renderWithProviders(<IngestPage />);

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, reportFile());

    expect(await screen.findByText('results.xml')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /start ingestion/i })).toBeEnabled();
  });

  it('describes the work in progress without inventing a progress bar', async () => {
    const user = setupUser();
    mocked.ingestTestRun.mockReturnValue(new Promise(() => {}));
    const { container } = renderWithProviders(<IngestPage />);

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, reportFile());
    await user.click(screen.getByRole('button', { name: /start ingestion/i }));

    expect(
      await screen.findByText(/this happens in a single request/i),
    ).toBeInTheDocument();
    // No percentage, because the backend reports none.
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
  });

  it('reports the persisted counts on success', async () => {
    const user = setupUser();
    mocked.ingestTestRun.mockResolvedValue(
      wrap({
        run_id: 'run-9',
        status: 'COMPLETED',
        run_status: 'PARSED',
        framework: 'Selenium',
        source_format: 'JUNIT_XML',
        suite_name: 'Checkout Regression',
        run_name: null,
        total_tests: 250,
        passed: 214,
        failed: 31,
        skipped: 5,
        parsed_records: 250,
        failed_to_parse_records: 0,
        failures_ready_for_analysis: 31,
        issues: [],
      }),
    );
    const { container } = renderWithProviders(<IngestPage />);

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, reportFile());
    await user.click(screen.getByRole('button', { name: /start ingestion/i }));

    expect(await screen.findByText('Completed')).toBeInTheDocument();
    expect(screen.getAllByText('250').length).toBeGreaterThan(0);
    expect(screen.getByText('214')).toBeInTheDocument();
    // 'Failed' and 'Ready for triage' both read 31 here.
    expect(screen.getAllByText('31').length).toBe(2);
    expect(screen.getByText('Checkout Regression')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /view test run/i })).toBeInTheDocument();
  });

  it('reports a partial completion as partial, not as success', async () => {
    const user = setupUser();
    mocked.ingestTestRun.mockResolvedValue(
      wrap({
        run_id: 'run-9',
        status: 'PARTIALLY_COMPLETED',
        run_status: 'PARSED',
        framework: 'Selenium',
        source_format: 'JUNIT_XML',
        suite_name: null,
        run_name: null,
        total_tests: 247,
        passed: 200,
        failed: 47,
        skipped: 0,
        parsed_records: 247,
        failed_to_parse_records: 3,
        failures_ready_for_analysis: 47,
        issues: [{ location: 'testcase[12]', reason: 'Missing name attribute.' }],
      }),
    );
    const { container } = renderWithProviders(<IngestPage />);

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, reportFile());
    await user.click(screen.getByRole('button', { name: /start ingestion/i }));

    expect(await screen.findByText('Partially Completed')).toBeInTheDocument();
    expect(
      screen.getByText(/some records in this report could not be parsed/i),
    ).toBeInTheDocument();
    expect(screen.getByText('testcase[12]')).toBeInTheDocument();
    expect(screen.getByText(/missing name attribute/i)).toBeInTheDocument();
  });

  it('explains a rejected upload and offers both recoveries', async () => {
    const user = setupUser();
    mocked.ingestTestRun.mockRejectedValue(
      new ApiError(409, {
        code: 'DUPLICATE_RUN',
        message: 'This run has already been ingested.',
        details: {},
      }),
    );
    const { container } = renderWithProviders(<IngestPage />);

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, reportFile());
    await user.click(screen.getByRole('button', { name: /start ingestion/i }));

    const alert = await screen.findByRole('alert');
    expect(within(alert).getByText(/already been ingested/i)).toBeInTheDocument();
    // The code-specific recovery hint adds a next step rather than repeating
    // the message.
    expect(
      within(alert).getByText(/open the existing run from test runs/i),
    ).toBeInTheDocument();
    expect(within(alert).getByRole('button', { name: /try again/i })).toBeInTheDocument();
    expect(
      within(alert).getByRole('button', { name: /choose another file/i }),
    ).toBeInTheDocument();
  });

  it('says AI analysis is not run automatically on upload', () => {
    renderWithProviders(<IngestPage />);

    expect(
      screen.getByText(/ai analysis is not run automatically on upload/i),
    ).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Signatures and clusters                                             */
/* ================================================================== */

describe('failure signatures', () => {
  it('frames a signature as a potential pattern, not a confirmed cause', async () => {
    renderWithProviders(<SignaturesPage />);

    expect(
      await screen.findByText(/potential common failure pattern/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/still need to be investigated on their merits/i),
    ).toBeInTheDocument();
  });

  it('shows occurrence and impact counts from the backend', async () => {
    mocked.listSignatures.mockResolvedValue(
      paginated([
        {
          id: 'sig-1',
          signature_key: 'key-1',
          exception_type: 'AssertionError',
          normalized_error_pattern: 'Expected HTTP <NUM> but received HTTP <NUM>',
          http_status: 500,
          endpoint: '/api/checkout',
          application_component: 'checkout',
          counts: {
            occurrence_count: 7,
            affected_test_count: 3,
            affected_suite_count: 1,
            affected_environment_count: 2,
            first_seen_at: '2026-08-10T10:00:00Z',
            last_seen_at: '2026-08-20T10:00:00Z',
          },
          is_demo_data: false,
          created_at: '2026-08-10T10:00:00Z',
        },
      ]),
    );

    renderWithProviders(<SignaturesPage />);

    expect(
      await screen.findByText('Expected HTTP <NUM> but received HTTP <NUM>'),
    ).toBeInTheDocument();
    expect(screen.getByText('500')).toBeInTheDocument();
    expect(screen.getByText('/api/checkout')).toBeInTheDocument();
    expect(screen.getByText('7')).toBeInTheDocument();
  });
});

describe('failure clusters', () => {
  it('states that membership does not establish a shared cause', async () => {
    renderWithProviders(<ClustersPage />);

    expect(
      await screen.findByText(/potential common failure pattern/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/it does not establish that they share a cause/i),
    ).toBeInTheDocument();
  });

  it('labels similarity as how alike members look, not as certainty', async () => {
    mocked.listClusters.mockResolvedValue(
      paginated([
        {
          id: 'clu-1',
          name: 'Checkout 500s',
          description: 'Server errors from the checkout endpoint',
          status: 'ACTIVE',
          representative_signature_id: 'sig-1',
          similarity_score: '0.91',
          counts: {
            occurrence_count: 12,
            affected_test_count: 4,
            affected_suite_count: 2,
            affected_environment_count: 1,
            first_seen_at: null,
            last_seen_at: '2026-08-20T10:00:00Z',
          },
          is_demo_data: false,
          created_at: '2026-08-10T10:00:00Z',
        },
      ]),
    );

    renderWithProviders(<ClustersPage />);

    expect(await screen.findByText('Checkout 500s')).toBeInTheDocument();
    expect(
      screen.getByTitle(/not a measure of shared cause/i),
    ).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Flakiness list                                                      */
/* ================================================================== */

describe('flaky tests list', () => {
  it('distinguishes an unstable test from a consistently failing one', async () => {
    mocked.listFlakyTests.mockResolvedValue(
      paginated([
        flakyTest(),
        flakyTest({
          test_case: { id: 'tc-2', name: 'Broken_Test', framework: 'Selenium', suite_id: null },
          passed_executions: 0,
          failed_executions: 30,
          transition_count: 0,
          failure_rate: '100.00',
          flakiness_score: '0.00',
          flakiness_level: 'STABLE',
        }),
      ]),
    );

    renderWithProviders(<FlakyTestsPage />);

    await screen.findByText('Checkout_Test');
    // High failure rate with no transitions is broken, not flaky, and the
    // screen must say which is which.
    expect(screen.getByText('Consistently failing')).toBeInTheDocument();
    expect(screen.getByText('Unstable')).toBeInTheDocument();
  });

  it('shows transitions beside the failure rate', async () => {
    mocked.listFlakyTests.mockResolvedValue(paginated([flakyTest()]));

    renderWithProviders(<FlakyTestsPage />);

    await screen.findByText('Checkout_Test');
    expect(screen.getByText('Transitions')).toBeInTheDocument();
    expect(screen.getByTitle(/11 of 49 possible pass\/fail changes/i)).toBeInTheDocument();
    expect(screen.getByText('24.0%')).toBeInTheDocument();
  });

  it('explains that a test needs history before it can be measured', async () => {
    renderWithProviders(<FlakyTestsPage />);

    expect(
      await screen.findByText('No flakiness assessments yet'),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/minimum number of valid executions/i),
    ).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Integrations                                                        */
/* ================================================================== */

describe('integrations', () => {
  it('shows configured and verified as two separate facts', async () => {
    mocked.listIntegrations.mockResolvedValue(
      paginated([
        integration({
          status: 'DISCONNECTED',
          is_configured: true,
          is_verified: false,
          configuration: { base_url: 'https://example.atlassian.net', project_key: 'QA' },
        }),
      ]),
    );

    renderWithProviders(<IntegrationsPage />);

    expect(await screen.findByText('Configured')).toBeInTheDocument();
    expect(screen.getByText('Not verified')).toBeInTheDocument();
    expect(
      screen.getByText(/configuration alone does not prove the system can be reached/i),
    ).toBeInTheDocument();
  });

  it('never displays credentials', async () => {
    mocked.listIntegrations.mockResolvedValue(
      paginated([
        integration({
          is_configured: true,
          configuration: {
            base_url: 'https://example.atlassian.net',
            project_key: 'QA',
            issue_type: 'Bug',
          },
        }),
      ]),
    );

    renderWithProviders(<IntegrationsPage />);

    await screen.findByText('Base URL');
    expect(
      screen.getByText(/credentials are held by the backend/i),
    ).toBeInTheDocument();

    // Exactly the three non-secret settings the backend returns, and nothing
    // that could carry a credential.
    const labels = Array.from(document.querySelectorAll('.meta__label')).map(
      (node) => node.textContent,
    );
    expect(labels).toContain('Base URL');
    expect(labels).toContain('Project key');
    expect(labels).toContain('Issue type');
    expect(labels.join(' | ')).not.toMatch(/token|password|api key|credential/i);
  });

  it('cannot test a connection that is not configured', async () => {
    mocked.listIntegrations.mockResolvedValue(paginated([integration()]));

    renderWithProviders(<IntegrationsPage />);

    expect(
      await screen.findByRole('button', { name: /test connection/i }),
    ).toBeDisabled();
    expect(
      screen.getByText(/cannot be tested until the integration is configured/i),
    ).toBeInTheDocument();
  });

  it('reports a failed verification as failure, not as success', async () => {
    const user = setupUser();
    mocked.listIntegrations.mockResolvedValue(
      paginated([
        integration({
          is_configured: true,
          configuration: { base_url: 'https://example.atlassian.net', project_key: 'QA' },
        }),
      ]),
    );
    // The endpoint answers 200 with the recorded outcome — which may be a
    // failure. A resolved response must not be read as success.
    mocked.testIntegration.mockResolvedValue(
      wrap(
        integration({
          status: 'ERROR',
          is_configured: true,
          is_verified: false,
          last_connection_error: 'Jira authentication failed.',
        }),
      ),
    );

    renderWithProviders(<IntegrationsPage />);

    await user.click(await screen.findByRole('button', { name: /test connection/i }));

    await waitFor(() => {
      expect(mocked.testIntegration).toHaveBeenCalledWith('int-1');
    });
    expect(
      await screen.findByText(/could not be verified/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/verified just now/i)).not.toBeInTheDocument();
  });

  it('confirms verification only when the backend reports it verified', async () => {
    const user = setupUser();
    mocked.listIntegrations.mockResolvedValue(
      paginated([
        integration({
          is_configured: true,
          configuration: { base_url: 'https://example.atlassian.net', project_key: 'QA' },
        }),
      ]),
    );
    mocked.testIntegration.mockResolvedValue(
      wrap(
        integration({
          status: 'CONNECTED',
          is_configured: true,
          is_verified: true,
        }),
      ),
    );

    renderWithProviders(<IntegrationsPage />);

    await user.click(await screen.findByRole('button', { name: /test connection/i }));

    expect(await screen.findByText(/verified just now/i)).toBeInTheDocument();
  });

  it('omits integrations the backend does not support rather than listing them as unconfigured', async () => {
    renderWithProviders(<IntegrationsPage />);

    expect(await screen.findByText('Not yet supported')).toBeInTheDocument();
    expect(
      screen.getByText(/showing them now as "not configured" would suggest/i),
    ).toBeInTheDocument();
  });
});

/* ================================================================== */
/* Honest placeholders                                                 */
/* ================================================================== */

describe('capabilities without a backend endpoint', () => {
  it('says suite views are unavailable rather than assembling a partial list', () => {
    renderWithProviders(<SuitesPage />);

    expect(
      screen.getByText(/suite views are not available yet/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/counts that could not be trusted/i)).toBeInTheDocument();
    // And still routes the user somewhere useful.
    expect(screen.getByRole('link', { name: /test runs/i })).toBeInTheDocument();
  });
});
