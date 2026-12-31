/* Score Time LED renderer for the browser.
 * Same layout as device/scoretime/render.py, drawn on a 192x32 canvas.
 * Used by the phone app preview (index.html) and the virtual board (demo.html). */
var FONT = {"0":["01110","10001","10011","10101","11001","10001","01110"],"1":["00100","01100","00100","00100","00100","00100","01110"],"2":["01110","10001","00001","00010","00100","01000","11111"],"3":["11110","00001","00001","01110","00001","00001","11110"],"4":["00010","00110","01010","10010","11111","00010","00010"],"5":["11111","10000","11110","00001","00001","10001","01110"],"6":["00110","01000","10000","11110","10001","10001","01110"],"7":["11111","00001","00010","00100","01000","01000","01000"],"8":["01110","10001","10001","01110","10001","10001","01110"],"9":["01110","10001","10001","01111","00001","00010","01100"],"A":["01110","10001","10001","11111","10001","10001","10001"],"B":["11110","10001","10001","11110","10001","10001","11110"],"C":["01110","10001","10000","10000","10000","10001","01110"],"D":["11100","10010","10001","10001","10001","10010","11100"],"E":["11111","10000","10000","11110","10000","10000","11111"],"F":["11111","10000","10000","11110","10000","10000","10000"],"G":["01110","10001","10000","10111","10001","10001","01111"],"H":["10001","10001","10001","11111","10001","10001","10001"],"I":["01110","00100","00100","00100","00100","00100","01110"],"J":["00111","00010","00010","00010","00010","10010","01100"],"K":["10001","10010","10100","11000","10100","10010","10001"],"L":["10000","10000","10000","10000","10000","10000","11111"],"M":["10001","11011","10101","10101","10001","10001","10001"],"N":["10001","10001","11001","10101","10011","10001","10001"],"O":["01110","10001","10001","10001","10001","10001","01110"],"P":["11110","10001","10001","11110","10000","10000","10000"],"Q":["01110","10001","10001","10001","10101","10010","01101"],"R":["11110","10001","10001","11110","10100","10010","10001"],"S":["01111","10000","10000","01110","00001","00001","11110"],"T":["11111","00100","00100","00100","00100","00100","00100"],"U":["10001","10001","10001","10001","10001","10001","01110"],"V":["10001","10001","10001","10001","10001","01010","00100"],"W":["10001","10001","10001","10101","10101","10101","01010"],"X":["10001","10001","01010","00100","01010","10001","10001"],"Y":["10001","10001","10001","01010","00100","00100","00100"],"Z":["11111","00001","00010","00100","01000","10000","11111"]," ":["000","000","000","000","000","000","000"],":":["0","1","1","0","1","1","0"],".":["0","0","0","0","0","1","1"],",":["00","00","00","00","01","01","10"],"%":["11001","11010","00010","00100","01000","01011","10011"],"*":["000","101","010","101","000","000","000"],"°":["010","101","010","000","000","000","000"],"'":["1","1","0","0","0","0","0"],"-":["000","000","000","111","000","000","000"],"+":["000","010","010","111","010","010","000"],"/":["00001","00010","00010","00100","01000","01000","10000"],"&":["01100","10010","10100","01000","10101","10010","01101"],"@":["01110","10001","10111","10101","10111","10000","01111"],"#":["01010","11111","01010","01010","01010","11111","01010"],"!":["1","1","1","1","1","0","1"],"?":["01110","10001","00001","00010","00100","00000","00100"],"(":["01","10","10","10","10","10","01"],")":["10","01","01","01","01","01","10"],"$":["00100","01111","10100","01110","00101","11110","00100"],"\"":["101","101","000","000","000","000","000"],"=":["000","000","111","000","111","000","000"],">":["1000","0100","0010","0001","0010","0100","1000"],"▲":["00000","00100","01110","11111","00000","00000","00000"],"▼":["00000","11111","01110","00100","00000","00000","00000"]}; // generated from device/scoretime/font.py
var LEAGUE_COLORS = {};
function hexRgb(h) { h = (h || "444444").replace("#", ""); return [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)); }
function ledSafe(c, min = 90) { const p = Math.max(...c); if (p >= min) return c; if (!p) return [60, 60, 60]; return c.map(v => Math.min(255, Math.round(v * min / p))); }
function tw(t, s = 1) { let w = 0; for (const ch of String(t).toUpperCase()) w += ((FONT[ch] || FONT["?"])[0].length + 1) * s; return Math.max(0, w - s); }
function makeBuf(w) { return { w, h: 32, px: new Uint8ClampedArray(w * 32 * 3) }; }
function fill(b, x, y, w, h, c) { for (let j = y; j < y + h; j++) for (let i = x; i < x + w; i++) if (i >= 0 && i < b.w && j >= 0 && j < 32) { const o = (j * b.w + i) * 3; b.px[o] = c[0]; b.px[o + 1] = c[1]; b.px[o + 2] = c[2]; } }
function text(b, x, y, t, c, s = 1) {
  for (const ch of String(t).toUpperCase()) { const g = FONT[ch] || FONT["?"];
    g.forEach((row, r) => [...row].forEach((bit, k) => { if (bit === "1") fill(b, x + k * s, y + r * s, s, s, c); }));
    x += (g[0].length + 1) * s; }
}
const C = { W: [255, 255, 255], DIM: [110, 110, 110], LIVE: [255, 200, 0], FIN: [170, 170, 170], UP: [0, 190, 255], RED: [255, 40, 40], DIV: [40, 40, 40] };
function preStatus(g) { const d = new Date(g.start);
  if (g.time_valid === false) return [d.toLocaleDateString([], { weekday: "short" }).toUpperCase(), d.toLocaleDateString([], { month: "short", day: "numeric" }).toUpperCase()]; const t = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }).replace(/\s?([AP])M/i, " $1M").split(" ");
  if (d.toDateString() === new Date().toDateString()) return [t[0], t[1] || ""];
  return [d.toLocaleDateString([], { weekday: "short" }).toUpperCase(), t[0] + (t[1] || "")[0]]; }
// ---- team logos: 15x15 LED-ready PNGs from the server (/api/logo) ----
const LOGO = 15, LOGO_PX = {}, LOGO_LISTENERS = new Set();
function logoPx(url, size = LOGO) {
  if (!url || !url.startsWith("https://a.espncdn.com/")) return null;
  const k = size + "|" + url;
  if (k in LOGO_PX) return LOGO_PX[k];
  LOGO_PX[k] = null;
  const img = new Image();
  img.onload = () => {
    const c = document.createElement("canvas"); c.width = c.height = size;
    const x = c.getContext("2d"); x.drawImage(img, 0, 0, size, size);
    LOGO_PX[k] = x.getImageData(0, 0, size, size).data; LOGO_LISTENERS.forEach(f => f());
  };
  img.src = "/api/logo?s=" + size + "&u=" + encodeURIComponent(url);
  return null;
}
function blitLogo(b, x0, y0, d, size = LOGO) {
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const i = (y * size + x) * 4, o = ((y0 + y) * b.w + x0 + x) * 3;
    b.px[o] = d[i]; b.px[o + 1] = d[i + 1]; b.px[o + 2] = d[i + 2];
  }
}
function gameCard(g, logos) {
  const lw = logos ? LOGO + 1 : 0;
  const BOX = 27, sa = String(g.away.score || ""), sh = String(g.home.score || ""), showS = g.state !== "pre";
  const sw = showS ? Math.max(tw(sa, 2), tw(sh, 2), 12) : 0;
  let [l1, l2] = g.state === "pre" ? preStatus(g) : g.status; const col = g.state === "pre" ? C.UP : g.state === "post" ? C.FIN : C.LIVE;
  const bases = g.sport === "baseball" && g.state === "in";
  const stw = Math.max(tw(l1), tw(l2), bases ? 21 : 0), posw = g.sport === "football" ? 4 : 0;
  const w = lw + BOX + posw + (showS ? 3 + sw : 0) + 5 + stw + 2, b = makeBuf(w);
  let leader = null; if (showS && /^\d+$/.test(sa) && /^\d+$/.test(sh) && sa !== sh) leader = +sa > +sh ? "away" : "home";
  [["away", g.away, 1], ["home", g.home, 17]].forEach(([side, t, y]) => {
    if (logos) { const d = logoPx(t.logo); if (d) blitLogo(b, 0, y, d); }
    const tc = ledSafe(hexRgb(t.color)); fill(b, lw, y, BOX, 15, tc); const a = t.abbr.slice(0, 4), aw = tw(a);
    text(b, lw + Math.floor((BOX - aw) / 2) + (BOX - aw) % 2, y + 4, a, (0.299 * tc[0] + 0.587 * tc[1] + 0.114 * tc[2]) > 150 ? [0, 0, 0] : C.W); let x = lw + BOX;
    if (posw) { if (g.situation.possession === t.id) fill(b, x + 1, y + 6, 2, 3, g.situation.redzone ? C.RED : [200, 120, 40]); x += posw; }
    if (showS) { const s = side === "away" ? sa : sh; text(b, x + 3 + sw - tw(s, 2), y + 1, s, g.state === "post" && leader && leader !== side ? C.DIM : C.W, 2); }
  });
  text(b, w - stw - 2, 5, l1, col); text(b, w - stw - 2, 21, l2, col);
  return b;
}
// Game mode (same layout as render.focus_base / focus_ticker): one game held still.
function focusShow(g, show) {
  show = show || {}; const ex = g.extras || {};
  return { play: show.play !== false ? ex.last_play || "" : "", stats: show.stats !== false ? ex.stats || [] : [],
           wp: show.winprob !== false && typeof ex.winprob === "number" ? ex.winprob : null };
}
function gmShow(s) { s = s || {}; return { play: s.gm_play !== false, stats: s.gm_stats !== false, winprob: s.gm_winprob !== false, field: s.gm_field !== false }; }
// Live mini field (same as render.field_kind / draw_football_field / draw_baseball_field)
const MF = { TURF: [[0, 62, 0], [0, 80, 0]], YARD: [70, 120, 70], FIFTY: [120, 170, 120], LOS: [0, 130, 255], FIRST: [255, 210, 0],
             BALL: [200, 120, 40], DIRT: [120, 75, 30], INF: [0, 55, 0], OFF: [90, 90, 90], ON: [255, 200, 0] };
function fieldKind(g, show) {
  if ((show || {}).field === false || g.state !== "in") return null; const s = g.situation || {};
  if (g.sport === "football" && Number.isInteger(s.ball) && (s.possession === g.away.id || s.possession === g.home.id)) return "football";
  if (g.sport === "baseball" && "outs" in s) return "baseball";
  return null;
}
function fieldDim(c, peak = 120) { c = ledSafe(c); const p = Math.max(...c) || 1; return c.map(v => Math.min(255, Math.floor(v * peak / p))); }
function yardX(x0, y) { return x0 + 6 + Math.max(0, Math.min(49, Math.round(y * 49 / 100))); }
function footballField(b, x0, y0, g) {
  const s = g.situation, H = 7;
  fill(b, x0, y0, 6, H, fieldDim(hexRgb(g.away.color))); fill(b, x0 + 56, y0, 6, H, fieldDim(hexRgb(g.home.color)));
  for (let i = 0; i < 10; i++) { const a = yardX(x0, i * 10), e = yardX(x0, (i + 1) * 10); fill(b, a, y0, e - a + (i === 9 ? 1 : 0), H, MF.TURF[i % 2]); }
  for (let yd = 10; yd < 100; yd += 10) fill(b, yardX(x0, yd), y0, 1, H, yd === 50 ? MF.FIFTY : MF.YARD);
  const pos = 100 - s.ball, homeBall = s.possession === g.home.id, togo = +s.togo || 0;
  if (s.down_n && togo && !s.goal) { const ln = homeBall ? pos - togo : pos + togo; if (ln > 0 && ln < 100) fill(b, yardX(x0, ln), y0, 1, H, MF.FIRST); }
  const bx = yardX(x0, pos), by = y0 + (H >> 1), ball = s.redzone ? C.RED : MF.BALL;
  fill(b, bx, y0, 1, H, MF.LOS); fill(b, bx - 1, by, 3, 1, ball); fill(b, bx, by - 1, 1, 1, ball); fill(b, bx, by + 1, 1, 1, ball);
  fill(b, homeBall ? bx - 2 : bx + 2, by, 1, 1, C.W);
}
function diamond(b, cx, y0, s) {
  const top = y0 + 1, mid = y0 + 7, bot = y0 + 13;
  for (let dy = -5; dy <= 5; dy++) { const h = 5 - Math.abs(dy); fill(b, cx - h, mid + dy, 2 * h + 1, 1, MF.INF); }
  for (let i = 0; i < 7; i++) [[cx + i, bot - i], [cx + 6 - i, mid - i], [cx - i, top + i], [cx - 6 + i, mid + i]].forEach(([x, y]) => fill(b, x, y, 1, 1, MF.DIRT));
  fill(b, cx, mid, 1, 1, MF.DIRT);
  const base = (x, y, lit) => [[0, -1], [-1, 0], [0, 0], [1, 0], [0, 1]].forEach(([dx, dy]) => fill(b, x + dx, y + dy, 1, 1, lit ? MF.ON : MF.OFF));
  base(cx, top, s.on2); base(cx - 6, mid, s.on3); base(cx + 6, mid, s.on1);
  fill(b, cx - 1, bot - 1, 3, 1, C.W); fill(b, cx, bot, 1, 1, C.W);
}
function baseballField(b, cx, y0, s) {
  const count = `${s.balls || 0}-${s.strikes || 0}`, dx = cx - 7;
  diamond(b, cx, y0, s); text(b, dx - 5 - tw(count), y0 + 4, count, C.UP);
  for (let i = 0; i < 3; i++) fill(b, dx + 15 + 4 + i * 4, y0 + 6, 3, 3, i < (s.outs || 0) ? C.RED : [70, 70, 70]);
}
function sitLines(g) {
  const s = g.situation || {}; if (g.state !== "in") return ["", ""];
  if (g.sport === "football") return [(s.down || "").toUpperCase(), (s.spot || "").toUpperCase()];
  if (g.sport === "baseball" && "outs" in s) return [`${s.balls || 0}-${s.strikes || 0}`, `${s.outs} OUT${s.outs === 1 ? "" : "S"}`];
  return ["", ""];
}
function focusBuf(g, logos, t = 0, show = null) {
  const W = 192, L = 30, b = makeBuf(W), showS = g.state !== "pre", f = focusShow(g, show), compact = !!(f.play || f.stats.length);
  const sa = String(g.away.score || ""), sh = String(g.home.score || "");
  let leader = null; if (showS && /^\d+$/.test(sa) && /^\d+$/.test(sh) && sa !== sh) leader = +sa > +sh ? "away" : "home";
  const sc = side => g.state === "post" && leader && leader !== side ? C.DIM : C.W;
  [["away", g.away, 1], ["home", g.home, W - L - 1]].forEach(([side, tm, x]) => {
    const d = logos ? logoPx(tm.logo, L) : null, col = ledSafe(hexRgb(tm.color));
    if (d) blitLogo(b, x, 0, d, L);
    else { fill(b, x, 0, L, L, col); const a = tm.abbr.slice(0, 4); text(b, x + ((L - tw(a)) >> 1), 11, a, textOn(col)); }
    if (g.focus_team && g.focus_team === tm.id) fill(b, x + 3, 31, L - 6, 1, ledSafe(hexRgb(tm.color), 160));
  });
  const left = L + 4, right = W - L - 4, iw = right - left, ha = g.home.abbr.slice(0, 4), sy = compact ? 8 : 12;
  text(b, left, 0, g.away.abbr.slice(0, 4), C.W); text(b, right - tw(ha), 0, ha, C.W);
  if (showS) { text(b, left, sy, sa, sc("away"), 2); text(b, right - tw(sh, 2), sy, sh, sc("home"), 2); }
  const sit = g.situation || {};
  if (g.sport === "football" && (sit.possession === g.away.id || sit.possession === g.home.id)) {
    const ball = sit.redzone ? C.RED : [200, 120, 40];
    if (sit.possession === g.away.id) fill(b, left + tw(sa, 2) + 2, sy + 5, 2, 3, ball); else fill(b, right - tw(sh, 2) - 4, sy + 5, 2, 3, ball);
  }
  const [l1, l2] = g.state === "pre" ? preStatus(g) : g.status, col = g.state === "pre" ? C.UP : g.state === "post" ? C.FIN : C.LIVE;
  const field = fieldKind(g, show);
  if (field) {
    const st = [l1, l2].filter(Boolean).join(" "); text(b, 96 - (tw(st) >> 1), 0, st, col);
    const fy = compact ? 8 : 11;
    if (field === "football") { footballField(b, 96 - 31, fy, g); const dn = (sit.down || "").toUpperCase(); text(b, 96 - (tw(dn) >> 1), fy + 8, dn, C.UP); }
    else baseballField(b, 96, fy, sit);
  }
  if (compact) {
    if (!field) { const st = [l1, l2].filter(Boolean).join(" "); text(b, 96 - (tw(st) >> 1), 0, st, col);
      const [s1, s2] = sitLines(g); text(b, 96 - (tw(s1) >> 1), 8, s1, C.UP); text(b, 96 - (tw(s2) >> 1), 15, s2, C.UP); }
    // bottom row: last play scrolling by, then one team-stat row at a time
    const items = [];
    if (f.play) { const p = f.play.toUpperCase(); items.push(["play", p, (tw(p) + iw) / 40]); }
    f.stats.forEach(r => items.push(["stat", r, 3]));
    const total = items.reduce((s, i) => s + i[2], 0); let pos = t % total;
    const row = makeBuf(iw);
    for (const [kind, v, d] of items) {
      if (pos < d) {
        if (kind === "play") text(row, iw - Math.floor(pos * 40), 0, v, C.W);
        else { const [lbl, a, h] = v.map(String); text(row, 0, 0, a, C.W); text(row, iw - tw(h), 0, h, C.W); text(row, (iw - tw(lbl)) >> 1, 0, lbl, C.LIVE); }
        break;
      }
      pos -= d;
    }
    for (let y = 0; y < 7; y++) b.px.set(row.px.subarray(y * iw * 3, (y + 1) * iw * 3), ((23 + y) * W + left) * 3);
  } else if (!field) { text(b, 96 - (tw(l1) >> 1), 9, l1, col); text(b, 96 - (tw(l2 || "") >> 1), 19, l2 || "", col); }
  if (f.wp !== null) { const hw = Math.max(0, Math.min(iw, Math.round(iw * f.wp)));
    fill(b, left, 31, iw - hw, 1, ledSafe(hexRgb(g.away.color), 160)); fill(b, left + iw - hw, 31, hw, 1, ledSafe(hexRgb(g.home.color), 160)); }
  return b;
}
// Pair screen (same layout as render.pair_screen): QR on a light square + typed code.
function pairBuf(rows, code, link) {
  const b = makeBuf(192), n = rows.length + 2, y0 = (32 - n) >> 1;
  if (n > 32) return messageBuf("ENTER THIS CODE IN THE APP", code);
  fill(b, 2, y0, n, n, [200, 200, 200]);
  rows.forEach((r, y) => { for (let x = 0; x < r.length; x++) if (r[x] === "1") fill(b, 3 + x, y0 + 1 + y, 1, 1, [0, 0, 0]); });
  const x = 2 + n + 6; text(b, x, 2, "SCAN TO SET UP", C.UP);
  text(b, x, 13, "OR ENTER CODE", C.DIM); text(b, x + tw("OR ENTER CODE") + 5, 13, code, C.W);
  let host = ""; try { host = new URL(link).host.toUpperCase(); } catch (e) {}
  text(b, x, 24, host.slice(0, Math.max(0, (192 - x) / 6 | 0)), C.DIM);
  return b;
}
async function qrRows(text) { const r = await fetch("/api/qr?d=" + encodeURIComponent(text)); if (!r.ok) throw new Error("qr"); return (await r.json()).m; }
function leagueCard(lbl, color) { const w = tw(lbl, 2) + 10, b = makeBuf(w); fill(b, 0, 4, w, 24, ledSafe(hexRgb(color), 120)); text(b, 5, 9, lbl, C.W, 2); return b; }
function messageBuf(top, big, col) {
  const b = makeBuf(192);
  if (big) { text(b, (192 - tw(top)) / 2 | 0, 0, top, col || C.UP); text(b, (192 - tw(big, 2)) / 2 | 0, 11, big, C.W, 2); }
  else { text(b, Math.max(0, (192 - tw(top)) / 2 | 0), 12, top, col || C.UP); }
  return b;
}
// ---- between games (same as render.next_card / standings_card / weather_card) ----
function joinH(parts) { const w = parts.reduce((s, p) => s + p[0].w, 0), b = makeBuf(Math.max(1, w)); let x = 0;
  parts.forEach(([p]) => { for (let j = 0; j < 32; j++) b.px.set(p.px.subarray(j * p.w * 3, (j + 1) * p.w * 3), (j * w + x) * 3); x += p.w; }); return b; }
function countdown(iso) {
  const m = Math.floor((new Date(iso) - Date.now()) / 60000);
  if (m <= 0) return "STARTING"; if (m < 60) return `IN ${m} MIN`;
  if (m < 1440) { const h = Math.floor(m / 60); return `IN ${h} HR${h === 1 ? "" : "S"}`; }
  const d = Math.round(m / 1440); return `IN ${d} DAY${d === 1 ? "" : "S"}`;
}
function nextCard(g, logos) {
  const label = "NEXT GAME", when = countdown(g.start), lw = Math.max(tw(label), tw(when)) + 6, lb = makeBuf(lw);
  text(lb, 0, 6, label, C.DIM); text(lb, 0, 19, when, C.LIVE);
  return joinH([[lb], [gameCard(g, logos)]]);
}
function standingsCard(gr, logos) {
  const ents = gr.teams.map(t => [t, (logos ? LOGO + 2 : 0) + Math.max(tw(t.abbr), tw(t.record), tw(t.extra || ""))]);
  const title = `${gr.league_label || ""} ${gr.name}`.trim();
  const b = makeBuf(Math.max(tw(title), ents.reduce((s, e) => s + e[1], 0) + 8 * (ents.length - 1)));
  text(b, 0, 0, title, C.UP); let x = 0;
  ents.forEach(([t, w]) => { let tx = x;
    if (logos) { const d = logoPx(t.logo); if (d) blitLogo(b, x, 9, d); tx += LOGO + 2; }
    const mine = t.id === gr.team_id;
    text(b, tx, 9, t.abbr, mine ? C.LIVE : C.W); text(b, tx, 17, t.record, mine ? C.W : C.DIM); text(b, tx, 25, t.extra || "", C.DIM);
    x += w + 8; });
  return b;
}
// ---- playoffs (same as render.race_card / bracket_card) ----
const PO = { IN: [0, 220, 90], PLAYIN: [255, 140, 0], OUT: [200, 60, 60] };
function dashed(b, x, c) { for (let y = 8; y < 32; y += 2) fill(b, x, y, 1, 1, c); }
function raceCard(p, logos) {
  const gap = 9, dots = tw("...") + gap;
  const ents = p.teams.map(t => [t, (logos ? LOGO + 2 : 0) + Math.max(tw(`${t.seed} ${t.abbr}`), tw(t.record), tw(t.note || ""))]);
  const title = `${p.league_label || ""} ${p.name} PLAYOFF RACE`.trim();
  const b = makeBuf(Math.max(tw(title), ents.reduce((s, e) => s + e[1], 0) + gap * (ents.length - 1) + ents.filter(e => e[0].gap).length * dots));
  text(b, 0, 0, title, C.UP); let x = 0;
  ents.forEach(([t, w], i) => {
    if (t.gap) { text(b, x, 17, "...", C.DIM); x += dots; }
    let tx = x;
    if (logos) { const d = logoPx(t.logo); if (d) blitLogo(b, x, 9, d); tx += LOGO + 2; }
    const mine = t.id === p.team_id, zc = t.zone === "in" ? PO.IN : t.zone === "playin" ? PO.PLAYIN : C.DIM, sd = String(t.seed);
    text(b, tx, 9, sd, zc); text(b, tx + tw(sd) + 5, 9, t.abbr, mine ? C.LIVE : C.W);
    text(b, tx, 17, t.record, mine ? C.W : C.DIM);
    const n = t.note || "", nc = n === "IN" || n.startsWith("+") ? PO.IN : n === "OUT" || n.startsWith("-") ? PO.OUT : C.DIM;
    text(b, tx, 25, n, nc);
    x += w; const nx = ents[i + 1];
    if (nx && !nx[0].gap) { if (t.seed === p.cut) dashed(b, x + (gap >> 1), PO.OUT); else if (p.playin && t.seed === p.playin) dashed(b, x + (gap >> 1), PO.PLAYIN); }
    x += gap;
  });
  return b;
}
function matchupPieces(m, team) {
  const out = [];
  m.teams.forEach((t, i) => {
    const c = t.id === team ? C.LIVE : m.state === "post" && !t.won ? C.DIM : C.W;
    out.push([t.abbr, c]);
    if (m.state !== "pre" || m.series) out.push([" " + t.score, m.state === "in" && !m.series ? C.LIVE : c]);
    if (i === 0) out.push([m.state !== "pre" ? "  " : " - ", C.DIM]);
  });
  if (m.state === "pre" && !m.series && m.start) { const d = new Date(m.start), opt = BOARD_TZ ? { timeZone: BOARD_TZ } : {};
    let md; try { md = d.toLocaleDateString("en-US", { ...opt, month: "numeric", day: "numeric" }); } catch (e) { md = `${d.getMonth() + 1}/${d.getDate()}`; }
    out.push([" " + md, C.UP]); }
  return out;
}
function bracketCard(p) {
  const gap = 6, arrow = tw(">") + 12;
  const cols = p.rounds.map((r, i) => { const ms = r.matchups.map(m => matchupPieces(m, p.team_id)), chunks = [];
    for (let k = 0; k < ms.length; k += 3) chunks.push(ms.slice(k, k + 3));
    const title = i === 0 ? `${p.league_label || ""} ${r.name}`.trim() : r.name;
    const cw = chunks.map(ch => Math.max(...ch.map(ps => tw(ps.map(q => q[0]).join("")))));
    return { title, chunks, cw, w: Math.max(tw(title), cw.reduce((s, v) => s + v, 0) + gap * (cw.length - 1)) }; });
  const b = makeBuf(Math.max(1, cols.reduce((s, c) => s + c.w, 0) + arrow * (cols.length - 1)));
  let x = 0;
  cols.forEach((c, i) => {
    text(b, x, 0, c.title, C.UP); let cx = x;
    c.chunks.forEach((ch, k) => { ch.forEach((ps, row) => { let px = cx; ps.forEach(([s, col]) => { text(b, px, 9 + 8 * row, s, col); px += tw(s) + 1; }); }); cx += c.cw[k] + gap; });
    x += c.w;
    if (i < cols.length - 1) { text(b, x + 6, 17, ">", C.DIM); x += arrow; }
  });
  return b;
}
function playoffCard(p, logos) { return p.kind === "bracket" ? bracketCard(p) : raceCard(p, logos); }
let BOARD_TZ = undefined;   // set from the board's time zone setting
function tempColor(t, u) { const f = u === "C" ? t * 9 / 5 + 32 : t; return f < 32 ? [120, 180, 255] : f < 60 ? [120, 230, 200] : f < 80 ? [255, 200, 0] : [255, 120, 40]; }
function weatherCard(w) {
  const now = new Date(), opt = BOARD_TZ ? { timeZone: BOARD_TZ } : {};
  let hm, ap, date;
  try {
    [hm, ap] = now.toLocaleTimeString("en-US", { ...opt, hour: "numeric", minute: "2-digit" }).split(" ");
    date = now.toLocaleDateString("en-US", { ...opt, weekday: "short", month: "short", day: "numeric" }).replace(",", "").toUpperCase();
  } catch (e) { BOARD_TZ = undefined; return weatherCard(w); }
  const cw = Math.max(tw(hm, 2) + 2 + tw(ap), tw(date));
  let temp, hilo, ww = 0;
  if (w) { temp = `${w.temp}°`; hilo = `H ${w.hi}  L ${w.lo}`; ww = Math.max(tw(temp, 2), tw(w.words || ""), tw(hilo)); }
  const b = makeBuf(cw + (w ? 12 + ww : 0));
  text(b, 0, 2, hm, C.W, 2); text(b, tw(hm, 2) + 2, 2, ap, C.DIM); text(b, 0, 22, date, C.DIM);
  if (w) { const x = cw + 12; text(b, x, 2, temp, tempColor(w.temp, w.units), 2); text(b, x + tw(temp, 2) + 4, 2, w.units || "F", C.DIM);
    text(b, x, 18, w.words || "", C.UP); text(b, x, 25, hilo, C.DIM); }
  return b;
}
function idleCards(idle, logos) {
  if (!idle) return [];
  const out = (idle.next || []).map(g => nextCard(g, logos)).concat((idle.standings || []).map(g => standingsCard(g, logos)),
    (idle.playoffs || []).map(p => playoffCard(p, logos)));
  if (idle.weather || idle.clock) out.push(weatherCard(idle.weather));
  return out;
}
// ---- favorite players (same as render.player_card) ----
function playerCard(p, logos) {
  const team = p.team || {}, col = ledSafe(hexRgb(team.color || "444444"), 120), d = logos ? logoPx(team.logo) : null;
  const tx = 4 + (d ? LOGO + 3 : 1), head = (p.name || "").toUpperCase(), pos = (p.pos || "").toUpperCase(), line = p.line || "", when = p.when || "";
  const b = makeBuf(tx + Math.max(tw(head) + (pos ? tw(pos) + 4 : 0), tw(line), tw(when)) + 2);
  fill(b, 0, 2, 2, 28, col); if (d) blitLogo(b, 4, 8, d);
  text(b, tx, 1, head, C.W); if (pos) text(b, tx + tw(head) + 4, 1, pos, C.DIM);
  text(b, tx, 12, line, p.live ? C.LIVE : C.W); text(b, tx, 23, when, p.live ? C.RED : C.DIM); return b;
}
// ---- market ticker (same as render.ticker_card) ----
function tickerCard(quotes) {
  const blocks = quotes.map(q => { const pct = +q.change_pct || 0, chg = `${pct >= 0 ? "\u25b2" : "\u25bc"}${Math.abs(pct).toFixed(2)}%`;
    return [q, chg, Math.max(tw(q.label || ""), tw(q.price_text || ""), tw(chg))]; });
  const b = makeBuf(Math.max(1, blocks.reduce((s, x) => s + x[2], 0) + 10 * Math.max(0, blocks.length - 1))); let x = 0;
  blocks.forEach(([q, chg, w]) => { text(b, x, 2, q.label || "", C.UP); text(b, x, 12, q.price_text || "", C.W);
    text(b, x, 22, chg, (+q.change_pct || 0) >= 0 ? [40, 220, 90] : C.RED); x += w + 10; });
  return b;
}
// ---- Sleeper fantasy (same as render.fantasy_card) ----
function fantasyCard(f) {
  const title = `FANTASY WK ${f.week ?? ""}  ${f.league || ""}`.trim();
  const blocks = (f.pairs || []).map(pair => { const pts = pair.map(t => (+t.points).toFixed(2));
    return [pair, pts, Math.max(...pair.map(t => tw(t.name))), Math.max(...pts.map(p => tw(p)))]; });
  const b = makeBuf(Math.max(1, tw(title), blocks.reduce((s, [, , nw, pw]) => s + nw + pw + 6, 0) + 12 * Math.max(0, blocks.length - 1)));
  text(b, 0, 1, title, C.UP); let x = 0;
  blocks.forEach(([pair, pts, nw, pw]) => {
    pair.forEach((t, i) => { const y = i ? 23 : 12, me = +pair[i].points, other = +pair[1 - i].points;
      text(b, x, y, t.name, t.me ? C.LIVE : C.W);
      text(b, x + nw + 6 + pw - tw(pts[i]), y, pts[i], me > other ? [40, 220, 90] : me < other ? C.RED : C.DIM); });
    x += nw + pw + 18; });
  return b;
}
// ---- custom messages (same as render.message_card / announce_frame) ----
function messageCard(m) { const col = ledSafe(hexRgb(m.color || "FFFFFF"), 120), b = makeBuf(tw(m.text, 2) + 4); text(b, 2, 9, m.text, col, 2); return b; }
const ANNOUNCE_PX_PER_S = 60, ANNOUNCE_PASSES = 2;
function announceSeconds(t) { return ANNOUNCE_PASSES * (192 + tw(t, 2)) / ANNOUNCE_PX_PER_S; }
function announceBuf(m, t) {
  const col = ledSafe(hexRgb(m.color || "FFFFFF"), 120), b = makeBuf(192), on = t >= 1.2 || Math.floor(t / 0.3) % 2 === 0;
  if (on) { fill(b, 0, 0, 192, 3, col); fill(b, 0, 29, 192, 3, col); }
  const span = 192 + tw(m.text, 2); text(b, 192 - Math.floor(t * ANNOUNCE_PX_PER_S) % span, 9, m.text, col, 2); return b;
}
function msgAlert(m) { return { kind: "msg", text: m.text, color: m.color, seconds: announceSeconds(m.text) }; }
function buildStrip(games, logos = true, idle = null, messages = null, players = null, ticker = null, fantasy = null) {
  if (games.length === 1 && "focus_team" in games[0]) return focusBuf(games[0], logos);
  const parts = (messages || []).filter(m => m.repeat && m.text).map(messageCard); let last = null;
  games.forEach(g => { if (g.league !== last) { parts.push(leagueCard(g.league_label, LEAGUE_COLORS[g.league])); last = g.league; } parts.push(gameCard(g, logos)); });
  (players || []).forEach(p => parts.push(playerCard(p, logos)));
  if (fantasy && (fantasy.pairs || []).length) parts.push(fantasyCard(fantasy));
  if (ticker && ticker.length) parts.push(tickerCard(ticker));
  if (!games.some(g => g.state === "in")) parts.push(...idleCards(idle, logos));
  if (!parts.length) { const b = makeBuf(192); text(b, (192 - tw("NO GAMES SELECTED")) / 2 | 0, 12, "NO GAMES SELECTED", C.DIM); return b; }
  const total = parts.reduce((s, p) => s + p.w + 12, 0), b = makeBuf(total); let x = 0;
  parts.forEach(p => { for (let j = 0; j < 32; j++) b.px.set(p.px.subarray(j * p.w * 3, (j + 1) * p.w * 3), (j * total + x) * 3); x += p.w + 6; fill(b, x, 4, 1, 24, C.DIV); x += 6; });
  return b;
}
const SCALE = 4;
// ---- pixel animations (same as device/scoretime/anims.py) ----
const ANIM = { touchdown: 5.5, field_goal: 5, first_down: 4, three_pointer: 5.2, home_run: 6, run_scores: 4.4, hockey_goal: 5.4, soccer_goal: 5.8, win: 5 }, HOLD_SECONDS = 8;
const FB = { GRASS: [0, 70, 20], EDGE: [0, 90, 28], YARD: [150, 150, 150], BALL: [150, 75, 25], LACE: [230, 230, 230], POST: [255, 210, 0], CHAINS: [255, 120, 0], SKIN: [230, 170, 120], TRAIL: [60, 30, 10] };
function px1(b, x, y, c) { fill(b, Math.floor(x), Math.floor(y), 1, 1, c); }
function line(b, x0, y0, x1, y1, c) { const n = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0), 1);
  for (let i = 0; i <= n; i++) px1(b, Math.round(x0 + (x1 - x0) * i / n), Math.round(y0 + (y1 - y0) * i / n), c); }
function rect(b, x0, y0, x1, y1, c) { fill(b, x0, y0, x1 - x0 + 1, y1 - y0 + 1, c); }
function rng(seed) { return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
  t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function brightC(c, m = 120) { const p = Math.max(...c); if (p >= m) return c; if (!p) return [m, m, m]; return c.map(v => Math.min(255, Math.floor(v * m / p))); }
function teamColors(tm) { const main = brightC(hexRgb(tm.color || "444444")); let alt = brightC(hexRgb(tm.alt_color || "ffffff"));
  if (main.reduce((s, v, i) => s + Math.abs(v - alt[i]), 0) < 120) alt = main[0] + main[1] + main[2] < 500 ? C.W : [40, 40, 40]; return [main, alt]; }
function scoreLine(g, side) { const me = g[side], o = g[side === "home" ? "away" : "home"]; return `${me.abbr} ${me.score ?? ""}  ${o.abbr} ${o.score ?? ""}`; }
function centered(b, y, t, c, s = 1) { text(b, (b.w - tw(t, s)) / 2 | 0, y, t, c, s); }
function fbField(b, scroll, ez, ezc) { rect(b, 0, 18, b.w - 1, 31, FB.GRASS); line(b, 0, 31, b.w - 1, 31, FB.EDGE);
  for (let x = ((-scroll % 16) + 16) % 16; x < b.w; x += 16) line(b, x, 18, x, 31, FB.YARD);
  if (ez != null && ez < b.w) { rect(b, Math.max(0, ez), 18, b.w - 1, 31, ezc.map(v => v * 45 / 100 | 0)); line(b, ez, 18, ez, 31, C.W); } }
function fbBall(b, x, y, spin = 0) {
  if (Math.abs(Math.sin(spin)) > 0.7) { rect(b, x - 1, y - 2, x + 1, y + 2, FB.BALL); rect(b, x - 2, y - 1, x + 2, y + 1, FB.BALL); px1(b, x, y, FB.LACE); return; }
  rect(b, x - 2, y - 2, x + 2, y + 2, FB.BALL); rect(b, x - 4, y - 1, x + 4, y + 1, FB.BALL); line(b, x - 1, y - 1, x + 1, y - 1, FB.LACE); }
function fbPlayer(b, x, y, t, jersey, helmet, carry = true, running = true) {
  const step = running ? Math.floor(t * 12) % 2 : 0;
  rect(b, x + 1, y, x + 4, y + 3, helmet); px1(b, x + 4, y + 2, [60, 60, 60]); rect(b, x, y + 4, x + 5, y + 9, jersey); rect(b, x, y + 10, x + 5, y + 11, C.W);
  if (step) { line(b, x, y + 12, x - 2, y + 14, C.W); line(b, x + 5, y + 12, x + 7, y + 14, C.W); }
  else { line(b, x + 1, y + 12, x + 2, y + 14, C.W); line(b, x + 4, y + 12, x + 3, y + 14, C.W); }
  if (carry) { rect(b, x + 6, y + 5, x + 8, y + 8, FB.BALL); rect(b, x + 5, y + 6, x + 9, y + 7, FB.BALL); } }
function fbSparks(b, bursts, t, seed) {
  bursts.forEach(([t0, bx, by, col], n) => { const age = (t - t0) * 20; if (age < 0 || age > 33) return;
    const r = rng(seed * 1000 + n), life = 1 - 0.03 * age;
    for (let i = 0; i < 24; i++) { const a = r() * 6.283, v = 0.6 + r() * 1.6;
      const x = bx + Math.cos(a) * v * age, y = by + Math.sin(a) * v * age + 0.025 * age * age;
      if (x >= 0 && x < b.w && y >= 0 && y < 32) px1(b, x, y, col.map(c => c * life | 0)); } }); }
function touchdownBuf(al, t) {
  const b = makeBuf(192), W = 192, [main, alt] = teamColors(al.team);
  if (t < 2.2) { fbField(b, t * 60 | 0, W + 40 - (t * 90 | 0), main); fbPlayer(b, Math.min(40 + (t * 55 | 0), W - 42), 15, t, main, alt);
    text(b, 4, 3, "GO! GO! GO!", Math.floor(t * 6) % 2 ? FB.POST : C.W); return b; }
  if (t < 2.7) { fbField(b, 0, W - 60, main); const px = W - 42; fbPlayer(b, px, 15, 0, main, alt, false, false);
    const k = (t - 2.2) / 0.5; fbBall(b, px + 12, k < 0.6 ? (18 + k * 10 | 0) : 28 - ((k - 0.6) * 15 | 0), k * 9); return b; }
  const flash = Math.floor(t * 5) % 2 === 0 && t < 3.6; if (flash) rect(b, 0, 0, W - 1, 31, main);
  const r = rng(31), bursts = []; for (let i = 0; i < 7; i++) bursts.push([2.7 + i * 0.3, 20 + (r() * (W - 42) | 0), 4 + (r() * 16 | 0), [main, alt, C.W][r() * 3 | 0]]);
  fbSparks(b, bursts, t, 31);
  const sc = t >= 2.95 ? 2 : 1; centered(b, t < 3.6 ? (32 - 7 * sc) / 2 | 0 : 6, "TOUCHDOWN", flash ? textOn(main) : alt, sc);
  if (t >= 3.6) centered(b, 24, scoreLine(al.game, al.side), C.LIVE); return b; }
function fieldGoalBuf(al, t) {
  const b = makeBuf(192), W = 192, [main, alt] = teamColors(al.team), px = W - 34;
  rect(b, 0, 28, W - 1, 31, FB.GRASS); line(b, px, 14, px, 27, FB.POST); line(b, px - 14, 14, px + 14, 14, FB.POST);
  const ups = (c = FB.POST) => { line(b, px - 14, 0, px - 14, 14, c); line(b, px + 14, 0, px + 14, 14, c); }; ups();
  if (t < 0.5) { fbPlayer(b, 8 + (t * 20 | 0), 13, t, main, alt, false); fbBall(b, 24, 26); return b; }
  if (t < 2.3) { const k = (t - 0.5) / 1.8, end = px + 12, at = kk => [24 + kk * (end - 24), 26 - Math.sin(kk * Math.PI * 0.85) * 24];
    fbPlayer(b, 18, 13, 0, main, alt, false, false);
    for (let j = 1; j < 6; j++) { const [tx, ty] = at(Math.max(0, k - j * 0.03)); if (ty >= 0 && ty < 32) px1(b, tx, ty, FB.TRAIL); }
    const [x, y] = at(k); fbBall(b, x | 0, y | 0, k * 20); ups(); return b; }
  const good = t < 3.6; fbSparks(b, [0, 1, 2, 3, 4].map(i => [2.3 + i * 0.25, px, 6, FB.POST]), t, 7);
  if (Math.floor(t * 6) % 2 === 0 && t < 3.0) ups(C.W);
  text(b, 8, 4, good ? "IT'S GOOD!" : "FIELD GOAL", good ? FB.POST : alt, 2); text(b, 8, 23, "+3  " + scoreLine(al.game, al.side), C.W); return b; }
function firstDownBuf(al, t) {
  const b = makeBuf(192), W = 192, [, alt] = teamColors(al.team); fbField(b, t * 30 | 0);
  const ln = (Math.min(1, t) * (W - 72) | 0) + 20; rect(b, ln, 18, ln + 1, 31, FB.POST);
  const cx = Math.min(ln, 20 + (t * 120 | 0));
  for (const x of [cx - 30, cx]) { line(b, x, 8, x, 17, FB.CHAINS); rect(b, x - 1, 6, x + 1, 8, FB.CHAINS); }
  line(b, cx - 30, 10, cx, 10, [120, 120, 120]);
  if (t > 1) { const k = Math.min(1, (t - 1) / 0.3), rx = W - 42; rect(b, rx, 1, rx + 3, 4, FB.SKIN); line(b, rx, 1, rx + 3, 1, C.W);
    for (let y = 5; y < 16; y += 2) line(b, rx, y, rx + 3, y, C.W); rect(b, rx + 4, 6, rx + 4 + (10 * k | 0), 7, C.W);
    line(b, rx, 16, rx - 1, 20, [30, 30, 30]); line(b, rx + 3, 16, rx + 4, 20, [30, 30, 30]); }
  if (t > 1.3) { const k = Math.min(1, (t - 1.3) / 0.4), w = tw("1ST DOWN", 2), x = -w + (4 + w) * k | 0;
    text(b, x, 1, "1ST DOWN", Math.floor(t * 4) % 2 ? FB.POST : C.W, 2);
    for (let j = 0; j < 3; j++) { const ax = x + w + 8 + j * 8 + (t * 20 | 0) % 8; if (ax < cx - 33) { line(b, ax, 4, ax + 3, 8, alt); line(b, ax + 3, 8, ax, 12, alt); } } }
  return b; }
// ---- other sports (same as the rest of device/scoretime/anims.py) ----
const SP = { SKIN: [210, 150, 110], RED: [230, 20, 20], FLOOR: [120, 70, 25], FLOOR_DOT: [95, 55, 20], RIM: [255, 60, 0], BBALL: [255, 110, 0], SEAM: [90, 30, 0],
  TURF: [0, 80, 25], TURF2: [0, 100, 30], DIRT: [140, 80, 40], WALL: [0, 55, 30], BAT: [200, 150, 90], ICE: [30, 45, 60], ICE_MARK: [54, 72, 90],
  PITCH: [0, 90, 25], PITCH2: [0, 110, 35], NET: [77, 77, 77], KEEPER: [240, 200, 0] };
const dimC = (c, k) => c.map(v => Math.max(0, Math.min(255, v * k | 0)));
function disc(b, x, y, r, c) { for (let j = -r; j <= r; j++) for (let i = -r; i <= r; i++) if (i * i + j * j <= r * r + r) px1(b, x + i, y + j, c); }
function person(b, x, y, shirt, pants = C.W, step = 0) {
  rect(b, x + 1, y, x + 3, y + 2, SP.SKIN); rect(b, x, y + 3, x + 4, y + 8, shirt); rect(b, x, y + 9, x + 4, y + 10, pants);
  if (step) { line(b, x, y + 11, x - 1, y + 13, pants); line(b, x + 4, y + 11, x + 5, y + 13, pants); }
  else { line(b, x + 1, y + 11, x + 1, y + 13, pants); line(b, x + 3, y + 11, x + 3, y + 13, pants); } }
function confetti(b, cols, t, t0, seed, perSec = 60) {
  if (t < t0) return; const r = rng(seed);
  for (let n = 0; n < (t - t0) * perSec | 0; n++) { const age = t - (t0 + n / perSec), x0 = r() * b.w, vx = -6 + r() * 12, vy = 8 + r() * 12, col = cols[r() * cols.length | 0];
    const x = x0 + vx * age, y = -1 + vy * age; if (x >= 0 && x < b.w && y >= 0 && y < 32) px1(b, x, y, col); } }
function plusTxt(p, d) { const n = parseInt(p); return "+" + (isNaN(n) ? d : n); }
function scoredCard(b, g, side, big, bigCol) {
  const me = g[side], o = g[side === "home" ? "away" : "home"]; text(b, 6, 4, big, bigCol, 3); const x = 8 + tw(big, 3) + 6;
  text(b, x, 3, `${me.abbr} ${me.score ?? ""}`, C.W, 2); text(b, x, 21, `${o.abbr} ${o.score ?? ""}`, dimC(C.W, 0.6));
  const st = (g.status || []).filter(s => s).join(" ").trim(); if (st) text(b, b.w - 4 - tw(st), 21, st, C.LIVE); }
function bball(b, x, y, spin = 0) { disc(b, x, y, 2, SP.BBALL); if (Math.floor(spin) % 2) line(b, x - 2, y, x + 2, y, SP.SEAM); else line(b, x, y - 2, x, y + 2, SP.SEAM); }
function threeBuf(al, t) {
  const W = 192, b = makeBuf(W), [main, alt] = teamColors(al.team), rx = W - 32, ry = 12, sx = 40;
  if (t < 2.6) {
    rect(b, 0, 28, W - 1, 31, SP.FLOOR); for (let x = 0; x < W; x += 6) px1(b, x, 29, SP.FLOOR_DOT); line(b, 60, 28, 60, 31, C.W);
    rect(b, rx + 12, 2, rx + 13, 16, C.W); rect(b, rx + 8, 6, rx + 11, 10, [200, 200, 200]); line(b, rx - 6, ry, rx + 6, ry, SP.RIM);
    const sway = t > 1.75 && t < 2.2 ? Math.floor((t - 1.75) * 20) % 3 - 1 : 0;
    for (let k = 0; k < 5; k++) { const y = ry + 1 + k, w = 6 - (k >> 1); px1(b, rx - w + sway * (k % 2), y, C.W); px1(b, rx + w + sway * (k % 2), y, C.W);
      if (k % 2) line(b, rx - w + 1, y, rx + w - 1, y, dimC(C.W, 0.35)); }
    const jump = t < 0.6 ? 4 * Math.sin(t / 0.6 * Math.PI) | 0 : 0; person(b, sx, 14 - jump, main, alt);
    if (t < 0.45) bball(b, sx + 3, 10 - jump);
    else if (t < 1.75) { const k = (t - 0.45) / 1.3, at = kk => [sx + 3 + kk * (rx - sx - 3), 10 - Math.sin(kk * Math.PI) * 26 + kk * 2];
      for (let j = 1; j < 5; j++) { const [tx, ty] = at(Math.max(0, k - j * 0.03)); if (ty >= 0 && ty < 32) px1(b, tx, ty, dimC(SP.BBALL, 0.35 - j * 0.06)); }
      const [x, y] = at(k); bball(b, x | 0, y | 0, k * 12); let tx = 4;
      [["3...", 0.4, 0], ["2...", 0.75, 0.35], ["1", 2, 0.7]].forEach(([s, until, from]) => { if (k > from) { text(b, tx, 2, s, k < until ? FB.POST : dimC(FB.POST, 0.4)); tx += tw(s); } }); }
    else { const y = ry + ((t - 1.75) * 40 | 0); if (y < 28) bball(b, rx, y);
      if (t > 1.85) text(b, 80, 1, "SWISH!", Math.floor(t * 8) % 2 ? C.W : FB.POST); fbSparks(b, [[2.0, rx, ry, alt]], t, 3); }
    return b; }
  const r = rng(33), bursts = []; for (let i = 0; i < 7; i++) bursts.push([2.6 + i * 0.25, 15 + (r() * (W - 32) | 0), 4 + (r() * 18 | 0), [main, alt, C.W][r() * 3 | 0]]);
  fbSparks(b, bursts, t, 33); const col = Math.floor(t * 5) % 2 ? alt : C.W;
  if (t < 3.6) { if (t < 2.9) centered(b, 12, "FROM DOWNTOWN!", col); else centered(b, 3, "FROM DOWNTOWN!", col, 2); return b; }
  scoredCard(b, al.game, al.side, plusTxt(al.points, 3), alt); return b; }
function baseball(b, x, y) { disc(b, x, y, 1, C.W); px1(b, x, y, [220, 40, 40]); }
function homeRunBuf(al, t) {
  const W = 192, b = makeBuf(W), [main, alt] = teamColors(al.team);
  if (t < 1) {
    rect(b, 0, 26, W - 1, 31, SP.TURF); rect(b, 20, 27, 60, 31, SP.DIRT); rect(b, W - 42, 24, W - 22, 31, SP.DIRT); rect(b, 36, 28, 40, 29, C.W); px1(b, 38, 30, C.W);
    person(b, 30, 13, main, alt); person(b, W - 34, 11, [120, 120, 120], [200, 200, 200]);
    const k = (t - 0.6) / 0.15; if (k <= 0) line(b, 34, 13, 30, 7, SP.BAT); else if (k < 1) line(b, 34, 15, 38, 10, SP.BAT); else line(b, 34, 15, 41, 15, SP.BAT);
    if (t < 0.7) baseball(b, W - 36 - (t / 0.7) * (W - 74) | 0, 18); else fbSparks(b, [[0.7, 40, 16, C.W]], t, 4);
    if (t > 0.75) { const k2 = (t - 0.75) / 0.25; baseball(b, 40 + k2 * 150 | 0, 16 - k2 * 14 | 0); }
    if (t > 0.75 && t < 0.95) text(b, 48, 2, "CRACK!", FB.POST); return b; }
  if (t < 3) {
    const k = (t - 1) / 2, off = k * 260 | 0; rect(b, 0, 26, W - 1, 31, SP.TURF);
    for (let x = ((-off % 12) + 12) % 12; x < W; x += 12) rect(b, x, 26, x + 5, 31, SP.TURF2);
    const wx = W + 110 - off;
    if (wx < W) { rect(b, Math.max(0, wx), 14, W - 1, 25, SP.WALL); line(b, Math.max(0, wx), 14, W - 1, 14, FB.POST); text(b, wx + 4, 17, "408", C.W);
      const crowd = [[200, 60, 60], [220, 220, 220], [60, 80, 200], [230, 180, 120]];
      for (let x = Math.max(wx, wx + (((-wx) % 3) + 3) % 3); x < W; x += 3) { px1(b, x, 8 + (x * 7) % 5, crowd[(x * 13) % 4]); px1(b, x, 10 + (x * 3) % 4, dimC([200, 200, 200], 0.6)); } }
    const bx = 30 + k * 140 | 0, by = 4 + (k - 0.55) ** 2 * 18 | 0;
    for (let j = 1; j < 6; j++) px1(b, bx - j * 3, by + Math.floor((k > 0.55 ? j : -j) / 3), dimC(C.W, 0.5 - j * 0.08));
    baseball(b, bx, by);
    if (k < 0.5) text(b, 6, 2, "GOING...", C.W); else text(b, 6, 2, "GOING... GONE!", Math.floor(t * 8) % 2 ? FB.POST : C.W); return b; }
  const r = rng(44), bursts = []; for (let i = 0; i < 10; i++) bursts.push([3 + i * 0.2, 15 + (r() * (W - 30) | 0), 3 + (r() * 11 | 0), [main, alt, SP.RED, FB.POST, C.W][r() * 5 | 0]]);
  fbSparks(b, bursts, t, 44);
  if (t < 4.3) { centered(b, 4, "HOME RUN!", Math.floor(t * 5) % 2 ? C.W : FB.POST, 3); return b; }
  scoredCard(b, al.game, al.side, plusTxt(al.points, 1), FB.POST); return b; }
function runScoresBuf(al, t) {
  const W = 192, b = makeBuf(W), [main, alt] = teamColors(al.team), label = al.label || "RUN SCORES";
  if (t < 1.6) {
    const pl = W - 71; rect(b, 0, 26, W - 1, 31, SP.TURF); rect(b, pl - 58, 26, pl + 32, 31, SP.DIRT); rect(b, pl - 3, 27, pl + 3, 28, C.W); rect(b, pl - 1, 29, pl + 1, 29, C.W); px1(b, pl, 30, C.W);
    const k = Math.min(1, t / 1.2), rx = 10 + k * (pl - 26) | 0;
    if (k < 0.8) person(b, rx, 12, main, alt, Math.floor(t * 12) % 2);
    else { rect(b, rx, 21, rx + 10, 23, main); rect(b, rx + 11, 22, rx + 14, 23, alt); rect(b, rx - 3, 21, rx - 1, 23, SP.SKIN);
      fbSparks(b, [0, 1, 2, 3].map(i => [0.96 + i * 0.1, rx + 12, 24, SP.DIRT]), t, 9); }
    person(b, pl + 7, 12, [60, 60, 60], [150, 150, 150]);
    if (t > 1.25) text(b, pl + 19, 2, "SAFE!", FB.POST, 2);
    if (t > 1.2) { line(b, pl + 29, 18, pl + 23, 18, C.W); line(b, pl + 35, 18, pl + 41, 18, C.W); } return b; }
  if (t < 2.6) { const on = Math.floor(t * 5) % 2 === 0; if (on) rect(b, 0, 0, W - 1, 31, main);
    const sc = tw(label, 2) <= W - 4 ? 2 : 1; centered(b, (32 - 7 * sc) / 2 | 0, label, on ? textOn(main) : alt, sc); return b; }
  scoredCard(b, al.game, al.side, plusTxt(al.points, 1), FB.POST); return b; }
function hockeyBuf(al, t) {
  const W = 192, b = makeBuf(W), [main, alt] = teamColors(al.team);
  if (t < 1.6) {
    const net = W - 34; rect(b, 0, 20, W - 1, 31, SP.ICE); for (let x = 0; x < W; x += 9) px1(b, x, 24 + (x / 9 | 0) % 5, SP.ICE_MARK);
    line(b, 60, 20, 60, 31, [0, 60, 200]); line(b, net - 8, 20, net - 8, 31, [200, 0, 0]);
    for (let y = 13; y < 26; y += 2) line(b, net + 1, y, net + 11, y, SP.NET); for (let x = net + 2; x < net + 12; x += 2) line(b, x, 13, x, 25, SP.NET);
    line(b, net, 12, net + 12, 12, [200, 0, 0]); line(b, net, 26, net + 12, 26, [200, 0, 0]); line(b, net, 12, net, 26, [200, 0, 0]); line(b, net + 12, 12, net + 12, 26, [200, 0, 0]);
    person(b, net - 6, 10, C.W, [40, 40, 40]);
    const sx = 10 + Math.min(1, t) * 100 | 0; person(b, sx, 9, main, alt, Math.floor(t * 10) % 2);
    line(b, sx + 5, 17, sx + 9, 24, [150, 110, 60]); line(b, sx + 9, 24, sx + 12, 24, [150, 110, 60]);
    if (t < 1) { rect(b, sx + 12, 24, sx + 13, 25, [20, 20, 20]); return b; }
    const k = Math.min(1, (t - 1) / 0.25), x = sx + 12 + k * (net + 8 - sx - 12) | 0, y = 24 - k * 8 | 0;
    for (let j = 1; j < 4; j++) px1(b, x - j * 4, y + j * 2, dimC(C.W, 0.5 - j * 0.12));
    rect(b, x, y, x + 1, y + 1, [20, 20, 20]); px1(b, x, y, C.W);
    if (k >= 1) { line(b, net + 13, 13, net + 14, 25, dimC(C.W, 0.6)); rect(b, net + 4, 2, net + 8, 6, Math.floor(t * 10) % 2 ? SP.RED : [120, 0, 0]); }
    return b; }
  const on = Math.floor(t * 4) % 2;
  if (t < 4.2) {
    rect(b, 0, 0, W - 1, 31, on ? [70, 0, 0] : [25, 0, 0]); const a = (t - 1.6) * 7;
    for (const off of [0, Math.PI]) { const bx = W / 2 + Math.cos(a + off) * 120;
      for (const [h, col] of [[10, [120, 0, 0]], [6, [180, 10, 10]], [2, SP.RED]]) for (let y = 0; y < 32; y++) { const cx = bx - 9.6 + y * 19.2 / 31; rect(b, Math.round(cx - h), y, Math.round(cx + h), y, col); } }
    const sc = t > 1.75 ? 3 : 2; centered(b, (32 - 7 * sc) / 2 + 1 | 0, "GOAL!", C.W, sc);
    for (const x of [2, W - 10]) rect(b, x, 2, x + 7, 9, on ? SP.RED : FB.POST); return b; }
  rect(b, 0, 0, W - 1, 1, on ? SP.RED : [90, 0, 0]); scoredCard(b, al.game, al.side, plusTxt(al.points, 1), SP.RED); return b; }
function sball(b, x, y, spin = 0) { disc(b, x, y, 2, C.W); const s = Math.floor(spin) % 2; px1(b, x + (s ? 1 : -1), y, [30, 30, 30]); px1(b, x, y - 1 + s * 2, [30, 30, 30]); }
function soccerBuf(al, t) {
  const W = 192, b = makeBuf(W), [main, alt] = teamColors(al.team), cols = [main, alt, FB.POST, C.W];
  if (t < 1.7) {
    const gx = W - 24; rect(b, 0, 24, W - 1, 31, SP.PITCH); for (let x = 0; x < W; x += 24) rect(b, x, 24, x + 11, 31, SP.PITCH2);
    rect(b, gx, 8, gx + 1, 27, C.W); line(b, gx, 8, W - 1, 8, C.W);
    const bulge = t > 1.25 ? Math.max(0, 4 * Math.sin(Math.min(1, (t - 1.25) / 0.35) * Math.PI) | 0) : 0;
    for (let y = 10; y < 27; y += 2) line(b, gx + 3, y, W - 2, y, SP.NET); for (let x = gx + 3; x < W - 1; x += 3) line(b, x + bulge, 9, x + bulge, 26, SP.NET);
    const keeper = main.reduce((s, v, i) => s + Math.abs(v - SP.KEEPER[i]), 0) > 150 ? SP.KEEPER : [0, 200, 255]; person(b, gx - 12, 11, keeper, [30, 30, 30]);
    const sx = 20 + Math.min(1, t / 0.8) * 90 | 0; person(b, sx, 11, main, alt, t < 0.8 ? Math.floor(t * 10) % 2 : 1);
    if (t < 0.85) sball(b, sx + 7, 23);
    else { const k = Math.min(1, (t - 0.85) / 0.4), x = sx + 7 + k * (gx + 6 - sx - 7) | 0, y = 23 - Math.sin(k * Math.PI * 0.6) * 12 | 0;
      for (let j = 1; j < 5; j++) px1(b, x - j * 4, y + j, dimC(C.W, 0.5 - j * 0.1)); sball(b, x + bulge, y, k * 10); fbSparks(b, [[1.25, gx + 8, 15, C.W]], t, 8); }
    return b; }
  if (t < 3.9) { if (Math.floor(t * 6) % 2 === 0 && t < 3.4) rect(b, 0, 0, W - 1, 31, dimC(main, 0.7)); confetti(b, cols, t, 1.7, 8);
    const n = Math.min(8, ((t - 1.7) * 10 | 0) + 1), shake = t < 3.4 ? Math.floor(t * 20) % 3 - 1 : 0;
    centered(b, 9 + shake, "G" + "O".repeat(n) + "AL!", Math.floor(t * 6) % 2 ? C.W : FB.POST, 2); return b; }
  confetti(b, cols, t, 1.7, 8); scoredCard(b, al.game, al.side, plusTxt(al.points, 1), FB.POST); return b; }
function winBuf(al, t) {
  const W = 192, b = makeBuf(W), [main, alt] = teamColors(al.team), k = Math.min(1, Math.max(0.05, t / 0.5));
  rect(b, 0, 0, W / 2 * k | 0, 3, main); rect(b, W - (W / 2 * k | 0), 28, W - 1, 31, alt);
  confetti(b, [main, alt, C.W, FB.POST], t, 0.6, 2, 40); if (t < 0.5) return b;
  if (t < 2.6) { centered(b, 6, "FINAL", dimC(C.W, 0.7)); if (t > 0.8) centered(b, 15, `${al.team.abbr} WIN!`, Math.floor(t * 5) % 2 ? alt : C.W, 2); return b; }
  rect(b, 0, 0, W - 1, 3, main); rect(b, 0, 28, W - 1, 31, alt);
  const g = al.game, me = g[al.side], o = g[al.side === "home" ? "away" : "home"], mine = `${me.abbr} ${me.score ?? ""}`;
  text(b, 10, 8, "\u25b2", FB.POST, 2); text(b, 26, 8, mine, C.W, 2); text(b, 26 + tw(mine, 2) + 12, 8, `${o.abbr} ${o.score ?? ""}`, dimC(C.W, 0.5), 2); text(b, W - 10, 12, "F", FB.POST); return b; }
// which animation a scoring play gets (same as alerts.anim_for)
function animFor(sport, label, g) {
  if (sport === "football") return ({ TOUCHDOWN: "touchdown", "FIELD GOAL": "field_goal" })[label] || null;
  if (sport === "basketball") return label === "3 POINTER" ? "three_pointer" : null;
  if (sport === "hockey") return "hockey_goal";
  if (sport === "soccer") return "soccer_goal";
  if (sport === "baseball") { const p = String((g.situation || {}).last_play || "").toLowerCase(); return p.includes("homer") || p.includes("home run") ? "home_run" : "run_scores"; }
  return null; }
// a team you follow just won (live -> final)
function winnerSide(g, was) {
  if (g.state !== "post" || was.length < 6 || was[5] !== "in") return null;
  const a = parseInt(g.away.score), h = parseInt(g.home.score); if (isNaN(a) || isNaN(h) || a === h) return null;
  const side = h > a ? "home" : "away", mine = [...(g.alert_teams || [])]; if ("focus_team" in g) mine.push(g.focus_team);
  return mine.includes(g[side].id) ? side : null; }
const ANIM_BUF = { touchdown: touchdownBuf, field_goal: fieldGoalBuf, first_down: firstDownBuf, three_pointer: threeBuf, home_run: homeRunBuf,
  run_scores: runScoresBuf, hockey_goal: hockeyBuf, soccer_goal: soccerBuf, win: winBuf };
function sitOf(g) { const s = g.situation || {}; return [String(s.possession || ""), String(s.down || ""), String(s.spot || "")]; }
function firstDown(g, was, scored) {
  if (g.sport !== "football" || !("focus_team" in g) || scored || was.length < 5) return false;
  const [poss, down, spot] = sitOf(g), d = down.toLowerCase(), wd = was[3].toLowerCase();
  if (!poss || poss !== g.focus_team || poss !== was[2] || !d.startsWith("1st")) return false;
  if (!wd.startsWith("1st")) return !!wd;
  return d.startsWith("1st & 10") && !!spot && spot !== was[4]; }
// ---- score alerts (same rules as device/scoretime/alerts.py) ----
const ALERT_SECONDS = 14;
function alertLabel(sport, d) {
  if (d <= 0) return null;
  if (sport === "football") return d >= 6 ? "TOUCHDOWN" : ({ 3: "FIELD GOAL", 2: "SAFETY" })[d] || null;
  if (sport === "hockey" || sport === "soccer") return "GOAL";
  if (sport === "baseball") return d === 1 ? "RUN SCORES" : `${d} RUNS SCORE`;
  return null;
}
// scope: all = both teams of every game, games = both teams of games with your teams, mine = only your teams
function alertSides(g, scope) {
  const mine = g.alert_teams || [], both = [g.away.id, g.home.id];
  if (scope === "mine") return mine;
  if (scope === "games") return mine.length ? both : [];
  return both;
}
function detectAlerts(prev, games, scope) {
  const found = [], snap = {};
  for (const g of games) {
    const a = parseInt(g.away.score), h = parseInt(g.home.score); snap[g.id] = [a, h, ...sitOf(g), g.state];
    const was = prev[g.id]; if (!was || g.state === "pre") continue;
    const flash = alertSides(g, scope || "games"), held = "focus_team" in g; let scored = false;
    [["away", a, was[0]], ["home", h, was[1]]].forEach(([side, now, before]) => {
      if (!isNaN(now) && !isNaN(before) && now !== before) scored = true;
      const t = g[side]; if (isNaN(now) || isNaN(before) || !flash.includes(t.id)) return;
      const focus = held && g.focus_team === t.id, d = now - before;
      const label = focus && g.sport === "basketball" && d > 0 ? ({ 1: "FREE THROW", 2: "2 POINTS", 3: "3 POINTER" })[d] || `+${d}` : alertLabel(g.sport, d);
      if (!label) return;
      const anim = animFor(g.sport, label, g);
      if (anim) found.push({ game: g, side, team: t, label, anim, points: d, seconds: ANIM[anim] + (held ? 0 : HOLD_SECONDS) });
      else found.push({ game: g, side, team: t, label, seconds: held ? (focus && g.sport === "basketball" ? 1.8 : 6) : ALERT_SECONDS });
    });
    if (firstDown(g, was, scored)) { const side = g.home.id === g.focus_team ? "home" : "away";
      found.push({ game: g, side, team: g[side], label: "1ST DOWN", anim: "first_down", seconds: ANIM.first_down }); }
    const win = winnerSide(g, was);
    if (win) found.push({ game: g, side: win, team: g[win], label: "FINAL", anim: "win", seconds: ANIM.win + (held ? 0 : HOLD_SECONDS) });
  }
  return [found, snap];
}
function textOn(c) { return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) > 150 ? [0, 0, 0] : C.W; }
function alertBuf(al, t) {
  if (al.kind === "msg") return announceBuf(al, t);
  if (al.kind === "kickoff") return kickoffBuf(al, t, al.logos !== false);
  if (al.anim && ANIM_BUF[al.anim] && t < ANIM[al.anim]) return ANIM_BUF[al.anim](al, t);
  if (al.anim) t = 99;                            // after the animation: hold the game card
  const b = makeBuf(192), col = ledSafe(hexRgb(al.team.color), 120), fg = textOn(col), label = al.label;
  if (t < 1.8) { const on = Math.floor(t / 0.3) % 2 === 0; if (on) fill(b, 0, 0, 192, 32, col);
    text(b, (192 - tw(label, 2)) / 2 | 0, 9, label, on ? fg : col, 2); return b; }
  if (t < 6) {
    const bw = 46, ab = al.team.abbr.slice(0, 4); fill(b, 0, 0, bw, 32, col);
    let sc = tw(ab, 2) <= bw - 4 ? 2 : 1; text(b, (bw - tw(ab, sc)) / 2 | 0, (32 - 7 * sc) / 2 | 0, ab, fg, sc);
    const x = bw + 6; sc = tw(label, 2) <= 192 - x - 2 ? 2 : 1; text(b, x, sc === 2 ? 3 : 6, label, C.W, sc);
    const g = al.game; text(b, x, 22, `${g.away.abbr} ${g.away.score}  ${g.home.abbr} ${g.home.score}`, C.LIVE); return b;
  }
  const card = gameCard(al.game), out = makeBuf(192), x0 = Math.max(0, (192 - card.w) / 2 | 0);
  for (let y = 0; y < 32; y++) for (let x = 0; x < Math.min(card.w, 192); x++) { const o = (y * card.w + x) * 3, q = (y * 192 + x0 + x) * 3;
    out.px[q] = card.px[o]; out.px[q + 1] = card.px[o + 1]; out.px[q + 2] = card.px[o + 2]; }
  return out;
}
// ---- game day countdown + kickoff animation (same as device/scoretime/countdown.py) ----
const CD = { WINDOW: 12 * 3600, EVERY: 40, SHOW: 10, HOLD: 300, LATE: 600, HYPE: 6.5, L: 30 };
const START_WORD = { football: "KICKOFF", soccer: "KICKOFF", basketball: "TIP-OFF", baseball: "FIRST PITCH", hockey: "PUCK DROP" };
const KICKED_OFF = new Set();
function startWord(g) { return START_WORD[g.sport] || "GAME TIME"; }
function cdSecondsLeft(g, nowMs = Date.now()) {
  if (!g || g.time_valid === false || (g.status || [""])[0] === "PPD") return null;
  const t = new Date(g.start).getTime(); return isNaN(t) ? null : (t - nowMs) / 1000; }
function cdInWindow(s) { return s != null && s > 0 && s <= CD.WINDOW; }
function cdShowing(s, nowS, hold = false) { return cdInWindow(s) && (hold || s <= CD.HOLD || nowS % CD.EVERY < CD.SHOW); }
function cdDueKickoff(s) { return s != null && s > -CD.LATE && s <= 0; }
function cdClock(secs) { const s = Math.max(0, Math.ceil(secs)), h = s / 3600 | 0, m = (s / 60 | 0) % 60, ss = s % 60, p = v => String(v).padStart(2, "0");
  return h ? `${h}:${p(m)}:${p(ss)}` : `${m}:${p(ss)}`; }
function cdLogo(b, tm, x, y, logos) {
  const d = logos ? logoPx(tm.logo, CD.L) : null;
  if (d) { for (let j = 0; j < CD.L; j++) for (let i = 0; i < CD.L; i++) { const k = (j * CD.L + i) * 4; px1(b, x + i, y + j, [d[k], d[k + 1], d[k + 2]]); } return; }
  const col = brightC(hexRgb(tm.color)), a = (tm.abbr || "?").slice(0, 4); rect(b, x, y, x + CD.L - 1, y + CD.L - 1, col);
  text(b, x + ((CD.L - tw(a)) >> 1), y + ((CD.L - 7) >> 1), a, textOn(col)); }
function cdWhen(g) {
  let when = ""; try { when = new Date(g.start).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", ...(BOARD_TZ ? { timeZone: BOARD_TZ } : {}) }).toUpperCase(); } catch (e) {}
  const bc = String(g.broadcast || "").split(",")[0].trim().toUpperCase();
  return [`${g.away.abbr} @ ${g.home.abbr}`, when, bc].filter(Boolean).join("  "); }
function countdownBuf(g, secs, logos = true) {
  const W = 192, L = CD.L, b = makeBuf(W), ca = brightC(hexRgb(g.away.color), 160), ch = brightC(hexRgb(g.home.color), 160);
  cdLogo(b, g.away, 1, 1, logos); cdLogo(b, g.home, W - L - 1, 1, logos);
  rect(b, 1, 31, L, 31, ca); rect(b, W - L - 1, 31, W - 2, 31, ch);
  const word = startWord(g);
  if (secs <= 10) { const n = Math.max(1, Math.ceil(secs)), frac = Math.ceil(secs) - secs;
    centered(b, 5, String(n), frac < 0.5 ? C.W : (Math.ceil(secs) % 2 ? ca : ch), 3); return b; }
  centered(b, 0, Math.floor(secs) % 6 >= 3 ? "GAME DAY" : `${word} IN`, C.LIVE);
  centered(b, 9, cdClock(secs), secs <= 60 && Math.floor(secs * 2) % 2 ? C.RED : C.W, 2);
  let ln = cdWhen(g); if (tw(ln) > W - 2 * L - 8) ln = `${g.away.abbr} @ ${g.home.abbr}`;
  centered(b, 25, ln, C.UP); return b; }
function kickoffBuf(al, t, logos = true) {
  const W = 192, L = CD.L, g = al.game, b = makeBuf(W), mid = W / 2, word = startWord(g) + "!";
  const ca = brightC(hexRgb(g.away.color), 140), ch = brightC(hexRgb(g.home.color), 140);
  if (t < 1) { const k = t * t, xa = Math.floor(-L + (mid - 3) * k), xh = Math.floor(W - (W - mid - 3) * k);
    rect(b, 0, 12, Math.max(0, xa + (L >> 1)), 19, dimC(ca, 0.6)); rect(b, Math.min(W - 1, xh + (L >> 1)), 12, W - 1, 19, dimC(ch, 0.6));
    cdLogo(b, g.away, xa, 1, logos); cdLogo(b, g.home, xh, 1, logos); return b; }
  if (t < 2) { const flash = t < 1.15;
    if (flash) rect(b, 0, 0, W - 1, 31, C.W); else { rect(b, 0, 0, mid - 1, 31, dimC(ca, 0.35)); rect(b, mid, 0, W - 1, 31, dimC(ch, 0.35)); }
    const sh = t < 1.5 ? Math.trunc(Math.sin(t * 60) * 2) : 0;
    cdLogo(b, g.away, mid - L - 14 + sh, 1, logos); cdLogo(b, g.home, mid + 14 - sh, 1, logos);
    if (!flash) centered(b, 12, "VS", Math.floor(t * 8) % 2 ? FB.POST : C.W); return b; }
  if (t < 5) { const cols = [ca, ch, C.LIVE];
    for (let i = 0; i < 12; i++) { const a = t * 1.2 + i * Math.PI / 6; line(b, mid, 16, Math.round(mid + Math.cos(a) * 140), Math.round(16 + Math.sin(a) * 140), dimC(cols[i % 3], 0.35)); }
    cdLogo(b, g.away, 1, 1, logos); cdLogo(b, g.home, W - L - 1, 1, logos);
    const s = Math.min(1, (t - 2) / 0.25), sc = tw(word, 2) > W - 2 * L - 6 ? 1 : 2;
    centered(b, sc === 2 ? Math.trunc(-16 + 25 * s) : 12, word, [ca, ch, C.W][Math.floor(t * 6) % 3], sc);
    confetti(b, [ca, ch, C.LIVE, C.W], t, 2.1, 7, 70); return b; }
  rect(b, 0, 0, mid - 1, 2, ca); rect(b, mid, 0, W - 1, 2, ch); rect(b, 0, 29, mid - 1, 31, ca); rect(b, mid, 29, W - 1, 31, ch);
  cdLogo(b, g.away, 1, 1, logos); cdLogo(b, g.home, W - L - 1, 1, logos);
  centered(b, 6, "GAME ON", C.W, 2); centered(b, 22, `${g.away.abbr} @ ${g.home.abbr}`, C.LIVE);
  confetti(b, [ca, ch, C.LIVE, C.W], t, 2.1, 7, 70); return b; }
// ---- golf simulator mode (same as device/scoretime/golf.py) ----
const GF = { GREY: [120, 120, 120], YEL: [255, 210, 0], RED: [235, 30, 30], PIN: [60, 230, 90], CYAN: [70, 200, 255], TURF: [0, 85, 28], TURF2: [0, 110, 36],
  GREEN: [40, 190, 70], LINE: [45, 45, 45], FLIGHT: 2.8, RESULT: 3, PUTT: 2.2, HOLE: 3.4, SWAP: 8, FEET: 40 };
const GF_CLUBS = { DR: "DRIVER", PT: "PUTTER", PW: "P WEDGE", GW: "G WEDGE", AW: "A WEDGE", SW: "S WEDGE", LW: "L WEDGE" };
const gfR = v => Math.floor(v + 0.5);
function gfClub(c) { c = (c || "").toUpperCase(); if (GF_CLUBS[c]) return GF_CLUBS[c];
  const m = /^([WHI])(\d)$/.exec(c); return m ? `${m[2]} ${{ W: "WOOD", H: "HYB", I: "IRON" }[m[1]]}` : c.slice(0, 7); }
function gfPx(b, x, y, c) { rect(b, gfR(x), gfR(y), gfR(x), gfR(y), c); }
function gfRight(b, x, y, t, c, s = 1) { text(b, x - tw(t, s), y, t, c, s); }
function gfBig(b, x, y, n, unit, c) { text(b, x, y, n, c, 3); text(b, x + tw(n, 3) + 3, y + 14, unit, dimC(c, 0.6)); }
function gfFlag(b, x, base, h, t = 0) { rect(b, x, base - h, x, base, C.W); const wave = Math.floor(t * 4) % 2;
  [6, 5, 4, 2].forEach((w, r) => rect(b, x + 1, base - h + r, x + w - (wave ? r % 2 : 0), base - h + r, GF.RED)); }
function gfPin(g) { if (g.pin_wait) return ["---", ""]; const d = +g.to_pin || 0;
  return g.club === "PT" && d <= GF.FEET ? [String(gfR(d * 3)), "FT"] : [String(gfR(d)), "YD"]; }
function gfShot(sh) { return sh.putt ? [String(gfR(sh.total * 3)), "FT"] : [String(gfR(sh.total)), "YD"]; }
function gfSplit(g, sh) {
  const b = makeBuf(192); let [n, u] = gfPin(g); text(b, 3, 1, "TO PIN", GF.GREY); gfBig(b, 3, 10, n, u, GF.PIN);
  for (const x of [73, 119]) rect(b, x, 2, x, 29, GF.LINE);
  const rows = g.hole && g.par ? [[`HOLE ${g.hole}`, C.W], [`PAR ${g.par}`, GF.GREY]] : []; if (g.stroke) rows.push([`SHOT ${g.stroke}`, GF.YEL]); if (g.club && rows.length < 2) rows.push([gfClub(g.club), C.W]);
  if (sh && !sh.putt && rows.length < 3) rows.push([`${gfR(sh.speed)} MPH`, GF.CYAN]);
  rows.forEach(([t, c], i) => text(b, 96 - (tw(t) >> 1), (rows.length === 1 ? 12 : rows.length === 2 ? 7 : 2) + i * 10, t, c));
  if (sh) { [n, u] = gfShot(sh); text(b, 124, 1, gfClub(sh.club) || "LAST SHOT", GF.GREY); gfBig(b, 124, 10, n, u, C.W); }
  else { text(b, 124, 1, "LAST SHOT", GF.GREY); text(b, 124, 14, "READY", dimC(C.W, 0.6), 2); }
  return b; }
function gfMap(g, sh) {
  const W = 192, b = makeBuf(W); let [n, u] = gfPin(g); text(b, 3, 1, n, GF.PIN, 2); text(b, 3 + tw(n, 2) + 3, 8, u === "FT" ? "FT TO PIN" : "TO PIN", GF.GREY);
  if (sh) { [n, u] = gfShot(sh); gfRight(b, W - 3, 1, n, C.W, 2); gfRight(b, W - 7 - tw(n, 2), 8, gfClub(sh.club) || "LAST", GF.GREY); }
  else gfRight(b, W - 3, 8, "READY", GF.GREY);
  rect(b, 4, 22, 14, 28, GF.TURF2); rect(b, 22, 21, 158, 29, GF.TURF); rect(b, 24, 20, 156, 30, GF.TURF);
  for (let x = 26; x < 150; x += 12) rect(b, x, 21, x + 5, 29, dimC(GF.TURF2, 0.85));
  for (let y = 18; y < 32; y++) { const h = gfR(Math.sqrt(Math.max(0, 1 - ((y - 24.5) / 7) ** 2)) * 11.5); rect(b, 177 - h, y, 177 + h, y, GF.GREEN); }
  gfFlag(b, 178, 26, 9);
  const k = g.hole_yds ? Math.min(1, Math.max(0, 1 - g.to_pin / g.hole_yds)) : 0, bx = gfR(9 + k * 169);
  for (let x = 9; x < bx; x += 4) gfPx(b, x, 25, GF.YEL);
  if (!g.pin_wait) rect(b, bx - 1, 24, bx + 1, 26, C.W); return b; }
function gfRange(g, sh) {
  const W = 192, b = makeBuf(W);
  if (!sh) { text(b, 6, 4, "GOLF MODE", GF.PIN, 2); text(b, 6, 23, "READY WHEN YOU ARE", GF.GREY); rect(b, 140, 28, W - 1, 31, GF.TURF); rect(b, 160, 28, 184, 29, GF.GREEN); gfFlag(b, 172, 27, 15); return b; }
  const [n, u] = gfShot(sh); text(b, 3, 1, gfClub(sh.club) || "LAST SHOT", GF.GREY); gfBig(b, 3, 10, n, u, C.W); rect(b, 73, 2, 73, 29, GF.LINE);
  const off = gfR(Math.abs(sh.offline || 0)), rows = sh.putt ? [["BALL", `${sh.speed.toFixed(1)} MPH`, GF.CYAN]] :
    [["CARRY", `${gfR(sh.carry)} YD`, GF.PIN], ["BALL", `${gfR(sh.speed)} MPH`, GF.CYAN], ...(sh.offline == null ? [] : [["OFFLINE", off ? `${off} YD ${sh.offline > 0 ? "R" : "L"}` : "STRAIGHT", GF.YEL]])];
  rows.forEach(([l, v, c], i) => { text(b, 79, 2 + i * 10, l, GF.GREY); gfRight(b, W - 3, 2 + i * 10, v, c); }); return b; }
function gfFlight(sh, t) {
  const W = 192, b = makeBuf(W), total = Math.max(1, sh.total), carry = Math.max(1, Math.min(sh.carry, sh.total)), pin = +sh.from || 0;
  const scale = (pin >= total ? 174 : 160) / Math.max(pin, total), x0 = 8, xc = 8 + carry * scale, xe = 8 + total * scale;
  for (let x = 0; x < W; x += 12) { rect(b, x, 28, x + 5, 31, GF.TURF2); rect(b, x + 6, 28, x + 11, 31, GF.TURF); }
  if (pin) { const xp = gfR(8 + pin * scale); rect(b, xp - 13, 28, xp + 13, 29, GF.GREEN); gfFlag(b, xp, 27, 13, t); }
  const peak = Math.min(23, 6 + carry * 0.12), at = u => { if (u <= 1) return [x0 + (xc - x0) * u, 26 - peak * Math.sin(Math.PI * u ** 1.12)];
    const r = 1 - (1 - Math.min(1, (u - 1) / 0.35)) ** 2; return [xc + (xe - xc) * r, 26 - 1.5 * Math.abs(Math.sin(r * 9)) * (1 - r)]; };
  const u = Math.min(1.35, t / (GF.FLIGHT - 0.4) * 1.35);
  for (let j = 0; j < 60; j++) { const v = u * j / 60; if (v <= 1) gfPx(b, ...at(v), dimC(GF.YEL, 0.15 + 0.55 * j / 60)); }
  const [bx, by] = at(u); rect(b, gfR(bx) - 1, gfR(by) - 1, gfR(bx), gfR(by), C.W);
  const yd = u <= 1 ? carry * u : carry + (total - carry) * (1 - (1 - (u - 1) / 0.35) ** 2), n = String(u >= 1.35 ? gfR(yd) : Math.floor(yd));
  const long = xc - x0 >= 90, cx = long ? gfR((x0 + xc) / 2) - 9 : xe < 105 ? 150 : 40, nw = tw(n, 2);
  text(b, cx - (nw >> 1), long ? 11 : 2, n, C.W, 2); text(b, cx + nw - (nw >> 1) + 3, long ? 18 : 9, "YD", GF.GREY); return b; }
function gfResult(g, sh, t) {
  const b = makeBuf(192), n = String(gfR(sh.total)); text(b, 8, 5, n, t < 0.8 && Math.floor(t * 6) % 2 === 0 ? GF.YEL : C.W, 3); text(b, 8 + tw(n, 3) + 4, 5, "YDS", GF.GREY, 2);
  if (t > 0.3) { const [pn, u] = gfPin(g); text(b, 110, 3, gfClub(sh.club) || "NICE SHOT", GF.GREY); text(b, 110, 13, `CARRY ${gfR(sh.carry)}`, GF.CYAN);
    text(b, 110, 23, g.to_pin && !g.pin_wait ? `${pn} ${u === "FT" ? "FT " : ""}TO PIN` : `${gfR(sh.speed)} MPH`, GF.PIN); }
  return b; }
function gfPutt(sh, t) {
  const W = 192, b = makeBuf(W), k = 1 - (1 - Math.min(1, t / 1.6)) ** 2, feet = sh.total * 3, pin = (+sh.from || 0) * 3, scale = 150 / Math.max(feet, pin, 1);
  rect(b, 0, 26, W - 1, 31, [25, 130, 48]);
  if (pin) { const xp = gfR(20 + pin * scale); rect(b, xp - 3, 26, xp + 3, 28, [0, 0, 0]); gfFlag(b, xp, 26, 20, t); }
  const x = gfR(20 + feet * k * scale), n = String(gfR(feet * k)); for (let q = 22; q < x; q += 5) gfPx(b, q, 25, dimC(GF.YEL, 0.4));
  rect(b, x - 1, 24, x, 25, C.W); text(b, 30, 4, n, C.W, 2); text(b, 30 + tw(n, 2) + 3, 11, "FT PUTT", GF.GREY); return b; }
function gfHole(diff, t) {
  const W = 192, b = makeBuf(W), word = { "-1": "BIRDIE!", "-2": "EAGLE!" }[diff] || "ALBATROSS!", cols = [GF.PIN, GF.YEL, C.W, GF.RED];
  for (let i = 0; i < 70; i++) { const y = (t - (i * 7 % 23) / 23 * 1.6) * (12 + i * 5 % 11); if (y >= 0 && y < 32) gfPx(b, (i * 53) % W, Math.floor(y), dimC(cols[i % 4], 0.55)); }
  const s = word.length < 8 ? 3 : 2, w = tw(word, s), y = (32 - 7 * s) >> 1, x = (W - w - 36) >> 1; rect(b, x - 3, y - 2, x + w + 40, y + 7 * s + 1, [0, 0, 0]);
  text(b, x, y, word, Math.floor(t * 4) % 2 ? GF.YEL : C.W, s); text(b, x + w + 8, y, String(diff), GF.RED, s); return b; }
function gfSeconds(sh) { return sh.putt ? GF.PUTT : GF.FLIGHT + GF.RESULT; }
function golfBuf(g, shotT, nowS, holeT = null) {
  const sh = g.shot;
  if (sh && shotT != null && shotT < gfSeconds(sh)) return sh.putt ? gfPutt(sh, shotT) : shotT < GF.FLIGHT ? gfFlight(sh, shotT) : gfResult(g, sh, shotT - GF.FLIGHT);
  if (g.hole_result && holeT != null && holeT < GF.HOLE) return gfHole(g.hole_result.diff, holeT);
  if (!g.to_pin) return gfRange(g, sh);
  return g.layout === "map" || (g.layout === "both" && Math.floor(nowS / GF.SWAP) % 2) ? gfMap(g, sh) : gfSplit(g, sh); }
class GolfShotClock { // starts each shot's animation once, when it first arrives
  elapsed(sh, now) { if (!sh) return null; if (sh.id !== this.id) { this.id = sh.id; this.t0 = (sh.age || 0) < 10 ? now : null; } return this.t0 == null ? null : now - this.t0; }
  playing(sh, now, secs) { const t = this.elapsed(sh, now); return t != null && t < (secs || gfSeconds(sh)); } }
// a pretend hole for the "Preview golf mode" buttons: [seconds until the next step, golf state]
function golfDemoSteps(layout = "split") {
  const id = Date.now(), base = { layout, hole_yds: 412, pin_wait: false, hole: 4, par: 4 };
  const drive = { id: id + "a", age: 0, club: "DR", carry: 264, total: 287, speed: 158, offline: 6, putt: false, from: 412 };
  const iron = { id: id + "b", age: 0, club: "I9", carry: 117, total: 120, speed: 94, offline: -2, putt: false, from: 125 };
  const putt = { id: id + "c", age: 0, club: "PT", carry: 5, total: 5, speed: 5, offline: 0, putt: true, from: 4.7 };
  return [[3, { ...base, club: "DR", to_pin: 412, stroke: 1, shot: null }], [4, { ...base, club: "DR", to_pin: 412, pin_wait: true, stroke: 2, shot: drive }],
    [6, { ...base, club: "I9", to_pin: 125, stroke: 2, shot: drive }], [4, { ...base, club: "I9", to_pin: 125, pin_wait: true, stroke: 3, shot: iron }],
    [6, { ...base, club: "PT", to_pin: 4.7, stroke: 3, shot: iron }], [4, { ...base, club: "PT", to_pin: 4.7, pin_wait: true, stroke: 4, shot: putt }],
    [5, { ...base, club: "I7", to_pin: 165, hole_yds: 165, hole: 5, par: 3, stroke: 1, shot: putt, hole_result: { id: id + "d", age: 0, diff: -1 } }]]; }
// ---- night schedule (same rules as device/scoretime/app.py night_mode) ----
function nightMode(settings) {
  const n = (settings || {}).night || {}; if (n.mode !== "dim" && n.mode !== "blank") return null;
  let hm; try { hm = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: settings.timezone || undefined }).format(new Date()); }
  catch (e) { hm = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date()); }
  const m = v => { const [h, mm] = (v || "0:0").split(":"); return (+h % 24) * 60 + +mm; };
  const cur = m(hm), st = m(n.start || "23:00"), en = m(n.end || "07:00");
  return (st < en ? cur >= st && cur < en : cur >= st || cur < en) ? n.mode : null;
}

class LedPreview {
  constructor(canvas) { this.c = canvas; canvas.width = 192 * SCALE; canvas.height = 32 * SCALE; this.ctx = canvas.getContext("2d");
    this.strip = buildStrip([]); this.off = 0; this.speed = 1; this.bright = 1; this.alerts = []; this.blank = false; this.tick = this.tick.bind(this); this.raf = requestAnimationFrame(this.tick); this.last = 0; }
  set(games, idle, messages, players, ticker, fantasy) {
    if (idle !== undefined) this.idle = idle;
    if (idle && "countdown" in idle) this.countdown = idle.countdown;
    if (fantasy !== undefined) this.fantasy = fantasy;
    if (ticker !== undefined) this.ticker = ticker;
    if (players !== undefined) this.players = players;
    if (messages !== undefined) this.messages = messages;
    this.games = games;
    this.focusGame = games.length === 1 && "focus_team" in games[0] ? games[0] : null;
    this.setStrip(buildStrip(games, this.logos !== false, this.idle, this.messages, this.players, (this.tickerAlways || !games.some(g => g.state === "in")) ? this.ticker : null, this.fantasy));
    if (!this.onLogo) { this.onLogo = () => { if (this.games && this.strip === this.gamesStrip) this.set(this.games); }; LOGO_LISTENERS.add(this.onLogo); }
    this.gamesStrip = this.strip;
  }
  playGolfDemo(layout, done) { // pretend hole; the real state comes back after it
    const steps = golfDemoSteps(layout); clearTimeout(this.golfDemo); this.golfDemo = 1;
    const next = () => { const st = steps.shift(); if (!st) { this.golfDemo = null; this.golf = this.golfLive || null; if (done) done(); return; }
      this.golf = st[1]; this.golfDemo = setTimeout(next, st[0] * 1000); };
    next(); }
  setGolf(g) { this.golfLive = g || null; if (!this.golfDemo) this.golf = this.golfLive; }
  setStrip(buf) { this.strip = buf; if (buf.w <= 192) this.off = 0; else this.off %= buf.w; }
  stop() { cancelAnimationFrame(this.raf); clearTimeout(this.golfDemo); if (this.onLogo) LOGO_LISTENERS.delete(this.onLogo); }
  tick(ts) {
    this.raf = requestAnimationFrame(this.tick);
    if (ts - this.last < 25) return; const dt = Math.min(0.1, (ts - this.last) / 1000); this.last = ts;
    const { ctx } = this, k = this.bright;
    const min = Math.floor(Date.now() / 60000);
    if (this.idle && this.games && min !== this.lastMin && this.strip === this.gamesStrip) { this.lastMin = min; this.set(this.games); }
    let s = this.strip;
    if (this.focusGame && s === this.gamesStrip) s = focusBuf(this.focusGame, this.logos !== false, ts / 1000, this.show);
    // game day countdown: takes turns with the board, stays up in the last 5 minutes, kickoff animation at zero
    const cg = this.countdownOn !== false ? this.countdown : null, cs = cdSecondsLeft(cg);
    if (cg && !this.blank && cdDueKickoff(cs) && !KICKED_OFF.has(cg.id)) {
      KICKED_OFF.add(cg.id); this.alerts.splice(this.alerts.length && this.alerts[0].t0 ? 1 : 0, 0, { kind: "kickoff", game: cg, seconds: CD.HYPE, logos: this.logos !== false });
    } else if (cg && cdShowing(cs, Date.now() / 1000, !!(this.focusGame && this.focusGame.id === cg.id))) s = countdownBuf(cg, cs, this.logos !== false);
    // golf: a shot plays right away, score alerts show between shots
    this.golfClock ||= new GolfShotClock(); this.holeClock ||= new GolfShotClock(); const gf = this.golf, gt = gf ? this.golfClock.elapsed(gf.shot, ts / 1000) : null;
    if (gf) s = golfBuf(gf, gt, Date.now() / 1000, this.holeClock.elapsed(gf.hole_result, ts / 1000));
    const swing = gf && (this.golfClock.playing(gf.shot, ts / 1000) || this.holeClock.playing(gf.hole_result, ts / 1000, GF.HOLE)) && !(this.alerts.length && this.alerts[0].t0);
    if (this.blank) { s = makeBuf(192); this.alerts = []; }
    else if (swing) {}
    else if (this.alerts.length) {
      const al = this.alerts[0]; al.t0 ||= ts; const t = (ts - al.t0) / 1000;
      if (t < (al.seconds || ALERT_SECONDS)) s = alertBuf(al, t); else this.alerts.shift();
    }
    ctx.fillStyle = "#080808"; ctx.fillRect(0, 0, 192 * SCALE, 32 * SCALE);
    const scroll = s === this.strip && s.w > 192, base = scroll ? Math.floor(this.off) : -Math.floor((192 - s.w) / 2);
    for (let y = 0; y < 32; y++) for (let x = 0; x < 192; x++) {
      let sx = x + base; if (scroll) sx %= s.w; let r = 0, g = 0, bl = 0;
      if (sx >= 0 && sx < s.w) { const o = (y * s.w + sx) * 3; r = s.px[o]; g = s.px[o + 1]; bl = s.px[o + 2]; }
      ctx.fillStyle = (r | g | bl) ? `rgb(${r * k | 0},${g * k | 0},${bl * k | 0})` : "#161616";
      ctx.beginPath(); ctx.arc(x * SCALE + 2, y * SCALE + 2, 1.55, 0, 6.3); ctx.fill();
    }
    // pps: LED pixels per second (the app's speed slider); speed: old 1-3 setting, 40 px/s per step
    if (scroll && !this.paused) this.off = (this.off + (this.pps || this.speed * 40) * dt) % s.w;
  }
}

