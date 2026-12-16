/* NoMoreManual · Invoicer — small page effects (spotlight, count-up, logo clicks). */
(function () {
  'use strict';
  var W = window;
  if (W.__nmmFx) { return; }
  W.__nmmFx = true;
  var doc = document;
  var reduce = W.matchMedia && W.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- spotlight that follows the pointer on .fx cards and hero banners ---------- */
  doc.addEventListener('pointermove', function (e) {
    var t = e.target && e.target.closest ? e.target.closest('.fx, .hero') : null;
    if (!t) { return; }
    var r = t.getBoundingClientRect();
    t.style.setProperty('--mx', (e.clientX - r.left) + 'px');
    t.style.setProperty('--my', (e.clientY - r.top) + 'px');
  }, { passive: true });

  /* ---------- count-up for elements with class cnt and attributes data-to / data-fmt ---------- */
  var F = {
    eur: function (v) { return new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR' }).format(v); },
    int: function (v) { return Math.round(v).toLocaleString('de-DE'); },
    dec: function (v) { return v.toLocaleString('de-DE', { minimumFractionDigits: 1, maximumFractionDigits: 1 }); },
    pct: function (v) { return v.toLocaleString('de-DE', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + ' %'; }
  };
  function count(el) {
    var to = parseFloat(el.getAttribute('data-to'));
    if (!isFinite(to) || el._nmmTo === to) { return; }
    el._nmmTo = to;
    var f = F[el.getAttribute('data-fmt')] || F.int;
    if (reduce) { el.textContent = f(to); return; }
    var t0 = performance.now(), dur = 1100;
    (function step(t) {
      var p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 4);
      el.textContent = f(to * e);
      if (p < 1) { requestAnimationFrame(step); } else { el.textContent = f(to); }
    })(t0);
  }
  var pending = false;
  function scan() {
    pending = false;
    var list = doc.querySelectorAll('.cnt[data-to]');
    for (var i = 0; i < list.length; i++) { count(list[i]); }
  }
  new MutationObserver(function () {
    if (!pending) { pending = true; requestAnimationFrame(scan); }
  }).observe(doc.body, { childList: true, subtree: true });
  scan();
})();
