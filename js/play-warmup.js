// Warm only a small, immutable loader after deliberate Play intent. Never run it.
(() => {
  const MAX_MANIFEST_BYTES = 32 * 1024;
  const MAX_LOADER_BYTES = 256 * 1024;
  const state = window.__seybleWarmup = {state: 'idle', bytes: 0, requests: []};
  const playBase = new URL('/play/', location.href);
  let loaded = document.readyState === 'complete';
  let activeLink = null;
  let timer = 0;
  let attempted = false;
  let controller = null;

  function eligible() {
    if (document.visibilityState !== 'visible' || navigator.onLine === false) return false;
    if (!window.crypto || !window.crypto.subtle || !window.AbortController) return false;
    const connection = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
    return !(connection && (connection.saveData ||
      ['slow-2g', '2g', '3g'].includes(connection.effectiveType) || connection.type === 'cellular' ||
      (connection.downlink > 0 && connection.downlink < 2)));
  }

  async function readBounded(response, limit) {
    if (!response.ok || response.redirected || new URL(response.url).origin !== location.origin ||
        !response.body || !response.body.getReader) throw new Error('Unavailable warmup resource.');
    const length = Number(response.headers.get('Content-Length'));
    if (length > limit) throw new Error('Warmup resource exceeds budget.');
    const reader = response.body.getReader();
    const chunks = [];
    let total = 0;
    try {
      for (;;) {
        const chunk = await reader.read();
        if (chunk.done) break;
        total += chunk.value.byteLength;
        state.bytes += chunk.value.byteLength;
        if (total > limit) throw new Error('Warmup resource exceeds budget.');
        chunks.push(chunk.value);
      }
    } finally {
      reader.releaseLock();
    }
    const bytes = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return bytes;
  }

  async function warm() {
    if (attempted || !eligible()) return;
    attempted = true;
    state.state = 'loading';
    controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const manifestURL = new URL('startup.json', playBase).href;
      state.requests.push(manifestURL);
      const manifestBytes = await readBounded(await fetch(manifestURL, {
        cache: 'no-cache', credentials: 'same-origin', redirect: 'error', priority: 'low', signal: controller.signal,
      }), MAX_MANIFEST_BYTES);
      const manifest = JSON.parse(new TextDecoder().decode(manifestBytes));
      if (manifest.schema !== 1 || !/^engine\.[a-f0-9]{64}$/.test(manifest.runtime) ||
          !/^[a-f0-9]{7,40}$/.test(manifest.gameRevision) ||
          manifest.mainPack !== 'index.' + manifest.gameRevision + '.pck') throw new Error('Invalid startup manifest.');
      const name = manifest.runtime + '.js';
      const spec = manifest.assets && Object.prototype.hasOwnProperty.call(manifest.assets, name) && manifest.assets[name];
      if (!spec || spec.kind !== 'engine' || !Number.isSafeInteger(spec.bytes) ||
          spec.bytes <= 0 || spec.bytes > MAX_LOADER_BYTES || !/^[a-f0-9]{64}$/.test(spec.sha256)) {
        throw new Error('Invalid loader metadata.');
      }
      if (!eligible()) throw new Error('Warmup no longer appropriate.');
      const loaderURL = new URL(name, playBase).href;
      state.requests.push(loaderURL);
      const bytes = await readBounded(await fetch(loaderURL, {
        cache: 'force-cache', credentials: 'same-origin', mode: 'same-origin', redirect: 'error',
        priority: 'low', signal: controller.signal,
      }), spec.bytes);
      if (bytes.byteLength !== spec.bytes) throw new Error('Incomplete loader warmup.');
      // Fetch integrity buffers the entire body before resolving; hash only after
      // our streaming byte limit so a bad response cannot bypass the warmup cap.
      const digest = await crypto.subtle.digest('SHA-256', bytes);
      const hex = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
      if (hex !== spec.sha256) throw new Error('Loader digest mismatch.');
      state.state = 'complete';
    } catch (_) {
      // A cancelled or unavailable warmup must never affect normal Play navigation.
      state.state = 'failed';
      controller.abort();
    } finally {
      clearTimeout(timeout);
      controller = null;
    }
  }

  function schedule(link) {
    clearTimeout(timer);
    activeLink = link;
    if (attempted) return;
    if (!loaded) { state.state = 'waiting'; return; }
    if (!eligible()) { state.state = 'skipped'; return; }
    state.state = 'waiting';
    timer = setTimeout(() => { if (activeLink === link) warm(); }, 200);
  }

  function cancel(link) {
    if (activeLink !== link) return;
    activeLink = null;
    clearTimeout(timer);
    if (!attempted) state.state = 'idle';
  }

  for (const link of document.querySelectorAll('a[href]')) {
    const url = new URL(link.href, location.href);
    if (url.origin !== playBase.origin || !/^\/play\/?$/.test(url.pathname) || link.hasAttribute('download')) continue;
    link.addEventListener('pointerenter', event => { if (event.pointerType === 'mouse') schedule(link); });
    link.addEventListener('pointerleave', () => { if (!link.contains(document.activeElement)) cancel(link); });
    link.addEventListener('focusin', () => schedule(link));
    link.addEventListener('focusout', () => cancel(link));
  }

  window.addEventListener('load', () => {
    loaded = true;
    if (activeLink) schedule(activeLink);
  }, {once: true});
  const abort = () => {
    clearTimeout(timer);
    activeLink = null;
    if (controller) controller.abort();
  };
  window.addEventListener('pagehide', abort);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState !== 'visible') abort(); });
})();
