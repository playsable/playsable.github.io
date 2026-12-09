/* Seyble first-visit funnel. First-party only: no third-party scripts, no cookies.
   Sends a few plain events (page_view, play_clicked, load_complete) to Seyble's own account
   service with a random anonymous session id kept in sessionStorage, plus utm_source and
   utm_campaign from the link that brought the visitor. No IP, email or other personal data is
   read here. Does nothing when the browser sends Do Not Track or Global Privacy Control. */
(function () {
  "use strict";
  if (window.seyFunnel) return;
  var URL_BASE = "https://cbabwpvvwerumifvbema.supabase.co";
  var KEY = "sb_publishable_m7B1dfuXOznfW40swEe-xg_Q6Zqc643"; // publishable key, safe to ship
  var off = navigator.doNotTrack === "1" || window.doNotTrack === "1" || navigator.globalPrivacyControl === true;
  var mem = {};
  function get(k) { try { return sessionStorage.getItem(k) || mem[k] || ""; } catch (e) { return mem[k] || ""; } }
  function set(k, v) { mem[k] = v; try { sessionStorage.setItem(k, v); } catch (e) {} }
  function clean(v) { v = String(v || "").trim().toLowerCase(); return /^[a-z0-9_.-]{1,40}$/.test(v) ? v : ""; }
  function rand() {
    var a = new Uint8Array(12), s = "";
    if (window.crypto && crypto.getRandomValues) crypto.getRandomValues(a);
    else for (var i = 0; i < 12; i++) a[i] = Math.floor(Math.random() * 256);
    for (var j = 0; j < a.length; j++) s += ("0" + a[j].toString(16)).slice(-2);
    return s;
  }
  var q = new URLSearchParams(location.search);
  var sid = (q.get("sfid") || "").toLowerCase();
  if (!/^[a-f0-9]{16,40}$/.test(sid)) sid = get("seyble_sid");
  if (!/^[a-f0-9]{16,40}$/.test(sid)) sid = rand();
  set("seyble_sid", sid);
  var src = clean(q.get("utm_source")), camp = clean(q.get("utm_campaign"));
  if (src || camp) { set("seyble_utm_source", src); set("seyble_utm_campaign", camp); }
  else { src = get("seyble_utm_source"); camp = get("seyble_utm_campaign"); }

  function send(event, props) {
    if (off) return;
    try {
      var body = JSON.stringify({ p_events: [{ event: event, session_id: sid, utm_source: src || null, utm_campaign: camp || null, props: props || {} }] });
      fetch(URL_BASE + "/rest/v1/rpc/sable_funnel_log", {
        method: "POST", keepalive: true, credentials: "omit",
        headers: { "Content-Type": "application/json", apikey: KEY }, body: body
      }).catch(function () {});
    } catch (e) {}
  }
  window.seyFunnel = { sid: sid, utm_source: src, utm_campaign: camp, off: off, event: send };

  send("page_view", { page: location.pathname.slice(0, 40) || "/" });

  // Carry the session id and the campaign into the play page and the launcher download.
  function isPlay(a) { return a.origin === location.origin && /^\/play\/?$/.test(a.pathname); }
  function isLauncher(a) { return /Seyble-Launcher[^/]*\.zip$/i.test(a.pathname); }
  document.addEventListener("click", function (ev) {
    var a = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
    if (!a) return;
    var u;
    try { u = new window.URL(a.href, location.href); } catch (e) { return; }
    if (isPlay(u)) {
      if (!off) {
        u.searchParams.set("sfid", sid);
        if (src) u.searchParams.set("utm_source", src);
        if (camp) u.searchParams.set("utm_campaign", camp);
        a.href = u.toString();
      }
      send("play_clicked", { target: "web", page: location.pathname.slice(0, 40) || "/" });
    } else if (isLauncher(u)) {
      send("play_clicked", { target: "launcher", page: location.pathname.slice(0, 40) || "/" });
    }
  }, true);
})();
