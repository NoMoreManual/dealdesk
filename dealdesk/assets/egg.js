/* NoMoreManual · Dealdesk — Easter egg: "Paperwork Panic".
   Open: click the NoMoreManual logo 5x within 2.5 s, or type the Konami code.
   Keys: arrows / A D move, Space shoot, P pause, Esc close.            */
(function () {
  'use strict';
  var VERSION = 3;
  var W = window;
  if (W.__nmmEgg && W.__nmmEgg.version >= VERSION) { return; }
  if (W.__nmmEgg && W.__nmmEgg.destroy) { W.__nmmEgg.destroy(); }

  /* ------------------------------------------------------------------ texts */
  var QUOTES = [
      'Diyar hat das schon automatisiert.',
      'Angebot in 3 Minuten. Kaffee in 3 Minuten.',
      'Copy & Paste ist kein Vertragsmanagement.',
      'Wer liest das Kleingedruckte? Dealdesk.',
      'Dr.-Ing. Diyar Altinses: fehlerfrei seit 2026.',
      'Die Kündigungsfrist vergisst du nie wieder.',
      'Handarbeit ist nur noch ein Hobby.'
    ];
  var WAVES = [
      'Welle 1: Die Word-Vorlage ist wieder offen …',
      'Welle 2: Copy & Paste greift an!',
      'Welle 3: Tippfehler im Vertrag!',
      'Welle 4: Das Faxgerät lebt noch!',
      'Welle 5: BOSS: Das Kleingedruckte!'
    ];
  var OVER = [
      'Zu viel Handarbeit! Diyar hätte das Angebot in 3 Minuten fertig gehabt.',
      'Die Nerven sind weg. Zum Glück gibt es NoMoreManual.',
      'Manuell verloren. Automatisch gewinnt.'
    ];

  /* ------------------------------------------------------------------ setup */
  var GW = 720, GH = 540;
  var doc = document;
  var root = null, cv = null, ctx = null, raf = 0, last = 0, S = null;
  var keys = {}, pointerX = null, firing = false, open = false, best = 0;
  var clicks = [], konami = [], KON = 'ArrowUp,ArrowUp,ArrowDown,ArrowDown,ArrowLeft,ArrowRight,ArrowLeft,ArrowRight,b,a';
  try { best = parseInt(localStorage.getItem('nmm_dd_best') || '0', 10) || 0; } catch (e) { best = 0; }

  var TYPES = {
    xls:   { w: 46,  h: 36, hp: 1,  v: 70,  dmg: 1, pts: 10,  col: '#16a34a' },
    cp:    { w: 46,  h: 38, hp: 1,  v: 62,  dmg: 1, pts: 10,  col: '#0ea5e9', wob: 1 },
    typo:  { w: 40,  h: 26, hp: 1,  v: 125, dmg: 1, pts: 15,  col: '#f43f5e' },
    fax:   { w: 52,  h: 40, hp: 2,  v: 54,  dmg: 1, pts: 25,  col: '#64748b' },
    stack: { w: 58,  h: 50, hp: 3,  v: 42,  dmg: 2, pts: 40,  col: '#f59e0b' },
    form:  { w: 26,  h: 30, hp: 1,  v: 170, dmg: 1, pts: 5,   col: '#e11d48' },
    boss:  { w: 176, h: 94, hp: 38, v: 0,   dmg: 5, pts: 600, col: '#7c3aed' }
  };
  var DROPS = {
    coffee: { label: 'Kaffee', col: '#b45309', txt: 'Kaffee: Schnellfeuer!' },
    xml:    { label: 'Vorlage',    col: '#0ea5e9', txt: 'Vorlage: Dreifachschuss!' },
    shield: { label: 'Signatur', col: '#10b981', txt: 'Signatur-Schild: Nerven geschützt!' },
    nerve:  { label: '+1',     col: '#f43f5e', txt: 'Feierabend: +1 Nerv' },
    diyar:  { label: 'DIYAR',  col: '#6366f1', txt: 'DIYAR: alles automatisiert!' }
  };

  function rnd(a, b) { return a + Math.random() * (b - a); }
  function pick(a) { return a[Math.floor(Math.random() * a.length)]; }
  function hit(a, b) { return Math.abs(a.x - b.x) * 2 < a.w + b.w && Math.abs(a.y - b.y) * 2 < a.h + b.h; }

  /* ------------------------------------------------------------------ state */
  function reset() {
    S = { t: 0, score: 0, nerves: 5, wave: 0, px: GW / 2, cool: 0, shots: [], foes: [], drops: [], parts: [], pops: [],
          pw: { coffee: 0, xml: 0, shield: 0 }, msg: '', msgT: 0, over: false, paused: false, queue: [], spawnT: 0,
          waveWait: 0, shake: 0, combo: 0, kills: 0, bossT: 0, quoteT: 8, scroll: 0, boss: null };
    nextWave();
  }
  function say(t, sec) { S.msg = t; S.msgT = sec || 3; }
  function nextWave() {
    S.wave++;
    var w = S.wave, pool = ['xls', 'cp'];
    if (w >= 2) { pool.push('typo'); }
    if (w >= 3) { pool.push('fax'); }
    if (w >= 4) { pool.push('stack'); }
    S.queue = [];
    var n = 7 + w * 3;
    for (var i = 0; i < n; i++) { S.queue.push(pick(pool)); }
    if (w % 5 === 0) { S.queue.push('boss'); }
    S.spawnT = 1.2;
    say(WAVES[(w - 1) % WAVES.length].replace(/^Welle \d+/, 'Welle ' + w), 3.2);
  }
  function spawn(type) {
    var T = TYPES[type], sp = 1 + S.wave * 0.05;
    var f = { type: type, x: rnd(T.w / 2 + 10, GW - T.w / 2 - 10), y: -T.h, w: T.w, h: T.h, hp: T.hp, max: T.hp, v: T.v * sp, ph: rnd(0, 6.28), t: 0 };
    if (type === 'boss') { f.x = GW / 2; f.y = -60; S.boss = f; }
    S.foes.push(f);
  }
  function burst(x, y, col, n) {
    for (var i = 0; i < n; i++) {
      var a = rnd(0, 6.28), s = rnd(40, 220);
      S.parts.push({ x: x, y: y, vx: Math.cos(a) * s, vy: Math.sin(a) * s, l: rnd(.3, .7), m: .7, col: col, r: rnd(1.5, 3.5) });
    }
  }
  function pop(x, y, txt, col) { S.pops.push({ x: x, y: y, txt: txt, col: col || '#fff', l: 1 }); }
  function fire() {
    var rapid = S.pw.coffee > 0;
    S.cool = rapid ? 0.085 : 0.21;
    var angles = S.pw.xml > 0 ? [-0.2, 0, 0.2] : [0];
    for (var i = 0; i < angles.length; i++) {
      S.shots.push({ x: S.px, y: GH - 70, vx: Math.sin(angles[i]) * 620, vy: -Math.cos(angles[i]) * 620, w: 6, h: 18 });
    }
  }
  function lose(n) {
    if (S.pw.shield > 0) { pop(S.px, GH - 90, 'geschützt', '#34d399'); return; }
    S.nerves -= n; S.combo = 0; S.shake = 0.35;
    if (S.nerves <= 0) {
      S.nerves = 0; S.over = true;
      if (S.score > best) { best = S.score; try { localStorage.setItem('nmm_dd_best', String(best)); } catch (e) { /* ignore */ } }
      S.overMsg = pick(OVER);
    }
  }
  function kill(f, silent) {
    var T = TYPES[f.type];
    S.kills++; S.combo++;
    var mult = 1 + Math.min(4, Math.floor(S.combo / 8));
    var pts = T.pts * mult;
    S.score += pts;
    burst(f.x, f.y, T.col, f.type === 'boss' ? 60 : 14);
    if (!silent) { pop(f.x, f.y, '+' + pts, '#fde68a'); }
    if (f.type === 'boss') { S.boss = null; S.shake = 0.6; say('Kleingedrucktes gelesen. Wirklich.', 3); dropAt(f.x, f.y, 'diyar'); return; }
    if (f.type !== 'form' && !silent) {
      var r = Math.random();
      if (r < 0.03) { dropAt(f.x, f.y, 'diyar'); }
      else if (r < 0.09) { dropAt(f.x, f.y, 'coffee'); }
      else if (r < 0.14) { dropAt(f.x, f.y, 'xml'); }
      else if (r < 0.18) { dropAt(f.x, f.y, 'shield'); }
      else if (r < 0.21 && S.nerves < 5) { dropAt(f.x, f.y, 'nerve'); }
    }
  }
  function dropAt(x, y, kind) { S.drops.push({ kind: kind, x: x, y: y, w: 44, h: 26, v: 90 }); }
  function take(kind) {
    var D = DROPS[kind];
    if (kind === 'coffee') { S.pw.coffee = 8; }
    if (kind === 'xml') { S.pw.xml = 8; }
    if (kind === 'shield') { S.pw.shield = 6; }
    if (kind === 'nerve') { S.nerves = Math.min(5, S.nerves + 1); }
    if (kind === 'diyar') {
      S.pw.shield = Math.max(S.pw.shield, 6);
      for (var i = S.foes.length - 1; i >= 0; i--) {
        var f = S.foes[i];
        if (f.type === 'boss') { f.hp -= 12; if (f.hp <= 0) { S.foes.splice(i, 1); kill(f, true); } } else { S.foes.splice(i, 1); kill(f, true); }
      }
      S.shake = 0.5;
    }
    say(D.txt, 2.2);
  }

  /* ------------------------------------------------------------------ update */
  function update(dt) {
    if (S.over || S.paused) { return; }
    S.t += dt; S.scroll = (S.scroll + dt * 40) % 44;
    var vx = (keys.ArrowLeft || keys.a ? -1 : 0) + (keys.ArrowRight || keys.d ? 1 : 0);
    if (vx) { S.px += vx * 460 * dt; pointerX = null; }
    else if (pointerX !== null) { S.px += (pointerX - S.px) * Math.min(1, dt * 14); }
    S.px = Math.max(28, Math.min(GW - 28, S.px));
    S.cool -= dt;
    if ((keys[' '] || firing) && S.cool <= 0) { fire(); }
    ['coffee', 'xml', 'shield'].forEach(function (k) { if (S.pw[k] > 0) { S.pw[k] -= dt; } });
    if (S.msgT > 0) { S.msgT -= dt; }
    S.shake = Math.max(0, S.shake - dt);
    S.quoteT -= dt;
    if (S.quoteT <= 0 && S.msgT <= 0) { say(pick(QUOTES), 3); S.quoteT = rnd(10, 16); }

    /* spawning */
    if (S.queue.length) {
      S.spawnT -= dt;
      if (S.spawnT <= 0) { spawn(S.queue.shift()); S.spawnT = Math.max(0.32, 1.1 - S.wave * 0.06) * rnd(.7, 1.2); }
    } else if (!S.foes.length) {
      S.waveWait += dt;
      if (S.waveWait > 1.6) { S.waveWait = 0; nextWave(); }
    }

    /* shots */
    for (var i = S.shots.length - 1; i >= 0; i--) {
      var s = S.shots[i]; s.x += s.vx * dt; s.y += s.vy * dt;
      if (s.y < -30 || s.x < -20 || s.x > GW + 20) { S.shots.splice(i, 1); }
    }
    /* foes */
    for (var j = S.foes.length - 1; j >= 0; j--) {
      var f = S.foes[j]; f.t += dt;
      if (f.type === 'boss') {
        if (f.y < 125) { f.y += 50 * dt; } else { f.x = GW / 2 + Math.sin(f.t * 0.8) * (GW / 2 - 110); }
        S.bossT -= dt;
        if (S.bossT <= 0 && f.y >= 125) {
          S.bossT = 1.5;
          var form = { type: 'form', x: f.x + rnd(-50, 50), y: f.y + 40, w: 26, h: 30, hp: 1, max: 1, v: TYPES.form.v, ph: 0, t: 0 };
          S.foes.push(form);
        }
      } else {
        f.y += f.v * dt;
        if (f.type === 'cp') { f.x += Math.sin(f.t * 3 + f.ph) * 70 * dt; }
        if (f.type === 'typo') { f.x += Math.sin(f.t * 7 + f.ph) * 40 * dt; }
        f.x = Math.max(f.w / 2, Math.min(GW - f.w / 2, f.x));
      }
      /* shot hits */
      for (var k = S.shots.length - 1; k >= 0; k--) {
        var sh = S.shots[k];
        if (hit({ x: sh.x, y: sh.y, w: sh.w, h: sh.h }, f)) {
          S.shots.splice(k, 1); f.hp--; burst(sh.x, sh.y, '#7dd3fc', 3);
          if (f.hp <= 0) { S.foes.splice(j, 1); kill(f); break; }
        }
      }
      if (f.hp <= 0) { continue; }
      /* reached the bottom / hit the player */
      if (f.type !== 'boss' && f.y > GH - 34) {
        S.foes.splice(j, 1); lose(TYPES[f.type].dmg); burst(f.x, GH - 30, '#fb7185', 10);
        if (!S.over) { pop(f.x, GH - 50, 'Handarbeit!', '#fda4af'); }
      }
    }
    /* drops */
    for (var d = S.drops.length - 1; d >= 0; d--) {
      var p = S.drops[d]; p.y += p.v * dt;
      if (hit(p, { x: S.px, y: GH - 56, w: 54, h: 54 })) { S.drops.splice(d, 1); take(p.kind); }
      else if (p.y > GH + 20) { S.drops.splice(d, 1); }
    }
    /* particles / pops */
    for (var q = S.parts.length - 1; q >= 0; q--) {
      var pt = S.parts[q]; pt.x += pt.vx * dt; pt.y += pt.vy * dt; pt.vy += 260 * dt; pt.l -= dt;
      if (pt.l <= 0) { S.parts.splice(q, 1); }
    }
    for (var o = S.pops.length - 1; o >= 0; o--) { S.pops[o].y -= 34 * dt; S.pops[o].l -= dt * 1.1; if (S.pops[o].l <= 0) { S.pops.splice(o, 1); } }
  }

  /* ------------------------------------------------------------------ drawing */
  function rr(x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function txt(t, x, y, size, col, al, wt) {
    ctx.font = (wt || 700) + ' ' + size + 'px Inter, "Segoe UI", system-ui, sans-serif';
    ctx.fillStyle = col; ctx.textAlign = al || 'left'; ctx.textBaseline = 'middle'; ctx.fillText(t, x, y);
  }
  function drawBot(x, y) {
    ctx.save(); ctx.translate(x, y);
    var g = ctx.createLinearGradient(-24, -24, 24, 24); g.addColorStop(0, '#4f46e5'); g.addColorStop(.6, '#2563eb'); g.addColorStop(1, '#06b6d4');
    if (S.pw.shield > 0) {
      ctx.beginPath(); ctx.arc(0, 0, 40 + Math.sin(S.t * 8) * 2, 0, 6.283); ctx.strokeStyle = 'rgba(52,211,153,.85)'; ctx.lineWidth = 3; ctx.stroke();
      ctx.fillStyle = 'rgba(52,211,153,.12)'; ctx.fill();
    }
    ctx.shadowColor = 'rgba(79,70,229,.6)'; ctx.shadowBlur = 18; rr(-24, -24, 48, 48, 14); ctx.fillStyle = g; ctx.fill(); ctx.shadowBlur = 0;
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 3; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.save(); ctx.rotate(S.t * 1.4); ctx.beginPath(); ctx.arc(0, 0, 13, -1.57, 3.9); ctx.stroke(); ctx.restore();
    ctx.lineWidth = 3.4; ctx.beginPath(); ctx.moveTo(-6.5, 0.8); ctx.lineTo(-2, 5.4); ctx.lineTo(6.6, -4.4); ctx.stroke();
    ctx.strokeStyle = '#fbbf24'; ctx.lineWidth = 2.6; ctx.shadowColor = '#fbbf24'; ctx.shadowBlur = 8; ctx.beginPath(); ctx.ellipse(0, -33, 11, 3.5, 0, 0, 6.283); ctx.stroke(); ctx.shadowBlur = 0; /* halo */
    ctx.restore();
  }
  function drawFoe(f) {
    var T = TYPES[f.type], w = f.w, h = f.h;
    ctx.save(); ctx.translate(f.x, f.y);
    if (f.type === 'xls') {
      rr(-w / 2, -h / 2, w, h, 6); ctx.fillStyle = '#16a34a'; ctx.fill();
      ctx.fillStyle = '#fff'; ctx.globalAlpha = .9; ctx.fillRect(-w / 2 + 5, -h / 2 + 9, w - 10, h - 14); ctx.globalAlpha = 1;
      ctx.strokeStyle = '#86efac'; ctx.lineWidth = 1;
      for (var i = 1; i < 3; i++) { ctx.beginPath(); ctx.moveTo(-w / 2 + 5, -h / 2 + 9 + i * (h - 14) / 3); ctx.lineTo(w / 2 - 5, -h / 2 + 9 + i * (h - 14) / 3); ctx.stroke(); ctx.beginPath(); ctx.moveTo(-w / 2 + 5 + i * (w - 10) / 3, -h / 2 + 9); ctx.lineTo(-w / 2 + 5 + i * (w - 10) / 3, h / 2 - 5); ctx.stroke(); }
      txt('XLS', 0, -h / 2 + 5, 9, '#fff', 'center', 800);
    } else if (f.type === 'cp') {
      rr(-w / 2 + 8, -h / 2 + 5, w - 8, h - 5, 5); ctx.fillStyle = '#bae6fd'; ctx.fill();
      rr(-w / 2, -h / 2, w - 8, h - 5, 5); ctx.fillStyle = '#0ea5e9'; ctx.fill();
      txt('Ctrl+V', -4, 0, 9, '#fff', 'center', 800);
    } else if (f.type === 'typo') {
      txt('Teh', 0, -3, 15, '#f43f5e', 'center', 800);
      ctx.strokeStyle = '#f43f5e'; ctx.lineWidth = 1.6; ctx.beginPath();
      for (var x = -17; x < 17; x += 4) { ctx.lineTo(x, 8 + ((x / 4) % 2 ? 2 : -2)); } ctx.stroke();
    } else if (f.type === 'fax') {
      ctx.fillStyle = '#fff'; ctx.fillRect(-14, -h / 2 - 4, 28, 18);
      rr(-w / 2, -h / 2 + 8, w, h - 8, 7); ctx.fillStyle = '#64748b'; ctx.fill();
      ctx.fillStyle = '#cbd5e1'; ctx.fillRect(-w / 2 + 8, -h / 2 + 15, 18, 6); ctx.fillStyle = '#22d3ee'; ctx.fillRect(w / 2 - 16, -h / 2 + 15, 7, 6);
      txt('FAX', 0, 10, 10, '#e2e8f0', 'center', 800);
    } else if (f.type === 'stack') {
      for (var s = 3; s >= 0; s--) { rr(-w / 2 + (s % 2) * 3, -h / 2 + s * 8, w - 6, 20, 4); ctx.fillStyle = s % 2 ? '#fde68a' : '#fbbf24'; ctx.fill(); ctx.strokeStyle = '#d97706'; ctx.lineWidth = 1; ctx.stroke(); }
      txt('Zettel', 0, h / 2 - 5, 10, '#78350f', 'center', 800);
    } else if (f.type === 'form') {
      rr(-w / 2, -h / 2, w, h, 4); ctx.fillStyle = '#fff'; ctx.fill(); ctx.strokeStyle = '#fb7185'; ctx.lineWidth = 2; ctx.stroke();
      txt('!', 0, 1, 18, '#e11d48', 'center', 900);
    } else if (f.type === 'boss') {
      var bg = ctx.createLinearGradient(0, -h / 2, 0, h / 2); bg.addColorStop(0, '#8b5cf6'); bg.addColorStop(1, '#5b21b6');
      ctx.shadowColor = 'rgba(139,92,246,.7)'; ctx.shadowBlur = 24; rr(-w / 2, -h / 2, w, h, 12); ctx.fillStyle = bg; ctx.fill(); ctx.shadowBlur = 0;
      ctx.fillStyle = 'rgba(255,255,255,.18)'; ctx.fillRect(-w / 2 + 38, -h / 2 + 12, w - 54, h - 24);
      for (var r = 0; r < 3; r++) { ctx.beginPath(); ctx.arc(-w / 2 + 19, -h / 2 + 20 + r * 27, 7, 0, 6.283); ctx.fillStyle = '#e2e8f0'; ctx.fill(); }
      txt('Das Kleingedruckte', 14, -8, 14, '#fff', 'center', 800); txt('Seite 1 von 87', 14, 12, 10, '#ddd6fe', 'center', 600);
      /* eyes */
      ctx.fillStyle = '#fff'; ctx.fillRect(w / 2 - 44, -h / 2 + 10, 8, 8); ctx.fillRect(w / 2 - 28, -h / 2 + 10, 8, 8);
    }
    if (f.max > 1) {
      var bw = Math.max(34, w * .8); ctx.fillStyle = 'rgba(15,23,42,.55)'; ctx.fillRect(-bw / 2, -h / 2 - 11, bw, 4);
      ctx.fillStyle = f.type === 'boss' ? '#f472b6' : '#fbbf24'; ctx.fillRect(-bw / 2, -h / 2 - 11, bw * Math.max(0, f.hp) / f.max, 4);
    }
    ctx.restore();
  }
  function draw() {
    var g = ctx.createLinearGradient(0, 0, 0, GH); g.addColorStop(0, '#0b1b3a'); g.addColorStop(1, '#14307a');
    ctx.fillStyle = g; ctx.fillRect(0, 0, GW, GH);
    ctx.save();
    if (S.shake > 0) { ctx.translate(rnd(-5, 5) * S.shake * 2, rnd(-5, 5) * S.shake * 2); }
    ctx.strokeStyle = 'rgba(148,163,255,.08)'; ctx.lineWidth = 1;
    for (var x = 0; x <= GW; x += 44) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, GH); ctx.stroke(); }
    for (var y = -44 + S.scroll; y <= GH; y += 44) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(GW, y); ctx.stroke(); }
    ctx.fillStyle = 'rgba(239,68,68,.12)'; ctx.fillRect(0, GH - 34, GW, 34);
    txt('HANDARBEIT-ZONE', GW / 2, GH - 17, 11, 'rgba(252,165,165,.5)', 'center', 800);
    S.foes.forEach(drawFoe);
    S.drops.forEach(function (p) {
      var D = DROPS[p.kind]; ctx.save(); ctx.translate(p.x, p.y);
      rr(-22, -13, 44, 26, 13); ctx.fillStyle = D.col; ctx.shadowColor = D.col; ctx.shadowBlur = 14; ctx.fill(); ctx.shadowBlur = 0;
      txt(D.label, 0, 1, 10, '#fff', 'center', 800); ctx.restore();
    });
    S.shots.forEach(function (s) { ctx.save(); ctx.translate(s.x, s.y); ctx.rotate(Math.atan2(s.vx, -s.vy)); rr(-3, -9, 6, 18, 3); ctx.fillStyle = '#5eead4'; ctx.shadowColor = '#2dd4bf'; ctx.shadowBlur = 10; ctx.fill(); ctx.restore(); });
    drawBot(S.px, GH - 56);
    S.parts.forEach(function (p) { ctx.globalAlpha = Math.max(0, p.l / p.m); ctx.fillStyle = p.col; ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.283); ctx.fill(); });
    ctx.globalAlpha = 1;
    S.pops.forEach(function (p) { ctx.globalAlpha = Math.max(0, Math.min(1, p.l)); txt(p.txt, p.x, p.y, 13, p.col, 'center', 800); }); ctx.globalAlpha = 1;
    ctx.restore();

    /* HUD */
    txt('Score ' + S.score, 16, 20, 15, '#fff'); txt('Best ' + best, 16, 40, 11, '#93a8dd', 'left', 600);
    txt('Welle ' + S.wave, GW / 2, 20, 14, '#cbd5ff', 'center');
    if (S.combo >= 8) { txt('Combo x' + (1 + Math.min(4, Math.floor(S.combo / 8))), GW / 2, 40, 12, '#fbbf24', 'center'); }
    var hearts = ''; for (var i = 0; i < 5; i++) { hearts += i < S.nerves ? '♥ ' : '♡ '; }
    txt('Nerven ' + hearts, GW - 54, 20, 14, '#fb7185', 'right');
    var py = GH - 52, px = 16;
    [['coffee', 'Kaffee', '#f59e0b', 8], ['xml', 'Vorlage', '#38bdf8', 8], ['shield', 'Signatur', '#34d399', 6]].forEach(function (a) {
      if (S.pw[a[0]] > 0) { ctx.fillStyle = 'rgba(255,255,255,.12)'; rr(px, py, 74, 9, 4); ctx.fill(); ctx.fillStyle = a[2]; rr(px, py, 74 * S.pw[a[0]] / a[3], 9, 4); ctx.fill(); txt(a[1], px + 37, py - 8, 9, '#cbd5ff', 'center', 700); px += 84; }
    });
    if (S.msgT > 0) {
      ctx.globalAlpha = Math.min(1, S.msgT * 2); var tw = Math.min(GW - 40, ctx.measureText(S.msg).width + 40);
      ctx.font = '700 14px Inter, sans-serif'; tw = Math.min(GW - 40, ctx.measureText(S.msg).width + 36);
      rr(GW / 2 - tw / 2, 62, tw, 32, 16); ctx.fillStyle = 'rgba(255,255,255,.12)'; ctx.fill(); ctx.strokeStyle = 'rgba(255,255,255,.22)'; ctx.stroke();
      txt(S.msg, GW / 2, 78, 14, '#fff', 'center'); ctx.globalAlpha = 1;
    }
    if (S.paused) { panel('Pause', 'P zum Weitermachen · Esc zum Schließen'); }
    if (S.over) {
      panel('TEST FAILED… äh, GAME OVER', S.overMsg, 'Score ' + S.score + (S.score >= best && S.score > 0 ? '  ·  Neuer Bestwert!' : '  ·  Best ' + best), 'Enter = nochmal · Esc = schließen');
    }
  }
  function panel(a, b, c, d) {
    ctx.fillStyle = 'rgba(8,16,40,.72)'; ctx.fillRect(0, 0, GW, GH);
    txt(a, GW / 2, GH / 2 - 52, 26, '#fff', 'center', 800);
    if (b) { wrap(b, GW / 2, GH / 2 - 14, 520, 20); }
    if (c) { txt(c, GW / 2, GH / 2 + 38, 18, '#5eead4', 'center', 800); }
    if (d) { txt(d, GW / 2, GH / 2 + 74, 13, '#93a8dd', 'center', 600); }
  }
  function wrap(t, x, y, maxW, lh) {
    ctx.font = '600 15px Inter, sans-serif'; var words = t.split(' '), line = '', yy = y;
    words.forEach(function (w) { var test = line ? line + ' ' + w : w; if (ctx.measureText(test).width > maxW && line) { txt(line, x, yy, 15, '#c7d2fe', 'center', 600); line = w; yy += lh; } else { line = test; } });
    txt(line, x, yy, 15, '#c7d2fe', 'center', 600);
  }

  /* ------------------------------------------------------------------ loop */
  function loop(ts) {
    if (!open) { return; }
    var dt = Math.min(0.05, (ts - last) / 1000 || 0); last = ts;
    update(dt); draw();
    raf = requestAnimationFrame(loop);
  }

  /* ------------------------------------------------------------------ overlay */
  function build() {
    root = doc.createElement('div'); root.id = 'nmm-egg';
    root.setAttribute('style', 'position:fixed;inset:0;z-index:1000000;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:12px;background:rgba(6,12,32,.82);backdrop-filter:blur(6px);animation:nmmRise .35s ease both;font-family:Inter,system-ui,sans-serif;touch-action:none');
    var wrapEl = doc.createElement('div'); wrapEl.setAttribute('style', 'position:relative;width:min(96vw,calc((100vh - 90px) * 4 / 3),720px);aspect-ratio:4/3;border-radius:22px;overflow:hidden;box-shadow:0 40px 90px -20px #000,0 0 0 1px rgba(255,255,255,.14)');
    cv = doc.createElement('canvas'); cv.setAttribute('style', 'width:100%;height:100%;display:block;cursor:crosshair');
    var dpr = Math.min(2, W.devicePixelRatio || 1); cv.width = GW * dpr; cv.height = GH * dpr; ctx = cv.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    wrapEl.appendChild(cv);
    var close = doc.createElement('button'); close.type = 'button'; close.textContent = '✕'; close.setAttribute('aria-label', 'Schließen');
    close.setAttribute('style', 'position:absolute;top:10px;right:10px;width:30px;height:30px;border-radius:50%;border:1px solid rgba(255,255,255,.25);background:rgba(255,255,255,.1);color:#fff;cursor:pointer;font-size:14px;line-height:1');
    close.addEventListener('click', closeGame); wrapEl.appendChild(close);
    var hint = doc.createElement('div'); hint.textContent = '← → bewegen · Leertaste schießen · P Pause · Esc schließen · NoMoreManual: Paperwork Panic';
    hint.setAttribute('style', 'color:#93a8dd;font-size:12.5px;font-weight:600;text-align:center;padding:0 12px');
    root.appendChild(wrapEl); root.appendChild(hint); doc.body.appendChild(root);
    function rel(e) { var r = cv.getBoundingClientRect(); return (e.clientX - r.left) / r.width * GW; }
    cv.addEventListener('pointermove', function (e) { pointerX = rel(e); });
    cv.addEventListener('pointerdown', function (e) { pointerX = rel(e); firing = true; if (S && S.over) { reset(); } try { cv.setPointerCapture(e.pointerId); } catch (x) { /* ignore */ } });
    cv.addEventListener('pointerup', function () { firing = false; });
    cv.addEventListener('pointercancel', function () { firing = false; });
    root.addEventListener('click', function (e) { if (e.target === root) { closeGame(); } });
  }
  function openGame() {
    if (open) { return; }
    open = true; keys = {}; pointerX = null; firing = false; build(); reset();
    last = performance.now(); raf = requestAnimationFrame(loop);
  }
  function closeGame() {
    if (!open) { return; }
    open = false; cancelAnimationFrame(raf); keys = {}; firing = false;
    if (root && root.parentNode) { root.parentNode.removeChild(root); }
    root = cv = ctx = null;
  }

  /* ------------------------------------------------------------------ triggers */
  function onKey(e) {
    var k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (!open) {
      var t = e.target; if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) { return; }
      konami.push(k); if (konami.length > 10) { konami.shift(); }
      if (konami.join(',') === KON) { konami = []; openGame(); }
      return;
    }
    e.stopPropagation();
    if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', ' '].indexOf(k) >= 0 || k === 'a' || k === 'd') { e.preventDefault(); }
    if (k === 'Escape') { closeGame(); return; }
    if (k === 'p' && S && !S.over) { S.paused = !S.paused; return; }
    if (k === 'Enter' && S && S.over) { reset(); return; }
    keys[k] = true;
  }
  function onKeyUp(e) { if (!open) { return; } e.stopPropagation(); var k = e.key.length === 1 ? e.key.toLowerCase() : e.key; keys[k] = false; }
  function onClick(e) {
    var logo = e.target && e.target.closest ? e.target.closest('.nmm-logo') : null;
    if (!logo || open) { return; }
    var now = Date.now(); clicks = clicks.filter(function (t) { return now - t < 2500; }); clicks.push(now);
    logo.classList.remove('wiggle'); void logo.offsetWidth; logo.classList.add('wiggle');
    if (clicks.length >= 5) { clicks = []; openGame(); }
    else if (clicks.length === 3) { toast('Noch ' + (5 - clicks.length) + ' Klicks … 👀'); }
  }
  function toast(t) {
    var el = doc.createElement('div'); el.className = 'nmm-toast'; el.textContent = t; doc.body.appendChild(el);
    setTimeout(function () { if (el.parentNode) { el.parentNode.removeChild(el); } }, 1400);
  }
  doc.addEventListener('keydown', onKey, true);
  doc.addEventListener('keyup', onKeyUp, true);
  doc.addEventListener('click', onClick, true);

  W.__nmmEgg = {
    version: VERSION,
    open: openGame,
    close: closeGame,
    state: function () { return S; },
    destroy: function () {
      closeGame();
      doc.removeEventListener('keydown', onKey, true); doc.removeEventListener('keyup', onKeyUp, true); doc.removeEventListener('click', onClick, true);
    }
  };
})();
