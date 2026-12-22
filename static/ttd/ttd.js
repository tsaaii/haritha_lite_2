// TTD dashboard. Every request goes to this site's own /TTD/api/*, which needs the signed-in session.
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var nf2 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var nf0 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  var mt = function (v) { return nf2.format(v || 0); };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var iso = function (d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };

  function api(path) {
    return fetch('/TTD/api/' + path, { credentials: 'same-origin', cache: 'no-store' }).then(function (r) {
      if (r.status === 401) { location.href = '/TTD'; throw new Error('Signed out'); }
      return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || ('Error ' + r.status)); return j; });
    });
  }
  function showErr(msg) { var e = $('err'); e.textContent = msg || ''; e.hidden = !msg; }

  // ------------------------------------------------------------------ tabs
  var current = 'overview';
  document.querySelectorAll('.tab').forEach(function (b) {
    b.addEventListener('click', function () { show(b.dataset.view); });
  });
  function show(v) {
    current = v;
    document.querySelectorAll('.tab').forEach(function (b) { var on = b.dataset.view === v; b.classList.toggle('on', on); b.setAttribute('aria-selected', on); });
    ['overview', 'reports', 'trips', 'cameras'].forEach(function (x) { $('v-' + x).hidden = x !== v; });
    showErr('');
    if (v === 'overview') loadOverview();
    if (v === 'reports') loadReport();
    if (v === 'trips') loadTrips();
    if (v === 'cameras') camStart(); else camStopView();
  }

  // ------------------------------------------------------------------ overview
  function loadOverview() {
    return api('overview').then(function (o) {
      showErr('');
      $('o-awarded').textContent = nf0.format(o.awarded_mt);
      $('o-proc').textContent = mt(o.processed_mt);
      $('o-pct').textContent = o.pct.toFixed(1) + '%';
      $('o-bal').textContent = mt(o.balance_mt);
      $('o-fill').style.width = Math.min(100, o.pct) + '%';
      $('o-bar').setAttribute('aria-valuenow', o.pct);
      $('o-trips').textContent = nf0.format(o.trips_today);
      $('o-trips-s').textContent = o.trips_today_complete + ' complete' + (o.trips_today > o.trips_today_complete ? ', ' + (o.trips_today - o.trips_today_complete) + ' awaiting empty weight' : '');
      $('o-inward').textContent = mt(o.processed_mt);
      $('o-inward-s').textContent = '+' + mt(o.inward_today_mt) + ' MT today';
      document.querySelectorAll('[data-mat]').forEach(function (el) { el.textContent = mt(o.disposed[el.dataset.mat]); });
      if (o.impact) renderImpact(o.impact);
      $('o-upd').textContent = o.updated;
    }).catch(function (e) { showErr(e.message); });
  }
  setInterval(function () { if (current === 'overview' && !document.hidden) loadOverview(); }, 60000);

  // ------------------------------------------------------------------ climate impact tiles
  // Each tile's "How?" panel shows the method, the formula and the live numbers behind it.
  var nf1 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  var num = function (v, d) { return new Intl.NumberFormat('en-IN', { maximumFractionDigits: d == null ? 2 : d }).format(v || 0); };
  function tip(id, title, lines, formula, numbers, note) {
    $(id).innerHTML = '<b>' + esc(title) + '</b><br>' + esc(lines.join(' ')) +
      '<span class="tip-f">' + esc(formula) + '</span>' + esc(numbers) +
      (note ? '<span class="tip-n">' + esc(note) + '</span>' : '');
  }
  function renderImpact(x) {
    var f = x.factors, p = x.inputs.processed_mt, rdf = x.inputs.rdf_mt;
    $('i-trees').textContent = nf0.format(x.trees);
    $('i-ch4').textContent = nf1.format(x.ch4_t);
    $('i-co2e').textContent = nf0.format(x.co2e_t);
    $('i-cc').textContent = nf0.format(x.carbon_credits);
    $('i-epr').textContent = nf1.format(x.epr_plastic_t);

    tip('tip-ch4', 'Methane avoided by removing the legacy waste',
      ['Method: IPCC 2006 Guidelines, Vol. 5 (Waste), Ch. 3 — the methane the remaining',
       'degradable carbon would release if the waste stayed in the dump.'],
      'CH₄ = waste × MCF × DOC × DOCf × F × 16/12 × (1 − OX)\nCO₂e = CH₄ × GWP',
      num(p) + ' MT × ' + f.mcf + ' × ' + f.doc + ' × ' + f.docf + ' × ' + f.f + ' × 16/12 × ' + (1 - f.ox) +
        ' = ' + nf1.format(x.ch4_t) + ' t CH₄;  × GWP ' + f.gwp + ' = ' + nf0.format(x.co2e_t) + ' t CO₂e',
      'Waste = MSW processed (weighbridge). MCF ' + f.mcf + ' unmanaged deep dump; DOC ' + f.doc +
        ' assumes aged waste (replace with lab results); GWP ' + f.gwp + ' = IPCC AR5, as used in EU and UNFCCC reporting.');

    tip('tip-trees', 'Trees needed to absorb the same CO₂',
      ['Method: US EPA Greenhouse Gas Equivalencies — one urban tree seedling',
       'grown for 10 years absorbs ' + f.tree_tco2 + ' t CO₂.'],
      'trees = CO₂e avoided ÷ ' + f.tree_tco2 + ' t CO₂ per tree',
      nf0.format(x.co2e_t) + ' t CO₂e ÷ ' + f.tree_tco2 + ' = ' + nf0.format(x.trees) + ' trees',
      'An equivalence for communication, not trees actually planted. Uses methane avoided only.');

    tip('tip-cc', 'Potential carbon credits (not issued)',
      ['Basis: UN CDM methodology AMS-III.AF — avoiding methane by excavating and',
       'composting partially decayed municipal waste. 1 credit = 1 t CO₂e.'],
      'credits = CO₂e avoided × φ (model-uncertainty deduction)',
      nf0.format(x.co2e_t) + ' t CO₂e × ' + f.phi + ' = ' + nf0.format(x.carbon_credits) + ' credits',
      'Before project emissions (fuel, composting). Issued only after registration, validation and verification (e.g. Verra, Gold Standard, Article 6). The EU ETS does not accept such credits. RDF replacing coal is not counted.');

    tip('tip-epr', 'Potential EPR credits (not certified)',
      ['Basis: India\'s Plastic Waste Management Rules (EPR, end-of-life disposal) —',
       'plastic in RDF sent for co-processing in a cement kiln.'],
      'EPR-eligible plastic = RDF dispatched × plastic share of RDF',
      num(rdf) + ' MT × ' + f.rdf_plastic + ' = ' + nf1.format(x.epr_plastic_t) + ' t plastic',
      'Plastic share ' + Math.round(f.rdf_plastic * 100) + '% is an assumption — set it from an RDF lab test. Certificates are generated on the CPCB portal by a registered processor (the cement plant). The EU has no tradable EPR credit.');
  }
  // Tap support: touch screens have no hover, so a tap toggles the explanation.
  document.querySelectorAll('.itile').forEach(function (t) {
    t.addEventListener('click', function (e) {
      if (e.target.closest('.tip')) return;
      var open = !t.classList.contains('open');
      document.querySelectorAll('.itile.open').forEach(function (o) { o.classList.remove('open'); });
      t.classList.toggle('open', open);
    });
  });
  document.addEventListener('click', function (e) { if (!e.target.closest('.itile')) document.querySelectorAll('.itile.open').forEach(function (o) { o.classList.remove('open'); }); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { document.querySelectorAll('.itile.open').forEach(function (o) { o.classList.remove('open'); }); if (document.activeElement && document.activeElement.classList.contains('itile')) document.activeElement.blur(); } });

  // ------------------------------------------------------------------ reports
  var rview = 'day';
  function defaultRange() {
    var t = new Date(), f = new Date(t);
    if (rview === 'day') f.setDate(1); else { f.setMonth(0); f.setDate(1); }
    $('r-from').value = iso(f); $('r-to').value = iso(t);
  }
  document.querySelectorAll('[data-rview]').forEach(function (b) {
    b.addEventListener('click', function () {
      rview = b.dataset.rview;
      document.querySelectorAll('[data-rview]').forEach(function (x) { x.classList.toggle('on', x === b); });
      defaultRange(); loadReport();
    });
  });
  $('r-from').addEventListener('change', loadReport);
  $('r-to').addEventListener('change', loadReport);
  function qs() { return 'view=' + rview + '&from=' + encodeURIComponent($('r-from').value) + '&to=' + encodeURIComponent($('r-to').value); }
  function loadReport() {
    if (!$('r-from').value) defaultRange();
    return api('report?' + qs()).then(function (r) {
      showErr('');
      var label = { MSW: 'MSW inward', CnD: 'C&amp;D' };
      var mats = r.materials;
      var head = '<thead><tr><th>' + (r.view === 'day' ? 'Day' : 'Month') + '</th><th>Trips</th>' +
        mats.map(function (m) { return '<th' + (m === r.inward ? ' class="inward"' : '') + '>' + (label[m] || esc(m)) + '</th>'; }).join('') +
        '<th>Disposed</th></tr></thead>';
      var body = r.rows.slice().reverse().map(function (x) {
        var zero = !x.trips && !x.MSW && !x.disposed;
        return '<tr' + (zero ? ' class="zero"' : '') + '><td>' + esc(x.label) + '</td><td>' + x.trips + '</td>' +
          mats.map(function (m) { return '<td' + (m === r.inward ? ' class="inward"' : '') + '>' + mt(x[m]) + '</td>'; }).join('') +
          '<td>' + mt(x.disposed) + '</td></tr>';
      }).join('');
      var t = r.total;
      var foot = '<tfoot><tr><td>Total</td><td>' + t.trips + '</td>' + mats.map(function (m) { return '<td>' + mt(t[m]) + '</td>'; }).join('') +
        '<td>' + mt(t.disposed) + '</td></tr></tfoot>';
      $('r-table').innerHTML = head + '<tbody>' + (body || '<tr><td colspan="99" class="empty">No trips in these dates.</td></tr>') + '</tbody>' + foot;
    }).catch(function (e) { showErr(e.message); });
  }

  // ------------------------------------------------------------------ PDFs drawn by the Adex cloud
  // ISO weeks (Monday–Sunday), newest first, as the weighbridge PC numbers them.
  function isoWeek(d) {
    var t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
    var day = t.getUTCDay() || 7; t.setUTCDate(t.getUTCDate() + 4 - day);
    var y = t.getUTCFullYear(), w = Math.ceil(((t - Date.UTC(y, 0, 1)) / 864e5 + 1) / 7);
    return y + '-W' + (w < 10 ? '0' : '') + w;
  }
  var dm = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' });
  (function fillWeeks() {
    var mon = new Date(); mon.setHours(12, 0, 0, 0); mon.setDate(mon.getDate() - ((mon.getDay() + 6) % 7));
    var html = '';
    for (var i = 0; i < 26; i++) {
      var sun = new Date(mon); sun.setDate(mon.getDate() + 6);
      html += '<option value="' + isoWeek(mon) + '">' + isoWeek(mon).slice(5) + ' · ' + dm.format(mon) + ' – ' + dm.format(sun) + ' ' + sun.getFullYear() +
        (i === 0 ? ' (this week)' : '') + '</option>';
      mon.setDate(mon.getDate() - 7);
    }
    $('w-week').innerHTML = html;
    $('w-week').selectedIndex = 1;      // last full week
  })();
  function downloadPdf(b) {
    var kind = b.dataset.pdf;
    var path = 'pdf/' + kind + (
      kind === 'slip' ? '/' + encodeURIComponent(b.dataset.arg) :
      kind === 'weekly' ? '?week=' + encodeURIComponent($('w-week').value) :
      kind === 'summary' ? '?from=' + encodeURIComponent($('r-from').value) + '&to=' + encodeURIComponent($('r-to').value) :
      '?date=' + encodeURIComponent($('t-day').value));
    var label = b.textContent;
    b.disabled = true; b.textContent = 'Preparing…';
    var slow = setTimeout(function () { b.textContent = 'Collecting photos…'; }, 3000);
    api(path).then(function (r) {
      showErr(r.complete ? '' : 'Some photos are still uploading from the weighbridge; they are left blank in this PDF. Download again later for the full copy.');
      location.href = r.url;        // short-lived signed link; it downloads as an attachment
    }).catch(function (e) { showErr(e.message); }).then(function () {
      clearTimeout(slow); b.disabled = false; b.textContent = label;
    });
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-pdf]'); if (!b || b.disabled) return;
    e.preventDefault(); e.stopPropagation(); downloadPdf(b);
  });

  // ------------------------------------------------------------------ trips & photos
  var PHOTO_LABEL = { front1: 'Front · in (loaded)', back1: 'Back · in (loaded)', front2: 'Front · out (empty)', back2: 'Back · out (empty)' };
  var kgf = function (v) { return v == null ? '—' : nf0.format(v) + ' kg'; };
  function tripDay(delta) {
    var d = $('t-day').value ? new Date($('t-day').value + 'T12:00:00') : new Date();
    if (delta) d.setDate(d.getDate() + delta);
    var today = new Date(); if (d > today) d = today;
    $('t-day').value = iso(d); $('t-day').max = iso(today);
    loadTrips();
  }
  function loadTrips() {
    if (!$('t-day').value) { $('t-day').value = iso(new Date()); $('t-day').max = iso(new Date()); }
    var day = $('t-day').value;
    $('t-list').innerHTML = '<p class="muted">Loading…</p>';
    return api('trips?date=' + encodeURIComponent(day)).then(function (r) {
      if ($('t-day').value !== day) return;
      showErr('');
      $('t-sum').textContent = r.complete + ' complete trip' + (r.complete === 1 ? '' : 's') + ' · ' + mt(r.net_mt) + ' MT net';
      if (!r.trips.length) { $('t-list').innerHTML = '<p class="muted empty-day">No trips on this day.</p>'; return; }
      $('t-list').innerHTML = r.trips.map(function (t) {
        var thumbs = t.photos.length ? t.photos.map(function (p) {
          var full = '/TTD/api/photo/' + encodeURIComponent(t.ticket) + '/' + p + '.jpg';   // redirects to storage
          var small = (t.thumbs || {})[p];                                                     // straight from storage
          return '<button class="thumb" data-src="' + full + '" data-cap="' + esc(t.ticket + ' · ' + t.vno + ' · ' + (PHOTO_LABEL[p] || p)) + '">' +
            (small ? '<img loading="lazy" src="' + esc(small) + '" alt="' + esc(PHOTO_LABEL[p] || p) + '">' : '<img alt="">') +
            '<span>' + esc(PHOTO_LABEL[p] || p) + '</span></button>';
        }).join('') : '<p class="muted no-photo">No photos for this trip.</p>';
        return '<article class="trip card">' +
          '<header><b>' + esc(t.ticket) + '</b><span class="muted">' + esc(t.time_in) + '</span><span class="vno">' + esc(t.vno) + '</span>' +
          '<span class="grow"></span><span class="pill ' + (t.status === 'complete' ? 'pill--ok' : 'pill--off') + '">' + (t.status === 'complete' ? 'Net ' + kgf(t.net_kg) : 'Waiting for empty weight') + '</span>' +
          (t.status === 'complete' ? '<button class="btn btn--ghost btn--sm" data-pdf="slip" data-arg="' + esc(t.ticket) + '">Slip</button>' : '') + '</header>' +
          '<p class="trip-meta">' + esc(t.material) + ' · ' + esc(t.party) + ' · gross ' + kgf(t.gross_kg) + ' · tare ' + kgf(t.tare_kg) + '</p>' +
          '<div class="thumbs">' + thumbs + '</div></article>';
      }).join('');
      $('t-list').querySelectorAll('.thumb img').forEach(function (img) {
        if (!img.getAttribute('src')) { var b0 = img.parentNode; b0.classList.add('missing'); b0.disabled = true; img.remove(); b0.insertAdjacentHTML('afterbegin', '<i>Not in the cloud yet</i>'); return; }
        img.addEventListener('error', function () { var b = img.parentNode; b.classList.add('missing'); b.disabled = true; img.remove(); b.insertAdjacentHTML('afterbegin', '<i>Not in the cloud yet</i>'); });
      });
    }).catch(function (e) { $('t-list').innerHTML = ''; showErr(e.message); });
  }
  $('t-day').addEventListener('change', function () { tripDay(0); });
  $('t-prev').addEventListener('click', function () { tripDay(-1); });
  $('t-next').addEventListener('click', function () { tripDay(1); });
  $('t-list').addEventListener('click', function (e) {
    var b = e.target.closest('.thumb'); if (!b || b.disabled) return;
    $('lb-img').src = b.dataset.src; $('lb-img').alt = b.dataset.cap; $('lb-cap').textContent = b.dataset.cap;
    $('lb').hidden = false; $('lb-x').focus();
  });
  function lbClose() { $('lb').hidden = true; $('lb-img').removeAttribute('src'); }
  $('lb-x').addEventListener('click', lbClose);
  $('lb').addEventListener('click', function (e) { if (e.target === $('lb')) lbClose(); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !$('lb').hidden) lbClose(); });

  // ------------------------------------------------------------------ live cameras (on demand)
  // Nothing streams until Watch is clicked. A watched camera asks for its newest picture about
  // once a second (short requests). The cloud ends each Watch after 5 minutes (410).
  var CV = { cams: [], names: {}, q: 'normal', tiles: {}, stateT: null, maxMin: 5 };
  var mins = function (n) { return n + (n === 1 ? ' minute' : ' minutes'); };
  function camState() {
    return api('live/state').then(function (s) {
      $('c-plant').className = 'pill ' + (s.plant_online ? 'pill--ok' : 'pill--off');
      $('c-plant').textContent = s.plant_online ? 'Site online' : 'Site offline';
      var w = s.weight;
      $('c-weight').textContent = (w && w.connected ? nf0.format(w.weight) : '—') + ' kg' + (w && w.connected && w.stable ? ' · stable' : '');
      CV.maxMin = s.max_minutes;
      $('c-info').textContent = 'Cameras switch on only when you click Watch, and stop after ' + mins(s.max_minutes) + ' to save data.';
      s.cams.forEach(function (c) { CV.names[c[0]] = c[1]; });
      var ids = s.cams.map(function (c) { return c[0]; });
      if (JSON.stringify(ids) !== JSON.stringify(CV.cams)) { CV.cams = ids; camDraw(); }
      else ids.forEach(function (c) { var t = CV.tiles[c]; if (t) t.el.querySelector('.cam-name').textContent = CV.names[c] || c; });
    });
  }
  function camDraw() {
    Object.keys(CV.tiles).forEach(function (c) { if (CV.cams.indexOf(c) < 0) { camStop(c); CV.tiles[c].el.remove(); delete CV.tiles[c]; } });
    var grid = $('c-grid');
    var wait = grid.querySelector('.cam.wide'); if (wait) wait.remove();
    CV.cams.forEach(function (c) {
      var t = CV.tiles[c];
      if (!t) {
        var el = document.createElement('div'); el.className = 'cam'; el.dataset.cam = c;
        t = CV.tiles[c] = { el: el, on: false, timer: null, url: null };
        camIdle(c);
      }
      grid.appendChild(t.el);   // keeps the site's camera order
    });
  }
  function camIdle(c, msg) {
    var t = CV.tiles[c];
    t.el.innerHTML = '<span class="cam-name"></span><span class="cam-age" hidden></span><div class="go"><span>' + esc(msg || 'Not watching') +
      '</span><button class="btn">' + (msg ? 'Watch again' : 'Watch') + '</button><small>' + mins(CV.maxMin) + ' per Watch</small></div>';
    t.el.querySelector('.cam-name').textContent = CV.names[c] || c;
    t.el.querySelector('.go .btn').addEventListener('click', function () { camWatch(c); });
  }
  function camWatch(c) {
    var t = CV.tiles[c];
    if (!t || t.on) return;
    t.on = true;
    t.el.innerHTML = '<span class="cam-name"></span><span class="cam-age" hidden></span><span class="cam-wait">Switching on… (up to 20 s)</span><button class="stop-one">Stop</button>';
    t.el.querySelector('.cam-name').textContent = CV.names[c] || c;
    t.el.querySelector('.stop-one').addEventListener('click', function () { camStop(c); camIdle(c); });
    camPoll(c, true);
  }
  function camStop(c) {
    var t = CV.tiles[c]; if (!t) return;
    t.on = false; clearTimeout(t.timer);
    if (t.url) { URL.revokeObjectURL(t.url); t.url = null; }
  }
  function camPoll(c, first) {
    var t = CV.tiles[c];
    if (!t || !t.on) return;
    var wait = CV.q === 'high' ? 500 : 1000;
    var next = function () { if (t.on) t.timer = setTimeout(function () { camPoll(c, false); }, wait); };
    if (document.hidden) { wait = 2000; return next(); }   // tab hidden: stop asking, so the site stops sending
    fetch('/TTD/api/live/' + c + '.jpg?q=' + CV.q + (first ? '&start=1' : ''), { credentials: 'same-origin', cache: 'no-store' }).then(function (r) {
      if (!t.on) return;
      if (r.status === 401) { location.href = '/TTD'; return; }
      if (r.status === 410) { camStop(c); camIdle(c, 'Stopped after ' + mins(CV.maxMin)); return; }
      if (r.status !== 200) { if (r.status !== 204) wait = 3000; return; }
      var age = +r.headers.get('X-Age');
      return r.blob().then(function (b) {
        var url = URL.createObjectURL(b), img = t.el.querySelector('img');
        if (!img) { img = document.createElement('img'); img.alt = CV.names[c] || c; t.el.prepend(img); var w = t.el.querySelector('.cam-wait'); if (w) w.remove(); }
        img.src = url;
        if (t.url) URL.revokeObjectURL(t.url);
        t.url = url;
        var tag = t.el.querySelector('.cam-age'); tag.hidden = !(age > 4); tag.textContent = 'delayed ' + Math.round(age) + ' s';
      });
    }).catch(function () { wait = 3000; }).then(next);
  }
  function camStopAll() { Object.keys(CV.tiles).forEach(function (c) { if (CV.tiles[c].on) { camStop(c); camIdle(c); } }); }
  function camOpen() {
    if (!CV.cams.length) $('c-grid').innerHTML = '<div class="cam wide"><span>Checking which cameras the site has…</span></div>';
    camState().catch(function (e) { $('c-grid').innerHTML = '<div class="cam wide"><span>' + esc(e.message) + '</span></div>'; CV.cams = []; });
    clearInterval(CV.stateT);
    CV.stateT = setInterval(function () { camState().catch(function () {}); }, 5000);
  }
  function camStart() { camOpen(); }
  function camStopView() { clearInterval(CV.stateT); camStopAll(); }
  document.querySelectorAll('[data-q]').forEach(function (b) {
    b.addEventListener('click', function () { CV.q = b.dataset.q; document.querySelectorAll('[data-q]').forEach(function (x) { x.classList.toggle('on', x === b); }); });
  });
  $('c-all').addEventListener('click', function () { CV.cams.forEach(camWatch); });
  $('c-stop').addEventListener('click', camStopAll);

  loadOverview();
})();
