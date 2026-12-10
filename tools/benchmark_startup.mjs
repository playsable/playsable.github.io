#!/usr/bin/env node
/**
 * Real Chromium benchmark for exported Seyble launchers. No production writes.
 * npm install --no-save playwright && npx playwright install chromium
 * node tools/benchmark_startup.mjs --baseline ../baseline --candidate . \
 *   --runs 3 --mbps 20 --latency 40 --output startup-benchmark.json
 *
 * The update case changes revision URLs while serving the same game bytes. It
 * measures game-only update transfer behavior, not a future game's CPU cost.
 */
import {createServer} from 'node:http';
import {readFile, writeFile, stat} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {resolve, relative, extname, sep} from 'node:path';
import {gzipSync} from 'node:zlib';
import {performance} from 'node:perf_hooks';
import os from 'node:os';

function options(argv) {
  const out = {runs: 3, mbps: 20, latency: 40, timeout: 180000};
  for (let i = 0; i < argv.length; i++) {
    const key = argv[i].replace(/^--/, '');
    if (!['baseline', 'candidate', 'runs', 'mbps', 'latency', 'timeout', 'output'].includes(key)) {
      throw new Error(`Unknown option: ${argv[i]}`);
    }
    if (argv[i + 1] === undefined) throw new Error(`Missing value: ${argv[i]}`);
    out[key] = ['runs', 'mbps', 'latency', 'timeout'].includes(key) ? Number(argv[++i]) : argv[++i];
  }
  if (!out.baseline || !out.candidate || !out.output) {
    throw new Error('Required: --baseline <directory> --candidate <directory> --output <json>');
  }
  if (!Number.isInteger(out.runs) || out.runs < 1 || out.runs > 20 || out.mbps <= 0 || out.latency < 0) {
    throw new Error('Use 1–20 runs, positive Mbps, and nonnegative latency.');
  }
  return out;
}

const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8', '.wasm': 'application/wasm',
  '.pck': 'application/octet-stream', '.json': 'application/json',
  '.css': 'text/css', '.png': 'image/png', '.webp': 'image/webp',
  '.ttf': 'font/ttf', '.woff2': 'font/woff2', '.ogg': 'audio/ogg',
};

async function localServer() {
  let variant;
  let requests = [];
  const compressed = new Map();
  const server = createServer(async (req, res) => {
    try {
      const url = new URL(req.url, 'http://localhost');
      const requested = decodeURIComponent(url.pathname);
      const mapped = variant.to ? requested.replaceAll(variant.to, variant.from) : requested;
      const filename = resolve(variant.root, '.' + (mapped.endsWith('/') ? mapped + 'index.html' : mapped));
      const rel = relative(variant.root, filename);
      if (rel.startsWith('..' + sep) || rel === '..' || rel.startsWith(sep)) {
        res.writeHead(403).end(); return;
      }
      const info = await stat(filename);
      if (!info.isFile()) { res.writeHead(404).end(); return; }
      const key = `${filename}:${info.mtimeMs}:${variant.to || ''}`;
      let bytes = compressed.get(key);
      if (!bytes) {
        let decoded = await readFile(filename);
        if (variant.to && /\.(?:html|json)$/.test(filename)) {
          decoded = Buffer.from(decoded.toString('utf8').replaceAll(variant.from, variant.to));
        }
        bytes = {decoded, gzip: gzipSync(decoded, {level: 6})};
        compressed.set(key, bytes);
      }
      const useGzip = /\bgzip\b/.test(req.headers['accept-encoding'] || '');
      const body = useGzip ? bytes.gzip : bytes.decoded;
      const immutable = /\.(?:[a-f0-9]{7,64})\./.test(requested);
      res.writeHead(200, {
        'Content-Type': MIME[extname(filename)] || 'application/octet-stream',
        'Content-Length': String(body.length),
        'Cache-Control': immutable ? 'public,max-age=31536000,immutable' : 'no-store',
        'Vary': 'Accept-Encoding',
        ...(useGzip ? {'Content-Encoding': 'gzip'} : {}),
      });
      const record = {path: requested, decodedBytes: bytes.decoded.length,
        encodedBytes: body.length, complete: false};
      requests.push(record);
      res.on('finish', () => { record.complete = true; });
      res.end(body);
    } catch (error) {
      const status = error.code === 'ENOENT' ? 404 : 500;
      requests.push({path: req.url, status, error: String(error.message)});
      res.writeHead(status, {'Content-Type': 'text/plain'}).end(status === 404 ? 'Not found' : 'Local benchmark error');
    }
  });
  await new Promise(resolveListen => server.listen(0, '127.0.0.1', resolveListen));
  return {
    origin: `http://127.0.0.1:${server.address().port}`,
    setVariant(value) { variant = value; requests = []; },
    resetRequests() { requests = []; },
    requests() { return structuredClone(requests); },
    close() { return new Promise(done => server.close(done)); },
  };
}

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const half = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2;
}

const args = options(process.argv.slice(2));
const roots = {baseline: resolve(args.baseline), candidate: resolve(args.candidate)};
const manifests = {};
for (const [label, root] of Object.entries(roots)) {
  manifests[label] = JSON.parse(await readFile(resolve(root, 'play/version.json'), 'utf8'));
  for (const kind of ['wasm', 'pck', 'js']) {
    if (!existsSync(resolve(root, 'play', manifests[label][kind]))) throw new Error(`${label}: missing ${kind} artifact`);
  }
}
let chromium;
try { ({chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')); }
catch (error) { throw new Error('Install playwright or set PLAYWRIGHT_MODULE to its absolute index.mjs path.', {cause: error}); }
const launch = {headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage',
  '--enable-unsafe-swiftshader', '--use-angle=swiftshader']};
if (process.env.CHROME_BIN) launch.executablePath = process.env.CHROME_BIN;
const server = await localServer();
const browser = await chromium.launch(launch);
const report = {
  schema: 1, date: new Date().toISOString(),
  endpoint: 'Existing game seyble-title-presented performance mark; engine-ready is reported separately; not world ready',
  updateMethod: 'Simulated new game revision URLs using unchanged real exported bytes; candidate engine identity unchanged',
  profile: {downloadMbps: args.mbps, uploadMbps: 10, latencyMs: args.latency,
    gzipLevel: 6, runs: args.runs, cpu: os.cpus()[0]?.model,
    logicalCPUs: os.cpus().length, browser: await browser.version(), renderer: 'headless SwiftShader'},
  caveats: ['Local gzip server and simulated CDP network; not production CDN or a player device',
    'Warm uses the same browser context after waiting for CacheStorage writes',
    'External HTTPS and WSS requests are blocked; no login, multiplayer entry, or production writes',
    'Immutable local file caching is enabled; launcher HTML and version JSON use no-store',
    'Each repetition has a new context; the same browser process may retain compilation caches'],
  manifests, samples: [],
};

try {
  for (let run = 0; run < args.runs; run++) {
    // Alternate the order to reduce a systematic first-variant compilation bias.
    const labels = run % 2 ? ['candidate', 'baseline'] : ['baseline', 'candidate'];
    for (const label of labels) {
      const context = await browser.newContext({viewport: {width: 1280, height: 720}, serviceWorkers: 'block'});
      const page = await context.newPage();
      const session = await context.newCDPSession(page);
      await session.send('Network.enable');
      await session.send('Network.setBlockedURLs', {urls: ['https://*', 'wss://*']});
      await session.send('Network.emulateNetworkConditions', {offline: false, latency: args.latency,
        downloadThroughput: args.mbps * 1000000 / 8, uploadThroughput: 10000000 / 8});
      await page.addInitScript(() => {
        const observer = new MutationObserver(records => {
          for (const record of records) {
            if ([...record.removedNodes].some(node => node.id === 'status')) {
              window.__benchEngineReady = performance.now(); observer.disconnect(); return;
            }
          }
        });
        observer.observe(document, {subtree: true, childList: true});
      });
      for (const scenario of ['cold', 'cached', 'post-update']) {
        const revision = manifests[label].sha;
        server.setVariant({root: roots[label], from: revision,
          to: scenario === 'post-update' ? 'f00000000001' : null});
        const errors = [], consoleErrors = [], loading = new Map();
        const onError = error => errors.push(String(error));
        const onConsole = message => { if (message.type() === 'error' && consoleErrors.length < 30) consoleErrors.push(message.text()); };
        const onRequest = event => loading.set(event.requestId, {url: event.request.url});
        const onFinished = event => Object.assign(loading.get(event.requestId) || {}, {encodedDataLength: event.encodedDataLength});
        page.on('pageerror', onError); page.on('console', onConsole);
        session.on('Network.requestWillBeSent', onRequest); session.on('Network.loadingFinished', onFinished);
        const started = performance.now();
        let timeout = null;
        try {
          await page.goto(server.origin + '/play/', {waitUntil: 'domcontentloaded', timeout: args.timeout});
          await page.waitForFunction(() => typeof window.__benchEngineReady === 'number', null, {timeout: args.timeout});
          await page.waitForFunction(() => performance.getEntriesByName('seyble-title-presented').length > 0, null, {timeout: args.timeout});
        } catch (error) { timeout = String(error.message); }
        const details = await page.evaluate(() => ({
          engineReadyMs: window.__benchEngineReady ?? null,
          titlePresentedMs: performance.getEntriesByName('seyble-title-presented')[0]?.startTime ?? null,
          startup: window.__seybleStartup || null,
          resourceTiming: performance.getEntriesByType('resource').map(row => ({
            name: row.name, transferSize: row.transferSize, encodedBodySize: row.encodedBodySize,
            decodedBodySize: row.decodedBodySize, startTime: row.startTime, duration: row.duration})),
          statusNotice: document.getElementById('status-notice')?.textContent || '',
        })).catch(error => ({evaluateError: String(error)}));
        const row = {label, scenario, run: run + 1, ...details, wallMs: performance.now() - started,
          timeout, errors, consoleErrors, requests: server.requests(), cdp: [...loading.values()]};
        row.payloadEncodedBytes = row.requests.filter(r => /\.(?:wasm|pck)$/.test(r.path) && r.complete)
          .reduce((n, r) => n + r.encodedBytes, 0);
        row.payloadRequests = row.requests.filter(r => /\.(?:wasm|pck)$/.test(r.path)).map(r => r.path);
        report.samples.push(row);
        await writeFile(resolve(args.output), JSON.stringify(report, null, 2) + '\n');
        console.log(JSON.stringify({label, scenario, run: run + 1,
          engineReadyMs: row.engineReadyMs, titlePresentedMs: row.titlePresentedMs, payloadEncodedBytes: row.payloadEncodedBytes,
          payloadRequests: row.payloadRequests, timeout: row.timeout}));
        page.off('pageerror', onError); page.off('console', onConsole);
        session.off('Network.requestWillBeSent', onRequest); session.off('Network.loadingFinished', onFinished);
        if (timeout) throw new Error(`${label} ${scenario} did not reach engine-ready; inspect ${args.output}`);
        // Cache puts are deliberately off the boot critical path. Wait before a warm navigation.
        await page.waitForFunction(async () => {
          const config = typeof GODOT_CONFIG === 'object' ? GODOT_CONFIG : null;
          const pack = typeof SEYBLE_BOOT === 'object' ? SEYBLE_BOOT.mainPack : null;
          if (!config || !pack || !window.caches) return true;
          const files = [pack, config.executable + '.wasm'];
          const cachesToCheck = await caches.keys();
          for (const file of files) {
            let found = false;
            for (const name of cachesToCheck) if (await (await caches.open(name)).match(new URL(file, location.href))) { found = true; break; }
            if (!found) return false;
          }
          return true;
        }, null, {timeout: 15000});
        await page.goto('about:blank');
      }
      await context.close();
    }
  }
  report.medians = [];
  for (const label of ['baseline', 'candidate']) for (const scenario of ['cold', 'cached', 'post-update']) {
    const rows = report.samples.filter(r => r.label === label && r.scenario === scenario);
    report.medians.push({label, scenario, engineReadyMs: median(rows.map(r => r.engineReadyMs)),
      titlePresentedMs: median(rows.map(r => r.titlePresentedMs)),
      payloadEncodedBytes: median(rows.map(r => r.payloadEncodedBytes)), runs: rows.length});
  }
} finally {
  await writeFile(resolve(args.output), JSON.stringify(report, null, 2) + '\n');
  await browser.close(); await server.close();
}
