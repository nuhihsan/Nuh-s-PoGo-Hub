/* Reads a printed card number such as 215/203 on the phone itself. A small network, trained only for this job, runs here so the camera stays smooth. */
const CH = '0123456789/TGSVWHPM-', BX = 8, BY = 1, MAXW = 1536;
let layers = null, fast = null;
const ready = (async () => {
  const ok = async u => { const r = await fetch(u); if (!r.ok) throw Error(u); return r; };
  const [meta, buf] = await Promise.all([ok('reader.json').then(r => r.json()), ok('reader.bin').then(r => r.arrayBuffer())]), q = new Int16Array(buf);
  layers = meta.map(l => { const w = new Float32Array(l.n); for (let i = 0; i < l.n; i++) w[i] = q[l.at + i] * l.s; return {...l, w, b: Float32Array.from(l.b)}; });
  try { fast = await setUp(await (await ok('reader.wasm')).arrayBuffer()); } catch { fast = null; } /* an older phone uses the plain version below */
})();
ready.catch(() => {});
/* ---------- the quick way: vector instructions ---------- */
async function setUp(code) {
  const {instance} = await WebAssembly.instantiate(code, {}), x = instance.exports, size = (c, h, w) => c * (h + 2 * BY) * (w + 2 * BX);
  let at = x.base(); const take = n => { const p = at; at = (at + n * 4 + 63) & ~63; return p; };
  const L = layers.map(l => ({...l, pw8: take(l.n), pb: take(l.o)})), A = take(size(16, 32, MAXW)), B = take(size(16, 32, MAXW));
  const need = at - x.memory.buffer.byteLength; if (need > 0) x.memory.grow(Math.ceil(need / 65536));
  const f = new Float32Array(x.memory.buffer); L.forEach((l, i) => { f.set(layers[i].w, l.pw8 / 4); f.set(layers[i].b, l.pb / 4); });
  return (strip, w) => {
    let a = A, b = B, c = 1, h = 32; const S = w + 2 * BX; f.fill(0, a / 4, a / 4 + size(1, 32, w)); for (let y = 0; y < 32; y++) f.set(strip.subarray(y * w, y * w + w), a / 4 + (y + BY) * S + BX);
    const swap = () => { const t = a; a = b; b = t; };
    L.forEach((l, i) => { const last = i === L.length - 1; x.conv(a, c, h, w, l.pw8, l.pb, l.o, l.kh, l.kw, l.ph, l.pw, l.dw, last ? 0 : 1, b);
      if (i > 4 && !last) x.plus(b, a, size(c, h, w)); swap(); c = l.o; h = h - l.kh + 1 + 2 * l.ph;
      if (i < 3) { const k = i < 2 ? 2 : 1; x.pool(a, c, h, w, 2, k, b); swap(); h >>= 1; w = w / k | 0; } });
    const o = new Float32Array(c * w), R = w + 2 * BX; for (let k = 0; k < c; k++) o.set(f.subarray(a / 4 + (k * 3 + 1) * R + BX, a / 4 + (k * 3 + 1) * R + BX + w), k * w);
    return {d: o, c, w};
  };
}
/* ---------- the plain way ---------- */
function conv(x, l) {
  const {i: ci, o: co, kh, kw, ph, pw, dw, w, b} = l, H = x.h - kh + 1 + 2 * ph, W = x.w - dw * (kw - 1) + 2 * pw, out = new Float32Array(co * H * W), n = H * W;
  for (let o = 0; o < co; o++) {
    const base = o * n; out.fill(b[o], base, base + n);
    for (let c = 0; c < ci; c++) for (let a = 0; a < kh; a++) for (let e = 0; e < kw; e++) {
      const v = w[((o * ci + c) * kh + a) * kw + e]; if (v < 1e-4 && v > -1e-4) continue;
      const y0 = Math.max(0, ph - a), y1 = Math.min(H, x.h + ph - a), sx = e * dw - pw, x0 = Math.max(0, -sx), x1 = Math.min(W, x.w - sx);
      for (let y = y0; y < y1; y++) { let s = (c * x.h + y + a - ph) * x.w + x0 + sx, d = base + y * W + x0; for (let k = x0; k < x1; k++) out[d++] += v * x.d[s++]; }
    }
  }
  return {d: out, c: co, h: H, w: W};
}
const relu = x => { const d = x.d; for (let i = 0; i < d.length; i++) if (d[i] < 0) d[i] = 0; return x; };
function pool(x, ph, pw) { const H = x.h / ph | 0, W = x.w / pw | 0, o = new Float32Array(x.c * H * W); let k = 0; for (let c = 0; c < x.c; c++) for (let y = 0; y < H; y++) for (let i = 0; i < W; i++) { let m = -1e9; for (let a = 0; a < ph; a++) for (let e = 0; e < pw; e++) { const v = x.d[(c * x.h + y * ph + a) * x.w + i * pw + e]; if (v > m) m = v; } o[k++] = m; } return {d: o, c: x.c, h: H, w: W}; }
const add = (a, b) => { for (let i = 0; i < a.d.length; i++) a.d[i] += b.d[i]; return a; };

function plain(s, w) {
  const L = layers; let x = {d: s, c: 1, h: 32, w};
  x = pool(relu(conv(x, L[0])), 2, 2); x = pool(relu(conv(x, L[1])), 2, 2); x = pool(relu(conv(x, L[2])), 2, 1); x = relu(conv(x, L[3])); x = relu(conv(x, L[4]));
  for (let i = 5; i < 8; i++) x = add(relu(conv(x, L[i])), x); return conv(x, L[8]);
}
function run(s, w) {
  const x = fast ? fast(s, w) : plain(s, w), T = x.w, C = x.c, got = []; let prev = 0;
  for (let t = 0; t < T; t++) { let m = -1e9, k = 0, q = 0; for (let c = 0; c < C; c++) { const v = x.d[c * T + t]; if (v > m) { m = v; k = c; } } if (k) { for (let c = 0; c < C; c++) q += Math.exp(x.d[c * T + t] - m); if (k !== prev) got.push([CH[k - 1], 1 / q, t]); else got[got.length - 1][1] = Math.max(got[got.length - 1][1], 1 / q); } prev = k; }
  return got;
}
const FORM = /(?:TG|GG|SV)\d{2,3}\/(?:TG|GG|SV)\d{2,3}|\d{1,3}\/(?:SV|SM|S|M)-P|\d{1,3}\/\d{2,3}|SWSH\d{3}/g;
/* letters far apart belong to different words */
function numbers(got) {
  let word = []; const words = [word], out = []; for (const g of got) { if (word.length && g[2] - word[word.length - 1][2] > 9) words.push(word = []); word.push(g); }
  for (const q of words) for (const m of q.map(a => a[0]).join('').matchAll(FORM)) out.push([m[0], Math.min(...q.slice(m.index, m.index + m[0].length).map(a => a[1]))]);
  return out;
}
/* ---------- finding the card ---------- */
/* a small copy, each pixel the average of what it covers */
function small(g, W, H, w) {
  const k = W / w, h = Math.round(H / k), o = new Float32Array(w * h);
  for (let y = 0; y < h; y++) { const y0 = Math.floor(y * k), y1 = Math.max(y0 + 1, Math.min(H, Math.floor((y + 1) * k))), sy = Math.max(1, (y1 - y0) >> 2); for (let x = 0; x < w; x++) { const x0 = Math.floor(x * k), x1 = Math.max(x0 + 1, Math.min(W, Math.floor((x + 1) * k))), sx = Math.max(1, (x1 - x0) >> 2); let s = 0, n = 0; for (let a = y0; a < y1; a += sy) for (let b = x0; b < x1; b += sx) { s += g[a * W + b]; n++; } o[y * w + x] = s / n; } }
  return {d: o, w, h, k};
}
/* Look for four straight edges in the shape of a card, 63 by 88 mm, at a few tilts. Boxes: middle, width, height, tilt. */
function findCards(g, W, H, angles, least) {
  const S = small(g, W, H, 100), w = S.w, h = S.h, w1 = w + 1, src = S.d, cap = 38, V = new Int32Array(w * (h + 1)), R = new Int32Array(w1 * h), r = new Float32Array(w * h), gx = new Int32Array(w * h), gy = new Int32Array(w * h), mx = (w - 1) / 2, my = (h - 1) / 2;
  const CX = Math.ceil(w / 5), CY = Math.ceil(h / 5), CW = 14, best = new Float32Array(CX * CY * CW), at = new Float32Array(best.length * 5);
  const scan = (deg, widths, near) => {
    const c = Math.cos(deg * Math.PI / 180), s = Math.sin(deg * Math.PI / 180);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const fx = Math.min(w - 1.001, Math.max(0, mx + (x - mx) * c - (y - my) * s)), fy = Math.min(h - 1.001, Math.max(0, my + (x - mx) * s + (y - my) * c)), ix = fx | 0, iy = fy | 0, u = fx - ix, v = fy - iy, p = iy * w + ix; r[y * w + x] = (src[p] * (1 - u) + src[p + 1] * u) * (1 - v) + (src[p + w] * (1 - u) + src[p + w + 1] * u) * v; }
    for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) { const p = y * w + x; gx[p] = Math.min(cap, Math.abs(r[p + 1] - r[p - 1])) * 16; gy[p] = Math.min(cap, Math.abs(r[p + w] - r[p - w])) * 16; }
    /* running totals down and across, each taking the strongest of three neighbours so that a slight tilt still counts */
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const p = y * w + x; V[p + w] = V[p] + Math.max(gx[p], x ? gx[p - 1] : 0, x < w - 1 ? gx[p + 1] : 0); R[y * w1 + x + 1] = R[y * w1 + x] + Math.max(gy[p], y ? gy[p - w] : 0, y < h - 1 ? gy[p + w] : 0); }
    for (const bw of widths) for (let k = 0; k < 3; k++) { const bh = Math.round(bw * (1.355 + k * .042)); if (bh > h - 3) break; const big = Math.pow(bw / w, .35) / 16, wl = 5 * 16 * bw, hl = 5 * 16 * bh, st = near ? 1 : 2;
      for (let y = near ? Math.max(1, near[1] - bh / 2 + my - 4 | 0) : 1, ye = near ? Math.min(h - 1 - bh, y + 9) : h - 1 - bh; y < ye; y += st) { const t = y * w1, b = (y + bh) * w1, v0 = y * w, v1 = (y + bh) * w;
        for (let x = near ? Math.max(1, near[0] - bw / 2 + mx - 4 | 0) : 1, xe = near ? Math.min(w - 1 - bw, x + 9) : w - 1 - bw; x < xe; x += st) {
          const q1 = R[t + x + bw] - R[t + x]; if (q1 < wl) continue; const q2 = R[b + x + bw] - R[b + x]; if (q2 < wl) continue; const q3 = V[v1 + x] - V[v0 + x]; if (q3 < hl) continue; const q4 = V[v1 + x + bw] - V[v0 + x + bw]; if (q4 < hl) continue;
          const a1 = q1 / bw, a2 = q2 / bw, a3 = q3 / bh, a4 = q4 / bh, sc = (Math.min(a1, a2, a3, a4) * 2 + (a1 + a2 + a3 + a4) / 4) * big, ax = x + bw / 2, ay = y + bh / 2, cell = ((ay / 5 | 0) * CX + (ax / 5 | 0)) * CW + Math.min(CW - 1, bw / 8 | 0);
          if (sc > best[cell]) { best[cell] = sc; at[cell * 5] = ax - mx; at[cell * 5 + 1] = ay - my; at[cell * 5 + 2] = bw; at[cell * 5 + 3] = bh; at[cell * 5 + 4] = deg; } } } }
  };
  const top = n => { const ix = []; for (let i = 0; i < best.length; i++) if (best[i] > 14) ix.push(i); ix.sort((a, b) => best[b] - best[a]); const o = []; for (const i of ix) { const a = [...at.subarray(i * 5, i * 5 + 5), best[i]], c = Math.cos(a[4] * Math.PI / 180), s = Math.sin(a[4] * Math.PI / 180), x = a[0] * c - a[1] * s, y = a[0] * s + a[1] * c; if (o.some(q => Math.hypot(q.x - x, q.y - y) < a[2] * .09 && Math.abs(q.a[2] - a[2]) < a[2] * .12)) continue; o.push({x, y, a}); if (o.length >= n) break; } return o; };
  const W2 = []; for (let b = Math.round(w * least); b < w - 2; b += 2) W2.push(b); angles.forEach(d => scan(d, W2));
  const fine = angles.length > 1 ? Math.abs(angles[1] - angles[0]) / 2 : 1; for (const {a} of top(3)) for (const d of [-fine, 0, fine]) { const t = -d * Math.PI / 180; scan(a[4] + d, [a[2] - 1, a[2], a[2] + 1].map(Math.round), [a[0] * Math.cos(t) - a[1] * Math.sin(t), a[0] * Math.sin(t) + a[1] * Math.cos(t)]); }
  return top(5).map(({x, y, a}) => ({cx: (mx + x + .5) * S.k, cy: (my + y + .5) * S.k, w: a[2] * S.k, h: a[3] * S.k, deg: a[4], score: a[5]}));
}
/* ---------- cutting out the bottom of the card ---------- */
/* from and to: how far down the card, 0 to 1. The band comes out level, scaled so that a line rh tall is 32 pixels. */
function band(g, W, H, b, from, to, rh) {
  const k = rh / 32, ow = Math.min(MAXW, Math.ceil(b.w * 1.04 / k / 4) * 4), oh = Math.ceil((to - from) * b.h / k), o = new Float32Array(ow * oh), c = Math.cos(b.deg * Math.PI / 180), s = Math.sin(b.deg * Math.PI / 180), n = Math.max(1, Math.ceil(k * 1.1)), X = -b.w * .52, Y = (from - .5) * b.h;
  for (let y = 0; y < oh; y++) for (let x = 0; x < ow; x++) { let t = 0; for (let a = 0; a < n; a++) for (let e = 0; e < n; e++) { const px = X + (x + (e + .5) / n) * k, py = Y + (y + (a + .5) / n) * k, fx = Math.min(W - 1.001, Math.max(0, b.cx + px * c - py * s - .5)), fy = Math.min(H - 1.001, Math.max(0, b.cy + px * s + py * c - .5)), ix = fx | 0, iy = fy | 0, u = fx - ix, v = fy - iy, p = iy * W + ix; t += (g[p] * (1 - u) + g[p + 1] * u) * (1 - v) + (g[p + W] * (1 - u) + g[p + W + 1] * u) * v; } o[y * ow + x] = t / (n * n); }
  return {d: o, w: ow, h: oh};
}
/* One line of it, with its contrast stretched in windows 256 wide, like the strips it learned from. */
function level(B, y0) {
  const ow = B.w, o = B.d, at = y0 * ow, out = new Float32Array(32 * ow), step = Math.max(1, Math.ceil(ow / 256)), cw = ow / step, lo = [], hi = []; let flat = true;
  for (let k = 0; k < step; k++) { const a = Math.round(k * cw), b = Math.round((k + 1) * cw), hs = new Uint32Array(256); let n = 0; for (let y = 0; y < 32; y++) for (let x = a; x < b; x++) { hs[Math.max(0, Math.min(255, o[at + y * ow + x] | 0))]++; n++; } let s = 0, l = 0, q = 255; while ((s += hs[l]) < n * .01) l++; s = 0; while ((s += hs[q]) < n * .01) q--; if (q - l > 24) flat = false; lo.push(l); hi.push(Math.max(l + 20, q)); }
  if (flat) return null;
  for (let x = 0; x < ow; x++) { const f = Math.max(0, Math.min(step - 1, (x + .5) / cw - .5)), k = f | 0, k2 = Math.min(step - 1, k + 1), u = f - k, l = lo[k] * (1 - u) + lo[k2] * u, q = hi[k] * (1 - u) + hi[k2] * u; for (let y = 0; y < 32; y++) out[y * ow + x] = Math.max(0, Math.min(1, (o[at + y * ow + x] - l) / (q - l))) - .5; }
  return out;
}
const SIZES = [.046, .037, .055];
/* Only a number that a real set has can count. sets: how many cards each printed total really has. */
function real(t, sets) { if (/-P$|^[A-Z]/.test(t)) return true; const [a, b] = t.split('/').map(Number); return !!a && !!b && (sets ? a <= (sets[b] || -9) + 3 : a <= b * 1.7); }
/* b is a with one character missing or wrong: a blurred look at the same number */
function near(a, b) { if (Math.abs(a.length - b.length) > 1) return false; let i = 0, j = 0, n = 0; while (i < a.length && j < b.length) { if (a[i] === b[j]) { i++; j++; } else { if (++n > 1) return false; if (a.length > b.length) i++; else if (a.length < b.length) j++; else { i++; j++; } } } return n + a.length - i + b.length - j <= 1; }
onmessage = async e => {
  const {id, grey, w, h, deep, live, pass = 0, sets, limit} = e.data, t = performance.now();
  try {
    await ready;
    const boxes = findCards(grey, w, h, deep ? [-7.5, -4.5, -1.5, 1.5, 4.5, 7.5] : [-3, 0, 3], live ? .45 : .28), t1 = performance.now();
    const whole = {cx: w / 2, cy: h / 2, w: Math.min(w, h * 63 / 88), h: Math.min(h, w * 88 / 63), deg: 0, whole: true}, sum = {}, odd = {};
    const list = live ? [boxes[0] || whole] : [...boxes.slice(0, 2), whole, ...boxes.slice(2)], stop = t1 + (limit || 5000); let strips = 0, box = null, clear = '';
    /* likeliest first: the best boxes at the usual size, then smaller print, as on a card inside a slab, then larger */
    const plan = list.flatMap((b, i) => SIZES.map((_, z) => [b, z, i + [0, 2.1, 4.2][z]])).sort((a, c) => a[2] - c[2]);
    look: for (const [b, z] of plan) {
      const B = band(grey, w, h, b, .868, 1.012, b.w * SIZES[(z + pass) % SIZES.length]);
      for (let y = B.h - 32; y >= 0; y -= 9) { const s = level(B, y); if (!s) continue; strips++;
        for (const [text, sure] of numbers(run(s, B.w))) { if (sure < .3) continue; if (!real(text, sets)) { odd[text] = (odd[text] || 0) + sure; continue; } sum[text] = (sum[text] || 0) + sure; if (sure > .5) box = b; }
        const r = Object.entries(sum).map(([k, v]) => [k, v + Object.entries(odd).reduce((n, [o, q]) => n + (near(k, o) ? q * .4 : 0), 0)]).sort((a, c) => c[1] - a[1]); if (r[0] && r[0][1] > 1.75 && r[0][1] - (r[1]?.[1] || 0) > 1) { clear = r[0][0]; break look; }
        if (performance.now() > stop) break look; }
    }
    postMessage({id, reads: Object.entries(sum).map(([text, sure]) => ({text, sure})), odd, clear, box: box || (boxes[0]?.score > 30 ? boxes[0] : null), read: !!box, strips, fast: !!fast, find: t1 - t, ms: performance.now() - t});
  } catch (err) { postMessage({id, reads: [], error: String(err?.message || err)}); }
};
