/**
 * Browser verification for Phase 11.
 *
 * Drives the real application in a real browser against the real backend,
 * walks the documented investigation path, and captures a screenshot of every
 * screen plus a console/network error log.
 *
 * It uses the browser already installed on this machine via puppeteer-core,
 * so no 150MB browser download is added to the repo's dependencies.
 *
 * This is a verification script, not part of the application bundle. It is
 * never imported by src/.
 *
 * Usage (both servers must already be running):
 *   node scripts/verify-browser.mjs
 */

import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import puppeteer from 'puppeteer-core';

const APP = process.env.APP_URL ?? 'http://localhost:5173';
const API = process.env.API_URL ?? 'http://127.0.0.1:8000';
const OUT = join(process.cwd(), 'verification');

const BROWSERS = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
];

const executablePath = BROWSERS.find((path) => existsSync(path));
if (!executablePath) {
  console.error('No installed Chrome or Edge found.');
  process.exit(1);
}

/** Viewports covering the four widths the brief requires. */
const VIEWPORTS = {
  desktop: { width: 1600, height: 1000 },
  laptop: { width: 1280, height: 860 },
  tablet: { width: 900, height: 1000 },
  mobile: { width: 390, height: 844 },
};

const problems = [];
const captured = [];

/** Fetch one id from the API so detail routes can be visited for real. */
async function firstId(path, pick = (row) => row.id) {
  const response = await fetch(`${API}/api/v1/${path}?page_size=1`);
  if (!response.ok) return null;
  const body = await response.json();
  const row = body.data?.[0];
  return row ? pick(row) : null;
}

async function main() {
  mkdirSync(OUT, { recursive: true });

  const [runId, failureId, signatureId, clusterId, testCaseId, suiteId] =
    await Promise.all([
    firstId('test-runs'),
    firstId('failures'),
    firstId('failure-signatures'),
    firstId('failure-clusters'),
    firstId('test-cases'),
    firstId('suites', (row) => row.suite.id),
  ]);

  const routes = [
    ['dashboard', '/dashboard'],
    ['test-runs', '/test-runs'],
    ['test-run-detail', runId && `/test-runs/${runId}`],
    ['upload', '/test-runs/ingest'],
    ['failures', '/failures'],
    ['failure-detail', failureId && `/failures/${failureId}`],
    ['test-cases', '/test-cases'],
    ['test-case-detail', testCaseId && `/test-cases/${testCaseId}`],
    ['flaky-tests', '/flaky-tests'],
    ['quarantine', '/quarantine'],
    ['signatures', '/failure-signatures'],
    ['signature-detail', signatureId && `/failure-signatures/${signatureId}`],
    ['clusters', '/failure-clusters'],
    ['cluster-detail', clusterId && `/failure-clusters/${clusterId}`],
    ['jira-drafts', '/jira-drafts'],
    ['suites', '/suites'],
    ['suite-health', suiteId && `/suites/${suiteId}`],
    ['analytics', '/analytics'],
    ['integrations', '/integrations'],
    ['settings', '/settings'],
    ['not-found', '/no-such-page'],
  ].filter(([, path]) => path);

  const browser = await puppeteer.launch({
    executablePath,
    headless: 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });

  const page = await browser.newPage();

  page.on('console', (message) => {
    if (message.type() === 'error') {
      problems.push({ kind: 'console', where: page.url(), text: message.text() });
    }
  });
  page.on('pageerror', (error) => {
    problems.push({ kind: 'pageerror', where: page.url(), text: String(error) });
  });
  page.on('requestfailed', (request) => {
    // A navigation cancels the previous screen's in-flight reads: useQuery
    // aborts them deliberately so a slow earlier response cannot overwrite a
    // newer one. That is correct behaviour, not a failed request.
    if (request.failure()?.errorText === 'net::ERR_ABORTED') return;
    problems.push({
      kind: 'request',
      where: page.url(),
      text: `${request.method()} ${request.url()} — ${request.failure()?.errorText}`,
    });
  });

  // ---- Every screen at desktop width -------------------------------
  await page.setViewport(VIEWPORTS.desktop);

  for (const [name, path] of routes) {
    await page.goto(`${APP}${path}`, { waitUntil: 'networkidle0', timeout: 30000 });
    // Let skeletons resolve into content before capturing.
    await new Promise((resolve) => setTimeout(resolve, 700));

    const audit = await page.evaluate(() => {
      const documentWidth = document.documentElement.scrollWidth;
      const viewportWidth = document.documentElement.clientWidth;
      const main = document.querySelector('main');
      return {
        title: document.title,
        h1: Array.from(document.querySelectorAll('h1')).map((n) => n.textContent?.trim()),
        // A page body that scrolls sideways is a layout defect.
        horizontalOverflow: documentWidth > viewportWidth + 1,
        overflowBy: documentWidth - viewportWidth,
        mainText: (main?.textContent ?? '').replace(/\s+/g, ' ').trim().slice(0, 220),
        // Placeholder text that escaped into the UI would be a fabrication.
        lorem: /lorem ipsum|todo:|fixme|placeholder text/i.test(
          document.body.textContent ?? '',
        ),
        // Links must have an accessible name.
        namelessLinks: Array.from(document.querySelectorAll('a')).filter(
          (a) =>
            !a.textContent?.trim() &&
            !a.getAttribute('aria-label') &&
            !a.getAttribute('title'),
        ).length,
        namelessButtons: Array.from(document.querySelectorAll('button')).filter(
          (b) =>
            !b.textContent?.trim() &&
            !b.getAttribute('aria-label') &&
            !b.getAttribute('title'),
        ).length,
      };
    });

    if (audit.horizontalOverflow) {
      problems.push({
        kind: 'layout',
        where: path,
        text: `Page scrolls horizontally by ${audit.overflowBy}px`,
      });
    }
    if (audit.lorem) {
      problems.push({ kind: 'content', where: path, text: 'Placeholder text found' });
    }
    if (audit.namelessLinks > 0) {
      problems.push({
        kind: 'a11y',
        where: path,
        text: `${audit.namelessLinks} link(s) with no accessible name`,
      });
    }
    if (audit.namelessButtons > 0) {
      problems.push({
        kind: 'a11y',
        where: path,
        text: `${audit.namelessButtons} button(s) with no accessible name`,
      });
    }
    if (audit.h1.length !== 1) {
      problems.push({
        kind: 'a11y',
        where: path,
        text: `Expected exactly one <h1>, found ${audit.h1.length}`,
      });
    }

    // The app is a fixed shell with an internally scrolling main region, the
    // usual layout for a console. `fullPage` cannot see inside that scroll
    // container, so for the capture only, the shell is released to its
    // natural height. The overflow audit above ran against the real layout.
    await page.addStyleTag({
      content:
        '.shell{height:auto!important;min-height:100vh}' +
        '.main{overflow:visible!important}' +
        '.sidebar{position:sticky!important;top:0;height:100vh}',
    });
    await new Promise((resolve) => setTimeout(resolve, 150));

    await page.screenshot({
      path: join(OUT, `${name}.png`),
      fullPage: true,
    });
    captured.push({ name, path, ...audit });
    console.log(
      `${audit.horizontalOverflow ? 'OVERFLOW' : 'ok      '} ${name.padEnd(20)} ${path}`,
    );
  }

  // ---- The investigation screen at every width ---------------------
  if (failureId) {
    for (const [label, viewport] of Object.entries(VIEWPORTS)) {
      await page.setViewport(viewport);
      await page.goto(`${APP}/failures/${failureId}`, { waitUntil: 'networkidle0' });
      await new Promise((resolve) => setTimeout(resolve, 600));

      const overflowBefore = await page.evaluate(
        () =>
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
      );

      const overflow = overflowBefore;
      if (overflow > 1) {
        problems.push({
          kind: 'layout',
          where: `failure-detail @ ${label}`,
          text: `Page scrolls horizontally by ${overflow}px`,
        });
      }
      // Same capture-only release as above, so the whole screen is visible.
      await page.addStyleTag({
        content:
          '.shell{height:auto!important;min-height:100vh}' +
          '.main{overflow:visible!important}' +
          '.sidebar{position:sticky!important;top:0;height:100vh}',
      });
      await new Promise((resolve) => setTimeout(resolve, 150));
      await page.screenshot({
        path: join(OUT, `responsive-failure-${label}.png`),
        fullPage: true,
      });
      console.log(
        `${overflow > 1 ? 'OVERFLOW' : 'ok      '} failure-detail @ ${label} (${viewport.width}px)`,
      );
    }
  }

  // ---- Mobile navigation drawer ------------------------------------
  await page.setViewport(VIEWPORTS.mobile);
  await page.goto(`${APP}/dashboard`, { waitUntil: 'networkidle0' });
  await new Promise((resolve) => setTimeout(resolve, 400));

  const menu = await page.$('button[aria-label="Open navigation"]');
  if (!menu) {
    problems.push({
      kind: 'responsive',
      where: 'mobile',
      text: 'No navigation control at mobile width',
    });
  } else {
    await menu.click();
    await new Promise((resolve) => setTimeout(resolve, 400));
    const open = await page.evaluate(
      () => !!document.querySelector('.sidebar--open'),
    );
    if (!open) {
      problems.push({
        kind: 'responsive',
        where: 'mobile',
        text: 'Navigation drawer did not open',
      });
    }
    await page.screenshot({ path: join(OUT, 'responsive-nav-open.png') });
    console.log(`${open ? 'ok      ' : 'FAILED  '} mobile navigation drawer opens`);
  }

  await browser.close();

  writeFileSync(
    join(OUT, 'report.json'),
    JSON.stringify({ captured, problems }, null, 2),
  );

  console.log(`\n${captured.length} screens captured to ${OUT}`);
  if (problems.length === 0) {
    console.log('No problems detected.');
  } else {
    console.log(`\n${problems.length} problem(s):`);
    for (const problem of problems) {
      console.log(`  [${problem.kind}] ${problem.where}: ${problem.text}`);
    }
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
