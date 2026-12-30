/* Anonymous first-touch attribution for Seyble's own site and browser game. */
(function () {
  "use strict";
  if (window.seyFunnel) return;
  const optedOut = () => navigator.globalPrivacyControl === true ||
    [navigator.doNotTrack, window.doNotTrack, navigator.msDoNotTrack].some(v => v === "1" || v === "yes");
  if (optedOut()) {
    window.seyFunnel = {off: true, event() {}, game() {}};
    return;
  }
  const endpoint = "https://cbabwpvvwerumifvbema.supabase.co/rest/v1/rpc/sable_funnel_beacon?apikey=sb_publishable_m7B1dfuXOznfW40swEe-xg_Q6Zqc643";
  const key = "seyble_funnel_v2";
  const query = new URLSearchParams(location.search);
  const validId = s => /^[a-f0-9]{24}$/.test(s || "");
  const tag = s => /^[a-z0-9][a-z0-9_-]{0,39}$/.test(s || "") ? s : "";
  const channels = { "youtube.com":"youtube", "youtu.be":"youtube", "twitch.tv":"twitch",
    "itch.io":"itch", "discord.com":"discord", "discord.gg":"discord", "reddit.com":"reddit",
    "tiktok.com":"tiktok", "instagram.com":"instagram", "x.com":"x", "google.com":"google",
    "bing.com":"bing", "facebook.com":"facebook", "bsky.app":"bluesky" };
  function referral() {
    try {
      const url = new URL(document.referrer);
      if (url.origin === location.origin) return "direct";
      for (const [domain, name] of Object.entries(channels))
        if (url.hostname === domain || url.hostname.endsWith("." + domain)) return name;
      return "referral";
    } catch (_) { return "direct"; }
  }
  let state;
  try { state = JSON.parse(sessionStorage.getItem(key)); } catch (_) {}
  const incoming = query.get("sfid");
  if (!state || !validId(state.sid) || (validId(incoming) && incoming !== state.sid)) {
    const bytes = new Uint8Array(12);
    crypto.getRandomValues(bytes);
    state = {sid:validId(incoming) ? incoming : Array.from(bytes, b => b.toString(16).padStart(2,"0")).join(""),
      tags:{}, seen:{}, pending:[]};
    for (const k of ["utm_source","utm_medium","utm_campaign","utm_content"]) {
      const value = tag((query.get(k) || "").toLowerCase());
      if (value) state.tags[k] = value;
    }
    if (!state.tags.utm_source) state.tags.utm_source = referral();
    if (validId(incoming) && ["footer","navigation","hero","final","free","downloads","faq","body"].includes(query.get("sfplace")))
      state.placement = query.get("sfplace");
  }
  function save() { try { sessionStorage.setItem(key, JSON.stringify(state)); } catch (_) {} }
  const isPlay = url => url.origin === location.origin && /^\/play\/?$/.test(url.pathname);
  const playPage = isPlay(location);
  const page = playPage ? "play" : location.pathname === "/" ? "home" :
    (["patch-notes","download","wiki","ashbound","news"].find(p => location.pathname.replace(/^\/|\/$/g,"") === p) || "other");
  let timer, sending = false, retry = 350;
  function schedule(delay) {
    if (!timer) timer = setTimeout(() => { timer = null; flush(false); }, delay);
  }
  function flush(leaving) {
    if (!state.pending.length || optedOut()) return;
    const batch = state.pending.slice(0,20);
    const body = JSON.stringify(batch);
    if (leaving && navigator.sendBeacon) {
      try { if (navigator.sendBeacon(endpoint,new Blob([body],{type:"text/plain"}))) return; } catch (_) {}
    }
    if (sending && !leaving) return;
    sending = true;
    fetch(endpoint,{method:"POST",body,keepalive:true,credentials:"omit",referrerPolicy:"no-referrer"})
      .then(r => r.ok ? r.json() : null).then(result => {
        if (!result || !result.ok) throw Error();
        const sent = new Set(batch.map(row => row.event));
        state.pending = state.pending.filter(row => !sent.has(row.event));
        save();
        retry = 350;
      }).catch(() => { retry = Math.min(retry * 2,30000); }).finally(() => {
        sending = false;
        if (state.pending.length) schedule(retry);
      });
  }
  const allowed = new Set(["page_view","play_clicked","download_start","load_complete","title_ready",
    "entered_world","first_input","first_move","first_attack","first_kill","first_loot","tutorial_exit","cold_open_skip"]);
  function record(name, props) {
    if (optedOut() || !allowed.has(name) || state.seen[name]) return;
    state.seen[name] = true;
    const fields = Object.assign({},props);
    for (const k of ["utm_medium","utm_content"]) if (state.tags[k]) fields[k] = state.tags[k];
    if (state.placement) fields.placement = state.placement;
    state.pending.push({event:name,session_id:state.sid,once:true,utm_source:state.tags.utm_source,
      utm_campaign:state.tags.utm_campaign || null,props:fields});
    save();
    schedule(150);
  }
  let booted = false;
  const waiting = [];
  window.seyFunnel = {off:false,sid:state.sid,...state.tags,
    event(name,props) {
      record(name,props);
      if (name === "load_complete") {
        booted = true;
        for (const row of waiting.splice(0)) record(row.event,row.props);
      }
    },
    game(rows) {
      for (const row of rows) {
        if (playPage && !booted) waiting.push(row);
        else record(row.event,row.props);
      }
    }};
  record("page_view",{page});
  if (state.pending.length) schedule(150);
  function click(ev) {
    if (optedOut() || (ev.type === "auxclick" && ev.button !== 1)) return;
    const a = ev.target.closest && ev.target.closest("a[href]");
    if (!a) return;
    const u = new URL(a.href,location.href);
    const web = isPlay(u);
    if (!web && !/\/Seyble-Launcher[^/]*\.zip$/i.test(u.pathname)) return;
    const slots = [["footer","footer"],["header","navigation"],[".hero","hero"],[".final-cta","final"],
      ["#free","free"],["#downloads","downloads"],["#first-person","downloads"],["details","faq"]];
    const place = (slots.find(pair => a.closest(pair[0])) || [null,"body"])[1];
    if (!state.placement) state.placement = place;
    record("play_clicked",{page,target:web ? "web" : "launcher"});
    if (web) {
      u.searchParams.set("sfid",state.sid);
      u.searchParams.set("sfplace",state.placement);
      for (const [k,v] of Object.entries(state.tags)) u.searchParams.set(k,v);
      a.href = u.href;
    }
    flush(true);
  }
  document.addEventListener("click",click,true);
  document.addEventListener("auxclick",click,true);
  window.addEventListener("pagehide",() => flush(true));
  document.addEventListener("visibilitychange",() => { if (document.hidden) flush(true); });
})();
