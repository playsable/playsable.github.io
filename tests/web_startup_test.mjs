#!/usr/bin/env node
/**
 * Browser regressions for the production launcher cache code. The tiny fake
 * Engine validates response bytes; these tests are not a Godot timing benchmark.
 * PLAYWRIGHT_MODULE=/absolute/playwright/index.mjs CHROME_BIN=/path/chrome \
 *   node tests/web_startup_test.mjs
 */
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';

const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const shell = await readFile(new URL('../play/index.html', import.meta.url), 'utf8');
const bootMatch = shell.match(/<script id="seyble-boot-assets">([\s\S]*?)<\/script>/);
const startMatch = shell.match(/function startGameWithCachedPack\(config\) \{[\s\S]*?\n\}/);
assert.ok(bootMatch && startMatch, 'Expected current launcher boot script and startup function');
const engineA = Buffer.from('runtime-A:0123456789abcdef0123456789');
const engineB = Buffer.from('runtime-B:0123456789abcdef0123456789');
const packA = Buffer.from('game-A:0123456789abcdef');
const packB = Buffer.from('game-B:0123456789abcdef');
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
let variant, paths = [];

function configure({revision = 'a'.repeat(12), runtime = '1'.repeat(64),
  engine = engineA, pack = packA, fault = null, requestShape = 'string'} = {}) {
  const executable = `engine.${runtime}`;
  const mainPack = `index.${revision}.pck`;
  variant = {
    config: {executable, fileSizes: {[mainPack]: pack.length, [executable + '.wasm']: engine.length}},
    boot: {schema: 1, gameRevision: revision, mainPack, runtime: executable, assets: {
      [mainPack]: {bytes: pack.length, sha256: digest(pack), kind: 'game'},
      [executable + '.wasm']: {bytes: engine.length, sha256: digest(engine), kind: 'engine'},
    }}, engine, pack, fault, requestShape,
  };
  paths = [];
  return variant;
}

function fixture() {
  const boot = bootMatch[1].replace(/const GODOT_CONFIG = .*?;/,
    `const GODOT_CONFIG = ${JSON.stringify(variant.config)};`)
    .replace(/const SEYBLE_BOOT = .*?;/, `const SEYBLE_BOOT = ${JSON.stringify(variant.boot)};`);
  const expected = {[variant.boot.mainPack]: [...variant.pack],
    [variant.config.executable + '.wasm']: [...variant.engine]};
  return `<!doctype html><html><head><meta charset="utf-8"><script>
window.__originalFetch = window.fetch;
</script><script>${boot}</script></head><body><div id="status">Loading fixture</div><script>
const expected = ${JSON.stringify(expected)};
const shape = ${JSON.stringify(variant.requestShape)};
const engine = {startGame(config) {
  // Match the synchronous initial fetch calls used by this export's real Godot JS.
  const requests = [config.mainPack, GODOT_CONFIG.executable + '.wasm'].map(file => {
    const resource = shape === 'url' ? new URL(file, location.href) :
      shape === 'request' ? new Request(new URL(file, location.href)) : file;
    return fetch(resource).then(async response => {
      if (!response.ok) throw new Error('fixture HTTP ' + response.status);
      const bytes = new Uint8Array(await response.arrayBuffer());
      if (bytes.length !== expected[file].length || bytes.some((value, i) => value !== expected[file][i])) {
        throw new Error('fixture corrupt bytes: ' + file);
      }
    });
  });
  return Promise.all(requests);
}};
${startMatch[0]}
startGameWithCachedPack({mainPack: SEYBLE_BOOT.mainPack}).then(() => {
  markStartup('engine-ready'); window.__fixtureResult = {ok: true};
  document.getElementById('status').remove();
}, error => { window.__fixtureResult = {ok: false, error: String(error)}; });
</script></body></html>`;
}

const server = createServer((req, res) => {
  const pathname = new URL(req.url, 'http://localhost').pathname;
  paths.push(pathname);
  if (pathname === '/seed') { res.writeHead(200, {'Content-Type': 'text/html'}).end('<!doctype html><title>Seed cache</title>'); return; }
  if (pathname === '/play/' || pathname === '/play/index.html') {
    res.writeHead(200, {'Content-Type': 'text/html', 'Cache-Control': 'no-store'}).end(fixture()); return;
  }
  const wasm = pathname.endsWith('.wasm');
  const pack = pathname.endsWith('.pck');
  if (wasm || pack) {
    let body = wasm ? variant.engine : variant.pack;
    let status = 200, type = wasm ? 'application/wasm' : 'application/octet-stream';
    if (wasm) {
      if (variant.fault === 'short') body = body.subarray(0, body.length - 1);
      if (variant.fault === 'oversized') body = Buffer.concat([body, Buffer.from([1])]);
      if (variant.fault === 'html') type = 'text/html';
      if (variant.fault === 'http') status = 503;
      if (variant.fault === 'redirect' && pathname !== '/redirected.wasm') {
        res.writeHead(302, {'Location': '/redirected.wasm'}).end(); return;
      }
    }
    res.writeHead(status, {'Content-Type': type, 'Content-Length': body.length, 'Cache-Control': 'no-store'}).end(body); return;
  }
  if (pathname.endsWith('.js')) { res.writeHead(200, {'Content-Type': 'text/javascript'}).end(''); return; }
  res.writeHead(404).end();
});
await new Promise(done => server.listen(0, '127.0.0.1', done));
const origin = `http://127.0.0.1:${server.address().port}`;
const launch = {headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']};
if (process.env.CHROME_BIN) launch.executablePath = process.env.CHROME_BIN;
const browser = await chromium.launch(launch);
let passed = 0;
const results = [];

async function test(name, body) {
  const context = await browser.newContext({serviceWorkers: 'block'});
  const page = await context.newPage();
  const uncaught = [];
  page.on('pageerror', error => uncaught.push(String(error)));
  try {
    await body(page, context);
    assert.deepEqual(uncaught, [], 'No uncaught JavaScript errors');
    results.push({name, pass: true}); passed++; console.log('PASS ' + name);
  } catch (error) {
    results.push({name, pass: false, error: String(error.stack)}); console.error('FAIL ' + name + '\n' + error.stack);
  } finally { await context.close(); }
}

async function boot(page, expected = true) {
  paths = [];
  await page.goto(origin + '/play/', {waitUntil: 'domcontentloaded'});
  await page.waitForFunction(() => window.__fixtureResult, null, {timeout: 10000});
  const result = await page.evaluate(() => ({result: window.__fixtureResult,
    metrics: window.__seybleStartup, restored: window.fetch === window.__originalFetch}));
  assert.equal(result.result.ok, expected, JSON.stringify(result.result));
  assert.equal(result.restored, true, 'Global fetch restored after synchronous Godot calls');
  return result;
}

const payloadPaths = () => paths.filter(path => /\.(?:pck|wasm)$/.test(path));
async function has(page, file, cacheName = file.endsWith('.wasm') ? 'seyble-play-engines-v1' : 'seyble-play-game-packs-v1') {
  return page.evaluate(async ({origin, file, cacheName}) => !!await (await caches.open(cacheName)).match(origin + '/play/' + file), {origin, file, cacheName});
}
async function cached(page) {
  await page.waitForFunction(async files => {
    for (const file of files) {
      const name = file.endsWith('.wasm') ? 'seyble-play-engines-v1' : 'seyble-play-game-packs-v1';
      if (!await (await caches.open(name)).match(new URL(file, location.href))) return false;
    }
    return true;
  }, [variant.boot.mainPack, variant.config.executable + '.wasm'], {timeout: 5000});
}
async function seed(page, file, bytes, size = bytes.length, type = 'application/wasm') {
  await page.goto(origin + '/seed');
  await page.evaluate(async ({origin, file, bytes, size, type}) => {
    const name = file.endsWith('.wasm') ? 'seyble-play-engines-v1' : 'seyble-play-game-packs-v1';
    await (await caches.open(name)).put(origin + '/play/' + file,
      new Response(new Uint8Array(bytes), {headers: {'Content-Length': String(size), 'Content-Type': type}}));
  }, {origin, file, bytes: [...bytes], size, type});
}

try {
  await test('cold requests each payload once; warm requests neither', async page => {
    configure(); await boot(page); assert.equal(payloadPaths().length, 2); await cached(page);
    const warm = await boot(page); assert.deepEqual(payloadPaths(), []);
    assert.deepEqual(Object.values(warm.metrics.assets).map(asset => asset.source), ['cache', 'cache']);
  });
  await test('game-only update reuses runtime; engine update downloads only engine', async page => {
    configure(); await boot(page); await cached(page);
    configure({revision: 'b'.repeat(12), pack: packB});
    await boot(page); assert.deepEqual(payloadPaths(), ['/play/' + variant.boot.mainPack]); await cached(page);
    configure({revision: 'b'.repeat(12), pack: packB, runtime: '2'.repeat(64), engine: engineB});
    await boot(page); assert.deepEqual(payloadPaths(), ['/play/' + variant.config.executable + '.wasm']); await cached(page);
  });
  for (const shape of ['url', 'request']) await test(`${shape} fetch arguments consume prestarted transfers once`, async page => {
    configure({requestShape: shape}); await boot(page); assert.equal(payloadPaths().length, 2); await cached(page);
  });
  await test('denied CacheStorage degrades to network', async (page, context) => {
    configure(); await context.addInitScript(() => {
      CacheStorage.prototype.open = () => Promise.reject(new DOMException('blocked', 'SecurityError'));
    });
    await boot(page); assert.equal(payloadPaths().length, 2);
  });
  await test('quota errors do not fail startup or create cache hits', async (page, context) => {
    configure(); await context.addInitScript(() => {
      Cache.prototype.put = () => Promise.reject(new DOMException('full', 'QuotaExceededError'));
    });
    await boot(page); assert.equal(payloadPaths().length, 2);
    await boot(page); assert.equal(payloadPaths().length, 2);
  });
  for (const fault of ['short', 'oversized', 'http']) await test(`${fault} response is never cached as valid`, async page => {
    configure({fault}); await boot(page, false);
    // An observed rejection drains the clone branch. A following cache read must miss.
    await page.waitForTimeout(100);
    assert.equal(await has(page, variant.config.executable + '.wasm'), false);
    configure(); await boot(page); assert.ok(payloadPaths().some(path => path.endsWith('.wasm'))); await cached(page);
  });
  for (const fault of ['html', 'redirect']) await test(`${fault} response never enters runtime cache`, async page => {
    configure({fault}); await boot(page); await page.waitForTimeout(100);
    assert.equal(await has(page, variant.config.executable + '.wasm'), false);
  });
  await test('verified legacy runtime migrates without a runtime transfer', async page => {
    configure(); await seed(page, 'index.123456789abc.wasm', engineA);
    const result = await boot(page);
    assert.deepEqual(payloadPaths(), ['/play/' + variant.boot.mainPack]);
    assert.equal(result.metrics.assets[variant.config.executable + '.wasm'].source, 'legacy-cache');
    await cached(page);
  });
  await test('same-size wrong legacy runtime cannot migrate', async page => {
    configure(); await seed(page, 'index.123456789abc.wasm', engineB);
    const result = await boot(page);
    assert.equal(payloadPaths().length, 2);
    assert.equal(result.metrics.assets[variant.config.executable + '.wasm'].source, 'fetch'); await cached(page);
  });
  await test('legacy response with forged length and short body cannot migrate', async page => {
    configure(); await seed(page, 'index.123456789abc.wasm', engineA.subarray(1), engineA.length);
    await boot(page); assert.equal(payloadPaths().length, 2); await cached(page);
  });
  await test('failed cached startup evicts corrupt canonical entry for retry', async page => {
    configure(); const runtime = variant.config.executable + '.wasm';
    await seed(page, runtime, engineA.subarray(1), engineA.length);
    await boot(page, false); await page.waitForTimeout(100);
    assert.equal(await has(page, runtime), false);
    await boot(page); assert.ok(payloadPaths().some(path => path.endsWith('.wasm'))); await cached(page);
  });
  await test('three runtime versions retain current plus one previous', async page => {
    for (const id of ['1', '2', '3']) {
      configure({runtime: id.repeat(64)}); await boot(page); await cached(page);
    }
    await page.waitForFunction(async () => (await (await caches.open('seyble-play-engines-v1')).keys()).length === 2);
    assert.equal(await has(page, variant.config.executable + '.wasm'), true);
  });
} finally {
  await browser.close(); await new Promise(done => server.close(done));
}
console.log(JSON.stringify({suite: 'real Chromium cache regressions with byte-validating fake Engine',
  passed, failed: results.length - passed, results}, null, 2));
if (results.length !== passed) process.exitCode = 1;
