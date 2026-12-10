#!/usr/bin/env node
/** Real Chromium tests of the homepage's bounded, non-executing warmup. */
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';

const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const source = await readFile(new URL('../js/play-warmup.js', import.meta.url), 'utf8');
const loader = Buffer.from('window.__engineExecuted = (window.__engineExecuted || 0) + 1;');
const runtime = 'engine.' + '1'.repeat(64);
const runtimeFile = runtime + '.js';
const hash = createHash('sha256').update(loader).digest('hex');
const manifestBase = {schema: 1, gameRevision: 'a'.repeat(12), mainPack: 'index.' + 'a'.repeat(12) + '.pck',
  runtime, assets: {[runtimeFile]: {kind: 'engine', bytes: loader.length, sha256: hash}}};
let options = {}, requests = [], held = null, oversizedTransfer = null;
const server = createServer((req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname;
  requests.push(path);
  if (path === '/') {
    res.writeHead(200, {'Content-Type': 'text/html', 'Cache-Control': 'no-store'}).end(
      '<!doctype html><html><head><script type="module" src="/js/play-warmup.js"></script></head>' +
      '<body><a id="play" href="/play/">Play</a><a id="else" href="/about/">About</a>' +
      (options.holdLoad ? '<img src="/slow.svg" alt="Slow test image">' : '') + '</body></html>'); return;
  }
  if (path === '/js/play-warmup.js') {
    res.writeHead(200, {'Content-Type': 'text/javascript', 'Cache-Control': 'no-store'}).end(source); return;
  }
  if (path === '/slow.svg') {
    held = () => res.writeHead(200, {'Content-Type': 'image/svg+xml'}).end('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'); return;
  }
  if (path === '/play/startup.json') {
    const manifest = structuredClone(manifestBase);
    if (options.foreign) manifest.runtime = 'https://example.invalid/engine.' + '1'.repeat(64);
    if (options.tooLargeLoader) manifest.assets[runtimeFile].bytes = 256 * 1024 + 1;
    if (options.wrongDigest) manifest.assets[runtimeFile].sha256 = '0'.repeat(64);
    let data = Buffer.from(JSON.stringify(manifest));
    if (options.tooLargeManifest) data = Buffer.concat([data, Buffer.alloc(32 * 1024, 32)]);
    if (options.holdManifest) { held = () => res.writeHead(200, {'Content-Type': 'application/json'}).end(data); return; }
    res.writeHead(200, {'Content-Type': 'application/json', 'Content-Length': data.length, 'Cache-Control': 'no-store'}).end(data); return;
  }
  if (path === '/play/' + runtimeFile) {
    if (options.oversizedHeader || options.oversizedChunked) {
      const total = 8 * 1024 * 1024;
      const transfer = oversizedTransfer = {sent: 0, total, aborted: false};
      res.writeHead(200, {'Content-Type': 'text/javascript', 'Cache-Control': 'no-store',
        ...(options.oversizedHeader ? {'Content-Length': total} : {})});
      res.flushHeaders();
      if (options.oversizedChunked) {
        // The prefix alone exceeds the valid manifest's declared loader length.
        // Keep the multi-megabyte remainder withheld long enough to observe abort.
        const prefix = Buffer.concat([loader, Buffer.from(' ')]);
        res.write(prefix); transfer.sent = prefix.length;
      }
      const remainder = setTimeout(() => {
        if (res.destroyed) return;
        res.end(Buffer.alloc(total - transfer.sent, 32)); transfer.sent = total;
      }, 1500);
      res.on('close', () => {
        clearTimeout(remainder); transfer.aborted = !res.writableEnded;
      });
      return;
    }
    const body = options.shortLoader ? loader.subarray(1) : loader;
    res.writeHead(200, {'Content-Type': 'text/javascript', 'Content-Length': body.length,
      'Cache-Control': 'public,max-age=600'}).end(body); return;
  }
  if (path === '/play/') {
    res.writeHead(200, {'Content-Type': 'text/html'}).end('<!doctype html><script src="' + runtimeFile + '"></script>'); return;
  }
  res.writeHead(404).end();
});
await new Promise(done => server.listen(0, '127.0.0.1', done));
const origin = `http://127.0.0.1:${server.address().port}`;
const launch = {headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']};
if (process.env.CHROME_BIN) launch.executablePath = process.env.CHROME_BIN;
const browser = await chromium.launch(launch);
const results = [];

async function test(name, body, config = {}) {
  options = config; requests = []; held = null; oversizedTransfer = null;
  const context = await browser.newContext({serviceWorkers: 'block'});
  await context.addInitScript(() => Object.defineProperty(navigator, 'connection', {
    configurable: true, value: {saveData: false, effectiveType: '4g', type: 'wifi', downlink: 10},
  }));
  const page = await context.newPage();
  const uncaught = [];
  page.on('pageerror', error => uncaught.push(String(error)));
  try {
    await body(page, context);
    assert.deepEqual(uncaught, [], 'No uncaught errors');
    assert.equal(requests.some(path => /\.(?:wasm|pck)$/.test(path)), false, 'Never requests heavy game payloads');
    results.push({name, pass: true}); console.log('PASS ' + name);
  } catch (error) {
    results.push({name, pass: false, error: String(error.stack)}); console.error('FAIL ' + name + '\n' + error.stack);
  } finally {
    if (held) { held(); held = null; }
    await context.close();
  }
}
const warmRequests = () => requests.filter(path => path.startsWith('/play/'));
async function open(page, load = 'load') { await page.goto(origin, {waitUntil: load}); }
async function focus(page) { await page.locator('#play').focus(); }
async function state(page, value) { await page.waitForFunction(value => window.__seybleWarmup?.state === value, value, {timeout: 7000}); }
async function connection(context, value) {
  await context.addInitScript(value => Object.defineProperty(navigator, 'connection', {configurable: true, value}), value);
}

try {
  await test('ordinary homepage visit downloads no game resources', async page => {
    await open(page); await page.waitForTimeout(300); assert.deepEqual(warmRequests(), []);
  });
  await test('sustained mouse intent warms only manifest and loader without execution', async page => {
    await open(page); await page.locator('#play').hover(); await state(page, 'complete');
    assert.deepEqual(warmRequests(), ['/play/startup.json', '/play/' + runtimeFile]);
    assert.equal(await page.evaluate(() => typeof window.__engineExecuted), 'undefined');
    const total = await page.evaluate(() => window.__seybleWarmup.bytes);
    assert.ok(total <= 32 * 1024 + 256 * 1024);
    await page.locator('#else').hover(); await page.locator('#play').hover(); await page.waitForTimeout(300);
    assert.equal(warmRequests().length, 2, 'Only one attempt');
  });
  await test('keyboard focus warms loader and normal navigation reuses HTTP cache', async page => {
    await open(page); await focus(page); await state(page, 'complete');
    assert.equal(await page.evaluate(() => typeof window.__engineExecuted), 'undefined');
    await page.locator('#play').click(); await page.waitForFunction(() => window.__engineExecuted === 1);
    assert.equal(requests.filter(path => path === '/play/' + runtimeFile).length, 1);
  });
  await test('brief hover cancels before any warmup fetch', async page => {
    await open(page); await page.locator('#play').hover(); await page.locator('#else').hover();
    await page.waitForTimeout(300); assert.deepEqual(warmRequests(), []);
  });
  for (const [name, value] of [['save-data', {saveData: true, effectiveType: '4g'}],
    ['3g', {saveData: false, effectiveType: '3g'}], ['cellular', {type: 'cellular', effectiveType: '4g'}],
    ['low-downlink', {downlink: 1, effectiveType: '4g'}]]) {
    await test(`${name} skips speculation`, async (page, context) => {
      await connection(context, value); await open(page); await focus(page); await page.waitForTimeout(300);
      assert.deepEqual(warmRequests(), []); assert.equal(await page.evaluate(() => window.__seybleWarmup.state), 'skipped');
    });
  }
  for (const condition of ['hidden', 'offline']) await test(`${condition} skips speculation`, async (page, context) => {
    await context.addInitScript(condition => {
      if (condition === 'hidden') Object.defineProperty(document, 'visibilityState', {value: 'hidden'});
      else Object.defineProperty(navigator, 'onLine', {value: false});
    }, condition);
    await open(page); await focus(page); await page.waitForTimeout(300); assert.deepEqual(warmRequests(), []);
  });
  for (const capability of ['crypto', 'AbortController']) await test(`missing ${capability} skips speculation`, async (page, context) => {
    await context.addInitScript(capability => {
      Object.defineProperty(window, capability, {configurable: true,
        value: capability === 'crypto' ? {subtle: null} : undefined});
    }, capability);
    await open(page); await focus(page); await page.waitForTimeout(300);
    assert.deepEqual(warmRequests(), []);
    assert.equal(await page.evaluate(() => window.__seybleWarmup.state), 'skipped');
  });
  await test('warmup waits for critical homepage loading to finish', async page => {
    await open(page, 'domcontentloaded'); await focus(page); await page.waitForTimeout(300);
    assert.deepEqual(warmRequests(), []); assert.ok(held); held(); held = null;
    await state(page, 'complete');
  }, {holdLoad: true});
  for (const [name, config] of [['oversized manifest', {tooLargeManifest: true}],
    ['oversized loader metadata', {tooLargeLoader: true}], ['foreign runtime path', {foreign: true}],
    ['wrong integrity digest', {wrongDigest: true}], ['truncated loader', {shortLoader: true}]]) {
    await test(`${name} fails quietly and never executes`, async page => {
      await open(page); await focus(page); await state(page, 'failed');
      assert.equal(await page.evaluate(() => typeof window.__engineExecuted), 'undefined');
      assert.equal(await page.locator('#play').getAttribute('href'), '/play/');
      if (config.tooLargeManifest || config.tooLargeLoader || config.foreign) assert.deepEqual(warmRequests(), ['/play/startup.json']);
    }, config);
  }
  for (const [name, config] of [['oversized actual Content-Length', {oversizedHeader: true}],
    ['oversized chunked body', {oversizedChunked: true}]]) {
    await test(`${name} aborts before withheld body is transferred`, async page => {
      await open(page); await focus(page); await state(page, 'failed');
      await page.waitForTimeout(75); // Allow the server's close event to observe cancellation.
      assert.ok(oversizedTransfer, 'The loader response was requested');
      assert.equal(oversizedTransfer.aborted, true, 'Fetch cancellation closed the response');
      assert.ok(oversizedTransfer.sent < oversizedTransfer.total, 'Remainder never transferred');
      assert.equal(oversizedTransfer.sent, config.oversizedHeader ? 0 : loader.length + 1);
      assert.equal(await page.evaluate(() => typeof window.__engineExecuted), 'undefined');
    }, config);
  }
  await test('hidden-page transition aborts an in-flight manifest', async page => {
    await open(page); await focus(page);
    await page.waitForFunction(() => window.__seybleWarmup.state === 'loading');
    await page.evaluate(() => {
      Object.defineProperty(document, 'visibilityState', {value: 'hidden'});
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await state(page, 'failed'); assert.deepEqual(warmRequests(), ['/play/startup.json']);
  }, {holdManifest: true});
} finally {
  await browser.close(); await new Promise(done => server.close(done));
}
const passed = results.filter(result => result.pass).length;
console.log(JSON.stringify({suite: 'real Chromium homepage warmup', passed, failed: results.length - passed, results}, null, 2));
if (passed !== results.length) process.exitCode = 1;
