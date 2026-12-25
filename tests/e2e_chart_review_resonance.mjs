import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

async function loadPlaywright() {
    try {
        return await import('playwright');
    } catch {
        const globalCandidates = [
            path.join(process.env.APPDATA || '', 'npm', 'node_modules', 'playwright', 'index.mjs'),
            path.join(process.env.APPDATA || '', 'npm', 'node_modules', 'playwright-core', 'index.mjs'),
        ];
        for (const p of globalCandidates) {
            if (fs.existsSync(p)) return await import(pathToFileURL(p).href);
        }
        const npxCacheRoot = path.join(process.env.LOCALAPPDATA || '', 'npm-cache', '_npx');
        if (fs.existsSync(npxCacheRoot)) {
            for (const dir of fs.readdirSync(npxCacheRoot)) {
                for (const pkg of ['playwright', 'playwright-core']) {
                    const candidate = path.join(npxCacheRoot, dir, 'node_modules', pkg, 'index.mjs');
                    if (fs.existsSync(candidate)) return await import(pathToFileURL(candidate).href);
                }
            }
        }
        throw new Error('Could not locate playwright package.');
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

async function waitForServer(baseUrl, timeoutMs = 20000) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
        try {
            const res = await fetch(`${baseUrl}/backtest`);
            if (res.ok) return;
        } catch {}
        await new Promise(r => setTimeout(r, 250));
    }
    throw new Error(`Server at ${baseUrl} did not become ready in time`);
}

function rectsOverlap(a, b, tol = 1) {
    if (!a || !b) return false;
    const xOverlap = Math.min(a.right, b.right) > Math.max(a.left, b.left) + tol;
    const yOverlap = Math.min(a.bottom, b.bottom) > Math.max(a.top, b.top) + tol;
    return xOverlap && yOverlap;
}

async function assertDesktopChartLayout(page, label, { expectBanner = true, expectDrawerOpen = null } = {}) {
    const report = await page.evaluate((opts) => {
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const doc = document.documentElement;

        const rectOf = (el) => {
            if (!el) return null;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden') return null;
            const r = el.getBoundingClientRect();
            return {
                left: r.left,
                top: r.top,
                right: r.right,
                bottom: r.bottom,
                width: r.width,
                height: r.height,
            };
        };

        const cards = ['5k', '15k', '60k', '1d'].map(key => ({
            key,
            canvas: rectOf(document.getElementById(`canvas-${key}`)),
            overlay: rectOf(document.querySelector(`#chart-card-${key} .chart-floating-overlay`)),
            priceLbl: rectOf(document.getElementById(`price-lbl-${key}`)),
            controls: rectOf(document.querySelector(`#chart-card-${key} .chart-control-buttons`)),
            btnMax: rectOf(document.getElementById(`btn-max-${key}`)),
        }));

        const headerControls = [
            { name: 'stock-title', rect: rectOf(document.getElementById('stock-title')) },
            { name: 'sync-stock-btn', rect: rectOf(document.getElementById('sync-stock-btn')) },
            { name: 'resonance-slider', rect: rectOf(document.querySelector('#resonance-toggle + .slider')) },
            { name: 'smc-slider', rect: rectOf(document.querySelector('#smc-toggle + .slider')) },
            { name: 'resonance-box', rect: rectOf(document.querySelector('#resonance-toggle')?.closest('.smc-control-container')) },
            { name: 'smc-box', rect: rectOf(document.querySelector('#smc-toggle')?.closest('.smc-control-container')) },
            { name: 'btn-back-to-backtest', rect: rectOf(document.getElementById('btn-back-to-backtest')) },
            { name: 'home-back-btn', rect: rectOf(document.querySelector('a.back-btn[href="/"]')) },
        ];

        const bannerControls = opts.expectBanner ? [
            { name: 'review-banner', rect: rectOf(document.getElementById('review-banner')) },
            { name: 'btn-view-single', rect: rectOf(document.getElementById('btn-view-single')) },
            { name: 'btn-view-all', rect: rectOf(document.getElementById('btn-view-all')) },
            { name: 'btn-prev-trade', rect: rectOf(document.getElementById('btn-prev-trade')) },
            { name: 'review-trade-select', rect: rectOf(document.getElementById('review-trade-select')) },
            { name: 'btn-next-trade', rect: rectOf(document.getElementById('btn-next-trade')) },
            { name: 'tf-focus-group', rect: rectOf(document.getElementById('tf-focus-group')) },
            { name: 'btn-focus-trade', rect: rectOf(document.getElementById('btn-focus-trade')) },
            { name: 'btn-review-details', rect: rectOf(document.getElementById('btn-review-details')) },
            { name: 'review-summary-pills', rect: rectOf(document.getElementById('review-summary-pills')) },
        ] : [];

        const drawerEl = document.getElementById('review-detail-drawer');
        return {
            vw,
            vh,
            scrollW: doc.scrollWidth,
            scrollH: doc.scrollHeight,
            headerRect: rectOf(document.querySelector('header')),
            gridRect: rectOf(document.getElementById('chart-grid-container')),
            cards,
            headerControls,
            bannerControls,
            drawerOpen: drawerEl ? drawerEl.classList.contains('open') : false,
            drawerRect: rectOf(drawerEl),
        };
    }, { expectBanner });

    assert.ok(
        report.scrollH <= report.vh + 2,
        `[${label}] Vertical overflow: scrollH=${report.scrollH}, vh=${report.vh}`
    );
    assert.ok(
        report.scrollW <= report.vw + 2,
        `[${label}] Horizontal overflow: scrollW=${report.scrollW}, vw=${report.vw}`
    );

    for (const c of report.cards) {
        assert.ok(c.canvas && c.canvas.width > 200 && c.canvas.height > 200,
            `[${label}] Canvas ${c.key} invalid size: ${JSON.stringify(c.canvas)}`);
        assert.ok(c.overlay && c.priceLbl && c.controls && c.btnMax,
            `[${label}] Card ${c.key} header elements missing or hidden`);
        assert.ok(!rectsOverlap(c.overlay, c.canvas),
            `[${label}] Card ${c.key} .chart-floating-overlay overlaps #canvas-${c.key}: ${JSON.stringify({ overlay: c.overlay, canvas: c.canvas })}`);
        assert.ok(!rectsOverlap(c.priceLbl, c.canvas),
            `[${label}] Card ${c.key} #price-lbl-${c.key} overlaps #canvas-${c.key}`);
        assert.ok(!rectsOverlap(c.controls, c.canvas),
            `[${label}] Card ${c.key} .chart-control-buttons overlaps #canvas-${c.key}`);
        assert.ok(!rectsOverlap(c.btnMax, c.canvas),
            `[${label}] Card ${c.key} #btn-max-${c.key} overlaps #canvas-${c.key}`);
    }

    const assertInViewport = (item) => {
        assert.ok(item.rect && item.rect.width > 0 && item.rect.height > 0,
            `[${label}] Control ${item.name} not visible: ${JSON.stringify(item.rect)}`);
        assert.ok(
            item.rect.left >= -1 &&
            item.rect.top >= -1 &&
            item.rect.right <= report.vw + 1 &&
            item.rect.bottom <= report.vh + 1,
            `[${label}] Control ${item.name} out of viewport (${report.vw}x${report.vh}): ${JSON.stringify(item.rect)}`
        );
    };

    for (const item of report.headerControls) {
        assertInViewport(item);
    }

    const headerDistinct = report.headerControls.filter(
        c => !['resonance-slider', 'smc-slider'].includes(c.name)
    );
    for (let i = 0; i < headerDistinct.length; i++) {
        for (let j = i + 1; j < headerDistinct.length; j++) {
            assert.ok(
                !rectsOverlap(headerDistinct[i].rect, headerDistinct[j].rect),
                `[${label}] Header overlap: ${headerDistinct[i].name} vs ${headerDistinct[j].name}`
            );
        }
    }

    if (expectBanner) {
        for (const item of report.bannerControls) {
            assertInViewport(item);
        }
        const bannerItems = report.bannerControls.filter(c => c.name !== 'review-banner');
        for (let i = 0; i < bannerItems.length; i++) {
            for (let j = i + 1; j < bannerItems.length; j++) {
                assert.ok(
                    !rectsOverlap(bannerItems[i].rect, bannerItems[j].rect),
                    `[${label}] Banner overlap: ${bannerItems[i].name} vs ${bannerItems[j].name}`
                );
            }
        }
        const bannerRect = report.bannerControls.find(c => c.name === 'review-banner')?.rect;
        assert.ok(!rectsOverlap(report.headerRect, bannerRect), `[${label}] header overlaps #review-banner`);
        assert.ok(!rectsOverlap(bannerRect, report.gridRect), `[${label}] #review-banner overlaps #chart-grid-container`);
    }

    if (expectDrawerOpen === true) {
        assert.ok(report.drawerOpen, `[${label}] Expected #review-detail-drawer to be open`);
        assert.ok(report.drawerRect && report.drawerRect.width > 180 && report.drawerRect.height > 200,
            `[${label}] Drawer rect invalid: ${JSON.stringify(report.drawerRect)}`);
        assert.ok(
            report.drawerRect.right <= report.vw + 1 && report.drawerRect.bottom <= report.vh + 1,
            `[${label}] Drawer overflows viewport: ${JSON.stringify(report.drawerRect)}`
        );
        for (const c of report.cards) {
            assert.ok(!rectsOverlap(report.drawerRect, c.canvas),
                `[${label}] Drawer overlaps #canvas-${c.key}`);
        }
    } else if (expectDrawerOpen === false) {
        assert.ok(!report.drawerOpen && report.drawerRect === null,
            `[${label}] Expected #review-detail-drawer to be closed`);
    }

    return report;
}

async function assertMobileResponsiveLayout(page, label) {
    const report = await page.evaluate(() => {
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const doc = document.documentElement;
        const cards = ['5k', '15k', '60k', '1d'].map(key => {
            const cardEl = document.getElementById(`chart-card-${key}`);
            const canvasEl = document.getElementById(`canvas-${key}`);
            const cr = cardEl ? cardEl.getBoundingClientRect() : null;
            const cvr = canvasEl ? canvasEl.getBoundingClientRect() : null;
            return {
                key,
                card: cr ? { left: cr.left, top: cr.top, right: cr.right, bottom: cr.bottom, width: cr.width, height: cr.height } : null,
                canvas: cvr ? { width: cvr.width, height: cvr.height } : null,
            };
        });
        return { vw, vh, scrollW: doc.scrollWidth, cards };
    });

    assert.ok(
        report.scrollW <= report.vw + 2,
        `[${label}] Mobile horizontal overflow: scrollW=${report.scrollW}, vw=${report.vw}`
    );
    for (let i = 0; i < report.cards.length; i++) {
        const c = report.cards[i];
        assert.ok(c.card && c.card.height >= 250 && c.card.width > 200,
            `[${label}] Mobile card ${c.key} invalid size: ${JSON.stringify(c.card)}`);
        assert.ok(c.canvas && c.canvas.height > 180 && c.canvas.width > 200,
            `[${label}] Mobile canvas ${c.key} invalid size: ${JSON.stringify(c.canvas)}`);
        if (i > 0) {
            const prev = report.cards[i - 1];
            assert.ok(c.card.top >= prev.card.bottom - 1,
                `[${label}] Mobile cards should stack vertically (${prev.key} bottom=${prev.card.bottom}, ${c.key} top=${c.card.top})`);
        }
    }
}

async function run() {
    const { chromium } = await loadPlaywright();
    const port = await getFreePort();
    const baseUrl = `http://127.0.0.1:${port}`;
    const pyExe = path.join(ROOT_DIR, '.venv', 'Scripts', 'python.exe');

    // Start FastAPI with Shioaji login & scheduler disabled (uses real SQLite DB read-only)
    const serverCode = `
import uvicorn
import download_stock_data as dsd
import scheduler_manager as sm
dsd.get_shioaji_client = lambda: None
sm.start_scheduler = lambda api: None
sm.stop_scheduler = lambda: None
from app.main import app
uvicorn.run(app, host='127.0.0.1', port=${port}, log_level='warning')
`;
    const server = spawn(pyExe, ['-c', serverCode], {
        cwd: ROOT_DIR,
        stdio: ['ignore', 'pipe', 'pipe'],
    });

    const consoleErrors = [];
    const pageErrors = [];
    let browser;

    try {
        await waitForServer(baseUrl);
        browser = await chromium.launch({
            executablePath: findBrowserExecutable(),
            headless: true,
        });
        const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
        const page = await context.newPage();

        page.on('console', msg => {
            if (msg.type() === 'error') {
                const txt = msg.text();
                // Ignore unrelated favicon 404 or font CDN blocks if any
                if (!txt.includes('favicon.ico')) {
                    consoleErrors.push(txt);
                }
            }
        });
        page.on('pageerror', err => pageErrors.push(String(err)));

        // 1. Test backtest.html
        console.log('1. Loading /backtest...');
        await page.goto(`${baseUrl}/backtest`, { waitUntil: 'domcontentloaded' });
        await page.waitForFunction(() => {
            const sel = document.getElementById('backtest-code');
            return sel && sel.options.length > 0 && sel.value !== '';
        }, { timeout: 15000 });

        const gradeVals = await page.$$eval('#backtest-grade option', opts => opts.map(o => o.value));
        assert.deepEqual(gradeVals, ['S+', 'A', 'S+_A'], `Unexpected grade options: ${gradeVals}`);

        const descText = await page.textContent('#card-resonance .strategy-card-desc');
        assert.ok(descText.includes('15K'), `Expected 15K in resonance desc, got: ${descText}`);

        // Select 2330, S+_A, wide date range, disable momentum filter for guaranteed trades
        await page.selectOption('#backtest-code', '2330');
        await page.selectOption('#backtest-grade', 'S+_A');
        await page.fill('#backtest-start', '2025-07-01');
        await page.fill('#backtest-end', '2026-12-24');
        const momChecked = await page.isChecked('#backtest-momentum');
        if (momChecked) await page.click('#backtest-momentum');

        // Verify #run-btn is visible, enabled, and reachable cleanly within desktop viewport
        assert.ok(await page.isVisible('#run-btn'), '#run-btn should be visible');
        assert.ok(await page.isEnabled('#run-btn'), '#run-btn should be enabled');
        await page.locator('#run-btn').scrollIntoViewIfNeeded();
        const runBtnBox = await page.locator('#run-btn').boundingBox();
        assert.ok(runBtnBox && runBtnBox.width > 100 && runBtnBox.height > 30, '#run-btn boundingBox should be valid');
        const runBtnBottom = runBtnBox.y + runBtnBox.height;
        assert.ok(runBtnBox.y >= 0 && runBtnBottom <= 900 + 2, `#run-btn should be reachable inside 900px viewport (y=${runBtnBox.y}, bottom=${runBtnBottom})`);

        await page.click('#run-btn');
        await page.waitForFunction(() => {
            const rows = document.querySelectorAll('#log-body tr');
            return rows.length > 0 && !rows[0].textContent.includes('無符合');
        }, { timeout: 20000 });

        const allBtnVisible = await page.isVisible('#open-all-review-btn');
        assert.ok(allBtnVisible, '#open-all-review-btn should be visible when trades > 0');

        const tradeCount = await page.locator('#log-body tr').count();
        console.log(`   backtest.html rendered ${tradeCount} S+/A trades on 2330.`);

        const badgeCount = await page.locator('#log-body .grade-badge-splus, #log-body .grade-badge-a').count();
        assert.equal(badgeCount, tradeCount, 'Every S+/A trade row should show colored grade badge');

        // 1b. Verify #trade-filter-bar filters and restores full count
        assert.ok(await page.isVisible('#trade-filter-bar'), '#trade-filter-bar should be visible when trades > 0');
        await page.click('#trade-filter-bar button[data-filter="win"]');
        const winCount = await page.locator('#log-body .btn-row-review').count();
        await page.click('#trade-filter-bar button[data-filter="loss"]');
        const lossCount = await page.locator('#log-body .btn-row-review').count();
        assert.ok(winCount + lossCount <= tradeCount, `win(${winCount}) + loss(${lossCount}) should not exceed ${tradeCount}`);

        await page.click('#trade-filter-bar button[data-filter="splus"]');
        const splusCount = await page.locator('#log-body .btn-row-review').count();
        await page.click('#trade-filter-bar button[data-filter="a"]');
        const aCount = await page.locator('#log-body .btn-row-review').count();
        assert.equal(splusCount + aCount, tradeCount, `S+(${splusCount}) + A(${aCount}) should equal ${tradeCount}`);

        await page.click('#trade-filter-bar button[data-filter="all"]');
        const restoredCount = await page.locator('#log-body .btn-row-review').count();
        assert.equal(restoredCount, tradeCount, 'Clicking 全部 filter should restore full trade count');
        console.log(`   Trade filter bar OK (win=${winCount}, loss=${lossCount}, S+=${splusCount}, A=${aCount}, restored=${restoredCount}).`);

        // 1c. Verify explicit .btn-row-review opens /chart/2330 in view=single with matching tradeIdx
        const firstRowTradeNo = parseInt((await page.locator('#log-body tr').first().locator('td').first().textContent()).trim(), 10);
        const expectedRowIdx = firstRowTradeNo - 1;
        const [singlePopup] = await Promise.all([
            context.waitForEvent('page'),
            page.locator('#log-body .btn-row-review').first().click(),
        ]);
        singlePopup.on('console', msg => {
            if (msg.type() === 'error' && !msg.text().includes('favicon.ico')) {
                consoleErrors.push(`[row-review] ${msg.text()}`);
            }
        });
        singlePopup.on('pageerror', err => pageErrors.push(`[row-review] ${String(err)}`));
        await singlePopup.waitForLoadState('domcontentloaded');
        const singlePopupUrl = new URL(singlePopup.url());
        assert.ok(singlePopupUrl.pathname.endsWith('/chart/2330'), `Expected /chart/2330, got ${singlePopupUrl.pathname}`);
        assert.equal(singlePopupUrl.searchParams.get('view'), 'single', '.btn-row-review should open in view=single');
        assert.equal(singlePopupUrl.searchParams.get('tradeIdx'), String(expectedRowIdx), 'tradeIdx should match clicked row');
        await singlePopup.waitForSelector('#review-banner.active', { timeout: 15000 });
        await singlePopup.waitForTimeout(700);
        // Verify compact viewport default drawer state (< 1280px collapses drawer by default)
        await singlePopup.setViewportSize({ width: 1024, height: 768 });
        await singlePopup.waitForTimeout(400);
        await assertDesktopChartLayout(singlePopup, 'row-review 1024x768 default', { expectBanner: true, expectDrawerOpen: false });
        await singlePopup.close();
        console.log(`   Explicit .btn-row-review opened view=single&tradeIdx=${expectedRowIdx} OK.`);

        // 2. Click "全筆圖表總覽" and capture popup URL
        const [popup] = await Promise.all([
            context.waitForEvent('page'),
            page.click('#open-all-review-btn'),
        ]);
        popup.on('console', msg => {
            if (msg.type() === 'error' && !msg.text().includes('favicon.ico')) {
                consoleErrors.push(`[chart] ${msg.text()}`);
            }
        });
        popup.on('pageerror', err => pageErrors.push(`[chart] ${String(err)}`));

        await popup.waitForLoadState('domcontentloaded');
        const popupUrl = popup.url();
        console.log('2. Opened review chart:', popupUrl);
        assert.ok(popupUrl.includes('reviewId='), 'URL should include reviewId');
        assert.ok(popupUrl.includes('view=all'), 'URL should include view=all');
        assert.ok(popupUrl.includes('sl='), 'URL should include sl');
        assert.ok(popupUrl.includes('tp1='), 'URL should include tp1');
        assert.ok(popupUrl.includes('tp2='), 'URL should include tp2');

        // Wait for banner & charts to render
        await popup.waitForSelector('#review-banner.active', { timeout: 15000 });
        await popup.waitForTimeout(1200);

        const hasBannerClass = await popup.$eval('#chart-grid-container', el => el.classList.contains('has-review-banner'));
        assert.ok(hasBannerClass, '#chart-grid-container should have .has-review-banner');

        const resToggleChecked = await popup.isChecked('#resonance-toggle');
        assert.ok(resToggleChecked, '#resonance-toggle should default ON for S+/A resonance review');

        // Verify live-only #entry-lines-container is hidden in Review Mode
        assert.equal(await popup.isVisible('#entry-lines-container'), false, '#entry-lines-container should be hidden in review mode');

        const dimensions = await popup.evaluate(() => {
            const keys = ['5k', '15k', '60k', '1d'];
            return {
                canvases: keys.map(k => {
                    const el = document.getElementById(`canvas-${k}`);
                    const r = el.getBoundingClientRect();
                    return { key: k, w: r.width, h: r.height };
                }),
                scrollH: document.documentElement.scrollHeight,
                innerH: window.innerHeight,
            };
        });
        for (const c of dimensions.canvases) {
            assert.ok(c.w > 200 && c.h > 200, `Canvas ${c.key} has invalid size: ${c.w}x${c.h}`);
        }
        assert.ok(dimensions.scrollH <= dimensions.innerH + 2, `Vertical overflow detected: scrollH=${dimensions.scrollH}, innerH=${dimensions.innerH}`);
        console.log('   All 4 canvases non-zero & zero vertical overflow in view=all mode.');

        // 2b. Multi-viewport layout, non-occlusion & drawer matrix in view=all
        const desktopViewports = [
            { width: 1440, height: 900 },
            { width: 1280, height: 800 },
            { width: 1024, height: 768 },
        ];
        for (const vp of desktopViewports) {
            await popup.setViewportSize(vp);
            await popup.waitForTimeout(450);

            // Ensure drawer open state is tested cleanly at every viewport
            const isOpenInitially = await popup.$eval('#review-detail-drawer', el => el.classList.contains('open'));
            if (!isOpenInitially) {
                await popup.click('#btn-review-details');
                await popup.waitForTimeout(300);
            }
            await assertDesktopChartLayout(popup, `view=all ${vp.width}x${vp.height} drawer-open`, {
                expectBanner: true,
                expectDrawerOpen: true,
            });

            // Toggle drawer closed via #btn-review-details and verify
            await popup.click('#btn-review-details');
            await popup.waitForTimeout(300);
            await assertDesktopChartLayout(popup, `view=all ${vp.width}x${vp.height} drawer-closed`, {
                expectBanner: true,
                expectDrawerOpen: false,
            });
        }
        // Re-open drawer and restore 1440x900
        await popup.setViewportSize({ width: 1440, height: 900 });
        await popup.click('#btn-review-details');
        await popup.waitForTimeout(400);
        console.log('   Multi-viewport matrix (1440x900, 1280x800, 1024x768) & drawer toggle OK in view=all.');

        // 3. Switch to Single mode & navigate Prev/Next + verify multi-viewport in view=single
        await popup.click('#btn-view-single');
        await popup.waitForTimeout(900);
        for (const vp of desktopViewports) {
            await popup.setViewportSize(vp);
            await popup.waitForTimeout(400);
            await assertDesktopChartLayout(popup, `view=single ${vp.width}x${vp.height} drawer-open`, {
                expectBanner: true,
                expectDrawerOpen: true,
            });
        }
        await popup.setViewportSize({ width: 1440, height: 900 });
        await popup.waitForTimeout(400);

        const beforeIdx = await popup.$eval('#review-trade-select', el => el.value);
        if (tradeCount > 1) {
            await popup.click('#btn-prev-trade');
            await popup.waitForTimeout(900);
            const afterPrevIdx = await popup.$eval('#review-trade-select', el => el.value);
            assert.notEqual(afterPrevIdx, beforeIdx, 'Clicking Prev should change selected trade');

            // Verify history.replaceState updated URL & reload preserves tradeIdx + view
            const replacedUrl = new URL(popup.url());
            assert.equal(replacedUrl.searchParams.get('tradeIdx'), afterPrevIdx, 'URL tradeIdx should sync via replaceState');
            assert.equal(replacedUrl.searchParams.get('view'), 'single', 'URL view should sync via replaceState');

            await popup.reload({ waitUntil: 'domcontentloaded' });
            await popup.waitForSelector('#review-banner.active', { timeout: 15000 });
            await popup.waitForTimeout(800);
            const reloadedIdx = await popup.$eval('#review-trade-select', el => el.value);
            assert.equal(reloadedIdx, afterPrevIdx, 'page.reload() should preserve selected tradeIdx');
            const isSingleActive = await popup.$eval('#btn-view-single', el => el.classList.contains('active'));
            assert.ok(isSingleActive, 'page.reload() should preserve view=single');

            await popup.click('#btn-next-trade');
            await popup.waitForTimeout(900);
            const afterNextIdx = await popup.$eval('#review-trade-select', el => el.value);
            assert.equal(afterNextIdx, beforeIdx, 'Clicking Next should return to original trade');
            console.log(`   Prev/Next & URL reload persistence OK (${beforeIdx} -> ${afterPrevIdx} -> reload -> ${afterNextIdx}).`);
        }

        // 3b. Timeframe quick-focus pills (#tf-focus-group) & Escape/#btn-max-* sync
        await popup.click('#tf-focus-group button[data-tf="15k"]');
        await popup.waitForTimeout(350);
        assert.ok(await popup.$eval('#chart-grid-container', el => el.classList.contains('maximized')), 'Grid should have .maximized on 15M focus');
        assert.ok(await popup.$eval('#chart-card-15k', el => el.classList.contains('is-maximized')), '15k card should be maximized');
        assert.ok(await popup.$eval('#tf-focus-group button[data-tf="15k"]', el => el.classList.contains('active')), '15M pill should be active');
        const maxCanvas15k = await popup.locator('#canvas-15k').boundingBox();
        assert.ok(maxCanvas15k && maxCanvas15k.width > 900, `Maximized 15k canvas should expand wide, got ${JSON.stringify(maxCanvas15k)}`);

        await popup.click('#tf-focus-group button[data-tf="grid"]');
        await popup.waitForTimeout(350);
        assert.equal(await popup.$eval('#chart-grid-container', el => el.classList.contains('maximized')), false, 'Grid should restore from maximized');
        assert.ok(await popup.$eval('#tf-focus-group button[data-tf="grid"]', el => el.classList.contains('active')), '4格 pill should be active');

        await popup.click('#btn-max-60k');
        await popup.waitForTimeout(300);
        assert.ok(await popup.$eval('#tf-focus-group button[data-tf="60k"]', el => el.classList.contains('active')), '#btn-max-60k should sync 60M pill active');
        await popup.keyboard.press('Escape');
        await popup.waitForTimeout(300);
        assert.ok(await popup.$eval('#tf-focus-group button[data-tf="grid"]', el => el.classList.contains('active')), 'Escape should restore 4格 pill active');
        assert.equal(await popup.$eval('#chart-grid-container', el => el.classList.contains('maximized')), false, 'Escape should exit maximized mode');
        console.log('   TF focus pills, #btn-max-*, and Escape sync OK.');

        // Toggle resonance & SMC overlays OFF and back ON
        await popup.click('#resonance-toggle + .slider');
        await popup.waitForTimeout(250);
        assert.equal(await popup.isChecked('#resonance-toggle'), false);
        await popup.click('#resonance-toggle + .slider');
        await popup.waitForTimeout(250);
        assert.equal(await popup.isChecked('#resonance-toggle'), true);

        await popup.click('#smc-toggle + .slider');
        await popup.waitForTimeout(200);
        assert.equal(await popup.isChecked('#smc-toggle'), false);
        await popup.click('#smc-toggle + .slider');
        await popup.waitForTimeout(200);
        assert.equal(await popup.isChecked('#smc-toggle'), true);
        console.log('   Resonance & SMC overlay toggles OFF/ON OK.');

        // 3c. Mobile/narrow responsive check (<= 768px)
        for (const mobVp of [{ width: 768, height: 900 }, { width: 390, height: 844 }]) {
            await popup.setViewportSize(mobVp);
            await popup.waitForTimeout(450);
            await assertMobileResponsiveLayout(popup, `mobile ${mobVp.width}x${mobVp.height}`);
        }
        console.log('   Mobile responsive layout (768x900 & 390x844) OK.');

        // 4. Standalone URL-only fallback (no localStorage)
        const standaloneCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
        const standalonePage = await standaloneCtx.newPage();
        standalonePage.on('console', msg => {
            if (msg.type() === 'error' && !msg.text().includes('favicon.ico')) {
                consoleErrors.push(`[standalone] ${msg.text()}`);
            }
        });
        standalonePage.on('pageerror', err => pageErrors.push(`[standalone] ${String(err)}`));

        const standaloneUrl = `${baseUrl}/chart/2330?entryTime=2025-12-24%2012:05:00&exitTime=2025-12-29%2009:50:00&entryPrice=1488.0&exitPrice=1520.0&sl=1450.0&tp1=1515.0&tp2=1540.0&tp1Time=2025-12-29%2009:50:00&grade=A&signal=A%20%E5%9B%9E%E8%B8%A9%E9%A0%86%E5%8B%A2&pa=EMA20%E5%9B%9E%E8%B8%A9&dir=LONG&exitReason=TP1&pnl=30000&pnlPct=2.15&tf=15k`;
        await standalonePage.goto(standaloneUrl, { waitUntil: 'domcontentloaded' });
        await standalonePage.waitForSelector('#review-banner.active', { timeout: 15000 });
        await standalonePage.waitForTimeout(900);
        const pillsText = await standalonePage.textContent('#review-summary-pills');
        assert.ok(pillsText.includes('💎 A'), `Standalone banner should show grade A pill, got: ${pillsText}`);
        assert.ok(pillsText.includes('TP1'), `Standalone banner should show exit reason TP1, got: ${pillsText}`);
        await assertDesktopChartLayout(standalonePage, 'standalone 1440x900', { expectBanner: true, expectDrawerOpen: true });
        await standaloneCtx.close();
        console.log('   Standalone URL-only fallback OK.');

        assert.equal(consoleErrors.length, 0, `Console errors: ${JSON.stringify(consoleErrors)}`);
        assert.equal(pageErrors.length, 0, `Page errors: ${JSON.stringify(pageErrors)}`);
        console.log('E2E CHART REVIEW RESONANCE PASSED WITH 0 ERRORS!');
    } finally {
        if (browser) await browser.close();
        server.kill();
    }
}

run().catch(err => {
    console.error('E2E FAILED:', err);
    process.exit(1);
});
