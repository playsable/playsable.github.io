(function () {
  var idx = null, loading = null;
  function load() {
    if (idx) return Promise.resolve(idx);
    if (!loading) loading = fetch('/wiki/search-index.json').then(function (r) { return r.json(); }).then(function (j) { idx = j; return j; });
    return loading;
  }
  function score(e, q) {
    var t = e.t.toLowerCase();
    if (t === q) return 100;
    if (t.indexOf(q) === 0) return 80;
    var w = t.split(/[^a-z0-9]+/);
    for (var i = 0; i < w.length; i++) if (w[i].indexOf(q) === 0) return 60;
    if (t.indexOf(q) > -1) return 50;
    if ((e.s || '').toLowerCase().indexOf(q) > -1) return 20;
    return 0;
  }
  function wire(input, list) {
    if (!input || !list) return;
    var cur = -1;
    function render(q) {
      q = q.trim().toLowerCase();
      if (q.length < 2) { list.hidden = true; list.innerHTML = ''; return; }
      load().then(function (data) {
        var r = [];
        data.forEach(function (e) { var s = score(e, q); if (s) r.push([s, e]); });
        r.sort(function (a, b) { return b[0] - a[0] || a[1].t.localeCompare(b[1].t); });
        r = r.slice(0, 10);
        cur = -1;
        if (!r.length) { list.innerHTML = '<li><a href="#" tabindex="-1">No pages match</a></li>'; list.hidden = false; return; }
        list.innerHTML = r.map(function (x) {
          var e = x[1];
          var img = e.i ? '<img src="' + e.i + '" alt="">' : '<span style="width:32px"></span>';
          return '<li><a href="' + e.u + '">' + img + '<span>' + e.t.replace(/</g, '&lt;') + '<small>' + e.c.replace(/</g, '&lt;') + '</small></span></a></li>';
        }).join('');
        list.hidden = false;
      });
    }
    input.addEventListener('input', function () { render(input.value); });
    input.addEventListener('focus', load);
    input.addEventListener('keydown', function (ev) {
      var items = list.querySelectorAll('li a');
      if (ev.key === 'ArrowDown' && items.length) { cur = Math.min(cur + 1, items.length - 1); mark(items); ev.preventDefault(); }
      else if (ev.key === 'ArrowUp' && items.length) { cur = Math.max(cur - 1, 0); mark(items); ev.preventDefault(); }
      else if (ev.key === 'Enter') { var a = items[cur >= 0 ? cur : 0]; if (a && a.getAttribute('href') !== '#') location.href = a.href; }
      else if (ev.key === 'Escape') { list.hidden = true; }
    });
    function mark(items) { items.forEach(function (a, i) { a.parentNode.classList.toggle('on', i === cur); }); }
    document.addEventListener('click', function (ev) { if (!list.contains(ev.target) && ev.target !== input) list.hidden = true; });
  }
  wire(document.getElementById('wq'), document.getElementById('wres'));
  wire(document.getElementById('hq'), document.getElementById('hres'));
  var f = document.querySelector('[data-filter]');
  if (f) f.addEventListener('input', function () {
    var q = f.value.trim().toLowerCase();
    document.querySelectorAll('.entries li').forEach(function (li) { li.hidden = q && li.getAttribute('data-name').indexOf(q) < 0; });
    document.querySelectorAll('.group').forEach(function (g) { g.hidden = !g.querySelector('li:not([hidden])'); });
  });
  var side = document.getElementById('side');
  if (side && window.matchMedia('(min-width: 900px)').matches) side.open = true;
})();
