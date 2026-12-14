const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const script = fs.readFileSync(require("node:path").join(__dirname,"../js/funnel.js"),"utf8");

function visit({url="https://seyble.com/", storage=new Map(), privacy={}, referrer="", beacon=true}={}) {
  const clicks = {}, timers = [], sent = [];
  const window = {addEventListener() {}};
  const navigator = {...privacy, sendBeacon(endpoint,body) { sent.push({endpoint,body,method:"beacon"});return beacon; }};
  const ctx = {window,navigator,URL,URLSearchParams,crypto:require("node:crypto").webcrypto,Blob,
    location:new URL(url),document:{referrer,addEventListener(k,fn){clicks[k]=fn;}},
    sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    setTimeout(fn){timers.push(fn);return timers.length;},
    fetch(endpoint,options) { sent.push({endpoint,...options,method:"fetch"});return Promise.resolve({ok:true,json:async()=>({ok:true})}); }};
  vm.runInNewContext(script,ctx);
  return {f:window.seyFunnel,storage,sent,timers,click(place=".hero"){
    const anchor={href:"https://seyble.com/play/",closest:s=>s===place};
    clicks.click?.({type:"click",button:0,target:{closest:()=>anchor}});
    return anchor.href;
  }};
}

test("DNT and GPC each disable all storage, URL decoration, and network",()=>{
  for(const privacy of [{doNotTrack:"1"},{globalPrivacyControl:true}]) {
    const v=visit({privacy});
    v.f.event("load_complete",{});v.f.game([{event:"first_move"}]);v.click();
    assert.equal(v.f.off,true);assert.equal(v.storage.size,0);assert.equal(v.sent.length,0);assert.equal(v.timers.length,0);
  }
});
test("Play flushes both steps as plain text and carries first-touch campaign tags",async()=>{
  const v=visit({url:"https://seyble.com/?utm_source=youtube&utm_medium=video&utm_campaign=waking-dark&utm_content=trailer"});
  const next=new URL(v.click());
  assert.equal(next.searchParams.get("sfid"),v.f.sid);
  assert.equal(next.searchParams.get("utm_content"),"trailer");assert.equal(next.searchParams.get("sfplace"),"hero");
  assert.equal(v.sent[0].body.type,"text/plain");
  const rows=JSON.parse(await v.sent[0].body.text());
  assert.deepEqual(rows.map(r=>r.event),["page_view","play_clicked"]);assert.equal(rows[1].props.placement,"hero");
  const again=visit({url:next.href+"&utm_source=other",storage:v.storage});
  assert.equal(again.f.utm_source,"youtube");
});
test("fallback uses a keepalive string POST without custom headers",()=>{
  const v=visit({beacon:false});v.click("footer");
  const req=v.sent.find(x=>x.method==="fetch");
  assert.equal(req.keepalive,true);assert.equal(req.headers,undefined);assert.equal(typeof req.body,"string");
  assert.equal(JSON.parse(req.body)[1].props.placement,"footer");
});
test("load precedes game events, retries and repeated events retain one record",()=>{
  const v=visit();const game=visit({url:v.click(),storage:v.storage});
  game.f.event("download_start",{});game.f.game([{event:"title_ready"},{event:"entered_world"}]);
  game.f.event("load_complete",{});game.f.game([{event:"title_ready"},{event:"first_input"},{event:"first_move"}]);
  assert.deepEqual(JSON.parse(game.storage.get("seyble_funnel_v2")).pending.map(x=>x.event),
    ["page_view","play_clicked","download_start","load_complete","title_ready","entered_world","first_input","first_move"]);
});
test("referrers disclose only a channel; malformed tags and URL paths are discarded",()=>{
  for(const [referrer,channel] of [["https://sub.twitch.tv/private?email=secret","twitch"],["https://other.invalid/private","referral"],["","direct"]]){
    const v=visit({url:"https://seyble.com/unknown/person?utm_campaign=a%40b.com",referrer});
    const stored=v.storage.get("seyble_funnel_v2");
    assert.equal(v.f.utm_source,channel);assert.equal(v.f.utm_campaign,undefined);
    assert.doesNotMatch(stored,/secret|private|other\.invalid|person|@/);
  }
});
