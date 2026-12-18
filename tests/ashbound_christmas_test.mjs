/** Local Ashbound page and real DOM events. Route every request, including auth and Stripe, in memory. */
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { test, before, after } from "node:test";

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
let browser;
before(async () => {
  browser = await chromium.launch({headless: true, executablePath: process.env.CHROME_BIN});
});
after(async () => { if (browser) await browser.close(); });

const root = fileURLToPath(new URL("../", import.meta.url));
const renewal = Math.floor(Date.now() / 1000) + 90 * 86400;
const eligible = {member: false, christmas_intro: {available: true, renewal_at: renewal}};
const signed = {access_token: "fixture", expires_at: renewal, email: "test@example.invalid"};

async function fixture(t, {session = signed, status = eligible, width = 390, fallback = false} = {}) {
  const page = await browser.newPage({viewport: {width, height: 844}, serviceWorkers: "block"});
  page.setDefaultTimeout(4000);
  t.after(() => page.close());
  const calls = [], errors = [];
  page.on("pageerror", error => errors.push(error.message));
  const mock = {page, calls, status, poll: 0, result: "checkout_closed"};
  await page.addInitScript(data => {
    if (data) sessionStorage.setItem("seyble_session", JSON.stringify(data));
  }, session);
  await page.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    const json = (data, code = 200) => route.fulfill({status: code, json: data, headers: {"access-control-allow-origin": "*"}});
    if (url.pathname === "/functions/v1/create-checkout") {
      const body = req.postDataJSON();
      if (body.action === "status") {
        mock.poll++;
        if (req.headers()["x-seyble-return"] !== "ashbound") return json({ok:true, member:false});
        return mock.status ? json({ok: true, ...mock.status}) : json({}, 503);
      }
      calls.push(body);
      if (mock.wait) await mock.wait;
      if (mock.result === "network") return route.abort();
      if (mock.result === "success") return json({url: "https://checkout.stripe.com/fixture"});
      if (mock.result === "portal") return json({url: "https://billing.stripe.com/fixture"});
      return json({error: mock.result}, mock.result === "sign_in_required" ? 401 : 409);
    }
    if (url.pathname === "/auth/v1/otp") return json({});
    if (url.pathname === "/auth/v1/verify") return json({...signed, expires_in: 3600});
    if (url.hostname.endsWith(".stripe.com")) return route.fulfill({body: "Mock Stripe"});
    if (url.hostname !== "seyble.test") return route.abort();
    if (fallback && url.pathname.startsWith("/assets/")) return route.abort();
    if (url.pathname === "/js/funnel.js") return route.fulfill({body: "", contentType: "text/javascript"});
    const path = url.pathname === "/ashbound/" ? "ashbound/index.html" : url.pathname.slice(1);
    const base = path.startsWith("assets/ashbound/") && process.env.ASHBOUND_ASSETS_ROOT || root;
    const file = resolve(base, path);
    return existsSync(file) ? route.fulfill({path: file}) : route.abort();
  });
  await page.goto("https://seyble.test/ashbound/");
  if (session?.expires_at * 1000 > Date.now() + 60000) {
    await page.waitForFunction(() => document.body.classList.contains("signed-in"));
  }
  assert.deepEqual(errors, []);
  return mock;
}

async function accept(page) {
  await page.check("#ash-renew");
  await page.click("#ash-christmas-join");
}

test("Christmas is hidden without current eligibility", async t => {
  for (const opts of [
    {session: null}, {session: {...signed, expires_at: 1}}, {status: null},
    {status: {}}, {status: {...eligible, member: true}}, {status: {...eligible, ok: false}},
    {status: {christmas_intro: {available: false, renewal_at: renewal}}},
    {status: {christmas_intro: {available: true, renewal_at: 1}}},
    {status: {christmas_intro: {available: true, renewal_at: renewal * 1000}}}
  ]) {
    const {page, calls} = await fixture(t, opts);
    assert.equal(await page.isVisible("#ash-christmas"), false);
    await page.dispatchEvent("#ash-christmas", "submit");
    assert.equal(calls.length, 0);
    await page.close();
  }
});

test("the form starts unchecked and shows the exact renewal, benefits and billing options", async t => {
  const {page, calls} = await fixture(t);
  assert.equal(await page.isChecked("#ash-renew"), false);
  assert.equal(await page.isDisabled("#ash-christmas-join"), true);
  assert.equal(await page.getAttribute("#ash-renew-date", "datetime"), new Date(renewal * 1000).toISOString());
  const text = await page.innerText("#ash-christmas");
  for (const term of ["$5 USD total","500 Aether each month","$4.99 USD per month","until I cancel","7 days"]) {
    assert.ok(text.includes(term), term);
  }
  await page.dispatchEvent("#ash-christmas", "submit");
  assert.equal(calls.length, 0);
  await page.click("#ash-signout");
  assert.equal(await page.isVisible("#ash-christmas"), false);
});

for (const fallback of [false, true]) {
  test("Ashbound checkout fits the viewport " + (fallback ? "without images or web fonts" : "with local assets"), async t => {
    const {page} = await fixture(t, {fallback});
    await page.evaluate(() => document.fonts.ready);
    for (const width of [320, 390, 844, 1440]) {
      await page.setViewportSize({width, height: 844});
      const overflow = await page.evaluate(() =>
        Array.from(document.querySelectorAll(".hero, .hero *")).filter(el => {
          const box = el.getBoundingClientRect();
          return box.width && (box.left < -1 || box.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1);
        }).map(el => [el.id || el.className || el.tagName, el.clientWidth, el.scrollWidth, el.getBoundingClientRect().left]));
      assert.deepEqual(overflow, [], JSON.stringify({width, overflow}));
      if (process.env.ASHBOUND_SHOTS) {
        const file = (fallback ? "fallback-" : "ashbound-") + width + ".png";
        await page.locator("#ash-christmas").screenshot({path: resolve(process.env.ASHBOUND_SHOTS, file), animations: "disabled"});
      }
    }
  });
}

test("the offer requires explicit consent, prevents racing clicks, and uses a distinct idempotency key", async t => {
  const f = await fixture(t);
  const {page, calls} = f;
  let release;
  f.wait = new Promise(r => { release = r; });
  await accept(page);
  await page.dispatchEvent("#ash-christmas", "submit");
  await page.dispatchEvent("#ash-join","click");
  await page.dispatchEvent("#ash-starter","click");
  assert.equal(await page.isDisabled("#ash-join"), true);
  release();
  await page.waitForSelector("#ash-join:enabled");
  assert.equal(calls.length,1);
  assert.deepEqual(calls[0], {product_id:"ashbound_monthly", request_id:calls[0].request_id,
    offer:"christmas_3m", renewal_at:renewal, renewal_opt_in:true});
  await page.click("#ash-christmas-join");
  await page.waitForSelector("#ash-join:enabled");
  assert.equal(calls[1].request_id, calls[0].request_id);
  await page.click("#ash-join");
  await page.waitForSelector("#ash-join:enabled");
  assert.deepEqual(calls[2], {product_id:"ashbound_monthly", request_id:calls[2].request_id});
  assert.notEqual(calls[2].request_id, calls[0].request_id);
  f.result = "success";
  await page.click("#ash-starter");
  await page.waitForURL("https://checkout.stripe.com/fixture");
  assert.deepEqual(calls[3], {product_id:"ember_starter_pack", request_id:calls[3].request_id});
});

test("changed or withdrawn terms clear consent and never buy the regular plan instead", async t => {
  const f = await fixture(t);
  const {page,calls} = f;
  f.result = "offer_changed";
  f.status = {christmas_intro: {available: true, renewal_at: renewal+86400}};
  await accept(page);
  await page.waitForSelector("#ash-join:enabled");
  assert.equal(await page.isChecked("#ash-renew"), false);
  assert.equal(await page.getAttribute("#ash-renew-date","datetime"), new Date((renewal+86400)*1000).toISOString());
  assert.equal(calls.length,1);
  f.result = "offer_unavailable";
  f.status = {};
  await accept(page);
  await page.waitForSelector("#ash-join:enabled");
  assert.equal(await page.isVisible("#ash-christmas"), false);
  assert.equal(calls.length,2);
  assert.equal(f.poll,3);
});

async function signIn(page) {
  await page.waitForSelector("#ash-signin[open]");
  await page.fill("#ash-email",signed.email);
  await page.click("#ash-step-email button");
  await page.fill("#ash-code","123456");
  await page.click("#ash-step-code button[type=submit]");
  await page.waitForSelector("#ash-christmas:visible");
}

test("a newly eligible player chooses after sign-in and can open the intro checkout", async t => {
  const f = await fixture(t, {session: null});
  f.result = "success";
  await f.page.click("#ash-join");
  await signIn(f.page);
  assert.equal(f.calls.length,0);
  assert.equal(await f.page.isChecked("#ash-renew"),false);
  await accept(f.page);
  await f.page.waitForURL("https://checkout.stripe.com/fixture");
  assert.equal(f.calls.length,1);
  assert.equal(f.calls[0].offer,"christmas_3m");
});

test("an expired account cannot carry consent into a second sign-in", async t => {
  const f = await fixture(t);
  f.result = "sign_in_required";
  await accept(f.page);
  await signIn(f.page);
  assert.equal(await f.page.isChecked("#ash-renew"),false);
  assert.equal(f.calls.length,1);
});

test("a member can still open the billing portal", async t => {
  const f = await fixture(t, {status:{member:true, has_billing:true}});
  f.result = "portal";
  await f.page.click("#ash-manage");
  await f.page.waitForURL("https://billing.stripe.com/fixture");
  assert.deepEqual(f.calls,[{action:"portal"}]);
});
