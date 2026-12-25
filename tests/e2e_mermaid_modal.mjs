import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

async function loadPlaywright() {
    try {
        return await import('playwright');
    } catch {
        // Fallback 1: global node_modules
        const globalCandidates = [
            path.join(process.env.APPDATA || '', 'npm', 'node_modules', 'playwright', 'index.mjs'),
            path.join(process.env.APPDATA || '', 'npm', 'node_modules', 'playwright-core', 'index.mjs'),
        ];
        for (const p of globalCandidates) {
            if (fs.existsSync(p)) {
                return await import(pathToFileURL(p).href);
            }
        }
        // Fallback 2: npx cache
        const npxCacheRoot = path.join(process.env.LOCALAPPDATA || '', 'npm-cache', '_npx');
        if (fs.existsSync(npxCacheRoot)) {
            for (const dir of fs.readdirSync(npxCacheRoot)) {
                for (const pkg of ['playwright', 'playwright-core']) {
                    const candidate = path.join(npxCacheRoot, dir, 'node_modules', pkg, 'index.mjs');
                    if (fs.existsSync(candidate)) {
                        return await import(pathToFileURL(candidate).href);
                    }
                }
            }
        }
        throw new Error('Could not locate playwright package. Install playwright or warm npx cache.');
    }
}

function findBrowserExecutable() {
    const candidates = [
        process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
        'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
        'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
        'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    ].filter(Boolean);
    for (const exe of candidates) {
        if (fs.existsSync(exe)) return exe;
    }
    return undefined;
}

function getFreePort() {
    return new Promise((resolve, reject) => {
        const srv = net.createServer();
        srv.unref();
        srv.on('error', reject);
        srv.listen(0, '127.0.0.1', () => {
            const addr = srv.address();
            srv.close(() => resolve(addr.port));
        });
    });
}

async function waitForServerReady(baseUrl, timeoutMs = 20000) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
        try {
            const res = await fetch(`${baseUrl}/api/wishlist`);
            if (res.ok) {
                const list = await res.json();
                if (Array.isArray(list) && list.length >= 5) {
                    return;
                }
            }
        } catch {
            // retry
        }
        await new Promise((r) => setTimeout(r, 250));
    }
    throw new Error(`Test server at ${baseUrl} did not become ready within ${timeoutMs}ms`);
}

async function verifyActiveModalDiagram(page, code, expectedFragments, { expectCompact = false } = {}) {
    await page.waitForFunction(
        (targetCode) => {
            const modal = document.getElementById('analysis-report-modal');
            const title = document.getElementById('modal-stock-title');
            const box = document.getElementById('modal-mermaid-box');
            if (!modal || !modal.classList.contains('active')) return false;
            if (!title || !title.textContent.includes(targetCode)) return false;
            if (!box) return false;
            const svg = box.querySelector('svg');
            return Boolean(svg && svg.getBoundingClientRect().width > 0);
        },
        code,
        { timeout: 10000 }
    );

    const metrics = await page.evaluate(() => {
        const modal = document.querySelector('#analysis-report-modal .analysis-modal-content');
        const box = document.getElementById('modal-mermaid-box');
        const svgs = box ? box.querySelectorAll('svg') : [];
        const svg = svgs[0];
        const modalRect = modal.getBoundingClientRect();
        const boxRect = box.getBoundingClientRect();
        const svgRect = svg.getBoundingClientRect();
        return {
            titleText: document.getElementById('modal-stock-title')?.textContent || '',
            priceBadgeText: document.getElementById('modal-price-badge')?.textContent || '',
            svgCount: svgs.length,
            boxText: box.textContent || '',
            svgText: svg.textContent || '',
            boxScrollWidth: box.scrollWidth,
            boxClientWidth: box.clientWidth,
            modalRect: { left: modalRect.left, right: modalRect.right, width: modalRect.width },
            boxRect: { left: boxRect.left, right: boxRect.right, width: boxRect.width },
            svgRect: { left: svgRect.left, right: svgRect.right, width: svgRect.width, height: svgRect.height },
        };
    });

    assert.equal(metrics.svgCount, 1, `[${code}] Expected exactly 1 SVG inside #modal-mermaid-box`);
    assert.ok(!metrics.boxText.includes('flowchart TD'), `[${code}] Raw 'flowchart TD' text should not be displayed`);
    assert.ok(!metrics.priceBadgeText.includes('NaN'), `[${code}] Price badge should never show NaN`);

    if (expectCompact) {
        assert.ok(metrics.svgRect.width > 0 && metrics.svgRect.height > 0, `[${code}] Fallback SVG must have non-zero size`);
    } else {
        assert.ok(
            metrics.svgRect.width > 100 && metrics.svgRect.height > 100,
            `[${code}] Strategy SVG dimensions too small: ${JSON.stringify(metrics.svgRect)}`
        );
    }

    assert.ok(
        metrics.svgRect.left >= metrics.boxRect.left - 1,
        `[${code}] SVG left overflow: svg=${metrics.svgRect.left} < box=${metrics.boxRect.left}`
    );
    assert.ok(
        metrics.svgRect.right <= metrics.boxRect.right + 1,
        `[${code}] SVG right overflow: svg=${metrics.svgRect.right} > box=${metrics.boxRect.right}`
    );
    assert.ok(
        metrics.boxScrollWidth <= metrics.boxClientWidth + 1,
        `[${code}] #modal-mermaid-box horizontal scroll overflow: scrollWidth=${metrics.boxScrollWidth} > clientWidth=${metrics.boxClientWidth}`
    );
    assert.ok(
        metrics.boxRect.right <= metrics.modalRect.right + 1,
        `[${code}] #modal-mermaid-box overflows modal content: box=${metrics.boxRect.right} > modal=${metrics.modalRect.right}`
    );

    for (const frag of expectedFragments) {
        assert.ok(
            metrics.svgText.includes(frag),
            `[${code}] Expected SVG text to include '${frag}'. Actual text: ${metrics.svgText.slice(0, 300)}`
        );
    }
}

async function run() {
    const tempDbDir = fs.mkdtempSync(path.join(os.tmpdir(), 'shioaji_e2e_db_'));
    const port = await getFreePort();
    const baseUrl = `http://127.0.0.1:${port}`;
    const pythonExe = fs.existsSync(path.join(ROOT_DIR, '.venv', 'Scripts', 'python.exe'))
        ? path.join(ROOT_DIR, '.venv', 'Scripts', 'python.exe')
        : 'python';

    const serverProc = spawn(
        pythonExe,
        [path.join(__dirname, 'e2e_test_server.py'), '--db-dir', tempDbDir, '--port', String(port)],
        { cwd: ROOT_DIR, stdio: ['ignore', 'pipe', 'pipe'] }
    );

    let serverLogs = '';
    serverProc.stdout.on('data', (d) => { serverLogs += d.toString(); });
    serverProc.stderr.on('data', (d) => { serverLogs += d.toString(); });

    let browser;
    try {
        await waitForServerReady(baseUrl);
        const pw = await loadPlaywright();
        const executablePath = findBrowserExecutable();
        browser = await pw.chromium.launch({
            headless: true,
            ...(executablePath ? { executablePath } : {}),
        });

        const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
        const page = await context.newPage();

        const pageErrors = [];
        const consoleErrors = [];
        let suppressConsoleErrorCapture = false;

        page.on('pageerror', (err) => pageErrors.push(err.message || String(err)));
        page.on('console', (msg) => {
            if (msg.type() === 'error' && !suppressConsoleErrorCapture) {
                const loc = msg.location()?.url || '';
                consoleErrors.push(loc ? `${msg.text()} (${loc})` : msg.text());
            }
        });

        await page.goto(baseUrl, { waitUntil: 'networkidle' });

        // Wait until Mermaid library is loaded and openStockAnalysis exists
        await page.waitForFunction(() => typeof window.openStockAnalysis === 'function' && typeof window.mermaid !== 'undefined', {
            timeout: 15000,
        });

        // 1. Validate mermaid.parse() for all seeded stocks directly in browser context
        const seededCodes = ['2330', '2454', '2317', '9999', '8888'];
        const reports = {};
        for (const code of seededCodes) {
            const res = await fetch(`${baseUrl}/api/stock-analysis-report/${code}`);
            assert.equal(res.status, 200, `Expected HTTP 200 for ${code}`);
            const report = await res.json();
            reports[code] = report;

            const parsed = await page.evaluate(async (chart) => {
                await window.mermaid.parse(chart);
                return true;
            }, report.mermaid_chart);
            assert.equal(parsed, true, `mermaid.parse() failed for ${code}`);
        }

        // Distinct Left & Right TP1/TP2 expectations computed from seeded OBs
        const expected2330 = [
            reports['2330'].dual_setup.left.tp1.toFixed(2),
            reports['2330'].dual_setup.left.tp2.toFixed(2),
            reports['2330'].dual_setup.right.tp1.toFixed(2),
            reports['2330'].dual_setup.right.tp2.toFixed(2),
        ];
        const expected2454 = [
            reports['2454'].dual_setup.left.tp1.toFixed(2),
            reports['2454'].dual_setup.left.tp2.toFixed(2),
            reports['2454'].dual_setup.right.tp1.toFixed(2),
            reports['2454'].dual_setup.right.tp2.toFixed(2),
            '右側結構跌破確認',
        ];
        const expected2317 = [
            reports['2317'].dual_setup.left.tp1.toFixed(2),
            reports['2317'].dual_setup.left.tp2.toFixed(2),
            reports['2317'].dual_setup.right.tp1.toFixed(2),
            reports['2317'].dual_setup.right.tp2.toFixed(2),
        ];
        const expected8888 = [
            reports['8888'].dual_setup.left.tp1.toFixed(2),
            reports['8888'].dual_setup.right.tp1.toFixed(2),
        ];

        // 2. Open modal for individual edge cases (8888 special chars, 9999 no OB) & verify Escape close
        await page.evaluate(() => window.openStockAnalysis('8888'));
        await verifyActiveModalDiagram(page, '8888', expected8888);
        await page.keyboard.press('Escape');
        await page.waitForFunction(() => !document.getElementById('analysis-report-modal').classList.contains('active'));

        // 3. Consecutive stock switches: 2330 (Bullish) -> 2454 (Bearish) -> 9999 (No OB) -> 2330 (Bullish)
        await page.evaluate(() => window.openStockAnalysis('2330'));
        await verifyActiveModalDiagram(page, '2330', expected2330);

        await page.evaluate(() => window.openStockAnalysis('2454'));
        await verifyActiveModalDiagram(page, '2454', expected2454);

        await page.evaluate(() => window.openStockAnalysis('9999'));
        await verifyActiveModalDiagram(page, '9999', ['暫無有效策略點位'], { expectCompact: true });

        await page.evaluate(() => window.openStockAnalysis('2330'));
        await verifyActiveModalDiagram(page, '2330', expected2330);

        await page.evaluate(() => window.closeStockAnalysis());

        // 4. Rapid stock switch race-condition: trigger 2330 (delayed 350ms) then immediately 2317 without waiting
        await page.route('**/api/stock-analysis-report/2330', async (route) => {
            await new Promise((r) => setTimeout(r, 350));
            await route.continue();
        });
        await page.evaluate(() => {
            window.openStockAnalysis('2330');
            setTimeout(() => window.openStockAnalysis('2317'), 25);
        });
        await verifyActiveModalDiagram(page, '2317', expected2317);
        // Wait past 2330's delayed arrival and ensure 2317 remains intact
        await page.waitForTimeout(550);
        await verifyActiveModalDiagram(page, '2317', expected2317);
        await page.unroute('**/api/stock-analysis-report/2330');
        await page.evaluate(() => window.closeStockAnalysis());

        // Assert zero pageerror and zero console.error across all normal & rapid-switch scenarios
        assert.deepEqual(pageErrors, [], `Unexpected pageerror events: ${JSON.stringify(pageErrors)}`);
        assert.deepEqual(consoleErrors, [], `Unexpected console.error events: ${JSON.stringify(consoleErrors)}`);

        // 5a. Invalid Mermaid syntax fallback check
        suppressConsoleErrorCapture = true;
        await page.route('**/api/stock-analysis-report/2330', async (route) => {
            const payload = {
                ...reports['2330'],
                mermaid_chart: 'flowchart TD\n  BROKEN --> [invalid_syntax(((',
            };
            await route.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify(payload),
            });
        });
        await page.evaluate(() => window.openStockAnalysis('2330'));
        await page.waitForFunction(() => Boolean(document.querySelector('#modal-mermaid-box .mermaid-fallback')), {
            timeout: 10000,
        });
        const invalidFallback = await page.evaluate(() => {
            const box = document.getElementById('modal-mermaid-box');
            return {
                hasFallback: Boolean(box.querySelector('.mermaid-fallback')),
                svgCount: box.querySelectorAll('svg').length,
                text: box.textContent || '',
            };
        });
        assert.equal(invalidFallback.hasFallback, true, 'Invalid Mermaid should render .mermaid-fallback');
        assert.equal(invalidFallback.svgCount, 0, 'Invalid Mermaid should not leave partial SVG');
        assert.ok(!invalidFallback.text.includes('BROKEN -->'), 'Raw broken Mermaid text must not be shown');
        assert.deepEqual(pageErrors, [], `Invalid Mermaid must not throw uncaught pageerror: ${JSON.stringify(pageErrors)}`);
        await page.unroute('**/api/stock-analysis-report/2330');
        suppressConsoleErrorCapture = false;

        // 5b. Offline / CDN blocked Mermaid fallback check
        const offlineContext = await browser.newContext({ viewport: { width: 1440, height: 900 } });
        const offlinePage = await offlineContext.newPage();
        const offlinePageErrors = [];
        const offlineConsoleErrors = [];
        offlinePage.on('pageerror', (err) => offlinePageErrors.push(err.message || String(err)));
        offlinePage.on('console', (msg) => {
            if (msg.type() === 'error') {
                // Ignore browser network block log for aborted CDN script if any; verify our JS emits no errors
                const txt = msg.text();
                if (!txt.includes('ERR_FAILED') && !txt.includes('cdn.jsdelivr.net')) {
                    offlineConsoleErrors.push(txt);
                }
            }
        });
        await offlinePage.route('**/*mermaid*', (route) => route.abort());
        await offlinePage.goto(baseUrl, { waitUntil: 'domcontentloaded' });
        await offlinePage.waitForFunction(() => typeof window.openStockAnalysis === 'function', { timeout: 10000 });
        await offlinePage.evaluate(() => window.openStockAnalysis('2330'));
        await offlinePage.waitForFunction(() => Boolean(document.querySelector('#modal-mermaid-box .mermaid-fallback')), {
            timeout: 10000,
        });
        const offlineFallback = await offlinePage.evaluate(() => {
            const box = document.getElementById('modal-mermaid-box');
            return {
                hasFallback: Boolean(box.querySelector('.mermaid-fallback')),
                text: box.textContent || '',
            };
        });
        assert.equal(offlineFallback.hasFallback, true, 'Offline Mermaid should render .mermaid-fallback');
        assert.ok(!offlineFallback.text.includes('flowchart TD'), 'Offline fallback must not display raw Mermaid text');
        assert.deepEqual(offlinePageErrors, [], `Offline Mermaid threw pageerror: ${JSON.stringify(offlinePageErrors)}`);
        assert.deepEqual(offlineConsoleErrors, [], `Offline Mermaid emitted console.error: ${JSON.stringify(offlineConsoleErrors)}`);
        await offlineContext.close();

        console.log('E2E Mermaid Modal verification PASSED (all 5 stocks, switches, rapid race guard, geometry/overflow, and fallback checks).');
    } catch (err) {
        console.error('E2E Mermaid Modal verification FAILED:', err);
        if (serverLogs) {
            console.error('--- Server Logs ---\n' + serverLogs);
        }
        process.exitCode = 1;
    } finally {
        if (browser) {
            await browser.close().catch(() => {});
        }
        if (serverProc && !serverProc.killed) {
            serverProc.kill('SIGTERM');
        }
        try {
            fs.rmSync(tempDbDir, { recursive: true, force: true });
        } catch {
            // ignore cleanup warning on Windows file lock release
        }
    }
}

run();
